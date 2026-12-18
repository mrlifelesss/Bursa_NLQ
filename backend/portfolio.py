"""Serve public previews and authenticated report content from private S3."""

from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime
from functools import lru_cache
import json
import logging
import os
from typing import Literal
import unicodedata

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from fastapi import APIRouter, Depends, HTTPException, Query, Response

if __package__:
    from . import portfolio_data as schema
    from .member_auth import require_member
else:
    import portfolio_data as schema
    from member_auth import require_member

canonical_report_id = schema.canonical_report_id
router = APIRouter(prefix="/portfolio")
logger = logging.getLogger(__name__)
_PRIVATE_HEADERS = {"Cache-Control": "private, no-store"}


@dataclass
class Catalog:
    reports: list[dict]
    by_route: dict[str, dict]
    links: dict[str, str]
    published_at: datetime | None
    earliest_filing_date: date | None
    latest_filing_date: date | None
    object_releases: dict[str, str]
    search_text: list[str]
    orders: dict[str, list[int]]
    companies: list[str]
    forms: list[str]


def _normalize(value: str) -> str:
    return unicodedata.normalize("NFKC", value).casefold()


@lru_cache(maxsize=1)
def _s3():
    return boto3.client("s3", config=Config(signature_version="s3v4"))


def _load_json(bucket: str, key: str) -> tuple[dict, datetime | None]:
    try:
        obj = _s3().get_object(Bucket=bucket, Key=key)
        with closing(obj["Body"]) as stream:
            value = json.load(stream)
        if not isinstance(value, dict):
            raise ValueError("Expected a portfolio JSON object")
        return value, obj.get("LastModified")
    except (BotoCoreError, ClientError, ValueError):
        logger.exception("Unable to read portfolio object %s", key)
        raise HTTPException(503, "Portfolio data is temporarily unavailable") from None


@lru_cache(maxsize=1)
def _catalog(bucket: str, release: str) -> Catalog:
    prefix = schema.release_prefix(release)
    try:
        document, published_at = _load_json(bucket, f"{prefix}/catalog.json")
        reports = [schema.preview_fields(row) for row in document["reports"]]
        by_route = {schema.report_route(row["form_slug"], row["page_id"]): row for row in reports}
        object_releases = {}
        for row in document["reports"]:
            if "object_release" in row:
                schema.release_prefix(row["object_release"])
                object_releases[schema.report_route(row["form_slug"], row["page_id"])] = row["object_release"]
        links = {canonical_report_id(row["report_id"]): f"/{route}" for route, row in by_route.items()}
        if len(reports) != len(links):
            raise ValueError("Duplicate report in portfolio catalog")
    except (AttributeError, KeyError, TypeError, ValueError):
        logger.exception("Invalid portfolio catalog for release %s", release)
        raise HTTPException(503, "Portfolio data is temporarily unavailable") from None
    # Build these once per immutable release, keeping only one release in Lambda memory.
    del document
    dates = {}
    undated = []
    search_text = []
    for index, row in enumerate(reports):
        search_text.append(_normalize(" ".join(row[key] or "" for key in (
            "company", "report_id", "page_id", "form_type", "title", "tier1_one_liner",
        ))))
        if row["date_iso"]:
            try:
                dates[index] = date.fromisoformat(row["date_iso"])
                continue
            except ValueError:
                pass
        undated.append(index)
    newest = sorted(dates, key=dates.get, reverse=True) + undated
    orders = {
        "newest": newest,
        "oldest": sorted(dates, key=dates.get) + undated,
        "company": sorted(newest, key=lambda i: _normalize(reports[i]["company"] or "")),
    }
    return Catalog(
        reports, by_route, links, published_at, min(dates.values(), default=None), max(dates.values(), default=None),
        object_releases, search_text, orders,
        sorted({row["company"] for row in reports if row["company"]}, key=_normalize),
        sorted({row["form_type"] for row in reports}, key=_normalize),
    )


def _active_release(bucket: str) -> tuple[str, Catalog]:
    pointer, _ = _load_json(bucket, schema.CURRENT_KEY)
    release = pointer.get("release")
    if not isinstance(release, str) or not schema.RELEASE_ID.fullmatch(release):
        logger.error("Invalid active portfolio release pointer")
        raise HTTPException(503, "Portfolio data is temporarily unavailable")
    return release, _catalog(bucket, release)


def _bucket() -> str:
    bucket = os.getenv("PORTFOLIO_BUCKET")
    if not bucket:
        raise HTTPException(503, "Portfolio data is temporarily unavailable")
    return bucket


