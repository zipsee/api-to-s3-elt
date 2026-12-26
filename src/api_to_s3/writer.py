"""Write API pages to S3 under a Hive-style date partition.

Layout: s3://<bucket>/raw/<dataset>/date=YYYY-MM-DD/part-0000.jsonl.gz

Keys come from the request (dataset, day, page number), never from the run time, so a
rerun of the same day lands on the same keys. gzip's header normally embeds the current
time; mtime=0 keeps the bytes identical across reruns, which makes diffs and ETags useful.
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


class S3PartitionWriter:
    def __init__(self, s3_client, bucket: str, dataset: str = "nyc311"):
        self.s3 = s3_client
        self.bucket = bucket
        self.dataset = dataset

    def write_day(self, day: date, pages: Iterable[list[dict]]) -> list[str]:
        written = []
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
        # TODO(day 2): a rerun that returns fewer pages leaves stale part files behind.
        # Needs replace-partition semantics, not just deterministic keys.
        return written
