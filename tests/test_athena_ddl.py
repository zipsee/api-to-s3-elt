import re
from datetime import date
from pathlib import Path

from api_to_s3.writer import partition_prefix

DDL = (Path(__file__).parent.parent / "sql/athena/create_raw_table.sql").read_text()


def _prop(name):
    return re.search(rf"'{re.escape(name)}'\s*=\s*'([^']*)'", DDL).group(1)


def test_projection_template_matches_writer_layout():
    # if the writer's key layout changes, Athena would silently read nothing
    template = _prop("storage.location.template")
    day = date(2026, 12, 20)
    expected = "s3://nyc311-raw/" + partition_prefix("nyc311", day)
    assert template.replace("${date}", day.strftime("%Y-%m-%d")) == expected


def test_projection_is_daily_and_enabled():
    assert _prop("projection.enabled") == "true"
    assert _prop("projection.date.type") == "date"
    assert _prop("projection.date.format") == "yyyy-MM-dd"
    assert _prop("projection.date.interval.unit") == "DAYS"
