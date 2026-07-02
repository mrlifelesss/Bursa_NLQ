"""Structured-output LLM fallback for the NLQ parser.

Replaces the legacy free-text + fuzzy-canonicalization path (`llm.py`) with
Gemini structured outputs:

- `report_types` is enum-constrained to the canonical vocabulary from
  `announcement_aliases.json` (+ group titles), so no fuzzy canonization is
  needed and the model cannot invent labels.
- `companies` are extracted verbatim, then resolved with an exact
  normalized-alias lookup only (a high-threshold token_sort fuzzy match is
  the last resort; unresolved names are dropped, never passed through raw).
- `time_frame_text` is the verbatim time expression; all date math stays in
  the deterministic `timeframes` module. The LLM does no calendar arithmetic.

Select at runtime with NLQ_LLM_IMPL=structured (see parser.py); model via
NLQ_LLM_MODEL (default gemini-2.5-flash-lite).
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Dict, List, Optional

try:
    from rapidfuzz import fuzz as _fuzz  # type: ignore
except Exception:  # pragma: no cover
    from thefuzz import fuzz as _fuzz  # type: ignore

try:
    from google import genai  # type: ignore
    from google.genai import types  # type: ignore
except Exception:  # pragma: no cover
    genai = None
    types = None

from .models import QueryParseResult
from .reports import _load_title_events
from .text_utils import _normalize_text, _unique_preserve
from .timeframes import _extract_timeframe

_DEFAULT_MODEL = os.getenv("NLQ_LLM_MODEL", "gemini-2.5-flash-lite")
_BATCH_CHUNK = 20
_COMPANY_FUZZY_THRESHOLD = 90

_SYSTEM_INSTRUCTIONS = """אתה מנתח שאילתות בעברית על הודעות חברות לבורסה לניירות ערך בתל אביב.
חלץ מהשאילתה את השדות הבאים, בזהירות ובשמרנות:

