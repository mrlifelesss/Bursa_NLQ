"""Serve public previews and authenticated report content from private S3."""

from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime
from functools import lru_cache
import json
import logging
import os

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from fastapi import APIRouter, Depends, HTTPException, Response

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


@lru_cache(maxsize=4)
def _catalog(bucket: str, release: str) -> Catalog:
    prefix = schema.release_prefix(release)
    try:
        document, published_at = _load_json(bucket, f"{prefix}/catalog.json")
        reports = [schema.preview_fields(row) for row in document["reports"]]
        by_route = {schema.report_route(row["form_slug"], row["page_id"]): row for row in reports}
        links = {canonical_report_id(row["report_id"]): f"/{route}" for route, row in by_route.items()}
        if len(reports) != len(links):
            raise ValueError("Duplicate report in portfolio catalog")
    except (AttributeError, KeyError, TypeError, ValueError):
        logger.exception("Invalid portfolio catalog for release %s", release)
        raise HTTPException(503, "Portfolio data is temporarily unavailable") from None
    filing_dates = []
    for row in reports:
        if row["date_iso"]:
            try:
                filing_dates.append(date.fromisoformat(row["date_iso"]))
            except ValueError:
                continue
    return Catalog(reports, by_route, links, published_at, min(filing_dates, default=None), max(filing_dates, default=None))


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
    key = f"{schema.release_prefix(release)}/{route}"
    detail, _ = _load_json(bucket, f"{key}.json")
    try:
        return bucket, key, schema.report_fields(preview, detail["payload"], detail["has_pdf"])
    except (AttributeError, KeyError, TypeError, ValueError):
        logger.exception("Invalid published report for /%s", route)
        raise HTTPException(503, "Portfolio data is temporarily unavailable") from None


@router.get("/previews")
def previews(response: Response):
    release, catalog = _active_release(_bucket())
    response.headers["Cache-Control"] = "public, max-age=60"
    return {
        "release": release,
        "published_at": catalog.published_at,
        "earliest_filing_date": catalog.earliest_filing_date,
        "latest_filing_date": catalog.latest_filing_date,
        "reports": catalog.reports,
    }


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
