"""Shared keys and projections for the approved portfolio export."""

import re
from decimal import Decimal


PORTFOLIO_PREFIX = "portfolio"
CURRENT_KEY = f"{PORTFOLIO_PREFIX}/current.json"
RELEASE_ID = re.compile(r"[0-9a-f]{32}")
ROUTE_COMPONENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}")
PREVIEW_FIELDS = (
    "report_id", "page_id", "form_slug", "form_type", "company",
    "title", "date_iso", "date_display", "tier1_one_liner",
)


def canonical_report_id(value: object) -> str | None:
    if isinstance(value, bool) or not isinstance(value, (str, int, Decimal)):
        return None
    match = re.fullmatch(r"[Hh]?([0-9]{1,30})", str(value).strip())
    return match.group(1) if match else None


def release_prefix(release: str) -> str:
    if not isinstance(release, str) or not RELEASE_ID.fullmatch(release):
        raise ValueError("Invalid portfolio release ID")
    return f"{PORTFOLIO_PREFIX}/releases/{release}"


def report_route(form_slug: str, page_id: str) -> str:
    for part in (form_slug, page_id):
        if not isinstance(part, str) or not ROUTE_COMPONENT.fullmatch(part):
            raise ValueError("Invalid portfolio route")
    return f"reports/{form_slug}/{page_id}"


def optional_text(value: object) -> str | None:
    if value is not None and not isinstance(value, str):
        raise ValueError("Expected a string or null")
    return value.strip() or None if isinstance(value, str) else None


def preview_fields(source: dict) -> dict:
    preview = {key: optional_text(source.get(key)) for key in PREVIEW_FIELDS}
    if not canonical_report_id(preview["report_id"]):
        raise ValueError("Invalid report ID")
    report_route(preview["form_slug"], preview["page_id"])
    if not preview["form_type"]:
        raise ValueError("Missing form type")
    preview["tier1_one_liner"] = preview["tier1_one_liner"] or preview["title"]
    return preview


def report_fields(preview: dict, source_payload: dict, has_pdf: bool) -> dict:
    tier2 = source_payload.get("tier2")
    if tier2 is None:
        tier2 = {}
    if not isinstance(tier2, dict) or not isinstance(has_pdf, bool):
        raise ValueError("Invalid report detail")
    return {
        **preview,
        "payload": {
            "tier1_one_liner": preview["tier1_one_liner"],
            "tier2": {
                key: optional_text(tier2.get(key))
                for key in ("summary_text", "educational_narrative")
            },
            "tier3_professional_analysis": optional_text(
                source_payload.get("tier3_professional_analysis")
            ),
        },
        "has_pdf": has_pdf,
    }