- companies: שמות החברות המוזכרות, בדיוק כפי שנכתבו בשאילתה (ללא תיקון או נרמול). אם אין חברה — רשימה ריקה.
- report_types: בחר מרשימת הערכים המותרים רק סוגי דיווח שהשאילתה מבקשת במפורש או במשתמע ברור. אל תוסיף סוגים "ליתר ביטחון". אם מבקשים "כל הדיווחים" או רק מילים כלליות (הודעות/עדכונים/חדשות) — רשימה ריקה.
- quantity: מספר שמכמת את כמות התוצאות המבוקשת בלבד (למשל "10 דוחות"). מספרים בתוך ביטויי זמן או תאריכים אינם quantity.
- time_frame_text: ביטוי הזמן המופיע בשאילתה, מועתק מילה במילה (למשל "בשבוע האחרון", "בין ינואר למרץ 2023", "ברבעון השני של 2024"). אל תחשב תאריכים. אם אין ביטוי זמן — null.
"""


def _report_type_vocabulary(report_aliases: Dict[str, List[str]]) -> List[str]:
    vocab = list(report_aliases.keys())
    for title in _load_title_events().keys():
        if title not in vocab:
            vocab.append(title)
    return vocab


def _response_schema(report_vocab: List[str]):
    return types.Schema(
        type=types.Type.OBJECT,
        properties={
            "companies": types.Schema(type=types.Type.ARRAY, items=types.Schema(type=types.Type.STRING)),
            "report_types": types.Schema(
                type=types.Type.ARRAY,
                items=types.Schema(type=types.Type.STRING, enum=report_vocab),
            ),
            "quantity": types.Schema(type=types.Type.INTEGER, nullable=True),
            "time_frame_text": types.Schema(type=types.Type.STRING, nullable=True),
        },
        required=["companies", "report_types"],
    )


def _batch_response_schema(report_vocab: List[str]):
    item = _response_schema(report_vocab)
    item.properties["index"] = types.Schema(type=types.Type.INTEGER)
    item.required = ["index", "companies", "report_types"]
    return types.Schema(type=types.Type.ARRAY, items=item)


def _build_company_lookup(company_aliases: Dict[str, List[str]]) -> Dict[str, List[str]]:
    """phrase -> ALL owning canonicals (a bare name may belong to several issuers)."""
    lookup: Dict[str, List[str]] = {}
    for canon, arr in company_aliases.items():
        for a in [canon] + list(arr or []):
            n = _normalize_text(a)
            if n and canon not in lookup.setdefault(n, []):
                lookup[n].append(canon)
    return lookup


def _resolve_companies(raw_names: List[str], lookup: Dict[str, List[str]], notes: List[str]) -> List[str]:
    """Exact normalized lookup; token_sort fuzzy >= threshold as last resort.

    An ambiguous phrase returns every owning canonical (candidates for the
    caller/UI to disambiguate). Unresolved names are dropped — a spurious
    company filter is worse than a missing one (the DynamoDB query would
    return the wrong issuer's filings).
    """
    out: List[str] = []
    keys = list(lookup.keys())
    for raw in raw_names:
        n = _normalize_text(str(raw or ""))
        if not n:
            continue
        if n in lookup:
            out.extend(lookup[n])
            continue
        # try stripping a leading Hebrew preposition prefix (ב/ל/כ/ו/מ/ש/ה)
        if len(n) > 3 and n[0] in "בלכומשה":
            n2 = n[1:].lstrip("- ")
            if n2 in lookup:
                out.extend(lookup[n2])
                notes.append(f"company:prefix_stripped:'{raw}'")
                continue
        best_key, best_score = None, 0
        for k in keys:
            if abs(len(k) - len(n)) > max(4, len(n)):
                continue
            score = _fuzz.token_sort_ratio(n, k)
            if score > best_score:
                best_key, best_score = k, score
        if best_key and best_score >= _COMPANY_FUZZY_THRESHOLD:
            out.extend(lookup[best_key])
            notes.append(f"company:fuzzy:'{raw}'->'{'/'.join(lookup[best_key])}' ({best_score})")
        else:
            notes.append(f"company:unresolved_dropped:'{raw}'")
    return _unique_preserve(out)


def _expand_report_titles(report_types: List[str]) -> List[str]:
    """Expand a group title into subtypes only when no specific type was chosen
    (mirrors reports._postprocess_reports: title + specific -> keep specific)."""
    title_map = _load_title_events()
    specifics = [r for r in report_types if r not in title_map]
    out = list(report_types)
    if not specifics:
        # expansion is a query-layer concern; keep the title unless enabled
        if os.getenv("NLQ_EXPAND_TITLES", "0").lower() in ("1", "true", "yes"):
            for rt in report_types:
                if rt in title_map:
                    out.extend(title_map[rt])
                if rt == "מיזוגים ופיצולים":
                    out.extend(["מיזוג פעילות/חברה", "פיצול פעילות/חברה"])
    else:
        out = specifics + [
            r for r in report_types
            if r in title_map and not any(s in title_map[r] for s in specifics)
        ]
    return _unique_preserve(out)


def _result_from_payload(
    data: Dict,
    company_lookup: Dict[str, str],
    raw_text: Optional[str] = None,
) -> QueryParseResult:
    res = QueryParseResult()
    if raw_text is not None:
        res.llm_raw = raw_text

    res.companies = _resolve_companies(list(data.get("companies") or []), company_lookup, res.notes)
    res.report_types = _expand_report_titles([str(x) for x in (data.get("report_types") or [])])

    q = data.get("quantity")
    res.quantity = int(q) if isinstance(q, int) and not isinstance(q, bool) else None

    tf_text = data.get("time_frame_text")
    if isinstance(tf_text, str) and tf_text.strip():
        tf, tf_notes, _ = _extract_timeframe(_normalize_text(tf_text))
        res.time_frame = tf
        res.notes.extend(tf_notes)
        res.notes.append(f"tf:from_llm_text:'{tf_text}'")

    res.notes.append("llm:structured")
    return res


def _get_client():
    if genai is None:
        return None
    api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    if not api_key:
        # fall back to the repo's credential file convention
        cred = Path(__file__).resolve().parents[2] / "credentials" / "gemini.txt"
        if cred.exists():
            api_key = cred.read_text(encoding="utf-8").strip()
    if not api_key:
        return None
    return genai.Client(api_key=api_key)


def parse_structured(
    text: str,
    company_aliases: Dict[str, List[str]],
    report_aliases: Dict[str, List[str]],
    model_name: Optional[str] = None,
) -> Optional[QueryParseResult]:
    """Single-query structured parse. Returns None if the LLM is unavailable/fails."""
    client = _get_client()
    if client is None:
        return None
    model = model_name or _DEFAULT_MODEL
    vocab = _report_type_vocabulary(report_aliases)
    lookup = _build_company_lookup(company_aliases)
    try:
        response = client.models.generate_content(
            model=model,
            contents=f"{_SYSTEM_INSTRUCTIONS}\n\nשאילתה: \"{text}\"",
            config=types.GenerateContentConfig(
                temperature=0.0,
                response_mime_type="application/json",
                response_schema=_response_schema(vocab),
            ),
        )
        raw = getattr(response, "text", None) or ""
        data = json.loads(raw)
        res = _result_from_payload(data, lookup, raw_text=raw)
        res.notes.append(f"Parsed with LLM ({model}, structured).")
        return res
    except Exception as exc:  # pragma: no cover - network/API failures
        fallback = QueryParseResult()
        fallback.notes.append(f"llm:structured:error:{type(exc).__name__}")
        return None


def parse_structured_batch(
    texts: List[str],
    company_aliases: Dict[str, List[str]],
    report_aliases: Dict[str, List[str]],
    model_name: Optional[str] = None,
) -> List[Optional[QueryParseResult]]:
    """Batch structured parse; chunked, aligned with input order (None = failed)."""
    client = _get_client()
    if client is None:
        return [None] * len(texts)
    model = model_name or _DEFAULT_MODEL
    vocab = _report_type_vocabulary(report_aliases)
    lookup = _build_company_lookup(company_aliases)
    schema = _batch_response_schema(vocab)

    results: List[Optional[QueryParseResult]] = [None] * len(texts)
    for chunk_start in range(0, len(texts), _BATCH_CHUNK):
        chunk = texts[chunk_start:chunk_start + _BATCH_CHUNK]
        numbered = "\n".join(f"{i}: {t}" for i, t in enumerate(chunk))
        prompt = (
            f"{_SYSTEM_INSTRUCTIONS}\n\n"
            "לפניך מספר שאילתות ממוספרות. החזר מערך JSON ובו אובייקט אחד לכל שאילתה, "
            "עם השדה index התואם למספר השאילתה.\n\n"
            f"{numbered}"
        )
        try:
            response = client.models.generate_content(
                model=model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=0.0,
                    response_mime_type="application/json",
                    response_schema=schema,
                ),
            )
            raw = getattr(response, "text", None) or ""
            arr = json.loads(raw)
            for obj in arr if isinstance(arr, list) else []:
                if not isinstance(obj, dict):
                    continue
                idx = obj.get("index")
                if not isinstance(idx, int) or not (0 <= idx < len(chunk)):
                    continue
                res = _result_from_payload(obj, lookup)
                res.llm_raw = json.dumps(obj, ensure_ascii=False)
                res.notes.append(f"Parsed with LLM ({model}, structured batch).")
                results[chunk_start + idx] = res
        except Exception:  # pragma: no cover - fall back to per-item calls
            for i, t in enumerate(chunk):
                results[chunk_start + i] = parse_structured(
                    t, company_aliases, report_aliases, model_name=model)
    return results
