from pathlib import Path
import os
import sys
from time import sleep
from urllib.parse import urlsplit
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from mangum import Mangum
from pydantic import BaseModel, Field
from typing import Any, Dict, Iterable, List, Optional, Tuple
from decimal import Decimal
from datetime import date, datetime
import re, unicodedata
import json

import boto3

if __package__:
    from .member_auth import require_member
    from .portfolio import canonical_report_id, portfolio_links, router as portfolio_router
else:
    from member_auth import require_member
    from portfolio import canonical_report_id, portfolio_links, router as portfolio_router

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from nlq_parser_v5 import (
    parse_nlq,
    DynamoSchemaConfig,
    QueryParseResult,
    build_dynamodb_queries,
)
from nlq_parser_v5.text_utils import _load_aliases_from_json


def _build_alias_lookup(alias_map: Dict[str, List[str]]) -> List[Tuple[str, str]]:
    """Flatten {canonical: [aliases]} into [(alias, canonical)], dedup on normalized alias."""
    lookup: List[Tuple[str, str]] = []
    seen: set[str] = set()
    for canonical, aliases in alias_map.items():
        for alias in aliases:
            alias_value = (alias or "").strip()
            if not alias_value:
                continue
            norm_key = _norm(alias_value)
            if norm_key in seen:
                continue
            seen.add(norm_key)
            lookup.append((alias_value, canonical))  # keep original alias text for display
    return lookup

_HEB_NIKUD = re.compile(r"[\u0591-\u05C7]")
def _norm(s: str) -> str:
    """Normalize Hebrew strings for matching:
    - NFKC, remove niqqud
    - NBSP/narrow NBSP -> space
    - maqaf (־) -> hyphen
    - collapse whitespace
    - casefold
    """
    if not s:
        return ""
    s = unicodedata.normalize("NFKC", s)
    s = _HEB_NIKUD.sub("", s)                       # remove vowel marks (optional)
    s = s.replace("\u00A0", " ").replace("\u202F", " ")  # NBSPs -> space
    s = s.replace("\u05BE", "-").replace("־", "-")       # maqaf -> hyphen
    s = re.sub(r"\s+", " ", s).strip()
    return s.casefold()

def _suggest_from_lookup(lookup: List[Tuple[str, str]], term: str, limit: int) -> List[Dict[str, str]]:
    if not term or not lookup:
        return []
    q = _norm(term)

    prefix: List[Dict[str, str]] = []
    word:   List[Dict[str, str]] = []
    contains: List[Dict[str, str]] = []

    seen_norms: set[str] = set()
    seen_canon: set[str] = set()

    for alias, canonical in lookup:
        an = _norm(alias)
        if not an:
            continue

        item = {"alias": alias, "canonical": canonical}
        canon_key = _norm(canonical) if isinstance(canonical, str) else an

        if an.startswith(q):
            if an in seen_norms or canon_key in seen_canon:
                continue
            seen_norms.add(an)
            seen_canon.add(canon_key)
            prefix.append(item)
            if len(prefix) >= limit:
                # fast exit if we already have enough strong hits
                return prefix[:limit]
            continue

        if f" {q}" in an:
            if an in seen_norms or canon_key in seen_canon:
                continue
            seen_norms.add(an)
            seen_canon.add(canon_key)
            word.append(item)
            continue

        if q in an:
            if an in seen_norms or canon_key in seen_canon:
                continue
            seen_norms.add(an)
            seen_canon.add(canon_key)
            contains.append(item)

    results = (prefix + word + contains)[:limit]
    return results



#Run as uvicorn scripts.server:app --reload --port 8000
#  
# Load aliases exactly like your Streamlit app
package_dir = SCRIPT_DIR / "nlq_parser_v5"
try:
    company_aliases = _load_aliases_from_json(package_dir / "company_aliases.json")
    report_aliases  = _load_aliases_from_json(package_dir / "announcement_aliases.json")
    _company_alias_lookup = _build_alias_lookup(company_aliases)
    _report_alias_lookup = _build_alias_lookup(report_aliases)
