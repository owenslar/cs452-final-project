"""Small TMDB API client (https://developer.themoviedb.org/docs).

Uses the v4 read access token from .env as a Bearer header. The key never
leaves this process (the browser loads posters from TMDB's public image CDN).

This product uses the TMDB API but is not endorsed or certified by TMDB.
"""

import time

import httpx

from ingest import config

BASE_URL = "https://api.themoviedb.org/3"
MIN_INTERVAL = 0.1  # seconds between requests (~10/s; TMDB allows roughly 40-50/s)
MAX_RETRIES = 5


class TMDBClient:
    def __init__(self, token: str = config.TMDB_READ_TOKEN, transport: httpx.BaseTransport | None = None,
                 min_interval: float = MIN_INTERVAL):
        self._client = httpx.Client(
            base_url=BASE_URL,
            headers={"Authorization": f"Bearer {token}", "accept": "application/json"},
            timeout=20,
            transport=transport,
        )
        self.min_interval = min_interval
        self._last = 0.0
        self.requests = 0

    def _get(self, path: str, **params) -> dict:
        params = {k: v for k, v in params.items() if v is not None}
        for attempt in range(MAX_RETRIES):
            wait = self._last + self.min_interval - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()
            try:
                response = self._client.get(path, params=params)
            except httpx.TransportError:
                time.sleep(2 ** attempt)
                continue
            self.requests += 1
            if response.status_code == 429 or response.status_code >= 500:
                retry_after = response.headers.get("Retry-After", "")
                time.sleep(int(retry_after) if retry_after.isdigit() else 2 ** attempt)
                continue
            response.raise_for_status()  # 401 (bad token) etc. should fail loudly
            return response.json()
        raise RuntimeError(f"TMDB request kept failing: {path}")

    def genre_names(self) -> dict[int, str]:
        """{genre_id: name} for both movie and TV genres."""
        names: dict[int, str] = {}
        for kind in ("movie", "tv"):
            for g in self._get(f"/genre/{kind}/list", language="en-US")["genres"]:
                names[g["id"]] = g["name"]
        return names

    def search_movie(self, title: str, year: int | None = None) -> list[dict]:
        return self._get("/search/movie", query=title, year=year, include_adult="false")["results"]

    def search_tv(self, title: str, year: int | None = None) -> list[dict]:
        results = self._get("/search/tv", query=title, first_air_date_year=year, include_adult="false")["results"]
        # Normalize TV fields to the movie field names so matching code is shared.
        for r in results:
            r.setdefault("title", r.get("name"))
            r.setdefault("original_title", r.get("original_name"))
            r.setdefault("release_date", r.get("first_air_date"))
        return results

    def details(self, kind: str, tmdb_id: int) -> dict:
        """/movie/{id} or /tv/{id}, normalized to look like a search result."""
        d = self._get(f"/{kind}/{tmdb_id}")
        d.setdefault("title", d.get("name"))
        d.setdefault("original_title", d.get("original_name"))
        d.setdefault("release_date", d.get("first_air_date"))
        d["genre_ids"] = [g["id"] for g in d.get("genres", [])]
        return d

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "TMDBClient":
        return self

    def __exit__(self, *exc) -> None:
        self.close()
