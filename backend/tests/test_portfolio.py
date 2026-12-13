import io
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend import portfolio, portfolio_data
from backend.publish_portfolio import activate_release, publish_release, validate_export


class MemoryS3:
    def __init__(self):
        self.objects = {}
        self.timestamps = {}
        self.now = datetime(2026, 12, 10, 16, 30, tzinfo=timezone.utc)
        self.fail_upload = False
        self.signed_keys = []

    def put_object(self, *, Bucket, Key, Body, **_):
        self.objects[Bucket, Key] = Body
        self.timestamps[Bucket, Key] = self.now

    def get_object(self, *, Bucket, Key):
        return {"Body": io.BytesIO(self.objects[Bucket, Key]), "LastModified": self.timestamps.get((Bucket, Key))}

    def head_object(self, *, Bucket, Key):
        self.objects[Bucket, Key]

    def upload_file(self, filename, bucket, key, **_):
        if self.fail_upload:
            raise OSError("Upload interrupted")
        self.objects[bucket, key] = Path(filename).read_bytes()

    def generate_presigned_url(self, operation, *, Params, ExpiresIn):
        self.signed_keys.append((Params["Key"], ExpiresIn))
        return "https://pdf.example/signed"


def write_export(root: Path):
    def write_json(name, value):
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(value), encoding="utf-8")

    report_path = "reports/t049/H123.json"
    pdf_path = "pdfs/t049/H123.pdf"
    row = {
        "report_id": "H123", "page_id": "H123", "form_slug": "t049",
        "form_type": "T049", "company": "Issuer", "title": "Filing title",
        "report_path": report_path, "pdf_path": pdf_path, "summary_text": "private",
    }
    write_json("index.json", [row])
    write_json("manifest.json", {
        "report_count": 1, "form_count": 1, "missing_pdf_count": 0,
        "forms": [{"form_type": "T049", "form_slug": "t049", "count": 1}],
    })
    write_json(report_path, {
        **row,
        "source_pdf_path": "internal/path.pdf",
        "payload": {"tier2": {"summary_text": "Member analysis", "debug": "drop"}},
        "assets": {"pdf_path": pdf_path},
    })
    target = root / pdf_path
    target.parent.mkdir(parents=True)
    target.write_bytes(b"%PDF-1.7")


class PortfolioTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        write_export(self.root)
        self.s3 = MemoryS3()
        self.bucket = "portfolio-test"
        self.app = FastAPI()
        self.app.include_router(portfolio.router)
        self.client = TestClient(self.app)
        self.enterContext(patch.dict(os.environ, {"PORTFOLIO_BUCKET": self.bucket}))
        self.enterContext(patch.object(portfolio, "_s3", return_value=self.s3))
        self.addCleanup(portfolio._catalog.cache_clear)

    def test_publish_rollback_and_incomplete_release(self):
        reports = validate_export(self.root)
        current_key = (self.bucket, portfolio_data.CURRENT_KEY)
        release = publish_release(self.s3, self.bucket, reports)
        self.s3.fail_upload = True
        with self.assertRaises(OSError):
            publish_release(self.s3, self.bucket, reports)
        self.assertEqual(json.loads(self.s3.objects[current_key]), {"release": release})
        self.s3.fail_upload = False
        other = publish_release(self.s3, self.bucket, reports)
        self.assertNotEqual(other, release)
        activate_release(self.s3, self.bucket, release)
        self.assertEqual(json.loads(self.s3.objects[current_key]), {"release": release})

    def test_public_preview_member_detail_pdf_and_crosswalk(self):
        release = publish_release(self.s3, self.bucket, validate_export(self.root))
        preview = self.client.get("/portfolio/previews")
        self.assertEqual(preview.status_code, 200)
        self.assertEqual(preview.json()["release"], release)
        self.assertEqual(set(preview.json()["reports"][0]), set(portfolio_data.PREVIEW_FIELDS))
        self.assertEqual(preview.json()["reports"][0]["tier1_one_liner"], "Filing title")
        self.assertEqual(portfolio.portfolio_links(), {"123": "/reports/t049/H123"})

        path = "/portfolio/reports/t049/H123"
        self.assertEqual(self.client.get(path).status_code, 401)
        self.assertEqual(self.client.get(f"{path}/pdf").status_code, 401)
        self.assertEqual(self.s3.signed_keys, [])

        self.app.dependency_overrides[portfolio.require_member] = lambda: None
        detail = self.client.get(path)
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.headers["Cache-Control"], "private, no-store")
        self.assertEqual(detail.json()["payload"]["tier2"]["summary_text"], "Member analysis")
        self.assertNotIn("debug", detail.json()["payload"]["tier2"])
        self.assertNotIn("internal/", detail.text)
        self.assertEqual(self.client.get(f"{path}/pdf").json(), {"url": "https://pdf.example/signed"})
        self.assertEqual(self.s3.signed_keys, [(f"portfolio/releases/{release}/reports/t049/H123.pdf", 300)])
        self.assertEqual(self.client.get("/portfolio/reports/t049/H404").status_code, 404)

    def test_public_archive_dates_come_from_the_active_catalog(self):
        date_values = ("2026-11-01", "2025-07-02", None, "unknown", "2026-02-31")
        reports = validate_export(self.root)
        sample = reports[0]
        reports = [
            type(sample)(
                {**sample.preview, "date_iso": value, "report_id": str(index), "page_id": str(index)},
                sample.detail,
                None,
            )
            for index, value in enumerate(date_values, start=1)
        ]
        old_published = self.s3.now.isoformat()
        release = publish_release(self.s3, self.bucket, reports)
        self.s3.now = datetime(2026, 12, 13, 19, 15, tzinfo=timezone.utc)
        publish_release(self.s3, self.bucket, reports[:1])
        self.assertEqual(self.client.get("/portfolio/previews").json()["latest_filing_date"], "2026-11-01")
        activate_release(self.s3, self.bucket, release)

        payload = self.client.get("/portfolio/previews").json()
        self.assertEqual(payload["release"], release)
        self.assertEqual(datetime.fromisoformat(payload["published_at"]).isoformat(), old_published)
        self.assertEqual(payload["earliest_filing_date"], "2025-07-02")
        self.assertEqual(payload["latest_filing_date"], "2026-11-01")
        self.assertEqual(len(payload["reports"]), len(date_values))

    def test_export_rejects_ambiguous_ids_and_bad_pdf(self):
        index = self.root / "index.json"
        manifest = self.root / "manifest.json"
        original = json.loads(index.read_text(encoding="utf-8"))
        duplicate = {**original[0], "report_id": "123", "page_id": "123"}
        index.write_text(json.dumps([*original, duplicate]), encoding="utf-8")
        original_manifest = json.loads(manifest.read_text(encoding="utf-8"))
        manifest.write_text(json.dumps({**original_manifest, "report_count": 2}), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Ambiguous filing ID"):
            validate_export(self.root)
        index.write_text(json.dumps(original), encoding="utf-8")
        manifest.write_text(json.dumps(original_manifest), encoding="utf-8")
        (self.root / original[0]["pdf_path"]).write_bytes(b"broken")
        with self.assertRaisesRegex(ValueError, "Invalid PDF"):
            validate_export(self.root)
