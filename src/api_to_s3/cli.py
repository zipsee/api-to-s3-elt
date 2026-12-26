from __future__ import annotations

import argparse
import logging
import os
from datetime import date, timedelta

import boto3

from api_to_s3.client import Nyc311Client, build_session
from api_to_s3.writer import S3PartitionWriter

log = logging.getLogger("api_to_s3")


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Load one day of NYC 311 requests into S3.")
    p.add_argument(
        "--date",
        type=date.fromisoformat,
        default=date.today() - timedelta(days=1),
        help="calendar day to load, YYYY-MM-DD (default: yesterday)",
    )
    p.add_argument("--bucket", default=os.getenv("RAW_BUCKET", "nyc311-raw"))
    p.add_argument("--endpoint-url", default=os.getenv("S3_ENDPOINT_URL"))
    p.add_argument("--page-size", type=int, default=5000)
    p.add_argument("--max-pages", type=int, default=None, help="cap pages, handy for smoke runs")
    return p.parse_args(argv)


def main(argv=None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    args = parse_args(argv)

    s3 = boto3.client(
        "s3",
        endpoint_url=args.endpoint_url,
        region_name=os.getenv("AWS_REGION", "us-east-1"),
    )
    client = Nyc311Client(
        session=build_session(os.getenv("SOCRATA_APP_TOKEN")), page_size=args.page_size
    )
    writer = S3PartitionWriter(s3, args.bucket)

    keys = writer.write_day(args.date, client.iter_pages(args.date, max_pages=args.max_pages))
    log.info("wrote %d part file(s) for %s to s3://%s", len(keys), args.date, args.bucket)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
