"""Thin client for the NYC 311 Socrata endpoint.

Socrata pages with $limit/$offset. Offset paging is only stable if the sort is on a
unique column, so every request orders by unique_key. Without that, rows shift between
pages when the dataset updates mid-run and you get silent dupes and gaps.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, timedelta

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

BASE_URL = "https://data.cityofnewyork.us/resource/erm2-nwe9.json"


def build_session(app_token: str | None = None, retries: int = 5) -> requests.Session:
    session = requests.Session()
    retry = Retry(
        total=retries,
        backoff_factor=1.5,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET",),
        respect_retry_after_header=True,
    )
    session.mount("https://", HTTPAdapter(max_retries=retry))
    if app_token:
        session.headers["X-App-Token"] = app_token
    return session


class Nyc311Client:
    def __init__(
        self,
        session: requests.Session | None = None,
        base_url: str = BASE_URL,
        page_size: int = 5000,
        timeout: float = 30.0,
    ):
        self.session = session or build_session()
        self.base_url = base_url
        self.page_size = page_size
        self.timeout = timeout

    def _day_filter(self, day: date) -> str:
        # created_date is a floating timestamp (no tz) in Socrata, so compare as strings
        start = day.isoformat()
        end = (day + timedelta(days=1)).isoformat()
        return f"created_date >= '{start}T00:00:00' AND created_date < '{end}T00:00:00'"

    def iter_pages(self, day: date, max_pages: int | None = None) -> Iterator[list[dict]]:
        """Yield one list of records per API page for a single calendar day."""
        offset = 0
        pages = 0
        while True:
            params = {
                "$where": self._day_filter(day),
                "$order": "unique_key",
                "$limit": self.page_size,
                "$offset": offset,
            }
            resp = self.session.get(self.base_url, params=params, timeout=self.timeout)
            resp.raise_for_status()
            rows = resp.json()
            if not rows:
                return
            yield rows
            pages += 1
            # a short page means we've hit the end; saves one empty round trip
            if len(rows) < self.page_size or (max_pages and pages >= max_pages):
                return
            offset += self.page_size
