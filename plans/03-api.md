# Plan 03: FastAPI backend (Nov 30 – Dec 1)

**Goal:** a local, read-only HTTP API that the React frontend calls for search,
recommendations and graph-view data. It's a thin layer over the functions
plan 02 already built and tested in `backend/queries.py`. The API adds
request validation, JSON shapes, error codes, CORS, and auto-generated docs
at `/docs`.

**Out of scope:** the frontend (plan 04), Letterboxd username import (stretch),
running the API in Docker (optional at the end), deployment (local only).

**Stack:** `fastapi` (comes with Pydantic v2) and `uvicorn`. The `neo4j` driver
and `backend.queries` are already done.

---

## Endpoints

| Method | Path | Wraps | Purpose |
| :--- | :--- | :--- | :--- |
| GET | `/health` | `RETURN 1` + film count | Is Neo4j up? Used by the frontend and for demo checks |
| GET | `/meta` | constants | Settings the UI needs: default α, max seeds, max limit, poster base URL, TMDB attribution text |
| GET | `/films/search?q=stalk&limit=10` | `search_films` | Seed-picker autocomplete |
| GET | `/films/{slug}` | `get_seeds([slug])` | One film plus diagnostics (fans, neighbors, component size) |
| POST | `/recommend` | `recommend` | Body `{seeds, alpha?, min_shared?, limit?}` → `{seeds, results, warnings, reason}` |
| POST | `/graph/neighborhood` | `neighborhood` | Body `{seeds, recs, max_fans_per_seed?}` → `{nodes, edges, paths, fans_hidden}` |

- **POST for recommend and neighborhood:** both take lists (up to 4 seeds,
  up to 50 recs). A JSON body validates cleanly with Pydantic and avoids long
  query strings. Neither one changes anything; POST is just for the body.
- **No write endpoints.** Only `ingest/` writes to the database.

## Phase 0: Dependencies and layout (~15 min) ✅

```
uv add fastapi "uvicorn[standard]"
```
```
backend/
  queries.py       # unchanged (plan 02)
  schemas.py       # Pydantic request + response models
  app.py           # FastAPI app: lifespan, routes, error handlers, CORS
tests/
  conftest.py      # shared Neo4j fixtures (move them out of test_queries.py)
  test_api.py
```
Run it with:
```
uv run python -m backend          # localhost only, auto-reload
```

**Done (Nov 30):** fastapi 0.165 and uvicorn 0.55 added. `backend/app.py`
(an app that serves `/docs`) and `backend/schemas.py` are stubs. The shared
test graph moved to `tests/conftest.py`; all 100 existing tests still pass.

## Phase 1: App skeleton (~45 min) ✅

1. **Lifespan:**
   - At startup, open one Neo4j driver (`ingest.db.get_driver`) and share it
     with every request.
   - Warm up: run each query once on a known film, so the first real request
     doesn't pay Neo4j's ~1 s query planning.
   - At shutdown, close the driver.
   - If Neo4j is down at startup, the server stops with the existing friendly
     message.
2. **Error handlers.** The client never sees a stack trace.

   | Cause | HTTP status | Body |
   | :--- | :--- | :--- |
   | `InvalidRequest` (unknown seed, etc.) | 400 | `{"detail": "films not in the graph: ..."}` |
   | Pydantic validation (wrong types, too many seeds) | 422 | FastAPI's default |
   | Neo4j unreachable mid-run (`ServiceUnavailable`) | 503 | "database unavailable" |
   | Anything else | 500 | Generic message; details go only to the server log |
3. `GET /health` and `GET /meta`.

**Check:**
- `curl localhost:8000/health` → `{"status": "ok", "films": 4129}`.
- With Docker stopped, `/health` returns 503, not a crash.

**Done (Nov 30):**
- `create_app(driver_factory, warm)` builds the app, so tests can pass in a
  fake driver.
- Startup: one shared driver, then `warm_up()` runs every query on a
  popular film and a niche film. ~0.1 s when Neo4j's plans are already
  cached; it saves the ~1 s first-call cost otherwise.
- **Changed:** if Neo4j is down at startup, the API **starts anyway**
  (logging a warning) instead of exiting with a traceback. `/health` returns 503
  with a "docker compose start" hint, and the driver connects on its own once
  Neo4j is up.
- The API's driver retries failed queries for 3 s (`API_RETRY_SECONDS`), not
  the driver's default 30 s, so a down database gives a 503 in ~3 s.
  `get_driver(verify, retry_seconds)` in `ingest/db.py` supports both cases.