except Exception as e:
    raise HTTPException(status_code=500, detail=f"Failed to load aliases: {e}")

app = FastAPI()


def _prevent_member_caching(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


member_router = APIRouter(dependencies=[Depends(require_member), Depends(_prevent_member_caching)])

def _company_name_suggestions(term: str, limit: int) -> List[Dict[str, str]]:
    return _suggest_from_lookup(_company_alias_lookup, term, limit)

def _report_type_suggestions(term: str, limit: int) -> List[Dict[str, str]]:
    return _suggest_from_lookup(_report_alias_lookup, term, limit)

def _smart_suggestions(term: str, limit: int) -> List[Dict[str, str]]:
    results: List[Dict[str, str]] = []
    if not term:
        return results
    company = _company_name_suggestions(term, limit)
    report = _report_type_suggestions(term, limit)
    sources = [(company, "company"), (report, "report")]
    indices = [0, 0]
    seen_aliases: set[str] = set()
    while len(results) < limit and any(idx < len(items) for (items, _), idx in zip(sources, indices)):
        for source_idx, (items, source_type) in enumerate(sources):
            index = indices[source_idx]
            while index < len(items) and len(results) < limit:
                item = items[index]
                index += 1
                indices[source_idx] = index
                alias = (item.get("alias") or "").strip() if isinstance(item, dict) else ""
                if not alias:
                    continue
                alias_key = alias.casefold()
                if alias_key in seen_aliases:
                    continue
                seen_aliases.add(alias_key)
                canonical = item.get("canonical") if isinstance(item, dict) else None
                results.append({
                    "alias": alias,
                    "canonical": canonical,
                    "type": source_type,
                })
                break
    return results

@member_router.get("/company-suggestions")
def company_suggestions(q: str = Query(""), limit: int = Query(8, ge=1, le=50)):
    term = (q or "").strip()
    if not term:
        return {"suggestions": []}
    matches = _company_name_suggestions(term, limit)
    return {"suggestions": matches}

@member_router.get("/report-suggestions")
def report_suggestions(q: str = Query(""), limit: int = Query(8, ge=1, le=50)):
    term = (q or "").strip()
    if not term:
        return {"suggestions": []}
    matches = _report_type_suggestions(term, limit)
    return {"suggestions": matches}

@member_router.get("/smart-suggestions")
def smart_suggestions(q: str = Query(""), limit: int = Query(8, ge=1, le=50)):
    term = (q or "").strip()
    if not term:
        return {"suggestions": []}
    matches = _smart_suggestions(term, limit)
    return {"suggestions": matches}

_allowed_origins = os.getenv("CORS_ALLOW_ORIGINS")
if _allowed_origins is None:
    _allowed_origins = "" if os.getenv("ENV") == "production" else (
        "http://localhost:3000,http://127.0.0.1:3000,"
        "http://localhost:5173,http://127.0.0.1:5173"
    )

app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in _allowed_origins.split(",") if origin.strip()],
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


def _coerce_str(value: Any) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, str):
        stripped = value.strip()
        return stripped or None
    if isinstance(value, (Decimal, int, float)):
        return str(value)
    return str(value)


def _to_iso_date(value: Any) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, (int, float, Decimal)):
        try:
            return datetime.utcfromtimestamp(float(value)).date().isoformat()
        except Exception:
            return None
    if isinstance(value, str):
        txt = value.strip()
        if not txt:
            return None
        normalised = txt.replace('Z', '+00:00')
        try:
            return datetime.fromisoformat(normalised).date().isoformat()
        except Exception:
            match = re.search(r"(\d{4}-\d{2}-\d{2})", txt)
            if match:
                return match.group(1)
    return None


