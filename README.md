# api-to-s3-elt

Rerunning a day should never double the rows. Most API-to-lake scripts I've inherited
name their files after the run timestamp, so a retry after a timeout quietly lands a
second copy of the same data and Athena counts both. This repo is a small, honest
version of the ingestion layer I'd want under any pipeline: one day per run, keys
derived from the request, and a partition you can replay without thinking.

Source is the NYC 311 service request API (Socrata). It's public, needs no key, pages
with `$limit`/`$offset`, and gets a few thousand rows a day, which is enough to make
pagination real.

## Architecture

```mermaid
flowchart LR
    API["NYC 311 API<br/>(Socrata, offset paging)"] -->|"one day per run<br/>ordered by unique_key"| ING["api-to-s3 CLI<br/>requests + retry"]
    ING -->|"part-NNNN.jsonl.gz<br/>deterministic keys"| RAW[("S3 raw/nyc311/<br/>date=YYYY-MM-DD/")]
    RAW --> ATH["Athena external table<br/>partition projection on date"]
    RAW -.->|local runs| DDB["DuckDB<br/>read_json over the same layout"]
```

More detail in [docs/architecture.md](docs/architecture.md).

## Design decisions

**Order by `unique_key` on every page.** Offset paging over an unsorted result is a
lie: if the dataset updates mid-run, rows slide between pages. Sorting on a unique
column makes offsets stable.

**Keys come from the request, not the clock.** `raw/nyc311/date=2026-12-20/part-0003.jsonl.gz`
is the same key every time page 3 of that day is fetched, so a rerun overwrites.

**gzip with `mtime=0`.** gzip writes the current time into its header by default, so
the same rows compress to different bytes on every run. Pinning it means an unchanged
day produces an identical object, which matters once I start comparing ETags.

**A partition is replaced, not patched.** Deterministic keys stop duplicates but not
leftovers: if a day had 5 pages last run and 3 now, `part-0003` and `part-0004` would
stay and get counted. `write_day` writes the new parts, then deletes anything else under
that `date=` prefix. New files go in before old ones go out, so a crash leaves extras
that the next rerun cleans up, never a half-empty day. An empty API response leaves the
partition alone, because that's more often an upstream blip than a quiet day in NYC.

**Partition projection instead of a crawler.** The Athena table in
`sql/athena/create_raw_table.sql` computes partitions from a `date=${date}` template, so
a new day is queryable the moment its files land. A test checks the template against the
writer's key layout, since a mismatch there fails silently with zero rows.

**Retries live in the session.** urllib3's `Retry` handles 429/5xx with backoff and
honours `Retry-After`. I'd rather not hand-roll that loop again.

## How to run

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt && pip install -e .
pytest -q
docker run -d -p 4566:4566 localstack/localstack
aws --endpoint-url http://localhost:4566 s3 mb s3://nyc311-raw
api-to-s3 --date 2026-12-20 --endpoint-url http://localhost:4566 --max-pages 2
```

Backfill a week. Each day is still one replaceable partition, so rerunning the
same range is safe — a failed day is logged and skipped, the rest of the range
still lands, and days that already landed are rewritten byte-identical. The
failure and rerun behaviour is written up in [docs/backfill.md](docs/backfill.md):

```bash
api-to-s3 --start-date 2026-12-14 --end-date 2026-12-20 --endpoint-url http://localhost:4566
```

Drop `--endpoint-url` to write to real S3 with your default AWS profile.

Query what landed with DuckDB, either from a local copy or straight from S3:

```bash
aws --endpoint-url http://localhost:4566 s3 sync s3://nyc311-raw ./data
api-to-s3-query ./data                      # rows vs distinct keys per day
api-to-s3-query ./data "SELECT borough, count(*) FROM nyc311_raw GROUP BY 1"
api-to-s3-query s3://nyc311-raw --endpoint-url http://localhost:4566
```

On AWS, run `sql/athena/create_raw_table.sql` once (swap in your bucket), then
`sql/athena/daily_counts.sql` as a first check.

## Local substitutions

No AWS account is wired to CI, so tests use moto for S3, and LocalStack covers manual
runs. Athena has a DuckDB twin that reads the same `date=` layout; the DDL is written
and tested against the key layout but hasn't been run on a real Athena workgroup yet.

## Progress

- **Day 1 (26 Dec 2026):** paginated client with retries, partitioned gzip writer,
  CLI, 8 tests, CI. Smoke-tested against the live API: 2 pages for 20 Dec 2026 landed
  under `date=2026-12-20/`.
- **Day 2 (27 Dec 2026):** reruns now replace the whole partition (stale parts from a
  longer earlier run get deleted), Athena DDL with date partition projection, DuckDB
  query layer and `api-to-s3-query` CLI. 16 tests.
- **Day 3 (28–29 Dec 2026):** `--start-date` / `--end-date` backfill — a
  failed day is logged and skipped, the rest of the range still lands, and
  rerunning the range rewrites landed days byte-identical. Backfill write-up in
  [docs/backfill.md](docs/backfill.md). 22 tests.

## References

- John Nessime, "Backfill Historical API Data into S3 Without Gaps" (2026). The
  retry-writes-twice failure mode is the reason keys come from the request here.
  https://john-nessime.com/blog/devops/backfill-historical-api-data-into-s3/
- Carlos Sotelo, "Idempotent loads on S3 + Athena" (2026), on treating a partition
  as a replaceable unit. https://dev.to/csotelo/idempotent-loads-on-s3-athena-skip-unchanged-partitions-with-content-signatures-1c80
- AWS docs, Athena partition projection date type.
  https://docs.aws.amazon.com/athena/latest/ug/partition-projection-supported-types.html
- Surfalytics async project 06, data ingestion patterns.
  https://github.com/surfalytics/data-projects/tree/main/async-projects/06-data-ingestion-patterns
