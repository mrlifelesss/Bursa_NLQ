"""Generate the legacy redirect list from the active private portfolio catalog."""

import argparse
from contextlib import closing
import json
from pathlib import Path

from backend import portfolio_data as schema


def export_routes(s3, bucket: str, out: Path) -> None:
    def read(key):
        with closing(s3.get_object(Bucket=bucket, Key=key)["Body"]) as body:
            return json.load(body)

    prefix = schema.release_prefix(read(schema.CURRENT_KEY)["release"])
    rows = read(f"{prefix}/catalog.json")["reports"]
    if not isinstance(rows, list) or not rows:
        raise ValueError("Empty or invalid portfolio catalog")
    routes = sorted({"/" + schema.report_route(row["form_slug"], row["page_id"]) for row in rows})
    with out.open("x", encoding="utf-8", newline="\n") as output:
        json.dump(routes, output, indent=2)
        output.write("\n")


def main():
    import boto3

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bucket", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        parser.error("Choose a new output filename")
    export_routes(boto3.client("s3"), args.bucket, args.out)


if __name__ == "__main__":
    main()
