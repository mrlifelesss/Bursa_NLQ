"""Validate or publish the completed export from the PC2 apply-and-export task."""

import argparse
from datetime import datetime
import os
from pathlib import Path
import re
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
LOG = ROOT / "logs" / "daily-portfolio.log"


def version(path: Path) -> str:
    value = path.read_text(encoding="utf-8-sig").strip()
    if not re.fullmatch(r"[1-9][0-9]*", value):
        raise ValueError(f"Invalid export version in {path}")
    return value


def publisher_command(args) -> list[str]:
    inbox = args.inbox.resolve()
    data = inbox / "summ_test_db"
    latest = version(inbox / "summ_test" / "LATEST")
    completed = version(data / "last_exported.txt")
    if latest != completed:
        raise ValueError(f"Export pending for version {latest} (last completed {completed})")
    export = data / f"site_export_v{completed}"
    db = data / "summaries.sqlite"
    for path in (db, export / "index.json", export / "manifest.json"):
        if not path.is_file():
            raise FileNotFoundError(f"Missing required file {path}")
    command = [
        sys.executable, "-X", "utf8", str(ROOT / "backend" / "publish_portfolio.py"),
        str(export), "--source-db", str(db), "--source-version", completed,
        "--min-reports", "50000", args.mode,
    ]
    if args.mode != "--validate-only":
        if not args.bucket or not args.archive_release:
            raise ValueError("Cloud modes require --bucket and --archive-release")
        command.extend(["--bucket", args.bucket, "--archive-release", args.archive_release])
    return command


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inbox", type=Path, default=Path("G:/tase-share/inbox"))
    parser.add_argument("--bucket")
    parser.add_argument("--archive-release")
    modes = parser.add_mutually_exclusive_group()
    for mode in ("--validate-only", "--dry-run", "--publish"):
        modes.add_argument(mode, action="store_const", const=mode, dest="mode")
    parser.set_defaults(mode="--validate-only")
    args = parser.parse_args(argv)
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as log:
        def emit(message):
            line = f"{datetime.now().astimezone().isoformat(timespec='seconds')} {message}"
            print(line, file=log, flush=True)
            print(line, flush=True)

        emit(f"Starting {args.mode}")
        try:
            command = publisher_command(args)
            emit(f"Processing export version {command[command.index('--source-version') + 1]}")
            env = os.environ.copy()
            if args.mode != "--validate-only":
                env.setdefault("AWS_DEFAULT_REGION", "us-east-1")
            result = subprocess.run(command, cwd=ROOT, env=env, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, encoding="utf-8", errors="replace")
            if result.stdout:
                emit(result.stdout.rstrip())
            code = result.returncode
        except (OSError, ValueError) as exc:
            emit(f"Error: {exc}")
            code = 1
        emit(f"Exit code {code}")
        return code


if __name__ == "__main__":
    sys.exit(main())
