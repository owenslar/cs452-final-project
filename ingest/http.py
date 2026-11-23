"""Polite, cached HTTP client for Letterboxd.

- One request at a time, at least MIN_DELAY seconds apart (plus random jitter).
- Honest User-Agent.
- Every fetched page is cached on disk (gzip) under data/page_cache/, so the
  same URL is never requested twice, even across runs.
- 429 / 5xx responses -> wait and retry with growing delays. After
  MAX_CONSECUTIVE_BACKOFFS in a row, raise BackoffLimitReached so the crawler stops
  instead of hammering the site.
- A Cloudflare challenge page raises Blocked immediately.
"""

import gzip
import hashlib
import json
import random
import time
from dataclasses import dataclass
from pathlib import Path

import httpx

from ingest import config

USER_AGENT = "FourDegrees/0.1 (academic class project; low-rate, non-commercial)"
MIN_DELAY = 1.0
JITTER = 0.5
BACKOFF_SCHEDULE = [30, 60, 120, 240, 480]  # seconds
MAX_CONSECUTIVE_BACKOFFS = len(BACKOFF_SCHEDULE)
RETRY_STATUSES = {429, 500, 502, 503, 504}


class Blocked(Exception):
    """Letterboxd served a challenge page or 403: stop and rethink, don't retry."""


class BackoffLimitReached(Exception):
    """Too many 429/5xx responses in a row: stop the crawl."""


@dataclass(frozen=True)
class Page:
    url: str
    status: int
    text: str
    from_cache: bool


def _looks_like_challenge(status: int, text: str) -> bool:
    head = text[:3000]
    return status == 403 or "cf-chl" in head or "Just a moment..." in head


class PoliteClient:
    def __init__(
        self,
        cache_dir: Path = config.PAGE_CACHE_DIR,
        min_delay: float = MIN_DELAY,
        transport: httpx.BaseTransport | None = None,  # tests pass a fake transport
    ):
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.min_delay = min_delay
        self._last_request = 0.0
        self._consecutive_backoffs = 0
        self.network_requests = 0
        self._client = httpx.Client(
            headers={"User-Agent": USER_AGENT},
            follow_redirects=True,
            timeout=30,
            transport=transport,
        )

    # -- cache ---------------------------------------------------------------
    def _cache_path(self, url: str) -> Path:
        key = hashlib.sha256(url.encode()).hexdigest()
        return self.cache_dir / key[:2] / f"{key}.json.gz"

    def _read_cache(self, url: str) -> Page | None:
        path = self._cache_path(url)
        if not path.exists():
            return None
        data = json.loads(gzip.decompress(path.read_bytes()))
        return Page(url=url, status=data["status"], text=data["text"], from_cache=True)

    def _write_cache(self, page: Page) -> None:
        path = self._cache_path(page.url)
        path.parent.mkdir(exist_ok=True)
        payload = json.dumps({"url": page.url, "status": page.status, "text": page.text})
        path.write_bytes(gzip.compress(payload.encode()))

    # -- network -------------------------------------------------------------
    def _wait_turn(self) -> None:
        wait = self._last_request + self.min_delay + random.uniform(0, JITTER) - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        self._last_request = time.monotonic()

    def get(self, url: str) -> Page:
        """Fetch a page (from cache if possible). Only 200 and 404 are cached."""
        cached = self._read_cache(url)
        if cached:
            return cached

        while True:
            self._wait_turn()
            try:
                response = self._client.get(url)
                status, text = response.status_code, response.text
            except httpx.TransportError as exc:  # timeouts, connection resets
                status, text = 0, str(exc)
            self.network_requests += 1

            if _looks_like_challenge(status, text):
                raise Blocked(f"{status} challenge/forbidden at {url}")

            if status == 0 or status in RETRY_STATUSES:
                if self._consecutive_backoffs >= MAX_CONSECUTIVE_BACKOFFS:
                    raise BackoffLimitReached(f"{self._consecutive_backoffs} backoffs in a row (last: {status} {url})")
                delay = BACKOFF_SCHEDULE[self._consecutive_backoffs]
                retry_after = response.headers.get("Retry-After") if status else None
                if retry_after and retry_after.isdigit():
                    delay = max(delay, int(retry_after))
                self._consecutive_backoffs += 1
                print(f"  [backoff] {status} on {url}; waiting {delay}s ({self._consecutive_backoffs}/{MAX_CONSECUTIVE_BACKOFFS})")
                time.sleep(delay)
                continue

            self._consecutive_backoffs = 0
            page = Page(url=url, status=status, text=text, from_cache=False)
            if status in (200, 404):
                self._write_cache(page)
            return page

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "PoliteClient":
        return self

    def __exit__(self, *exc) -> None:
        self.close()
