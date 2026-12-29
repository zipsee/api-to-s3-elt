# Backfill: loading a date range

`api-to-s3 --start-date 2026-12-14 --end-date 2026-12-20` loads one
replaceable partition per day in the range, inclusive at both ends.
`--date` and `--start-date`/`--end-date` are mutually exclusive, and an
end before the start is rejected.

## What happens when a day fails

A day whose fetch raises is logged and skipped; the rest of the range
still lands. The run ends by listing the failed days and exiting 1, so
a scheduler sees the failure instead of a silent half-loaded week.

## Rerunning a range

Rerunning the same range re-fetches every day in it — there is no
checkpoint file and no skip-if-present check. That is safe rather than
wasteful here: each day's partition is replaced wholesale, keys are
derived from the request (dataset, day, page number), and gzip is
written with `mtime=0`, so a day that already landed is rewritten
byte-identical. The only thing a rerun changes is the days that failed
before. Nothing is ever duplicated, because a partition holds exactly
the pages of its latest run.

## Limits

- Days run one after another, no parallelism; a long range re-fetches
  from the start, so a slow API makes the rerun slow too.
- The range itself is the resume unit — there is no per-day checkpoint
  on disk.

## Verified by

`tests/test_cli_backfill.py`: inclusive range, argument conflicts,
a 7-day write to moto S3, and a run that continues past a failed day.
22 tests in total.
