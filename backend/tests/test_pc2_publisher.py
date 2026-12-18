import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from backend import portfolio, portfolio_data as schema, publish_portfolio as pub
from backend.tests.test_portfolio import MemoryS3, write_export


class ConditionalS3(MemoryS3):
    etag = "initial"

    def get_public_access_block(self, **_):
        return {"PublicAccessBlockConfiguration": dict.fromkeys(
            ["BlockPublicAcls", "IgnorePublicAcls", "BlockPublicPolicy", "RestrictPublicBuckets"], True,
        )}

    def get_object(self, **kwargs):
        return {**super().get_object(**kwargs), "ETag": self.etag}

    def put_object(self, **kwargs):
        if kwargs["Key"] == schema.CURRENT_KEY:
            if kwargs.get("IfMatch", self.etag) != self.etag:
                raise ValueError("Pointer changed")
            self.etag += "x"
        super().put_object(**kwargs)


class PC2PublisherTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.bucket = "test"
        self.s3 = ConditionalS3()
        write_export(self.root)
        self.archive = pub.publish_release(self.s3, self.bucket, pub.validate_export(self.root))
        self.export = self.root / "site_export_v3"
        self.db = self.root / "summaries.sqlite"
        with sqlite3.connect(self.db) as db:
            db.executescript("""
                CREATE TABLE meta(k TEXT, v TEXT);
                INSERT INTO meta VALUES ('version', '3');
                CREATE TABLE summary(
                    filing_id INTEGER, status TEXT, origin TEXT, t1 TEXT DEFAULT 'Headline',
                    t2 TEXT DEFAULT 'Members', t3 TEXT, colour TEXT DEFAULT 'red',
                    colour_unsure INTEGER DEFAULT 1, edu_issue TEXT DEFAULT 'issue',
                    edu_text TEXT DEFAULT 'Note', PRIMARY KEY(filing_id, origin)
                );
            """)
            db.executemany("INSERT INTO summary(filing_id,status,origin) VALUES (?, 'active', 'pc1')",
                           [(i,) for i in range(20)])
        db.close()
        self.args = SimpleNamespace(
            bucket=self.bucket, archive_release=self.archive, export_dir=self.export, source_version=3,
            source_db=self.db, min_reports=1, dry_run=False, publish=True, activate=None,
        )
        self.write_snapshot()
        self.addCleanup(portfolio._catalog.cache_clear)

    def write_snapshot(self, count=20):
        def write(name, value):
            path = self.export / name
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_text(json.dumps(value), encoding="utf-8")

        rows = []
        for fid in range(count):
            rid = f"H{fid}"
            path = f"reports/t001/{rid}.json"
            url = f"https://mayafiles.tase.co.il/rhtm/1-1000/{rid}.htm"
            base = dict(report_id=rid, form_slug="t001", page_id=rid, form_type="T001",
                        colour="red", colour_unsure=True)
            rows.append(dict(**base, report_path=path, tier1_one_liner="Headline", maya_html_url=url,
                             edu_note={"text": "Internal only"}, object_release="invalid", tier2="private"))
            write(path, dict(
                **base, assets={"pdf_path": None}, source={"html_url": url, "html_path": "local-only"},
                edu_note={"issue": "issue", "text": "Note", "debug": "local-only"},
                payload={"tier2": {"summary_text": "Members", "educational_narrative": "Note"}},
            ))
        write("index.json", rows)
        write("manifest.json", dict(report_count=count, missing_pdf_count=count, form_count=1,
                                    forms=[dict(form_slug="t001", form_type="T001", count=count)]))

    def sql(self, command):
        with sqlite3.connect(self.db) as db:
            db.executescript(command)
        db.close()

    def current(self):
        return pub._current(self.s3, self.bucket)[0]

    def next_export(self):
        self.export = self.export.rename(self.root / "site_export_v4")
        self.args.export_dir = self.export
        self.args.source_version = 4

    def test_round_trip_and_incremental_withdrawal(self):
        before = self.s3.objects.copy()
        pub._run(self.s3, SimpleNamespace(**{**vars(self.args), "dry_run": True, "publish": False}))
        self.assertEqual(before, self.s3.objects)
        pub._run(self.s3, self.args)
        release = self.current()
        catalog = pub._catalog(self.s3, self.bucket, release)
        self.assertEqual(len(catalog["reports"]), 21)
        self.assertEqual(catalog["reports"][0]["object_release"], self.archive)
        with patch.object(pub, "validate_export", side_effect=AssertionError("should skip")):
            pub._run(self.s3, self.args)
        self.sql("UPDATE meta SET v='4'; INSERT INTO summary(filing_id,status,origin) VALUES(19,'withdrawn','pc2')")
        self.next_export()
        with self.assertRaisesRegex(ValueError, "inactive"):
            pub._run(self.s3, self.args)
        self.write_snapshot(19)
        detail_path = self.export / "reports/t001/H1.json"
        detail_path.write_text(detail_path.read_text().replace("Members", "Changed"), encoding="utf-8")
        self.sql("INSERT INTO summary(filing_id,status,origin,t2) VALUES(1,'active','pc2',' Changed ')")
        self.export.with_suffix(".dropped.json").write_text('["H19"]', encoding="utf-8")
        pub._run(self.s3, self.args)
        new = self.current()
        prefix = schema.release_prefix(new)
        self.assertEqual(sorted(k for _, k in self.s3.objects if k.startswith(prefix)), [
            f"{prefix}/catalog.json", f"{prefix}/reports/t001/H1.json",
        ])
        with patch.object(portfolio, "_s3", return_value=self.s3), patch.object(portfolio, "_bucket", return_value=self.bucket):
            active = portfolio._catalog(self.bucket, new)
            self.assertNotIn("19", active.links)
            self.assertEqual(len(active.reports), 20)
            preview = active.by_route["reports/t001/H0"]
            self.assertEqual(preview["colour"], "red")
            self.assertIs(preview["colour_unsure"], True)
            self.assertTrue(preview["maya_html_url"].endswith("/H0.htm"))
            self.assertFalse({"object_release", "edu_note", "tier2", "detail_sha256"} & preview.keys())
            _, key, report = portfolio._read_detail("t001", "H0")
            self.assertIn(release, key)
            self.assertEqual(report["edu_note"], {"issue": "issue", "text": "Note"})
            self.assertNotIn("local-only", json.dumps(report))
            self.assertEqual(portfolio._read_detail("t001", "H1")[2]["payload"]["tier2"]["summary_text"], "Changed")
            _, key, report = portfolio._read_detail("t049", "H123")
            self.assertIn(self.archive, key)
            self.assertTrue(report["has_pdf"])
        self.args.source_version = 3
        with self.assertRaisesRegex(ValueError, "stale"):
            pub._run(self.s3, self.args)

    def test_unconfirmed_loss_and_mass_withdrawal_leave_pointer_intact(self):
        pub._run(self.s3, self.args)
        release = self.current()
        self.sql("UPDATE meta SET v='4'")
        self.next_export()
        self.write_snapshot(18)
        with self.assertRaisesRegex(ValueError, "Unconfirmed dropped"):
            pub._run(self.s3, self.args)
        self.export.with_suffix(".dropped.json").write_text('["H19"]', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Unconfirmed withdrawals"):
            pub._run(self.s3, self.args)
        self.sql("UPDATE summary SET status='withdrawn' WHERE filing_id >=18")
        with self.assertRaisesRegex(ValueError, "over 5%"):
            pub._run(self.s3, self.args)
        self.assertEqual(release, self.current())

    def test_stale_source_and_concurrent_writer_fail_closed(self):
        self.sql("UPDATE meta SET v='4'")
        with self.assertRaisesRegex(ValueError, "database version"):
            pub._run(self.s3, self.args)
        self.sql("UPDATE meta SET v='3'")
        validate = pub._validate

        def race(args):
            self.s3.etag = "new"
            return validate(args)
        with patch.object(pub, "_validate", side_effect=race), self.assertRaisesRegex(ValueError, "Pointer changed"):
            pub._run(self.s3, self.args)
        self.assertEqual(self.archive, self.current())

    def test_stale_folder_or_mislabeled_snapshot_cannot_advance_release(self):
        self.sql("UPDATE meta SET v='4'; UPDATE summary SET t1='Updated' WHERE filing_id=0")
        self.args.source_version = 4
        with self.assertRaisesRegex(ValueError, "folder"):
            pub._run(self.s3, self.args)
        self.next_export()
        with self.assertRaisesRegex(ValueError, "database in t1"):
            pub._run(self.s3, self.args)
        manifest = self.export / "manifest.json"
        manifest.write_text(json.dumps({**json.loads(manifest.read_text()), "source_version": 3}))
        with self.assertRaisesRegex(ValueError, "manifest source_version"):
            pub._run(self.s3, self.args)
        self.assertEqual(self.archive, self.current())

    def test_database_tiers_severity_and_notes_must_match(self):
        reports = pub.validate_export(self.export)
        for field in ("t1", "t2", "t3", "colour", "colour_unsure", "edu_issue", "edu_text"):
            with self.subTest(field=field):
                value = "0" if field == "colour_unsure" else "'changed'"
                self.sql(f"INSERT INTO summary(filing_id,status,origin,{field}) VALUES(0,'active','pc2',{value})")
                with self.assertRaisesRegex(ValueError, f"database in {field}"):
                    pub.validate_source(self.export, reports, self.db, 3)
                self.sql("DELETE FROM summary WHERE origin='pc2'")
        self.sql("UPDATE summary SET t1=NULL,colour=NULL WHERE filing_id=0")
        reports[0].preview.update(title="Headline", colour=None, colour_unsure=False)
        self.assertEqual(pub.validate_source(self.export, reports, self.db, 3), set())

    def test_rejects_invalid_metadata_and_private_note_mismatch(self):
        for url in ("http://mayafiles.tase.co.il/a", "https://mayafiles.tase.co.il.evil/a",
                    "https://mayafiles.tase.co.il@evil/a", "javascript:void(0)", "file:///a"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                schema.maya_url(url)
        path = self.export / "reports/t001/H0.json"
        old = path.read_text()
        for changed in (old.replace('"red"', '"yellow"'), old.replace("true", "1"),
                        old.replace('"Note"', '"Different"', 1), old.replace("H0.htm", "H2.htm")):
            path.write_text(changed)
            with self.assertRaises(ValueError):
                pub.validate_export(self.export)