def _filters_from_parse_result(parsed: QueryParseResult) -> Dict[str, Any]:
    filters: Dict[str, Any] = {}
    if parsed.companies:
        filters['companyNames'] = parsed.companies
    if parsed.report_types:
        filters['announcementTypes'] = parsed.report_types
    if parsed.quantity:
        filters['limit'] = parsed.quantity
    if parsed.time_frame:
        filters['timeFrameKind'] = parsed.time_frame.kind
        if parsed.time_frame.start_date:
            filters['startDate'] = parsed.time_frame.start_date.isoformat()
        if parsed.time_frame.end_date:
            filters['endDate'] = parsed.time_frame.end_date.isoformat()
    return filters


def _company_candidates_from_parse_result(parsed: QueryParseResult) -> List[Dict[str, Any]]:
    """Group matched companies by the alias phrase that produced them.
    Groups with more than one canonical are ambiguous mentions ('אשטרום') that
    the UI should offer to disambiguate."""
    by_phrase: Dict[str, List[str]] = {}
    for canonical, phrase in (parsed.matched_company_aliases or {}).items():
        by_phrase.setdefault(phrase, []).append(canonical)
    return [
        {'alias': phrase, 'candidates': sorted(canons)}
        for phrase, canons in by_phrase.items()
        if len(canons) > 1
    ]


def _diagnostics_from_parse_result(parsed: QueryParseResult) -> Dict[str, Any]:
    return {
        'confidence': parsed.confidence,
        'error': parsed.error,
        'matchedCompanyAliases': parsed.matched_company_aliases,
        'matchedReportAliases': parsed.matched_report_aliases,
        'companyCandidates': _company_candidates_from_parse_result(parsed),
    }


def _extract_doc_link(item: Dict[str, Any]) -> Optional[str]:
    direct = _coerce_str(item.get('url') or item.get('doc_link') or item.get('docUrl'))
    if direct:
        return direct
    attached = item.get('attachedFiles') or item.get('files')
    if isinstance(attached, str):
        raw = attached.strip()
        if not raw:
            return None
        if raw.startswith('{') or raw.startswith('['):
            try:
                parsed = json.loads(raw)
            except Exception:
                return raw
            attached = parsed
        else:
            return raw
    if isinstance(attached, dict):
        return _coerce_str(attached.get('url') or attached.get('href'))
    if isinstance(attached, Iterable) and not isinstance(attached, (str, bytes)):
        for entry in attached:
            if isinstance(entry, dict):
                link = _coerce_str(entry.get('url') or entry.get('href'))
                if link:
                    return link
            else:
                link = _coerce_str(entry)
                if link:
                    return link
    return None


def _build_company_info_link(item: Dict[str, Any]) -> Optional[str]:
    link = _coerce_str(item.get('companyInfoLink') or item.get('company_info_link'))
    if link:
        return link
    registration = _coerce_str(item.get('registration_number') or item.get('companyId') or item.get('issuer_id'))
    if registration:
        return f"https://maya.tase.co.il/he/companies/{registration}"
    return None


def _build_stock_graph_link(item: Dict[str, Any]) -> Optional[str]:
    link = _coerce_str(item.get('stockGraphLink') or item.get('stock_graph_link'))
    if link:
        return link
    security_id = _coerce_str(item.get('security_id') or item.get('securityId') or item.get('securityNumber'))
    if security_id:
        return f"https://market.tase.co.il/he/market_data/security/{security_id}/graph"
    return None


def _public_link(value: Optional[str]) -> str:
    if value:
        try:
            parsed = urlsplit(value)
            if parsed.scheme in {"https", "http"} and parsed.hostname:
                return value
        except ValueError:
            pass
    return "#"


