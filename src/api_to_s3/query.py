"""DuckDB over the raw layout, as a local stand-in for the Athena table.

It reads the same date=YYYY-MM-DD/part-NNNN.jsonl.gz files the writer produces, from a
local directory (e.g. after `aws s3 sync s3://nyc311-raw ./data`) or straight from S3
via httpfs. The view is called nyc311_raw so queries port to Athena with only the
"date" quoting and type differences noted in sql/athena/create_raw_table.sql.
"""

from __future__ import annotations

import argparse
import os
from urllib.parse import urlparse

import duckdb


def raw_glob(root: str, dataset: str = "nyc311") -> str:
    return f"{root.rstrip('/')}/raw/{dataset}/date=*/part-*.jsonl.gz"


def _configure_s3(con: duckdb.DuckDBPyConnection, endpoint_url: str | None) -> None:
    con.install_extension("httpfs")
    con.load_extension("httpfs")
    opts = {
        "KEY_ID": os.getenv("AWS_ACCESS_KEY_ID", ""),
        "SECRET": os.getenv("AWS_SECRET_ACCESS_KEY", ""),
        "REGION": os.getenv("AWS_REGION", "us-east-1"),
    }
    if endpoint_url:
        # LocalStack: path-style URLs, usually plain http
        parsed = urlparse(endpoint_url)
        opts["ENDPOINT"] = parsed.netloc
        opts["URL_STYLE"] = "path"
        opts["USE_SSL"] = "true" if parsed.scheme == "https" else "false"
    body = ", ".join(f"{k} {v}" if k == "USE_SSL" else f"{k} '{v}'" for k, v in opts.items())
    con.execute(f"CREATE OR REPLACE SECRET raw_s3 (TYPE s3, {body})")


def connect(
    root: str,
    dataset: str = "nyc311",
    database: str = ":memory:",
    endpoint_url: str | None = None,
) -> duckdb.DuckDBPyConnection:
    """Open DuckDB with a `nyc311_raw` view over every partition under `root`."""
    con = duckdb.connect(database)
    if root.startswith("s3://"):
        _configure_s3(con, endpoint_url)
    glob = raw_glob(root, dataset).replace("'", "''")
    # union_by_name: Socrata omits keys that are null, so files don't share one schema.
    # hive_types turns the folder name into a real DATE instead of a string.
    con.execute(
        f"""
        CREATE OR REPLACE VIEW nyc311_raw AS
        SELECT * FROM read_json(
            '{glob}',
            format = 'newline_delimited',
            compression = 'gzip',
            union_by_name = true,
            hive_partitioning = true,
            hive_types = {{'date': 'DATE'}}
        )
        """
    )
    return con


def daily_counts(con: duckdb.DuckDBPyConnection) -> list[tuple]:
    """(date, rows, distinct unique_keys) per partition. rows != keys means duplicates."""
    return con.execute(
        """
        SELECT "date", count(*) AS rows, count(DISTINCT unique_key) AS keys
        FROM nyc311_raw
        GROUP BY 1
        ORDER BY 1
        """
    ).fetchall()


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Query the raw NYC 311 layout with DuckDB.")
    p.add_argument("root", help="local dir or s3://bucket holding raw/nyc311/date=*/")
    p.add_argument("sql", nargs="?", help="SQL against the nyc311_raw view")
    p.add_argument("--endpoint-url", default=os.getenv("S3_ENDPOINT_URL"))
    args = p.parse_args(argv)

    con = connect(args.root, endpoint_url=args.endpoint_url)
    if args.sql:
        con.sql(args.sql).show()
    else:
        for day, rows, keys in daily_counts(con):
            flag = "" if rows == keys else "  <- duplicates"
            print(f"{day}  rows={rows}  keys={keys}{flag}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
