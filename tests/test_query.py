from datetime import date

import pytest

from api_to_s3.query import connect, daily_counts, raw_glob
from api_to_s3.writer import encode_page, part_key


def _land(root, day, pages):
    for page_no, rows in enumerate(pages):
        path = root / part_key("nyc311", day, page_no)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(encode_page(rows))


@pytest.fixture
def lake(tmp_path):
    _land(
        tmp_path,
        date(2026, 12, 19),
        [[{"unique_key": "1", "borough": "BRONX"}, {"unique_key": "2", "borough": "QUEENS"}]],
    )
    # second day: two pages, and one row missing borough entirely, the way Socrata
    # drops null fields
    _land(
        tmp_path,
        date(2026, 12, 20),
        [[{"unique_key": "3", "borough": "BRONX"}], [{"unique_key": "4"}]],
    )
    return tmp_path


def test_glob_matches_writer_layout():
    assert raw_glob("s3://b/") == "s3://b/raw/nyc311/date=*/part-*.jsonl.gz"


def test_daily_counts_per_partition(lake):
    con = connect(str(lake))
    assert daily_counts(con) == [(date(2026, 12, 19), 2, 2), (date(2026, 12, 20), 2, 2)]


def test_partition_column_is_a_date_and_prunes(lake):
    con = connect(str(lake))
    rows = con.execute(
        """SELECT unique_key, borough FROM nyc311_raw
           WHERE "date" = DATE '2026-12-20' ORDER BY unique_key"""
    ).fetchall()
    assert rows == [("3", "BRONX"), ("4", None)]