def portfolio_links() -> dict[str, str]:
    """Return stable filing-ID links from the active catalog for NLQ enrichment."""
    bucket = os.getenv("PORTFOLIO_BUCKET")
    return _active_release(bucket)[1].links if bucket else {}


def _read_detail(form_slug: str, page_id: str) -> tuple[str, str, dict]:
    try:
        route = schema.report_route(form_slug, page_id)
    except ValueError:
        raise HTTPException(404, "Report not found") from None
    bucket = _bucket()
    release, catalog = _active_release(bucket)
    preview = catalog.by_route.get(route)
    if preview is None:
        raise HTTPException(404, "Report not found")
    key = f"{schema.release_prefix(catalog.object_releases.get(route, release))}/{route}"
    detail, _ = _load_json(bucket, f"{key}.json")
    try:
        return bucket, key, schema.report_fields(
            preview, detail["payload"], detail["has_pdf"], edu_note=detail.get("edu_note"),
        )
    except (AttributeError, KeyError, TypeError, ValueError):
        logger.exception("Invalid published report for /%s", route)
        raise HTTPException(503, "Portfolio data is temporarily unavailable") from None


@router.get("/previews")
def previews(
    response: Response,
    limit: int | None = Query(None, ge=1, le=100),
    offset: int = Query(0, ge=0),
    q: str = Query("", max_length=256),
    company: str = "",
    form: str = "",
    sort: Literal["newest", "oldest", "company"] = "newest",
    release: str | None = None,
    form_slug: str | None = None,
    page_id: str | None = None,
):
    active, catalog = _active_release(_bucket())
    if release is not None and release != active:
        raise HTTPException(409, "Portfolio changed. Reload the first page.")
    result = {
        "release": active,
        "published_at": catalog.published_at,
        "earliest_filing_date": catalog.earliest_filing_date,
        "latest_filing_date": catalog.latest_filing_date,
        "catalog_total": len(catalog.reports),
    }
    if form_slug is not None or page_id is not None:
        if not form_slug or not page_id:
            raise HTTPException(422, "Provide both form_slug and page_id")
        try:
            row = catalog.by_route[schema.report_route(form_slug, page_id)]
        except (KeyError, ValueError):
            raise HTTPException(404, "Report not found") from None
        result.update(total=1, reports=[row])
    else:
        words = _normalize(q).split()
        indexes = catalog.orders[sort]
        if words or company or form:
            indexes = [
                i for i in indexes
                if (not company or catalog.reports[i]["company"] == company)
                and (not form or catalog.reports[i]["form_type"] == form)
                and (not words or all(word in catalog.search_text[i] for word in words))
            ]
        # Existing clients fetch the entire original archive without query parameters.
        if limit is None and len(indexes) > 2000:
            raise HTTPException(400, "Use limit (1-100) and offset to page through this archive")
        page = indexes[offset:offset + (limit or 2000)]
        result.update(total=len(indexes), reports=[catalog.reports[i] for i in page])
        if not offset:
            result.update(companies=catalog.companies, forms=catalog.forms)
    # Allow room for the Lambda proxy envelope even with unusually long source text.
    if len(json.dumps(result, default=str)) > 4_500_000:
        raise HTTPException(413, "Request a smaller page")
    response.headers["Cache-Control"] = "public, max-age=60" if limit is None else "no-cache"
    return result


@router.get("/reports/{form_slug}/{page_id}", dependencies=[Depends(require_member)])
def detail(form_slug: str, page_id: str, response: Response):
    response.headers.update(_PRIVATE_HEADERS)
    return _read_detail(form_slug, page_id)[2]


@router.get("/reports/{form_slug}/{page_id}/pdf", dependencies=[Depends(require_member)])
def pdf(form_slug: str, page_id: str, response: Response):
    bucket, key, report = _read_detail(form_slug, page_id)
    if not report["has_pdf"]:
        raise HTTPException(404, "No archived PDF for this report")
    try:
        url = _s3().generate_presigned_url(
            "get_object", Params={"Bucket": bucket, "Key": f"{key}.pdf"}, ExpiresIn=300,
        )
    except (BotoCoreError, ClientError):
        logger.exception("Unable to sign portfolio PDF %s", key)
        raise HTTPException(503, "Portfolio data is temporarily unavailable") from None
    response.headers.update(_PRIVATE_HEADERS)
    return {"url": url}
