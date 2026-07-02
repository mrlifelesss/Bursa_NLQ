"""Eval harness for the NLQ parser against labeled test cases.

Runs the parser over a labeled case file (default: cat_8_bulk_300.json,
whose cases carry `expected_llm_output`) and reports per-field metrics:

- companies / report_types: micro precision / recall / F1 (set comparison,
  alias-canonicalized and normalized on both sides)
- quantity / time_frame: accuracy
- exact-match rate (all fields correct)
- LLM-usage and fuzzy-fallback rates (from result notes)

Usage:
    python -m nlq_parser_v5.eval_harness --mode heuristics
    python -m nlq_parser_v5.eval_harness --mode llm --llm-impl legacy
    python -m nlq_parser_v5.eval_harness --mode llm --llm-impl structured
    (add --limit 30 for a quick smoke run)

Set --today (default 2026-07-02) to pin relative-timeframe math; it is
exported as NLQ_TEST_TODAY for the parser.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

_PKG_DIR = Path(__file__).resolve().parent


def _load_cases(path: Path) -> List[Dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict) and "test_cases" in data:
        return data["test_cases"]
    if isinstance(data, list):
        return data
    raise ValueError(f"Unrecognized case file structure: {path}")


def _build_canonizer(alias_map: Dict[str, List[str]]):
    """Return fn(name) -> canonical (normalized); falls back to normalized input."""
    from .text_utils import _normalize_text

    lookup: Dict[str, str] = {}
    for canon, arr in alias_map.items():
        canon_n = _normalize_text(canon)
        for a in [canon] + list(arr or []):
            lookup.setdefault(_normalize_text(a), canon_n)

    def canonize(name: str) -> str:
        n = _normalize_text(name)
        return lookup.get(n, n)

    return canonize


def _tf_expected_vs_got(expected: Any, res: Any, today: dt.date) -> Tuple[bool, str, str]:
    """Compare expected time_frame against a QueryParseResult's time_frame.

    Expected forms: None | {"unit","value"} | {"start_date","end_date"}.
    Returns (ok, expected_str, got_str).
    """
    tf = res.time_frame
    if tf.kind == "relative" and tf.relative_value is not None and tf.relative_unit:
        got: Optional[Dict[str, Any]] = {"unit": tf.relative_unit.rstrip("s"), "value": int(tf.relative_value)}
        # quarter convention used by the test suite: N quarters == 3N months + 'רבעון' cue
        # NB: plural 'רבעונים' uses a regular nun, so match the stem 'רבעונ' too
        if tf.relative_unit == "months" and tf.relative_value % 3 == 0 and tf.raw and ("רבעון" in tf.raw or "רבעונ" in tf.raw):
            got = {"unit": "quarter", "value": tf.relative_value // 3}
        # 'today'/'yesterday' style day offsets can legitimately be expressed absolutely
    elif tf.kind == "absolute" and tf.start_date and tf.end_date:
        got = {"start_date": tf.start_date.isoformat(), "end_date": tf.end_date.isoformat()}
    else:
        got = None

    if expected in (None, {}, []):
        return got is None, "none", json.dumps(got, ensure_ascii=False)

    exp_str = json.dumps(expected, ensure_ascii=False)
    got_str = json.dumps(got, ensure_ascii=False)
    if got is None:
        return False, exp_str, got_str

    if "unit" in expected:
        exp_rel = {"unit": str(expected["unit"]).rstrip("s").lower(), "value": int(expected["value"])}
        if got == exp_rel:
            return True, exp_str, got_str
        # Accept the absolute expansion of the expected relative frame
        if "start_date" in got:
            unit, value = exp_rel["unit"], exp_rel["value"]
            days = {"day": 1, "week": 7, "month": 30, "quarter": 91, "year": 365}.get(unit)
            if days is not None:
                exp_start = today - dt.timedelta(days=days * value)
                got_start = dt.date.fromisoformat(got["start_date"])
                got_end = dt.date.fromisoformat(got["end_date"])
                if abs((got_start - exp_start).days) <= 3 and abs((got_end - today).days) <= 1:
                    return True, exp_str, got_str
        return False, exp_str, got_str

    # expected absolute
    ok = got.get("start_date") == expected.get("start_date") and got.get("end_date") == expected.get("end_date")
    return ok, exp_str, got_str


def run_eval(
    cases_path: Path,
    mode: str = "heuristics",
    llm_impl: str = "legacy",
    today: str = "2026-07-02",
    limit: Optional[int] = None,
    out_prefix: Optional[str] = None,
) -> Dict[str, Any]:
    os.environ["NLQ_TEST_TODAY"] = today
    os.environ["NLQ_LLM_IMPL"] = llm_impl
    today_d = dt.date.fromisoformat(today)

    from .parser import parse_nlq_batch
    from .text_utils import _load_aliases_from_json

    company_aliases = _load_aliases_from_json(_PKG_DIR / "company_aliases.json")
    report_aliases = _load_aliases_from_json(_PKG_DIR / "announcement_aliases.json")
    comp_canon = _build_canonizer(company_aliases)
    rep_canon = _build_canonizer(report_aliases)

    cases = _load_cases(cases_path)
    if limit:
        cases = cases[:limit]
    texts = [c["user_input"] for c in cases]

    results = parse_nlq_batch(
        texts,
        company_aliases,
        report_aliases,
        allow_llm_fallback=(mode == "llm"),
        force_absolute_timeframe=False,
    )

    # aggregates
    agg = {
        "companies": {"tp": 0, "fp": 0, "fn": 0, "exact": 0, "covers": 0},
        "report_types": {"tp": 0, "fp": 0, "fn": 0, "exact": 0},
        "quantity_ok": 0,
        "time_frame_ok": 0,
        "all_ok": 0,
        "llm_used": 0,
        "fuzzy_used": 0,
        "n": len(cases),
    }
    rows: List[Dict[str, Any]] = []

    for case, res in zip(cases, results):
        exp = case["expected_llm_output"]
        notes = " | ".join(res.notes)
        if "Parsed with LLM" in notes or "llm:" in notes:
            agg["llm_used"] += 1
        if "fallback_fuzzy" in notes or "Fuzzy match" in notes:
            agg["fuzzy_used"] += 1

        exp_comp = {comp_canon(x) for x in (exp.get("company_names") or [])}
        got_comp = {comp_canon(x) for x in (res.companies or [])}
        exp_rep = {rep_canon(x) for x in (exp.get("report_types") or [])}
        got_rep = {rep_canon(x) for x in (res.report_types or [])}

        c_tp, c_fp, c_fn = len(exp_comp & got_comp), len(got_comp - exp_comp), len(exp_comp - got_comp)
        r_tp, r_fp, r_fn = len(exp_rep & got_rep), len(got_rep - exp_rep), len(exp_rep - got_rep)
        agg["companies"]["tp"] += c_tp
        agg["companies"]["fp"] += c_fp
        agg["companies"]["fn"] += c_fn
        agg["report_types"]["tp"] += r_tp
        agg["report_types"]["fp"] += r_fp
        agg["report_types"]["fn"] += r_fn
        comp_exact = exp_comp == got_comp
        # 'covers': every expected company returned (superset OK) — the honest
        # metric for ambiguous aliases where the suite's single label is arbitrary
        agg["companies"]["covers"] += exp_comp <= got_comp
        rep_exact = exp_rep == got_rep
        agg["companies"]["exact"] += comp_exact
        agg["report_types"]["exact"] += rep_exact

        qty_ok = (exp.get("quantity") or None) == (res.quantity or None)
        agg["quantity_ok"] += qty_ok
        tf_ok, tf_exp_s, tf_got_s = _tf_expected_vs_got(exp.get("time_frame"), res, today_d)
        agg["time_frame_ok"] += tf_ok
        all_ok = comp_exact and rep_exact and qty_ok and tf_ok and not res.error
        agg["all_ok"] += all_ok

        rows.append({
            "test_id": case.get("test_id"),
            "input": case.get("user_input"),
            "all_ok": all_ok,
            "companies_ok": comp_exact,
            "expected_companies": " ; ".join(sorted(exp_comp)),
            "got_companies": " ; ".join(sorted(got_comp)),
            "report_types_ok": rep_exact,
            "expected_report_types": " ; ".join(sorted(exp_rep)),
            "got_report_types": " ; ".join(sorted(got_rep)),
            "quantity_ok": qty_ok,
            "expected_quantity": exp.get("quantity"),
            "got_quantity": res.quantity,
            "time_frame_ok": tf_ok,
            "expected_time_frame": tf_exp_s,
            "got_time_frame": tf_got_s,
            "error": res.error or "",
            "notes": notes,
        })

    def prf(d):
        p = d["tp"] / (d["tp"] + d["fp"]) if d["tp"] + d["fp"] else 0.0
        r = d["tp"] / (d["tp"] + d["fn"]) if d["tp"] + d["fn"] else 0.0
        f = 2 * p * r / (p + r) if p + r else 0.0
        out = {"precision": round(p, 3), "recall": round(r, 3), "f1": round(f, 3),
               "exact_rate": round(d["exact"] / agg["n"], 3)}
        if "covers" in d:
            out["covers_expected_rate"] = round(d["covers"] / agg["n"], 3)
        return out

    n = agg["n"]
    summary = {
        "mode": mode,
        "llm_impl": llm_impl if mode == "llm" else None,
        "cases": n,
        "companies": prf(agg["companies"]),
        "report_types": prf(agg["report_types"]),
        "quantity_acc": round(agg["quantity_ok"] / n, 3),
        "time_frame_acc": round(agg["time_frame_ok"] / n, 3),
        "all_fields_exact": round(agg["all_ok"] / n, 3),
        "llm_used_rate": round(agg["llm_used"] / n, 3),
        "fuzzy_used_rate": round(agg["fuzzy_used"] / n, 3),
        "today": today,
    }

    if out_prefix:
        out_csv = Path(f"{out_prefix}.csv")
        out_csv.parent.mkdir(parents=True, exist_ok=True)
        with out_csv.open("w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
        Path(f"{out_prefix}.summary.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    return summary


def main() -> None:
    ap = argparse.ArgumentParser(description="NLQ parser eval harness")
    ap.add_argument("--cases", default=str(_PKG_DIR / "cat_8_bulk_300.json"))
    ap.add_argument("--mode", choices=["heuristics", "llm"], default="heuristics")
    ap.add_argument("--llm-impl", choices=["legacy", "structured"], default="legacy")
    ap.add_argument("--today", default="2026-07-02")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--out", default=None, help="output prefix for per-case CSV + summary JSON")
    args = ap.parse_args()

    summary = run_eval(Path(args.cases), args.mode, args.llm_impl, args.today, args.limit, args.out)
    json.dump(summary, sys.stdout, ensure_ascii=False, indent=2)
    print()


if __name__ == "__main__":
    main()