def _map_item_to_data_item(item: Dict[str, Any], idx: int) -> Dict[str, Any]:
    company = (
        _coerce_str(item.get('issuerName'))
        or _coerce_str(item.get('company_name_he'))
        or _coerce_str(item.get('company_name_en'))
        or 'Unknown'
    )
    raw_type = item.get('form_type') or item.get('formType') or item.get('events') or item.get('report_type')
    if isinstance(raw_type, dict):
        raw_type = ', '.join(key for key, value in raw_type.items() if value)
    elif isinstance(raw_type, Iterable) and not isinstance(raw_type, (str, bytes)):
        raw_type = ', '.join(str(v) for v in raw_type if v)
    announcement_type = _coerce_str(raw_type) or 'Unknown'

    announcement_date = (
        _to_iso_date(item.get('publicationDate'))
        or _to_iso_date(item.get('submission_date'))
        or _to_iso_date(item.get('publication_date'))
        or ''
    )

    summary = (
        _coerce_str(item.get('subject'))
        or _coerce_str(item.get('title'))
        or _coerce_str(item.get('headline'))
        or ''
    )

    doc_link = _public_link(_extract_doc_link(item))
    company_info_link = _public_link(_build_company_info_link(item))
    stock_graph_link = _public_link(_build_stock_graph_link(item))
    pro_summary_link = _public_link(_coerce_str(item.get('pro_url') or item.get('proUrl') or item.get('analysis_url')))

    return {
        'id': idx,
        'reportId': _coerce_str(item.get('reportId')),
        'companyName': company,
        'announcementType': announcement_type,
        'announcementDate': announcement_date,
        'summary': summary,
        'docLink': doc_link,
        'webLink': doc_link,
        'companyInfoLink': company_info_link,
        'stockGraphLink': stock_graph_link,
        'proSummaryLink': pro_summary_link if pro_summary_link != '#' else doc_link,
    }


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    auto_expand_aliases: bool = True
    force_absolute_timeframe: bool = True


class AnnouncementsRequest(SearchRequest):
    companies_override: list[str] | None = Field(default=None, max_length=50)
    max_items: int = Field(default=50, ge=1, le=500)


def _parse_search(req: SearchRequest) -> QueryParseResult:
    return parse_nlq(
        req.query,
        company_aliases,
        report_aliases,
        auto_expand_aliases=req.auto_expand_aliases,
        force_absolute_timeframe=req.force_absolute_timeframe,
    )


def _announcements_schema() -> DynamoSchemaConfig:
    return DynamoSchemaConfig(
        table_name=os.getenv("ANNOUNCEMENTS_TABLE", "CompanyDisclosuresHebrew"),
        pk_attr="issuerName",
        sk_attr="publicationDate",
        report_type_attr="events",
        report_type_match="map_keys",
        gsi_name_by_report_type=os.getenv("ANNOUNCEMENTS_FORM_INDEX", "form_type-publicationDate-index"),
        gsi_pk_attr="form_type",
        gsi_sk_attr="publicationDate",
        gsi_name_by_date=os.getenv("ANNOUNCEMENTS_DATE_INDEX", "Sort-By-Dates-Index"),
        gsi_date_pk_attr="dummy",
        gsi_date_pk_value=os.getenv("ANNOUNCEMENTS_DATE_PARTITION", "1"),
    )


def _hydrate_index_rows(dynamodb: Any, cfg: DynamoSchemaConfig, items: list[dict]) -> list[dict]:
    """Recover filing IDs and metadata from the base table when a GSI omits reportId."""
    key_names = [attr for attr in (cfg.pk_attr, cfg.sk_attr) if attr]

    def key_tuple(item: dict) -> tuple:
        return tuple(item.get(name) for name in key_names)

    keys = {
        key_tuple(item): {name: item[name] for name in key_names}
        for item in items
        if not item.get("reportId") and all(name in item for name in key_names)
    }
    base_items = {}
    unique_keys = list(keys.values())
    for start in range(0, len(unique_keys), 100):
        request = {cfg.table_name: {"Keys": unique_keys[start:start + 100]}}
        for attempt in range(3):
            if attempt:
                sleep(0.05 * 2 ** (attempt - 1))
            result = dynamodb.batch_get_item(RequestItems=request)
            base_items.update({
                key_tuple(item): item
                for item in result.get("Responses", {}).get(cfg.table_name, [])
            })
            request = result.get("UnprocessedKeys", {})
            if not request:
                break

    return [item if item.get("reportId") else {**item, **base_items.get(key_tuple(item), {})} for item in items]


