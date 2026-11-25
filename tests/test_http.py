"""PoliteClient tests using a fake network (no real requests are made)."""

import httpx
import pytest

from ingest import http as http_mod
from ingest.http import BackoffLimitReached, Blocked, PoliteClient


@pytest.fixture(autouse=True)
def no_sleeping(monkeypatch):
    monkeypatch.setattr(http_mod.time, "sleep", lambda s: None)


def make_client(tmp_path, responses, retry_403=False):
    """responses: list of (status, body) returned in order."""
    calls = []

    def handler(request):
        calls.append(str(request.url))
        status, body = responses[min(len(calls), len(responses)) - 1]
        return httpx.Response(status, text=body)

    client = PoliteClient(
        cache_dir=tmp_path / "cache",
        min_delay=0,
        transport=httpx.MockTransport(handler),
        blocked_dir=tmp_path / "blocked",
        log=lambda msg: None,
        retry_403=retry_403,
    )
    return client, calls


def test_second_fetch_comes_from_cache(tmp_path):
    client, calls = make_client(tmp_path, [(200, "<html>hi</html>")])
    first = client.get("https://example.test/a/")
    second = client.get("https://example.test/a/")
    assert (first.from_cache, second.from_cache) == (False, True)
    assert second.text == "<html>hi</html>"
    assert len(calls) == 1


def test_404_is_cached_too(tmp_path):
    client, calls = make_client(tmp_path, [(404, "not found")])
    client.get("https://example.test/missing/")
    assert client.get("https://example.test/missing/").status == 404
    assert len(calls) == 1


def test_retries_after_429_then_succeeds(tmp_path):
    client, calls = make_client(tmp_path, [(429, ""), (503, ""), (200, "ok")])
    page = client.get("https://example.test/a/")
    assert page.status == 200 and len(calls) == 3


def test_gives_up_after_too_many_backoffs(tmp_path):
    client, _ = make_client(tmp_path, [(429, "")])
    with pytest.raises(BackoffLimitReached):
        client.get("https://example.test/a/")


def test_default_stops_at_first_403_and_saves_page(tmp_path):
    client, calls = make_client(tmp_path, [(403, "challenge page"), (200, "ok")])
    with pytest.raises(Blocked):
        client.get("https://example.test/a/")
    assert len(calls) == 1
    saved = list((tmp_path / "blocked").glob("*.html"))
    assert len(saved) == 1 and saved[0].read_text() == "challenge page"


def test_single_403_waits_saves_page_and_recovers(tmp_path):
    client, calls = make_client(tmp_path, [(403, "forbidden page"), (200, "ok")], retry_403=True)
    page = client.get("https://example.test/a/")
    assert page.status == 200 and len(calls) == 2
    saved = list((tmp_path / "blocked").glob("*.html"))
    assert len(saved) == 1 and saved[0].read_text() == "forbidden page"
    assert client.total_403 == 1


def test_three_403s_in_a_row_raises_blocked(tmp_path):
    client, calls = make_client(tmp_path, [(403, "")], retry_403=True)
    with pytest.raises(Blocked):
        client.get("https://example.test/a/")
    assert len(calls) == 3


def test_challenge_page_with_200_counts_as_403(tmp_path):
    client, calls = make_client(tmp_path, [(200, "<title>Just a moment...</title>")], retry_403=True)
    with pytest.raises(Blocked):
        client.get("https://example.test/a/")
    assert len(calls) == 3


def test_too_many_403s_in_one_run_raises_blocked(tmp_path):
    # Alternating 403 / 200: never 3 in a row, but the run-wide limit still stops it.
    client, _ = make_client(tmp_path, [(403, ""), (200, "ok")] * 10, retry_403=True)
    with pytest.raises(Blocked):
        for i in range(10):
            client.get(f"https://example.test/{i}/")
    assert client.total_403 == http_mod.MAX_TOTAL_403 + 1
