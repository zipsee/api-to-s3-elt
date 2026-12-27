"""Write API pages to S3 under a Hive-style date partition.

Layout: s3://<bucket>/raw/<dataset>/date=YYYY-MM-DD/part-0000.jsonl.gz

Keys come from the request (dataset, day, page number), never from the run time, so a
rerun of the same day lands on the same keys. gzip's header normally embeds the current
time; mtime=0 keeps the bytes identical across reruns, which makes diffs and ETags useful.

Deterministic keys alone don't make a rerun safe. If day X had 5 pages yesterday and 3
today (late deletes upstream, or a smaller --page-size), part-0003 and part-0004 would
survive and Athena would read them. So write_day treats the partition as one unit: write
the new parts, then delete anything else under the prefix.
"""

from __future__ import annotations

import gzip
import json
from collections.abc import Iterable
from datetime import date


def partition_prefix(dataset: str, day: date) -> str:
    return f"raw/{dataset}/date={day.isoformat()}/"


def part_key(dataset: str, day: date, page_no: int) -> str:
    return f"{partition_prefix(dataset, day)}part-{page_no:04d}.jsonl.gz"


def encode_page(rows: list[dict]) -> bytes:
    body = "\n".join(json.dumps(r, sort_keys=True, ensure_ascii=False) for r in rows)
    return gzip.compress((body + "\n").encode("utf-8"), mtime=0)


def _batched(items: list[str], size: int) -> Iterable[list[str]]:
    for i in range(0, len(items), size):
        yield items[i : i + size]


class S3PartitionWriter:
    def __init__(self, s3_client, bucket: str, dataset: str = "nyc311"):
        self.s3 = s3_client
        self.bucket = bucket
        self.dataset = dataset

    def write_day(self, day: date, pages: Iterable[list[dict]]) -> list[str]:
        """Replace the partition for `day` with `pages` and return the keys written.

        New parts go in first, stale ones are deleted after, so a crash mid-run leaves
        extra files (fixed by the next rerun) rather than a half-empty day. A run that
        yields no pages leaves the partition alone: an empty response is more often an
        upstream hiccup than a day with zero 311 calls.
        """
        written: list[str] = []
        for page_no, rows in enumerate(pages):
            key = part_key(self.dataset, day, page_no)
            self.s3.put_object(
                Bucket=self.bucket,
                Key=key,
                Body=encode_page(rows),
                ContentType="application/x-ndjson",
                ContentEncoding="gzip",
            )
            written.append(key)
        if written:
            self.delete_stale(day, keep=set(written))
        return written

    def list_partition(self, day: date) -> list[str]:
        prefix = partition_prefix(self.dataset, day)
        paginator = self.s3.get_paginator("list_objects_v2")
        keys = []
        for page in paginator.paginate(Bucket=self.bucket, Prefix=prefix):
            keys.extend(obj["Key"] for obj in page.get("Contents", []))
        return keys

    def delete_stale(self, day: date, keep: set[str]) -> list[str]:
        stale = sorted(k for k in self.list_partition(day) if k not in keep)
        # delete_objects takes at most 1000 keys per call
        for batch in _batched(stale, 1000):
            resp = self.s3.delete_objects(
                Bucket=self.bucket,
                Delete={"Objects": [{"Key": k} for k in batch], "Quiet": True},
            )
            if resp.get("Errors"):
                raise RuntimeError(f"failed to delete stale parts: {resp['Errors']}")
        return stale