- Error handlers:
  - `InvalidRequest` → 400
  - `ServiceUnavailable` / `SessionExpired` → 503
  - anything else → 500 `{"detail": "Internal server error"}` (traceback only
    in the server log)
- `GET /health` → `{"status": "ok", "films": 4129}`. `GET /meta` → default
  α 0.75, limits, poster base URL, TMDB attribution.
- `tests/test_api.py`: 8 tests. Error paths use fake drivers, so they run
  without Neo4j.

## Phase 2: Schemas + endpoints (~1.5 hrs) ✅

1. **`schemas.py`, request models with the bounds the design doc's security
   section calls for:**
   - `RecommendRequest`:
     - `seeds`: 1–4 slugs (each ≤ 200 chars)
     - `alpha`: 0–1, default `DEFAULT_ALPHA`
     - `min_shared`: 1–50
     - `limit`: 1–50
   - `NeighborhoodRequest`:
     - `seeds`: 1–4
     - `recs`: ≤ 50
     - `max_fans_per_seed`: 1–50
   - Search: `q` 1–100 chars, `limit` 1–50.
   - These limits duplicate the checks in `queries.py` on purpose: Pydantic
     returns a clear 422 before any query runs, and `queries.py` stays safe if
     it's called directly.
2. **Response models**: `Film`, `SeedFilm` (+ diagnostics), `Recommendation`,
   `RecommendResponse`, `GraphNode`, `GraphEdge`, `Path`,
   `NeighborhoodResponse`.
   - They document the JSON at `/docs`.
   - They act as an allow-list: only declared fields leave the server, so an
     internal property can never leak by accident.
3. **Routes:**
   - Plain `def` routes (not `async`). The neo4j driver is synchronous, and
     FastAPI runs `def` routes in a thread pool.
   - Each route is a few lines: validate → call `queries.*` → return.

**Check:** open `http://localhost:8000/docs` and try every endpoint from the
browser. Use the plan 02 seeds (*La La Land* + *Whiplash*) and confirm the
results match the CLI.

**Done (Dec 1):**
- `backend/schemas.py`:
  - Requests forbid unknown fields and bound every input. Slugs are ≤ 200
    chars, `q` is 1–100.
  - Responses declare every field. Films with no TMDB genres come back as
    `[]`, not `null`.
  - Graph nodes are typed by `kind`, so a fan node can only ever contain
    `id`, `kind` and `films`.
- Routes:
  - `GET /films/search`
  - `GET /films/{slug}` (unknown → **404**)
  - `POST /recommend`
  - `POST /graph/neighborhood`
- Each route is a few lines that call `backend.queries`. `/docs` has a
  ready-made example (La La Land + Whiplash).
- `/recommend` returns exactly the CLI's results (checked on La La Land +
  Whiplash).
- Errors: bad input → 422 with a readable message; an unknown seed → 400.
- 13 new API tests (121 total).

## Phase 3: Security and local-only hardening (~30 min) ✅

- **Bound to `127.0.0.1` only** (the uvicorn `--host`), like the Neo4j ports.
- **CORS:** allow only the Vite dev server (`http://localhost:5173` and
  `http://127.0.0.1:5173`), methods `GET`/`POST`, no credentials.
- **Read-only:** every query already runs in a READ transaction (tested in
  plan 02). Add an API test that no endpoint can change the database: compare
  node and relationship counts before and after a run of every endpoint.
- **Privacy:** an API test checks that no response contains `user_id` or a
  test user's hash. That's already covered at the query level, but this checks
  the full HTTP output.
- **No secrets in responses or logs:** `/meta` returns only public
  constants. The TMDB key is never used by the API. Posters load in the
  browser from TMDB's public image CDN.
- **Request size:** with the Pydantic bounds, the largest possible request
  is 4 seeds + 50 recs + 50 fans per seed, which takes well under 100 ms
  (measured in plan 02).

**Done (Dec 1):**
- CORS allows only `http://localhost:5173` and `http://127.0.0.1:5173`,
  methods GET/POST, header Content-Type, no credentials. Other origins get no
  CORS headers, and their preflight is rejected (400).
- `uv run python -m backend [--port N] [--no-reload]` always binds
  127.0.0.1. Checked: it listens on `127.0.0.1` only, and the laptop's LAN IP
  can't reach it.
- Tests:
  - every endpoint called once leaves node and relationship counts unchanged
  - no response contains `user_id`, a test username or its hash
  - CORS allow/deny, including the browser preflight
- Note: a 500 response has no CORS headers (Starlette's outermost error
  layer), so the browser reports it as a CORS error. Check the API terminal
  for the real error.

