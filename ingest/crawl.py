"""Snowball crawler: Letterboxd profiles -> top-4 favorites -> Neo4j.

Usage:
  uv run python -m ingest.crawl --target 500       # crawl until 500 users are in the graph
  uv run python -m ingest.crawl --status           # just print queue stats
  caffeinate -is uv run python -m ingest.crawl --target 10000  # long run, keep Mac awake
  uv run python -m ingest.crawl --target 10000 --delay 5        # even slower (default 3s)

By default the crawl stops at the first Cloudflare challenge (403): that means
"done for today". --retry-403 waits 5-10 min and retries instead (max 5 per run).

How it works:
  1. First run only: seed the queue from the first pages of /members/popular/.
  2. Take pending users in the order they were found (breadth-first) and
     scrape each profile: 1 request per user.
  3. When the queue runs low, "expand" an already-scraped user: read page 1
     of their followers and following lists to discover ~50 more users.
  4. Stop when --target users with favorites are loaded, or on Ctrl-C.

Safe to stop and restart at any time: every user is marked in SQLite right
after being written to Neo4j, so a rerun picks up where it left off.
Output and data/crawl.log never contain usernames.
"""

import argparse
import fcntl
import sys
import time
from datetime import datetime

from ingest import config
from ingest.crawl_queue import CrawlQueue
from ingest.db import get_driver
from ingest.http import JITTER, MIN_DELAY, BackoffLimitReached, Blocked, PoliteClient
from ingest.loader import load_user
from ingest.parse import parse_favorites, parse_usernames

BASE = "https://letterboxd.com"
SEED_PAGES = 3          # /members/popular/ pages used to seed an empty queue (~90 users)
LOW_WATER = 300         # expand more users when fewer than this many are pending
PROGRESS_EVERY = 50
LOG_PATH = config.DATA_DIR / "crawl.log"
LOCK_PATH = config.DATA_DIR / "crawl.lock"


def log(message: str) -> None:
    line = f"{datetime.now():%Y-%m-%d %H:%M:%S}  {message}"
    print(line, flush=True)
    with LOG_PATH.open("a") as f:
        f.write(line + "\n")


def acquire_lock():
    """Only one crawler at a time, or two processes would double the request rate."""
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    handle = LOCK_PATH.open("w")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        sys.exit("Another crawler is already running (data/crawl.lock). Stop it first.")
    return handle


class Crawler:
    def __init__(self, queue: CrawlQueue, client: PoliteClient, driver, target: int):
        self.queue, self.client, self.driver, self.target = queue, client, driver, target
        self.started = time.monotonic()
        self.loaded_at_start = queue.loaded_count()
        self.processed = 0

    def seed(self) -> None:
        for page_no in range(1, SEED_PAGES + 1):
            url = f"{BASE}/members/popular/" + (f"page/{page_no}/" if page_no > 1 else "")
            page = self.client.get(url)
            new = self.queue.add_many(parse_usernames(page.text), source="popular")
            log(f"seeded {new} users from popular members page {page_no}")

    def expand(self) -> bool:
        """Discover new users from one scraped user's followers/following. False if nobody is left to expand."""
        source = self.queue.next_to_expand()
        if source is None:
            return False
        new = 0
        for kind in ("followers", "following"):
            page = self.client.get(f"{BASE}/{source}/{kind}/")
            if page.status == 200:
                new += self.queue.add_many(parse_usernames(page.text), source=f"{kind}:{source}")
        self.queue.mark_expanded(source)
        return True

    def process(self, username: str) -> None:
        page = self.client.get(f"{BASE}/{username}/")
        if page.status == 404:
            self.queue.mark(username, "missing")
        elif page.status == 200:
            favorites = parse_favorites(page.text)
            load_user(self.driver, username, favorites)
            self.queue.mark(username, "done", favorites_count=len(favorites))
        else:
            self.queue.mark(username, "failed")
        self.processed += 1

    def progress(self) -> None:
        s = self.queue.stats()
        minutes = max((time.monotonic() - self.started) / 60, 1e-9)
        gained = s["loaded (has favorites)"] - self.loaded_at_start
        rate = gained / minutes
        remaining = self.target - s["loaded (has favorites)"]
        eta = f"{remaining / rate / 60:.1f}h" if rate > 0 and remaining > 0 else "-"
        log(
            f"loaded {s['loaded (has favorites)']}/{self.target} | pending {s['pending']} | "
            f"no-favs {s['no favorites']} | 404 {s['missing (404)']} | failed {s['failed']} | "
            f"403s {self.client.total_403} | "
            f"requests {self.client.network_requests} ({self.client.network_requests / minutes:.0f}/min) | "
            f"+{rate:.0f} users/min | ETA {eta}"
        )

    def run(self) -> None:
        if self.queue.stats()["known"] == 0:
            self.seed()
        log(f"crawl started: target {self.target}, already loaded {self.loaded_at_start}")
        while self.queue.loaded_count() < self.target:
            while self.queue.pending_count() < LOW_WATER and self.expand():
                pass
            if self.queue.pending_count() == 0:
                log("ran out of users to discover; stopping")
                break
            for username in self.queue.next_batch(PROGRESS_EVERY):
                self.process(username)
                if self.queue.loaded_count() >= self.target:
                    break
            self.progress()
        log("target reached" if self.queue.loaded_count() >= self.target else "crawl ended")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--target", type=int, default=500, help="stop once this many users with favorites are loaded")
    parser.add_argument("--status", action="store_true", help="print queue stats and exit (no requests)")
    parser.add_argument(
        "--delay", type=float, default=MIN_DELAY,
        help=f"minimum seconds between requests (default {MIN_DELAY}, plus up to {JITTER}s jitter)",
    )
    parser.add_argument(
        "--retry-403", action="store_true",
        help="on a Cloudflare challenge, wait 5-10 min and retry instead of stopping (max 5 per run)",
    )
    args = parser.parse_args()

    if args.status:
        queue = CrawlQueue()
        for key, value in queue.stats().items():
            print(f"{key:>24}: {value}")
        return

    lock = acquire_lock()
    queue = CrawlQueue()
    if args.delay < 1.0:
        sys.exit("--delay below 1.0s is not allowed (be polite).")
    with PoliteClient(min_delay=args.delay, log=log, retry_403=args.retry_403) as client, get_driver() as driver:
        on_403 = "wait and retry" if args.retry_403 else "stop for the day"
        log(f"request delay: {args.delay:.1f}s + up to {JITTER:.1f}s jitter | on challenge: {on_403}")
        crawler = Crawler(queue, client, driver, args.target)
        try:
            crawler.run()
        except KeyboardInterrupt:
            log("stopped by Ctrl-C (safe to rerun; progress is saved)")
        except Blocked as exc:
            log(f"STOPPED: Cloudflare challenge ({exc}). Done for today; rerun tomorrow.")
            sys.exit(2)
        except BackoffLimitReached as exc:
            log(f"STOPPED: {exc}. Wait a while (hours), then rerun with care.")
            sys.exit(2)
        finally:
            crawler.progress()
            queue.close()
            lock.close()


if __name__ == "__main__":
    main()
