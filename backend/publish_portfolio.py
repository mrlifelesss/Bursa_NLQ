"""Validate and publish an approved export without copying pipeline internals."""

import argparse
from collections import Counter
from dataclasses import dataclass
import json
from pathlib import Path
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


def validate_export(export_dir: Path) -> list[PublishedReport]:
    root = export_dir.resolve()
    manifest = _read_json(root / "manifest.json")
    rows = _read_json(root / "index.json")
    if not isinstance(rows, list) or not rows or len(rows) != manifest["report_count"]:
        raise ValueError("Report count does not match the export manifest")

    reports = []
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

        report = _read_json(_asset(root, row["report_path"], "reports", ".json"))
        for field in ("report_id", "form_slug", "page_id", "form_type"):
            if report.get(field) != row.get(field):
                raise ValueError(f"Report detail disagrees with index for /{route}, field {field}")

        pdf_ref = row.get("pdf_path")
        if pdf_ref != report["assets"].get("pdf_path"):
            raise ValueError(f"PDF reference disagrees with index for /{route}")
        pdf = None
        if pdf_ref:
            pdf = _asset(root, pdf_ref, "pdfs", ".pdf")
            with pdf.open("rb") as stream:
                if b"%PDF-" not in stream.read(1024):
                    raise ValueError(f"Invalid PDF for /{route}")
        else:
            missing_pdfs += 1

        detail = schema.report_fields(preview, report["payload"], has_pdf=pdf is not None)
        reports.append(PublishedReport(preview, detail, pdf))
        form_counts[(preview["form_type"], slug)] += 1

    expected_forms = {(row["form_type"], row["form_slug"]): row["count"] for row in manifest["forms"]}
    if form_counts != expected_forms or len(form_counts) != manifest["form_count"]:
        raise ValueError("Form counts do not match the export manifest")
    if missing_pdfs != manifest["missing_pdf_count"]:
        raise ValueError("Missing PDF count does not match the export manifest")
    return reports


def _put_json(s3, bucket: str, key: str, value: object) -> None:
    data = json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    s3.put_object(Bucket=bucket, Key=key, Body=data.encode("utf-8"), ContentType="application/json")


def activate_release(s3, bucket: str, release: str) -> None:
    prefix = schema.release_prefix(release)
    # The catalog is the last object staged, with one entry per successfully uploaded report.
    s3.head_object(Bucket=bucket, Key=f"{prefix}/catalog.json")
    _put_json(s3, bucket, schema.CURRENT_KEY, {"release": release})


def publish_release(s3, bucket: str, reports: list[PublishedReport]) -> str:
    release = uuid4().hex
    prefix = schema.release_prefix(release)
    for report in reports:
        route = schema.report_route(report.preview["form_slug"], report.preview["page_id"])
        _put_json(s3, bucket, f"{prefix}/{route}.json", report.detail)
        if report.pdf:
            s3.upload_file(
                str(report.pdf), bucket, f"{prefix}/{route}.pdf",
                ExtraArgs={"ContentType": "application/pdf", "CacheControl": "private, no-store"},
            )
    _put_json(s3, bucket, f"{prefix}/catalog.json", {"reports": [report.preview for report in reports]})
    activate_release(s3, bucket, release)
    return release


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export_dir", type=Path, nargs="?")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--validate-only", action="store_true")
    mode.add_argument("--publish", action="store_true")
    mode.add_argument("--activate", metavar="RELEASE")
    parser.add_argument("--bucket", help="Private destination S3 bucket")
    args = parser.parse_args()

    if args.activate is None and args.export_dir is None:
        parser.error("export_dir is required to validate or publish")
    if args.activate is not None and args.export_dir is not None:
        parser.error("restore an existing release without an export_dir")
    if not args.validate_only and not args.bucket:
        parser.error("--bucket is required to publish or activate")

    reports = validate_export(args.export_dir) if args.export_dir is not None else []
    if args.validate_only:
        print(f"Validated {len(reports)} reports and {sum(report.pdf is not None for report in reports)} PDFs")
        return

    import boto3

    s3 = boto3.client("s3")
    bucket_access = s3.get_public_access_block(Bucket=args.bucket)["PublicAccessBlockConfiguration"]
    if not all(bucket_access.get(setting) for setting in (
        "BlockPublicAcls", "IgnorePublicAcls", "BlockPublicPolicy", "RestrictPublicBuckets",
    )):
        raise ValueError("The portfolio bucket must block public access")
    if args.activate is not None:
        activate_release(s3, args.bucket, args.activate)
        print(f"Activated release {args.activate}")
    else:
        release = publish_release(s3, args.bucket, reports)
        print(f"Published release {release} ({len(reports)} reports)")


if __name__ == "__main__":
    main()
