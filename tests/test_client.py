from datetime import date

import responses

from api_to_s3.client import BASE_URL, Nyc311Client


def _rows(start, n):
    return [{"unique_key": str(start + i), "complaint_type": "Noise"} for i in range(n)]


@responses.activate
def test_pages_until_short_page():
    responses.get(BASE_URL, json=_rows(0, 3))
    responses.get(BASE_URL, json=_rows(3, 3))
    responses.get(BASE_URL, json=_rows(6, 1))

    pages = list(Nyc311Client(page_size=3).iter_pages(date(2026, 12, 1)))

    assert [len(p) for p in pages] == [3, 3, 1]
    offsets = [c.request.params["$offset"] for c in responses.calls]
    assert offsets == ["0", "3", "6"]


@responses.activate
def test_orders_by_unique_key_and_filters_one_day():
    responses.get(BASE_URL, json=[])
    list(Nyc311Client().iter_pages(date(2026, 12, 31)))

    params = responses.calls[0].request.params
    assert params["$order"] == "unique_key"
    assert "created_date >= '2026-12-31T00:00:00'" in params["$where"]
    # year boundary is where hand-rolled date math usually goes wrong
    assert "created_date < '2027-01-01T00:00:00'" in params["$where"]


@responses.activate
def test_empty_day_yields_nothing():
    responses.get(BASE_URL, json=[])
    assert list(Nyc311Client().iter_pages(date(2026, 12, 1))) == []


@responses.activate
def test_max_pages_caps_the_run():
    for i in range(5):
        responses.get(BASE_URL, json=_rows(i * 2, 2))
    pages = list(Nyc311Client(page_size=2).iter_pages(date(2026, 12, 1), max_pages=2))
    assert len(pages) == 2
