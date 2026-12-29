from datetime import date

import boto3
import pytest
from moto import mock_aws

from api_to_s3.cli import iter_days, parse_args, run_backfill
from api_to_s3.writer import S3PartitionWriter

BUCKET = "test-raw"


@pytest.fixture
def s3():
    with mock_aws():
        client = boto3.client("s3", region_name="us-east-1")
        client.create_bucket(Bucket=BUCKET)
        yield client


class FakeClient:
    """Stands in for Nyc311Client: one page per day, keys show which day it was."""

    def __init__(self, fail_on=()):
        self.fail_on = set(fail_on)

    def iter_pages(self, day, max_pages=None):
        if day in self.fail_on:
            raise RuntimeError(f"API down for {day}")
        yield [{"unique_key": f"{day.isoformat()}-1"}]


def _loaded_days(s3):
    listed = s3.list_objects_v2(Bucket=BUCKET, Prefix="raw/nyc311/")["Contents"]
    return sorted({o["Key"].split("date=")[1].split("/")[0] for o in listed})


def test_iter_days_is_inclusive():
    assert list(iter_days(date(2026, 12, 28), date(2026, 12, 31))) == [
        date(2026, 12, 28),
        date(2026, 12, 29),
        date(2026, 12, 30),
        date(2026, 12, 31),
    ]


def test_date_and_range_conflict():
    with pytest.raises(SystemExit):
        parse_args(
            [
                "--date",
                "2026-12-20",
                "--start-date",
                "2026-12-14",
                "--end-date",
                "2026-12-20",
            ]
        )


def test_end_before_start_rejected():
    with pytest.raises(SystemExit):
        parse_args(["--start-date", "2026-12-20", "--end-date", "2026-12-14"])


def test_range_needs_both_ends():
    with pytest.raises(SystemExit):
        parse_args(["--start-date", "2026-12-14"])


def test_backfill_writes_every_day(s3):
    writer = S3PartitionWriter(s3, BUCKET)
    failed = run_backfill(FakeClient(), writer, date(2026, 12, 14), date(2026, 12, 20))

    assert failed == []
    assert _loaded_days(s3) == [f"2026-12-{d}" for d in range(14, 21)]


def test_backfill_continues_past_a_failed_day(s3):
    writer = S3PartitionWriter(s3, BUCKET)
    failed = run_backfill(
        FakeClient(fail_on={date(2026, 12, 16)}),
        writer,
        date(2026, 12, 14),
        date(2026, 12, 17),
    )

    assert failed == [date(2026, 12, 16)]
    assert _loaded_days(s3) == ["2026-12-14", "2026-12-15", "2026-12-17"]
