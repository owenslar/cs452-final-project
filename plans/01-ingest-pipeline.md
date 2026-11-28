# Plan 01: Ingest pipeline (scraper → Neo4j)

**Status: complete (Nov 23–26).** The crawl stopped at **4,630 users** instead
of the 10k target because of Cloudflare challenges (see Phase 4). We agreed up
front that a smaller dataset was the fallback.

| Final dataset | |
| :--- | :--- |
| Users (each with 1–4 favorites) | 4,630 |
| `FAVORITED` edges | 18,160 |
| Films | 4,129 |
| Films matched to TMDB | 4,118 (4,102 exact, 14 fuzzy, 2 manual; 11 unmatched) |
| Films with posters | 4,112 |

**Goal:** a resumable crawler that loads Letterboxd top-4 favorites into Neo4j,
then adds TMDB metadata to each film.

**Out of scope (next plan):** post-processor (`CO_FAVORITED`, `fan_count`,
full-text title index), recommendation queries, API, frontend.

**Stack:** Python 3.12 via `uv`, `httpx` + `selectolax` (lexbor backend), the
official `neo4j` driver (v6), `sqlite3` (stdlib), `python-dotenv`, `pytest`.
Neo4j 5 Community + GDS in Docker Compose.

---

## Phase 0: Project setup ✅

- Secrets moved to `.env` (chmod 600, gitignored): `TMDB_API_KEY`,
  `TMDB_READ_TOKEN`, `NEO4J_URI`, `NEO4J_USER`, `NEO4J_PASSWORD`,
  `USER_HASH_SALT`. `.env.example` is committed with blank values.
- `.gitignore` covers `.env`, `secrets.json`, `data/`, `.venv/`, caches, and
  `tests/fixtures/*.html` (saved pages contain real user data).
- Python pinned to 3.12 with `.python-version`.

Layout as built:
```
ingest/
  config.py        # loads .env, data paths
  http.py          # PoliteClient: throttle, backoff, page cache, challenge handling
  parse.py         # pure HTML → data functions
  crawl_queue.py   # SQLite crawl queue (renamed from queue.py: clashed with stdlib)
  loader.py        # username hashing + Neo4j writes
  load_users.py    # CLI: load specific users by hand
  crawl.py         # snowball crawler (CLI)
  db.py            # Neo4j driver helper
  schema.cypher / schema.py
  tmdb.py          # TMDB API client
  match.py         # pick the right TMDB search result (pure functions)
  enrich.py        # TMDB enricher (CLI)
scripts/spike_fetch.py   # Phase 1 one-off fetch tool
tests/                   # 56 tests
data/                    # gitignored: crawl.db, page_cache/, blocked/, crawl.log
```

## Phase 1: Scraping spike ✅

- `robots.txt` (saved in `tests/fixtures/`) doesn't disallow profile,
  followers/following, or members pages.
- Plain `httpx` with an honest User-Agent got real server-rendered HTML.
  No JavaScript rendering needed.
- Selectors (in `parse.py`):
  - favorites: `section#favourites [data-item-slug]`, with the title and year
    in `data-item-name="Title (Year)"`
  - usernames: `a.name` links to `/user/`; pagination via `a.next`
  - film page: `og:title` and `[data-tmdb-id][data-tmdb-type="movie"]`
- Missing profiles show up as HTTP 404 and are marked `missing` in the queue,
  so no separate `is_private_or_missing` parser was needed.
- **Changed:** the planned `curl_cffi` browser-impersonation fallback was
  dropped. We don't disguise the crawler or try to get past Cloudflare
  challenges. If challenged, we stop.

## Phase 2: Neo4j in Docker ✅

- `docker-compose.yml`: `neo4j:5-community` + GDS plugin, ports bound to
  `127.0.0.1` only, named volumes `neo4j_data` and `neo4j_plugins`, healthcheck.
- Schema: unique constraints `user_id` and `film_slug`, plus index
  `film_tmdb_id`. `uv run python -m ingest.schema` applies and prints them.
- Day to day: `docker compose stop` / `start`. Use `up -d` after config
  changes. **Never `down -v`** (it deletes the data volume).

## Phase 3: Loader ✅

- `user_id` = SHA-256 of `USER_HASH_SALT + ":" + lowercased username`.
  Usernames never reach Neo4j, logs, or committed files. The only place real
  usernames are stored is `data/crawl.db`.
- `load_user` replaces a user's `FAVORITED` edges in one transaction.
  Reloading is idempotent. Film `title`/`year` from the profile are stored at
  crawl time (`coalesce`, never overwritten), so no film-page fetches were
  needed.