def _query_announcements(parsed: QueryParseResult, max_items: int) -> list[dict]:
    cfg = _announcements_schema()
    built = build_dynamodb_queries(parsed, cfg)
    if not built:
        return []

    region = os.getenv("ANNOUNCEMENTS_REGION") or os.getenv("AWS_REGION") or "us-east-1"
    dynamodb = boto3.session.Session(region_name=region).resource("dynamodb")
    table = dynamodb.Table(cfg.table_name)
    items = []
    for query in built:
        params = {name: value for name, value in query.api_params.items() if name != "TableName"}
        while len(items) < max_items:
            response = table.query(**params)
            page = (response.get("Items") or [])[:max_items - len(items)]
            if params.get("IndexName"):
                page = _hydrate_index_rows(dynamodb, cfg, page)
            items.extend(page)
            last_key = response.get("LastEvaluatedKey")
            if not last_key:
                break
            params["ExclusiveStartKey"] = last_key
        if len(items) >= max_items:
            break
    return items


@app.get("/health")
def health():
    return {"ok": True}


@member_router.post("/filters")
def extract_filters(req: SearchRequest):
    parsed = _parse_search(req)
    return {
        "filters": _filters_from_parse_result(parsed),
        "diagnostics": _diagnostics_from_parse_result(parsed),
    }


@member_router.post("/announcements")
def announcements(req: AnnouncementsRequest):
    parsed = _parse_search(req)
    if req.companies_override:
        pinned = [company.strip() for company in req.companies_override if company.strip()]
        if pinned:
            parsed.companies = pinned

    rows = _query_announcements(parsed, req.max_items) if not parsed.error else []
    items = [_map_item_to_data_item(row, idx) for idx, row in enumerate(rows, start=1)]
    links = {}
    if any(item["reportId"] for item in items):
        try:
            links = portfolio_links()
        except HTTPException as error:
            if error.status_code != 503:
                raise
    for item in items:
        item["portfolioUrl"] = links.get(canonical_report_id(item["reportId"]))
    return {
        "items": items,
        "fetched": len(items),
        "filters": _filters_from_parse_result(parsed),
        "diagnostics": _diagnostics_from_parse_result(parsed),
    }


app.include_router(member_router)
app.include_router(portfolio_router)
_lambda_adapter = Mangum(app)
_EXECUTE_API_DOMAIN = re.compile(r"[a-z0-9]+\.execute-api\.[a-z0-9-]+\.amazonaws\.com(?:\.cn)?")
_NAMED_STAGE = re.compile(r"[A-Za-z0-9_-]+")


def _without_api_stage(event: dict[str, Any]) -> dict[str, Any]:
    """Use the application path Mangum expects on native HTTP API v2 URLs."""
    if event.get("version") != "2.0":
        return event
    request_context = event.get("requestContext")
    if not isinstance(request_context, dict):
        return event
    domain = request_context.get("domainName")
    stage = request_context.get("stage")
    http = request_context.get("http")
    if (
        not isinstance(domain, str) or not _EXECUTE_API_DOMAIN.fullmatch(domain)
        or not isinstance(stage, str) or not _NAMED_STAGE.fullmatch(stage)
        or not isinstance(http, dict)
    ):
        return event

    path = http.get("path")
    prefix = f"/{stage}"
    if not isinstance(path, str) or (path != prefix and not path.startswith(f"{prefix}/")):
        return event
    # Mangum reads requestContext.http.path for v2 events. Preserve rawPath and the caller's event.
    return {
        **event,
        "requestContext": {
            **request_context,
            "http": {**http, "path": path[len(prefix):] or "/"},
        },
    }


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    return _lambda_adapter(_without_api_stage(event), context)
