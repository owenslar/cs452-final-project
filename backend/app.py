"""Four Degrees API: a thin, read-only HTTP layer over backend.queries.

Run (localhost only):
  uv run uvicorn backend.app:app --host 127.0.0.1 --port 8000 --reload
Then open http://localhost:8000/docs for interactive docs.

Built in phases (plans/03-api.md): lifespan + errors + /health + /meta (Phase 1),
search / recommend / neighborhood routes (Phase 2), CORS + hardening (Phase 3).
"""

import logging
import time
from collections.abc import Callable
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from neo4j import Driver
from neo4j.exceptions import ServiceUnavailable, SessionExpired

from backend import queries
from backend.schemas import ErrorBody, Health, Meta
from ingest.db import Neo4jNotRunning, get_driver

log = logging.getLogger("uvicorn.error")  # shows up in uvicorn's console output

POSTER_BASE_URL = "https://image.tmdb.org/t/p/w342"
TMDB_ATTRIBUTION = "This product uses the TMDB API but is not endorsed or certified by TMDB."


def warm_up(driver: Driver) -> float:
    """Run every query once so Neo4j plans and caches them now (~1 s each the
    first time) instead of on a user's first request. Returns seconds taken."""
    started = time.monotonic()
    rows = queries.read(driver, """
        MATCH (f:Film) WHERE f.fan_count = 1 AND f.component_size > 100
        WITH f ORDER BY f.slug LIMIT 1
        MATCH (p:Film) WITH f, p ORDER BY p.fan_count DESC LIMIT 1
        RETURN f.slug AS niche, p.slug AS popular, p.title AS title""")
    if not rows:
        log.warning("warm-up skipped: no post-processed films (run: uv run python -m ingest.postprocess)")
        return 0.0
    niche, popular, title = rows[0]["niche"], rows[0]["popular"], rows[0]["title"]
    queries.search_films(driver, title)
    for seed in (popular, niche):  # the niche seed exercises the 2-hop fill and bridge queries
        result = queries.recommend(driver, [seed], limit=10)
        queries.neighborhood(driver, [seed], [r["film"]["slug"] for r in result["results"]])
    return time.monotonic() - started


API_RETRY_SECONDS = 3.0  # how long a failing query retries before the API answers 503


def api_driver(verify: bool = True) -> Driver:
    return get_driver(verify=verify, retry_seconds=API_RETRY_SECONDS)


def create_app(driver_factory: Callable[[], Driver] = api_driver, warm: bool = True) -> FastAPI:
    """Build the app. Tests pass their own driver_factory (e.g. a fake that fails)."""

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # One driver for the whole process; it pools connections and is thread-safe.
        # If Neo4j is down, start anyway: /health answers 503 with a "start Docker"
        # hint, and the driver connects by itself once Neo4j is up.
        try:
            app.state.driver = driver_factory()
        except Neo4jNotRunning as exc:
            log.warning("%s", exc)
            log.warning("starting without the database; /health returns 503 until Neo4j is up")
            app.state.driver = api_driver(verify=False)
            warm_now = False
        else:
            warm_now = warm
        if warm_now:
            log.info("warm-up done in %.1fs", warm_up(app.state.driver))
        try:
            yield
        finally:
            app.state.driver.close()

    app = FastAPI(
        title="Four Degrees",
        summary="Movie recommendations from other people's top 4. Read-only, local only.",
        lifespan=lifespan,
        responses={503: {"model": ErrorBody, "description": "Database unavailable"}},
    )

    # --- errors: readable messages, never a stack trace -------------------------

    @app.exception_handler(queries.InvalidRequest)
    async def invalid_request(request: Request, exc: queries.InvalidRequest):
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    @app.exception_handler(ServiceUnavailable)
    @app.exception_handler(SessionExpired)
    async def database_down(request: Request, exc: Exception):
        log.warning("Neo4j unavailable: %s", type(exc).__name__)
        return JSONResponse(status_code=503, content={
            "detail": "Database unavailable. Is Docker running? Try: docker compose start"})

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception):
        log.exception("unhandled error on %s %s", request.method, request.url.path)  # details stay in the log
        return JSONResponse(status_code=500, content={"detail": "Internal server error"})

    # --- routes -------------------------------------------------------------------

    def db(request: Request) -> Driver:
        return request.app.state.driver

    DB = Annotated[Driver, Depends(db)]

    @app.get("/health", response_model=Health, tags=["status"])
    def health(driver: DB) -> Health:
        """Is Neo4j reachable? 503 if not."""
        films = queries.read(driver, "MATCH (f:Film) RETURN count(f) AS n")[0]["n"]
        return Health(status="ok", films=films)

    @app.get("/meta", response_model=Meta, tags=["status"])
    def meta() -> Meta:
        """Settings the UI needs (defaults and limits). No secrets."""
        return Meta(
            default_alpha=queries.DEFAULT_ALPHA,
            max_seeds=queries.MAX_SEEDS,
            max_limit=queries.MAX_LIMIT,
            max_fans_per_seed=queries.MAX_FANS_PER_SEED,
            poster_base_url=POSTER_BASE_URL,
            attribution=TMDB_ATTRIBUTION,
        )

    return app


app = create_app()