- Users with 0 favorites aren't stored.
- Hand loading: `uv run python -m ingest.load_users <user>...`

## Phase 4: Crawl queue + snowball crawl ✅ (target reduced)

- Queue: `crawl_queue(username, status, attempts, last_attempt,
  discovered_from, favorites_count, expanded, added_at)`, with status
  `pending | done | missing | failed`.
- Seeding uses popular members pages 1–3. When fewer than 300 users are
  pending, it expands a done user's `following` and `followers` page 1.
- `PoliteClient`:
  - one request at a time, **3 s + up to 1 s of jitter** (`--delay`, minimum 1 s)
  - backs off on 429/5xx (30 s → 480 s, gives up after 5)
  - gzip page cache, so nothing is fetched twice
  - an fcntl lock allows only one crawler at a time
- **Cloudflare:** challenges were managed JS challenges ("Just a moment..."),
  not IP bans. They came on cold starts and after ~4k requests in a day. The
  crawler now **stops at the first challenge** (exit code 2, page saved to
  `data/blocked/`). `--retry-403` keeps the old wait-and-retry behavior.
- Run history:
  - Nov 24: 500-user trial, then a ~5 hr run that stopped at ~4.6k users after 6 challenges.
  - Nov 25: challenged within a minute, twice. We stopped there.
- Check progress: `uv run python -m ingest.crawl --status`.
- **Result:** 4,630 users. 88% of favorite slots are on films with 2+ fans.
  WCC finds 61 components; the giant one holds 99% of users. The other 60
  small islands (~210 films) have no connection to the main graph, so the UI
  needs a "no recommendations" fallback.

## Phase 5: TMDB enricher ✅

- **Changed:** the plan was to read `tmdb_id` from each Letterboxd film page,
  which would have been ~4k more Letterboxd requests. Instead we **search TMDB
  by title + year** using the API only (Letterboxd's data comes from TMDB, so
  titles line up). This makes zero Letterboxd requests.
- `uv run python -m ingest.enrich` tries up to 6 searches per film: movie with
  year (plus a punctuation-free variant and the part before `:`/`,`), movie
  without year, then TV with and without year. It ranks across all of them:
  exact > fuzzy > sole result that year. Most films need one request; the full
  run was 4,431 requests in ~8 min.
- Film properties added: `tmdb_id`, `tmdb_type` (movie/tv), `tmdb_title`,
  `original_title`, `release_date`, `poster_path`, `genres`, `tmdb_popularity`,
  `overview`, `tmdb_match` (exact/fuzzy/none), `enriched_at`.
- Flags: `--limit N`, `--retry-none`, `--all` (redo everything), `--report`
  (stats only, no API calls).
- Hand-checked fixes live in `ingest/tmdb_overrides.json`, keyed by slug
  (`tmdb_match = 'manual'`; `"id": null` clears a wrong match). The enricher
  re-applies an override whenever its id changes. To remove one, delete it
  and run with `--all`.
  - *Twin Peaks: The Return* → TMDB TV "Twin Peaks (2017)", with the poster
    from season 3 and genres from the original series
  - *Sense8: Happy F\*cking New Year* → "Sense8: A Christmas Special"
  - *Absolutely* (2021): wrong "Absolutely Knot" match cleared
- The 11 unmatched films (1–2 fans each) are anime specials, shorts, and
  adult titles (TMDB search excludes adult titles). They're left unmatched.

---

## Done when
- [x] `.env` in use, `secrets.json` deleted, nothing secret tracked by git
- [x] Parse tests pass against saved fixtures (skip if fixtures are missing)
- [x] `docker compose up -d` starts Neo4j + GDS on localhost only
- [x] Loading the same user twice leaves exactly their 1–4 edges
- [x] 500-user trial run completes; top-films query looks sensible
- [x] Long crawl run. *Stopped at 4,630 users (Cloudflare), not 10k*
- [x] Films enriched with TMDB ids, posters, genres
- [x] Project log updated
- [ ] TMDB attribution notice ("This product uses the TMDB API but is not
  endorsed or certified by TMDB") in the README and UI. *No README yet; do this
  with the frontend.*

## Carried into the next plan
- Post-processor: `fan_count`, `CO_FAVORITED {weight}`, full-text index
  on `Film.title`. Re-run it after any future crawl or enrich.
- UI fallback for films in disconnected islands or with too few fans.
- Optional: more crawling on later days at the same polite settings (stops on
  the first challenge). It's resumable, and the queue has 311 users pending.
- Bias to mention in the presentation: snowballing from popular members leans
  toward "film Twitter" taste.
