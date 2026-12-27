import gzip
import json
from datetime import date

import boto3
import pytest
from moto import mock_aws

from api_to_s3.writer import S3PartitionWriter, encode_page, part_key

BUCKET = "test-raw"
DAY = date(2026, 12, 1)


@pytest.fixture
def s3():
    with mock_aws():
        client = boto3.client("s3", region_name="us-east-1")
        client.create_bucket(Bucket=BUCKET)
        yield client


def _read(s3, key):
    body = s3.get_object(Bucket=BUCKET, Key=key)["Body"].read()
    return [json.loads(line) for line in gzip.decompress(body).splitlines()]


def test_keys_follow_hive_date_layout():
    assert part_key("nyc311", DAY, 3) == "raw/nyc311/date=2026-12-01/part-0003.jsonl.gz"


def test_write_day_round_trips(s3):
    pages = [[{"unique_key": "1"}, {"unique_key": "2"}], [{"unique_key": "3"}]]
    keys = S3PartitionWriter(s3, BUCKET).write_day(DAY, pages)

    assert len(keys) == 2
    assert [r["unique_key"] for r in _read(s3, keys[0])] == ["1", "2"]
    assert [r["unique_key"] for r in _read(s3, keys[1])] == ["3"]


def test_encoding_is_byte_stable():
    rows = [{"b": 2, "a": 1}]
    # same input must give same bytes, otherwise a rerun looks like a change
    assert encode_page(rows) == encode_page([{"a": 1, "b": 2}])


def test_rerun_overwrites_same_keys(s3):
    writer = S3PartitionWriter(s3, BUCKET)
    writer.write_day(DAY, [[{"unique_key": "1"}]])
    writer.write_day(DAY, [[{"unique_key": "1"}]])

    listed = s3.list_objects_v2(Bucket=BUCKET, Prefix="raw/nyc311/")["Contents"]
    assert len(listed) == 1


def _keys(s3, prefix="raw/nyc311/"):
    return sorted(o["Key"] for o in s3.list_objects_v2(Bucket=BUCKET, Prefix=prefix)["Contents"])


def test_rerun_with_fewer_pages_drops_stale_parts(s3):
    writer = S3PartitionWriter(s3, BUCKET)
    writer.write_day(DAY, [[{"unique_key": str(i)}] for i in range(4)])
    writer.write_day(DAY, [[{"unique_key": "0"}, {"unique_key": "1"}]])

    assert _keys(s3) == ["raw/nyc311/date=2026-12-01/part-0000.jsonl.gz"]
    assert [r["unique_key"] for r in _read(s3, _keys(s3)[0])] == ["0", "1"]


def test_replace_leaves_other_days_alone(s3):
    writer = S3PartitionWriter(s3, BUCKET)
    # the sweep lists one date= prefix only; a neighbouring day must survive
    writer.write_day(date(2026, 12, 10), [[{"unique_key": "a"}], [{"unique_key": "b"}]])
    writer.write_day(DAY, [[{"unique_key": "x"}], [{"unique_key": "y"}]])
    writer.write_day(DAY, [[{"unique_key": "x"}]])

    assert len(_keys(s3, "raw/nyc311/date=2026-12-10/")) == 2
    assert len(_keys(s3, "raw/nyc311/date=2026-12-01/")) == 1


def test_empty_run_keeps_existing_partition(s3):
    writer = S3PartitionWriter(s3, BUCKET)
    writer.write_day(DAY, [[{"unique_key": "1"}], [{"unique_key": "2"}]])

    assert writer.write_day(DAY, []) == []
    assert len(_keys(s3)) == 2
