import io
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts import daily_portfolio as daily


class DailyPortfolioTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.inbox = Path(directory.name).resolve()
        self.latest = self.inbox / "summ_test" / "LATEST"
        self.latest.parent.mkdir()
        self.latest.write_text("3\n")
        self.data = self.inbox / "summ_test_db"
        self.export = self.data / "site_export_v3"
        self.export.mkdir(parents=True)
        self.completed = self.data / "last_exported.txt"
        self.completed.write_text("3\n")
        for path in (self.data / "summaries.sqlite", self.export / "manifest.json", self.export / "index.json"):
            path.touch()
        self.log = self.inbox / "logs" / "test.log"
        self.enterContext(patch.object(daily, "LOG", self.log))
        self.console = self.enterContext(patch("sys.stdout", new_callable=io.StringIO))
        self.run_command = self.enterContext(patch.object(daily.subprocess, "run"))
        self.run_command.return_value.stdout = "publisher output"
        self.run_command.return_value.returncode = 0

    def invoke(self, *args):
        return daily.main(["--inbox", str(self.inbox), *args])

    def test_default_validates_completed_version_locally(self):
        self.assertEqual(self.invoke(), 0)
        self.assertEqual(self.run_command.call_args.args[0], [
            sys.executable, "-X", "utf8", str(daily.ROOT / "backend" / "publish_portfolio.py"),
            str(self.export), "--source-db", str(self.data / "summaries.sqlite"),
            "--source-version", "3", "--min-reports", "50000", "--validate-only",
        ])
        self.assertIn("publisher output", self.console.getvalue())
        self.assertEqual(self.console.getvalue(), self.log.read_text(encoding="utf-8"))

    def test_incomplete_invalid_or_stale_exports_never_run(self):
        self.completed.unlink()
        self.assertNotEqual(self.invoke(), 0)
        for value in ("2", "0", "-1", "3/..", "test3", ""):
            self.completed.write_text(value)
            self.assertNotEqual(self.invoke(), 0)
        self.completed.write_text("3")
        self.export.rename(self.data / "site_export_test3")
        self.assertNotEqual(self.invoke(), 0)
        self.export.mkdir()
        (self.export / "index.json").touch()
        self.assertNotEqual(self.invoke(), 0)
        self.run_command.assert_not_called()

    def test_cloud_flags_region_and_error_propagation(self):
        for mode in ("--dry-run", "--publish"):
            self.assertNotEqual(self.invoke(mode, "--bucket", "target"), 0)
            self.assertNotEqual(self.invoke(mode, "--archive-release", "a" * 32), 0)
        self.run_command.assert_not_called()
        self.run_command.return_value.returncode = 9
        for mode, region in (("--dry-run", None), ("--publish", "us-west-1")):
            flags = [mode, "--bucket", "target", "--archive-release", "a" * 32]
            with patch.dict(os.environ, clear=True):
                if region:
                    os.environ["AWS_DEFAULT_REGION"] = region
                self.assertEqual(self.invoke(*flags), 9)
            self.assertEqual(self.run_command.call_args.args[0][-5:], flags)
            self.assertEqual(self.run_command.call_args.kwargs["env"]["AWS_DEFAULT_REGION"], region or "us-east-1")
        self.assertIn("Exit code 9", self.log.read_text(encoding="utf-8"))
