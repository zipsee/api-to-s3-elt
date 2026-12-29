from __future__ import annotations

import argparse
import logging
import os
from collections.abc import Iterator
from datetime import date, timedelta

import boto3

from api_to_s3.client import Nyc311Client, build_session
from api_to_s3.writer import S3PartitionWriter

log = logging.getLogger("api_to_s3")


def parse_args(argv=None):
    p = argparse.ArgumentParser(
        description="Load NYC 311 requests into S3, one day or a date range."
    )
    p.add_argument(
        "--date",
        type=date.fromisoformat,
        default=None,
        help="calendar day to load, YYYY-MM-DD (default: yesterday)",
    )
    p.add_argument(
        "--start-date",
        type=date.fromisoformat,
        default=None,
        help="first day of a backfill range, YYYY-MM-DD (needs --end-date)",
    )
    p.add_argument(
        "--end-date",
        type=date.fromisoformat,
        default=None,
        help="last day of a backfill range, YYYY-MM-DD, inclusive",
    )
    p.add_argument("--bucket", default=os.getenv("RAW_BUCKET", "nyc311-raw"))
    p.add_argument("--endpoint-url", default=os.getenv("S3_ENDPOINT_URL"))
    p.add_argument("--page-size", type=int, default=5000)
    p.add_argument(
        "--max-pages",
        type=int,
        default=None,
        help="cap pages per day, handy for smoke runs",
    )
    args = p.parse_args(argv)
    if args.date and (args.start_date or args.end_date):
        p.error("--date cannot be combined with --start-date/--end-date")
    if bool(args.start_date) != bool(args.end_date):
        p.error("--start-date and --end-date must be given together")
    if args.start_date and args.end_date < args.start_date:
        p.error("--end-date must be on or after --start-date")
    return args


def iter_days(start: date, end: date) -> Iterator[date]:
    day = start
    while day <= end:
        yield day
        day += timedelta(days=1)


def run_backfill(client, writer, start: date, end: date, max_pages=None) -> list[date]:
    """Load every day in [start, end]; a failed day is logged and skipped.

    A backfill that dies on day 2 of 7 leaves the week half loaded with no record
    of which days are missing. Continuing past failures and reporting them at the
    end keeps the run resumable: rerunning the same range re-fetches every day,
    but write_day replaces whole partitions with deterministic keys, so days that
    already landed come back byte-identical and only the failed days change.
    """
    failed: list[date] = []
    for day in iter_days(start, end):
        try:
            keys = writer.write_day(day, client.iter_pages(day, max_pages=max_pages))
        except Exception:
            log.exception("backfill failed for %s, continuing", day)
            failed.append(day)
            continue
        log.info("backfill %s: wrote %d part file(s)", day, len(keys))
    return failed


def main(argv=None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    args = parse_args(argv)
    s3 = boto3.client(
        "s3",
        endpoint_url=args.endpoint_url,
        region_name=os.getenv("AWS_REGION", "us-east-1"),
    )
    client = Nyc311Client(
        session=build_session(os.getenv("SOCRATA_APP_TOKEN")),
        page_size=args.page_size,
    )
    writer = S3PartitionWriter(s3, args.bucket)
    if args.start_date:
        failed = run_backfill(client, writer, args.start_date, args.end_date, args.max_pages)
        if failed:
            log.error(
                "backfill finished with %d failed day(s): %s",
                len(failed),
                ", ".join(d.isoformat() for d in failed),
            )
            return 1
        log.info("backfill complete: %s to %s", args.start_date, args.end_date)
        return 0
    day = args.date or (date.today() - timedelta(days=1))
    keys = writer.write_day(day, client.iter_pages(day, max_pages=args.max_pages))
    log.info("wrote %d part file(s) for %s to s3://%s", len(keys), day, args.bucket)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
