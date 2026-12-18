import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, call

from scripts.export_portfolio_routes import export_routes


class ExportRoutesTest(unittest.TestCase):
    def test_active_catalog_only(self):
        release = "a" * 32
        with TemporaryDirectory() as folder:
            out = Path(folder) / "routes.json"

            def run(*pages):
                rows = [{"form_slug": "t049", "page_id": page} for page in pages]
                s3 = Mock()
                s3.get_object.side_effect = [
                    {"Body": io.BytesIO(json.dumps(obj).encode())}
                    for obj in ({"release": release}, {"reports": rows})
                ]
                export_routes(s3, "test", out)
                self.assertEqual(s3.get_object.call_args_list, [
                    call(Bucket="test", Key="portfolio/current.json"),
                    call(Bucket="test", Key=f"portfolio/releases/{release}/catalog.json"),
                ])

            with self.assertRaises(ValueError):
                run("../H1")
            self.assertFalse(out.exists())
            run("H2", "H1", "H2")
            with self.assertRaises(FileExistsError):
                run("H3")
            self.assertEqual(json.loads(out.read_text()), ["/reports/t049/H1", "/reports/t049/H2"])
