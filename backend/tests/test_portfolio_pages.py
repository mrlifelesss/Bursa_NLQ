import json
import os
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend import portfolio, portfolio_data as schema
from backend.tests.test_portfolio import MemoryS3


class PortfolioPagesTest(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.include_router(portfolio.router)
        self.client = TestClient(app)
        self.s3 = MemoryS3()
        self.enterContext(patch.dict(os.environ, {"PORTFOLIO_BUCKET": "test"}))
        self.enterContext(patch.object(portfolio, "_s3", return_value=self.s3))
        self.addCleanup(portfolio._catalog.cache_clear)
        self.release = "a" * 32
        self.archive = "b" * 32
        self.rows = [
            dict(report_id=str(i), page_id=str(i), form_slug="t049", form_type="ת049",
                 date_iso=day, company=name, title="Nástroj מניות", payload="private",
                 object_release=self.archive)
            for i, (day, name) in enumerate([
                (None, "Beta"), ("2026-01-02", "Beta"), ("2026-01-02", "Alpha"),
                ("2026-01-01", "Alpha"),
            ])
        ]
        self.put(schema.CURRENT_KEY, {"release": self.release})
        self.put(f"{schema.release_prefix(self.release)}/catalog.json", {"reports": self.rows})

    def put(self, key, value):
        self.s3.put_object(Bucket="test", Key=key, Body=json.dumps(value).encode())

    def fetch(self, **params):
        return self.client.get("/portfolio/previews", params=params)

    def test_stable_pages_and_release_change(self):
        first = self.fetch(limit=1).json()
        self.assertEqual(first["total"], 4)
        self.assertEqual(first["companies"], ["Alpha", "Beta"])
        self.assertEqual(first["forms"], ["ת049"])
        self.assertEqual(first["reports"][0]["report_id"], "1")
        second = self.fetch(limit=1, offset=1, release=self.release).json()
        self.assertNotIn("companies", second)
        self.assertEqual(second["reports"][0]["report_id"], "2")
        self.assertEqual(self.fetch(limit=1, release=self.archive).status_code, 409)
        for params in ({"limit": 101}, {"offset": -1}, {"sort": "invalid"}, {"q": "x" * 257}):
            self.assertEqual(self.fetch(**params).status_code, 422)

    def test_search_and_order(self):
        result = self.fetch(q="מניות  NA\u0301STR", company="Alpha", form="ת049", sort="oldest").json()
        self.assertEqual(result["catalog_total"], 4)
        self.assertEqual(result["total"], 2)
        self.assertEqual([r["report_id"] for r in result["reports"]], ["3", "2"])
        self.assertEqual(self.fetch(form="ת077").json()["total"], 0)
        self.assertEqual(self.fetch(sort="oldest").json()["reports"][-1]["report_id"], "0")
        self.assertEqual(self.fetch(sort="company").json()["reports"][0]["company"], "Alpha")

    def test_public_deep_link_and_reused_member_objects(self):
        preview = self.fetch(form_slug="t049", page_id="2")
        self.assertEqual(preview.json()["total"], 1)
        self.assertNotIn("object_release", preview.text)
        self.assertNotIn("private", preview.text)
        self.assertEqual(self.fetch(form_slug="t049", page_id="99").status_code, 404)
        self.assertEqual(self.fetch(form_slug="t049").status_code, 422)
        key = f"{schema.release_prefix(self.archive)}/reports/t049/2"
        self.put(f"{key}.json", {"payload": {"tier2": {"summary_text": "Member"}}, "has_pdf": True})
        path = "/portfolio/reports/t049/2"
        self.assertEqual(self.client.get(path).status_code, 401)
        self.client.app.dependency_overrides[portfolio.require_member] = lambda: None
        self.assertEqual(self.client.get(path).json()["payload"]["tier2"]["summary_text"], "Member")
        self.assertEqual(self.client.get(path + "/pdf").status_code, 200)
        self.assertEqual(self.s3.signed_keys, [(key + ".pdf", 300)])

    def test_large_archive_requires_pagination(self):
        rows = [dict(self.rows[1], report_id=str(i), page_id=str(i)) for i in range(2001)]
        self.put(f"{schema.release_prefix(self.release)}/catalog.json", {"reports": rows})
        self.assertEqual(self.fetch().status_code, 400)
        last = self.fetch(limit=100, offset=2000).json()
        self.assertEqual(last["total"], 2001)
        self.assertEqual(len(last["reports"]), 1)
