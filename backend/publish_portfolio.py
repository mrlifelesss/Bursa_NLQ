"""Validate and publish an approved export without copying pipeline internals."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from uuid import uuid4

if __package__:
    from . import portfolio_data as schema
else:
    import portfolio_data as schema


@dataclass
class PublishedReport:
    preview: dict
    detail: dict
    pdf: Path | None


def _read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _asset(root: Path, reference: str, directory: str, suffix: str) -> Path:
    if not isinstance(reference, str) or not reference.startswith(f"{directory}/"):
        raise ValueError(f"Invalid {directory} asset reference")
    path = (root / reference).resolve()
    if not path.is_relative_to(root / directory) or path.suffix.lower() != suffix or not path.is_file():
        raise ValueError(f"Missing or invalid {directory} asset: {reference}")
    return path


def _load_report(root: Path, row: dict, preview: dict) -> PublishedReport:
    route = schema.report_route(preview["form_slug"], preview["page_id"])
    report = _read_json(_asset(root, row["report_path"], "reports", ".json"))
    for field in ("report_id", "form_slug", "page_id", "form_type"):
        if report.get(field) != row.get(field):
            raise ValueError(f"Report detail disagrees with index for /{route}, field {field}")
    source = report.get("source") or {}
    if not isinstance(source, dict):
        raise ValueError(f"Invalid source for /{route}")
    extras = {k: report[k] for k in ("colour", "colour_unsure") if k in report}
    for key in ("html_url", "pdf_url"):
        if key in source:
            extras[f"maya_{key}"] = source[key]
    if extras:
        merged = schema.preview_fields({**preview, **extras})
        if any(field in row and merged[field] != preview[field] for field in extras):
            raise ValueError(f"Report metadata disagrees with index for /{route}")
        preview = merged

    pdf_ref = row.get("pdf_path")
    if pdf_ref != report["assets"].get("pdf_path"):
        raise ValueError(f"PDF reference disagrees with index for /{route}")
    pdf = None
    if pdf_ref:
        pdf = _asset(root, pdf_ref, "pdfs", ".pdf")
        with pdf.open("rb") as stream:
            if b"%PDF-" not in stream.read(1024):
                raise ValueError(f"Invalid PDF for /{route}")
    detail = schema.report_fields(
        preview, report["payload"], has_pdf=pdf is not None, edu_note=report.get("edu_note")
    )
    if preview["form_slug"] == "tase_notice" and (
        detail.get("edu_note") or detail["payload"]["tier2"]["educational_narrative"]
        or detail["payload"]["tier3_professional_analysis"]
    ):
        raise ValueError(f"Exchange notices may contain Tier 1 and Tier 2 only: /{route}")
    return PublishedReport(preview, detail, pdf)


def validate_export(export_dir: Path) -> list[PublishedReport]:
    root = export_dir.resolve()
    manifest = _read_json(root / "manifest.json")
    rows = _read_json(root / "index.json")
    if not isinstance(rows, list) or not rows or len(rows) != manifest["report_count"]:
        raise ValueError("Report count does not match the export manifest")

    previews = []
    routes = set()
    route_by_id = {}
    form_counts = Counter()
    missing_pdfs = 0
    for row in rows:
        preview = schema.preview_fields(row)
        slug, page_id = preview["form_slug"], preview["page_id"]
        route = schema.report_route(slug, page_id)
        filing_id = schema.canonical_report_id(preview["report_id"])
        if route in routes:
            raise ValueError(f"Duplicate report route: /{route}")
        if filing_id in route_by_id:
            raise ValueError(f"Ambiguous filing ID {filing_id}: {route_by_id[filing_id]} and /{route}")
        routes.add(route)
        route_by_id[filing_id] = f"/{route}"

        previews.append(preview)
        missing_pdfs += not row.get("pdf_path")
        form_counts[(preview["form_type"], slug)] += 1

    expected_forms = {(row["form_type"], row["form_slug"]): row["count"] for row in manifest["forms"]}
    if form_counts != expected_forms or len(form_counts) != manifest["form_count"]:
        raise ValueError("Form counts do not match the export manifest")
    if missing_pdfs != manifest["missing_pdf_count"]:
        raise ValueError("Missing PDF count does not match the export manifest")
    with ThreadPoolExecutor(max_workers=8) as pool:
        return list(pool.map(lambda row, preview: _load_report(root, row, preview), rows, previews))


def _source_version(db: sqlite3.Connection) -> int:
    row = db.execute("SELECT v FROM meta WHERE k='version'").fetchone()
    if not row or not str(row[0]).isdigit():
        raise ValueError("Missing summary database version")
    return int(row[0])


def _check_export_version(export_dir: Path, version: int) -> None:
    if export_dir.name not in (f"site_export_v{version}", f"site_export_test{version}"):
        raise ValueError(f"Export folder does not match source version {version}")
    manifest = _read_json(export_dir / "manifest.json")
    for field in ("source_version", "summary_version"):
        if field in manifest and str(manifest[field]) != str(version):
            raise ValueError(f"Export manifest {field} does not match source version {version}")


def _check_summary(report: PublishedReport, row: sqlite3.Row) -> None:
    preview = report.preview
    payload = report.detail["payload"]
    tier2 = payload["tier2"]
    note = report.detail.get("edu_note") or {}
    text = schema.optional_text
    if "colour" not in preview or not preview["tier1_one_liner"]:
        raise ValueError(f"Expected a PC2 export with summary metadata for {row['filing_id']}")
    comparisons = (
        ("t1", preview["tier1_one_liner"], text(row["t1"]) or preview["title"]),
        ("t2", tier2["summary_text"], text(row["t2"])),
        ("t3", payload["tier3_professional_analysis"], text(row["t3"])),
        ("colour", preview["colour"], row["colour"]),
        ("colour_unsure", preview["colour_unsure"], bool(row["colour"] and row["colour_unsure"])),
        ("edu_issue", note.get("issue"), text(row["edu_issue"])),
        ("edu_text", note.get("text"), text(row["edu_text"])),
        ("educational_narrative", tier2["educational_narrative"], text(row["edu_text"])),
    )
    for field, actual, expected in comparisons:
        if actual != expected:
            raise ValueError(f"Summary {row['filing_id']} differs from the database in {field}")


def validate_source(export_dir: Path, reports: list[PublishedReport], db_path: Path, version: int) -> set[str]:
    """Only the winning PC2/PC1 row can confirm a publication or withdrawal."""
    _check_export_version(export_dir, version)
    pending = {schema.canonical_report_id(r.preview["report_id"]): r for r in reports}
    withdrawn = set()
    with closing(sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        if _source_version(db) != version:
            raise ValueError("Summary database version disagrees with export version")
        # Stream the winning rows from a single snapshot, including PC2 withdrawals.
        for row in db.execute("""
            SELECT filing_id, status, t1, t2, t3, colour, colour_unsure, edu_issue, edu_text
            FROM summary AS s WHERE origin='pc2' OR (origin='pc1' AND NOT EXISTS (
                SELECT 1 FROM summary AS local WHERE local.filing_id=s.filing_id AND local.origin='pc2'
            ))
        """):
            fid = str(row["filing_id"])
            if row["status"] == "withdrawn":
                withdrawn.add(fid)
            report = pending.pop(fid, None)
            if report:
                if row["status"] != "active":
                    raise ValueError(f"Cannot publish inactive summary {fid}")
                _check_summary(report, row)
    if pending:
        raise ValueError(f"Cannot publish missing summary {next(iter(pending))}")
    sidecar = export_dir.with_name(export_dir.name + ".dropped.json")
    if sidecar.exists():
        dropped = _read_json(sidecar)
        if not isinstance(dropped, list) or any(schema.canonical_report_id(fid) not in withdrawn for fid in dropped):
            raise ValueError(f"Unconfirmed withdrawals in {sidecar.name}")
    return withdrawn


def _encode(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False, sort_keys=True).encode("utf-8")


def _get_json(s3, bucket: str, key: str) -> tuple[dict, str]:
    obj = s3.get_object(Bucket=bucket, Key=key)
    with closing(obj["Body"]) as stream:
        return json.load(stream), obj["ETag"]


def _put_json(s3, bucket: str, key: str, value: object, **condition) -> None:
    s3.put_object(Bucket=bucket, Key=key, Body=_encode(value), ContentType="application/json", **condition)


def _catalog(s3, bucket: str, release: str) -> dict:
    document, _ = _get_json(s3, bucket, f"{schema.release_prefix(release)}/catalog.json")
    if not isinstance(document["reports"], list) or not document["reports"]:
        raise ValueError("Empty portfolio catalog")
    return document


def _current(s3, bucket: str) -> tuple[str | None, dict]:
    try:
        pointer, etag = _get_json(s3, bucket, schema.CURRENT_KEY)
    except s3.exceptions.NoSuchKey:
        return None, {"IfNoneMatch": "*"}
    schema.release_prefix(pointer["release"])
    return pointer["release"], {"IfMatch": etag}


def _route(row: dict) -> str:
    return schema.report_route(row["form_slug"], row["page_id"])


def _by_id(rows: list[dict]) -> dict[str, dict]:
    result = {}
    routes = set()
    for row in rows:
        fid = schema.canonical_report_id(row["report_id"])
        route = _route(row)
        if not fid or fid in result or route in routes:
            raise ValueError(f"Invalid or duplicate report ID or route: /{route}")
        result[fid] = row
        routes.add(route)
    return result


def plan_release(reports: list[PublishedReport], active: str | None, current: dict,
                 archive_release: str | None, archive: dict, withdrawn: set[str],
                 source_version: int | None) -> tuple[dict, list[PublishedReport]]:
    """Build a complete snapshot. Reuse immutable objects, never the prior PC2 membership."""
    previous = _by_id(current["reports"])
    archived = _by_id(archive["reports"])
    incoming = _by_id([report.preview for report in reports])
    if archived.keys() & (incoming.keys() | withdrawn):
        raise ValueError("Historical IDs overlap with the PC2 cohort. Review the archive before publishing")
    removed = previous.keys() - archived.keys() - incoming.keys()
    if removed - withdrawn:
        raise ValueError(f"Unconfirmed dropped filings: {sorted(removed - withdrawn)[:10]}")
    if len(removed) > 0.05 * len(previous.keys() - archived.keys()):
        raise ValueError(f"Refusing to withdraw over 5% of the prior PC2 catalog ({len(removed)} reports)")
    rows = []
    uploads = []
    for row in archived.values():
        origin = row.get("object_release", archive_release)
        schema.release_prefix(origin)
        rows.append({**schema.preview_fields(row), "object_release": origin})
    for report in reports:
        row = report.preview.copy()
        old = previous.get(schema.canonical_report_id(row["report_id"]), {})
        # PC2 stores source links only. Never infer a local PDF is unchanged from its JSON.
        if not report.pdf:
            row["detail_sha256"] = sha256(_encode(report.detail)).hexdigest()
        if not report.pdf and old.get("detail_sha256") == row["detail_sha256"]:
            row["object_release"] = old.get("object_release", active)
            schema.release_prefix(row["object_release"])
        else:
            uploads.append(report)
        rows.append(row)
    combined = _by_id(rows)
    old_routes = {_route(row): fid for fid, row in previous.items()}
    for fid, row in combined.items():
        route = _route(row)
        if (fid in previous and _route(previous[fid]) != route) or old_routes.get(route, fid) != fid:
            raise ValueError(f"Filing route changed for /{route}")
    print(f"Plan: {len(rows)} reports ({len(archived)} archived, {len(incoming)} incoming), "
          f"{len(uploads)} uploads, {len(removed)} confirmed withdrawals")
    return {"reports": rows, "source_version": source_version, "archive_release": archive_release}, uploads


def activate_release(s3, bucket: str, release: str, **condition) -> None:
    prefix = schema.release_prefix(release)
    # The catalog is the last object staged, with one entry per successfully uploaded report.
    s3.head_object(Bucket=bucket, Key=f"{prefix}/catalog.json")
    _put_json(s3, bucket, schema.CURRENT_KEY, {"release": release}, **condition)


def publish_release(s3, bucket: str, reports: list[PublishedReport], *, catalog: dict | None = None,
                    source_db: Path | None = None, **condition) -> str:
    release = uuid4().hex
    prefix = schema.release_prefix(release)

    def upload(report: PublishedReport):
        route = _route(report.preview)
        _put_json(s3, bucket, f"{prefix}/{route}.json", report.detail)
        if report.pdf:
            s3.upload_file(
                str(report.pdf), bucket, f"{prefix}/{route}.pdf",
                ExtraArgs={"ContentType": "application/pdf", "CacheControl": "private, no-store"},
            )
    with ThreadPoolExecutor(max_workers=8) as pool:
        for _ in pool.map(upload, reports):
            pass
    if catalog is None:
        catalog = {"reports": [report.preview for report in reports]}
    _put_json(s3, bucket, f"{prefix}/catalog.json", catalog)
    if source_db:
        with closing(sqlite3.connect(source_db.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            if _source_version(db) != catalog["source_version"]:
                raise ValueError("Summary database advanced during upload. Retry with the new export")
    activate_release(s3, bucket, release, **condition)
    return release


def _validate(args) -> tuple[list[PublishedReport], set[str]]:
    if args.source_db:
        _check_export_version(args.export_dir, args.source_version)
    reports = validate_export(args.export_dir)
    if len(reports) < args.min_reports:
        raise ValueError(f"Only {len(reports)} reports. Expected at least {args.min_reports}")
    withdrawn = set()
    if args.source_db:
        withdrawn = validate_source(args.export_dir, reports, args.source_db, args.source_version)
    print(f"Validated {len(reports)} reports and {sum(report.pdf is not None for report in reports)} PDFs")
    return reports, withdrawn


def _run(s3, args) -> None:
    bucket = args.bucket
    bucket_access = s3.get_public_access_block(Bucket=bucket)["PublicAccessBlockConfiguration"]
    if not all(bucket_access.get(setting) for setting in (
        "BlockPublicAcls", "IgnorePublicAcls", "BlockPublicPolicy", "RestrictPublicBuckets",
    )):
        raise ValueError("The portfolio bucket must block public access")
    active, condition = _current(s3, bucket)
    if args.activate is not None:
        activate_release(s3, bucket, args.activate, **condition)
        print(f"Activated release {args.activate}")
        return
    current = _catalog(s3, bucket, active) if active else {"reports": []}
    archive_release = args.archive_release
    if current.get("archive_release") and current["archive_release"] != archive_release:
        raise ValueError("Archive release differs from the active catalog")
    last = current.get("source_version")
    if last is not None:
        if args.source_version is None or args.source_version < last:
            raise ValueError("Refusing to publish a stale or unversioned export")
        if args.publish and args.source_version == last:
            _check_export_version(args.export_dir, args.source_version)
            print(f"Version {last} already active in release {active}")
            return
    archive = {"reports": []}
    if archive_release:
        archive = current if archive_release == active else _catalog(s3, bucket, archive_release)
        if archive.get("source_version") is not None:
            raise ValueError("Use the original historical release as the archive")
    reports, withdrawn = _validate(args)
    if not args.source_db and any("colour" in report.preview for report in reports):
        raise ValueError("PC2 publication requires --source-db, --source-version and --archive-release")
    catalog, uploads = plan_release(
        reports, active, current, archive_release, archive, withdrawn, args.source_version
    )
    if args.dry_run:
        print("Dry run complete. No objects written")
        return
    release = publish_release(s3, bucket, uploads, catalog=catalog, source_db=args.source_db, **condition)
    print(f"Published release {release} ({len(catalog['reports'])} reports)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export_dir", type=Path, nargs="?")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--validate-only", action="store_true")
    mode.add_argument("--dry-run", action="store_true", help="Check against the live catalog without S3 writes")
    mode.add_argument("--publish", action="store_true")
    mode.add_argument("--activate", metavar="RELEASE")
    parser.add_argument("--bucket", help="Private destination S3 bucket")
    parser.add_argument("--archive-release", help="Fixed historical release retained alongside the PC2 snapshot")
    parser.add_argument("--source-db", type=Path, help="Check PC2 status and withdrawals in read-only SQLite")
    parser.add_argument("--source-version", type=int, help="Expected PC2 summary version")
    parser.add_argument("--min-reports", type=int, default=1, help="Minimum report count before adding the archive")
    args = parser.parse_args()

    if args.activate is None and args.export_dir is None:
        parser.error("export_dir is required to validate or publish")
    if args.activate is not None and args.export_dir is not None:
        parser.error("restore an existing release without an export_dir")
    if not args.validate_only and not args.bucket:
        parser.error("--bucket is required to publish, dry-run or activate")
    if (args.source_db is None) != (args.source_version is None):
        parser.error("--source-db and --source-version must be used together")
    if args.min_reports < 1 or (args.source_version is not None and args.source_version < 1):
        parser.error("Counts and source versions must be positive")
    if args.activate and (args.source_db or args.archive_release):
        parser.error("Restore an existing release without PC2 options")
    if args.source_db and not args.validate_only and not args.archive_release:
        parser.error("PC2 publications require --archive-release")
    if args.validate_only:
        _validate(args)
        return

    import boto3

    _run(boto3.client("s3"), args)


if __name__ == "__main__":
    main()
