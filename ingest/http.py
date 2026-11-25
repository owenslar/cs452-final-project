"""Polite, cached HTTP client for Letterboxd.

- One request at a time, at least MIN_DELAY seconds apart (plus random jitter).
- Honest User-Agent.
- Every fetched page is cached on disk (gzip) under data/page_cache/, so the
  same URL is never requested twice, even across runs.
- 429 / 5xx responses -> wait and retry with growing delays. After
  MAX_CONSECUTIVE_BACKOFFS in a row, raise BackoffLimitReached so the crawler stops
  instead of hammering the site.
- 403 / Cloudflare challenge -> save the page to data/blocked/ for inspection.
  By default, raise Blocked immediately: one challenge means "done for today"
  (Nov 24: challenges grew more frequent after ~4k requests in a day).
  With retry_403=True: wait (5 min, then 10 min) and retry instead; a third 403
  in a row, or more than MAX_TOTAL_403 in one run, raises Blocked.
  We never disguise the client or try to solve challenges; we only wait or stop.
"""

import gzip
import hashlib
import json
import random
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import httpx

from ingest import config

USER_AGENT = "FourDegrees/0.1 (academic class project; low-rate, non-commercial)"
MIN_DELAY = 3.0  # seconds between requests (Nov 24: raised from 1.0 after a 403)
JITTER = 1.0     # plus 0..JITTER random seconds
BACKOFF_SCHEDULE = [30, 60, 120, 240, 480]  # seconds, for 429/5xx/network errors
MAX_CONSECUTIVE_BACKOFFS = len(BACKOFF_SCHEDULE)
RETRY_STATUSES = {429, 500, 502, 503, 504}
BLOCKED_WAITS = [300, 600]  # seconds to wait after the 1st and 2nd 403 in a row; 3rd stops
MAX_TOTAL_403 = 5           # stop the run after this many 403s overall, even if spread out
BLOCKED_DIR = config.DATA_DIR / "blocked"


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
        blocked_dir: Path = BLOCKED_DIR,
        log: Callable[[str], None] = print,  # the crawler passes its logger so warnings reach crawl.log
        retry_403: bool = False,  # False: first challenge stops the run
    ):
        self.retry_403 = retry_403
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.blocked_dir = blocked_dir
        self.log = log
        self.min_delay = min_delay
        self._last_request = 0.0
        self._consecutive_backoffs = 0
        self._consecutive_403 = 0
        self.total_403 = 0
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
                self._handle_403(url, status, text)
                continue

            if status == 0 or status in RETRY_STATUSES:
                if self._consecutive_backoffs >= MAX_CONSECUTIVE_BACKOFFS:
                    raise BackoffLimitReached(f"{self._consecutive_backoffs} backoffs in a row (last status: {status or 'network error'})")
                delay = BACKOFF_SCHEDULE[self._consecutive_backoffs]
                retry_after = response.headers.get("Retry-After") if status else None
                if retry_after and retry_after.isdigit():
                    delay = max(delay, int(retry_after))
                self._consecutive_backoffs += 1
                self.log(f"[backoff] {status or 'network error'}; waiting {delay}s ({self._consecutive_backoffs}/{MAX_CONSECUTIVE_BACKOFFS})")
                time.sleep(delay)
                continue

            self._consecutive_backoffs = 0
            self._consecutive_403 = 0
            page = Page(url=url, status=status, text=text, from_cache=False)
            if status in (200, 404):
                self._write_cache(page)
            return page

    def _handle_403(self, url: str, status: int, text: str) -> None:
        """Save the page, then either wait (and let get() retry) or raise Blocked."""
        self._consecutive_403 += 1
        self.total_403 += 1
        self.blocked_dir.mkdir(parents=True, exist_ok=True)
        saved = self.blocked_dir / f"{time.strftime('%Y%m%d-%H%M%S')}-{status}.html"
        saved.write_text(text)

        if not self.retry_403:
            raise Blocked(f"challenge/403 received; page saved to data/blocked/{saved.name}")
        if self._consecutive_403 > len(BLOCKED_WAITS):
            raise Blocked(f"{self._consecutive_403} challenge/403 responses in a row; page saved to data/blocked/{saved.name}")
        if self.total_403 > MAX_TOTAL_403:
            raise Blocked(f"{self.total_403} challenge/403 responses this run; page saved to data/blocked/{saved.name}")

        delay = BLOCKED_WAITS[self._consecutive_403 - 1]
        self.log(
            f"[403] challenge/forbidden ({self._consecutive_403} in a row, {self.total_403} this run); "
            f"page saved to data/blocked/{saved.name}; waiting {delay // 60} min before retrying"
        )
        time.sleep(delay)

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "PoliteClient":
        return self

    def __exit__(self, *exc) -> None:
        self.close()