## Phase 4: Tests (~1 hr) ✅

`tests/test_api.py` uses FastAPI's `TestClient` (no server process needed)
against the same `zz-test-` graph as plan 02, via the shared `conftest.py`
fixtures. Skipped if Neo4j is down.
- **Happy paths:**
  - search finds the test films
  - `/recommend` returns the design-doc scores
  - `/graph/neighborhood` returns nodes, edges and paths
  - `/films/{slug}` includes diagnostics
- **Validation:**
  - 0 or 5 seeds → 422
  - `alpha` 1.5 → 422
  - unknown seed → 400 with a readable message
  - empty `q` → 422
- **Errors:**
  - a simulated `ServiceUnavailable` → 503
  - an unexpected exception → 500 with a generic body
- **Hardening:**
  - CORS headers for `localhost:5173` but not for other origins
  - no `user_id` in any response
  - database counts unchanged

**Done (Dec 1):**
- Most of the list was already written during Phases 1–3. Checking it against
  the plan found gaps, now covered:
  - `SessionExpired` → 503
  - warm-up with no post-processed data skips cleanly
  - unknown rec in `/graph/neighborhood` → 400
  - an over-long slug in the path → 422
  - null genres → `[]`
  - duplicate or space-padded seeds are merged
  - 12 parallel requests on the shared driver all return 200
- Fixed the `StarletteDeprecationWarning` by adding `httpx2` as a **dev**
  dependency. That's what `starlette.testclient` now uses (it's the httpx
  successor, by the same author). The scraper and TMDB client still use
  `httpx`.
- Totals: 131 tests (31 API), no warnings, ~12 s.

## Phase 5: Manual check + docs (~30 min) ✅

- Walk through the demo flow with `curl` or `/docs`:
  1. search "la la"
  2. pick it plus *Whiplash*
  3. recommend
  4. neighborhood for those results
- Note the startup command and endpoint list in this plan (and later in the
  README). The README comes with the frontend, along with the TMDB attribution.
- Optional: an `api` service in `docker-compose.yml` so one command starts
  everything for the demo video. Skip it if time is short; two terminals work
  fine.

**Done (Dec 1): demo flow against the live API** (`python -m backend`,
warm start):

| Step | Call | Result |
| :--- | :--- | :--- |
| 1 | `GET /health` | `{"status":"ok","films":4129}` |
| 2 | `GET /meta` | default α 0.75, poster base `https://image.tmdb.org/t/p/w342` |
| 3 | `GET /films/search?q=la la` / `whipl` | La La Land first (7 ms) / Whiplash (4 ms) |
| 4 | `POST /recommend` La La Land + Whiplash | 10 results in 10 ms, 4 KB: Apocalypto, Rocky III, Central Station, Romeo + Juliet, Cold War… |
| 5 | `POST /graph/neighborhood` with those 10 | 12 films, 26 fans, 63 edges in 19 ms, 8 KB. Every rec has a path (Apocalypto: one fan who loves both seeds) |
| 6 | Poster from TMDB CDN | 200 `image/jpeg`, no key needed |
| 7 | Niche seed (The History of Concrete) | 1-fan warning, 3 one-hop + 2 two-hop results |
| 8 | 5 seeds | 422 "List should have at most 4 items" |

**How to run it:**
```
docker compose start          # Neo4j (wait for "healthy" in docker compose ps)
uv run python -m backend      # API on http://127.0.0.1:8000, docs at /docs
```

**Skipped:** an `api` service in `docker-compose.yml`. Two terminals work fine
for the demo, and the frontend is the priority. Revisit only if there's time
before recording.

---

## Done when
- [x] `uv run python -m backend` starts on 127.0.0.1:8000 and warms up. `/health` is OK
- [x] All six endpoints work from `/docs` and match the CLI's results
- [x] Errors map to 400 / 422 / 503 / 500 with no stack traces
- [x] CORS allows only the Vite dev server. Server bound to localhost
- [x] API tests pass, including read-only and no-user_id checks
- [ ] Project log updated

## Risks
- **Neo4j stopped during the demo** → `/health` turns 503 and the UI can show
  "start Docker." The fix is always `docker compose start`.
- **Response shapes the frontend ends up needing differently.** The response
  models are the contract. Adjusting them in plan 04 is cheap, since every
  field already exists in `queries.py`.
- **Schedule:** API Nov 30 – Dec 1, frontend Dec 1–3. If the frontend runs
  late, the Docker compose service and `/films/{slug}` are the first things
  to drop.
