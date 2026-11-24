"""SQLite crawl queue: which Letterboxd users we know about and what happened to each.

Lives in data/crawl.db (gitignored). This is the only place real usernames are
stored; Neo4j only ever sees salted hashes.

status:
  pending  - discovered, not scraped yet
  done     - scraped and loaded (favorites_count says how many, 0 = none set)
  missing  - profile 404 (deleted/renamed account)
  failed   - unexpected response; retried until attempts reaches MAX_ATTEMPTS
"""

import sqlite3
from collections import Counter
from pathlib import Path

from ingest import config

MAX_ATTEMPTS = 3

_SCHEMA = """
CREATE TABLE IF NOT EXISTS crawl_queue (
    username         TEXT PRIMARY KEY,
    status           TEXT NOT NULL DEFAULT 'pending',
    attempts         INTEGER NOT NULL DEFAULT 0,
    last_attempt     TEXT,
    discovered_from  TEXT,
    favorites_count  INTEGER,
    expanded         INTEGER NOT NULL DEFAULT 0,  -- 1 once we've read their followers/following
    added_at         TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_queue_status ON crawl_queue(status);
"""


class CrawlQueue:
    def __init__(self, path: Path = config.CRAWL_DB_PATH):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(_SCHEMA)

    def add_many(self, usernames: list[str], source: str) -> int:
        """Add newly discovered users. Already-known users are ignored. Returns how many were new."""
        before = self.db.total_changes
        with self.db:
            self.db.executemany(
                "INSERT OR IGNORE INTO crawl_queue (username, discovered_from) VALUES (?, ?)",
                [(u.lower(), source) for u in usernames],
            )
        return self.db.total_changes - before

    def next_batch(self, n: int = 50) -> list[str]:
        """Pending users first (oldest first = breadth-first), then failed users that can be retried."""
        rows = self.db.execute(
            """
            SELECT username FROM crawl_queue
            WHERE status = 'pending' OR (status = 'failed' AND attempts < ?)
            ORDER BY status = 'failed', added_at, rowid
            LIMIT ?
            """,
            (MAX_ATTEMPTS, n),
        ).fetchall()
        return [r["username"] for r in rows]

    def mark(self, username: str, status: str, favorites_count: int | None = None) -> None:
        with self.db:
            self.db.execute(
                """
                UPDATE crawl_queue
                SET status = ?, favorites_count = ?, attempts = attempts + 1, last_attempt = datetime('now')
                WHERE username = ?
                """,
                (status, favorites_count, username),
            )

    def next_to_expand(self) -> str | None:
        """A scraped user (with favorites) whose followers/following we haven't read yet."""
        row = self.db.execute(
            """
            SELECT username FROM crawl_queue
            WHERE status = 'done' AND favorites_count > 0 AND expanded = 0
            ORDER BY added_at, rowid LIMIT 1
            """
        ).fetchone()
        return row["username"] if row else None

    def mark_expanded(self, username: str) -> None:
        with self.db:
            self.db.execute("UPDATE crawl_queue SET expanded = 1 WHERE username = ?", (username,))

    def pending_count(self) -> int:
        return self.db.execute(
            "SELECT count(*) FROM crawl_queue WHERE status = 'pending' OR (status = 'failed' AND attempts < ?)",
            (MAX_ATTEMPTS,),
        ).fetchone()[0]

    def loaded_count(self) -> int:
        """Users actually in the graph (scraped, with at least one favorite)."""
        return self.db.execute(
            "SELECT count(*) FROM crawl_queue WHERE status = 'done' AND favorites_count > 0"
        ).fetchone()[0]

    def stats(self) -> dict[str, int]:
        counts = Counter({r["status"]: r["n"] for r in self.db.execute(
            "SELECT status, count(*) AS n FROM crawl_queue GROUP BY status"
        )})
        return {
            "known": sum(counts.values()),
            "pending": counts["pending"],
            "done": counts["done"],
            "loaded (has favorites)": self.loaded_count(),
            "no favorites": counts["done"] - self.loaded_count(),
            "missing (404)": counts["missing"],
            "failed": counts["failed"],
            "expanded": self.db.execute("SELECT count(*) FROM crawl_queue WHERE expanded = 1").fetchone()[0],
        }

    def close(self) -> None:
        self.db.close()
