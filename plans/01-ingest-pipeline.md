# Plan 01: Ingest pipeline (scraper → Neo4j), crawl running by Wed Nov 25

**Goal:** an unattended, resumable crawler loading Letterboxd top-4 favorites
into Neo4j, started before Thanksgiving, targeting **~10k users**.

**Out of scope:** post-processor (`CO_FAVORITED`, `fan_count`), recommendation
queries, API, frontend. The TMDB enricher is optional Phase 5.

**Stack:** Python via `uv`, `httpx` + `selectolax`, official `neo4j` driver,
`sqlite3` (stdlib), `python-dotenv`. Neo4j Community 5 + GDS in Docker Compose.

---

## Phase 0: Project setup (~30 min)

1. Move secrets to `.env`:
   ```
   TMDB_API_KEY=...
   TMDB_READ_TOKEN=...
   NEO4J_URI=bolt://localhost:7687
   NEO4J_USER=neo4j
   NEO4J_PASSWORD=<pick one>
   ```
   Add `.env`, `data/`, `.venv/`, `__pycache__/` to `.gitignore`. Commit a
   `.env.example` with blank values. Delete `secrets.json` once `.env` works.
2. `uv init` and set up the layout:
   ```
   ingest/
     __init__.py
     config.py        # loads .env
     http.py          # throttled client + on-disk page cache
     parse.py         # pure HTML → data functions (easy to test on saved pages)
     queue.py         # SQLite crawl queue
     loader.py        # Neo4j MERGE writes
     crawl.py         # main loop (CLI entry point)
   tests/fixtures/    # saved HTML pages from the spike
   data/              # gitignored: crawl.db, page cache
   ```
3. Dependencies: `uv add httpx selectolax neo4j python-dotenv` and
   `uv add --dev pytest`.

## Phase 1: Scraping spike (~1–2 hrs), the go/no-go checkpoint

Run by hand at a slow pace. Save every fetched page to `tests/fixtures/`.

1. Read `https://letterboxd.com/robots.txt`. Write down any disallowed paths
   and any `Crawl-delay`.
2. Fetch one known public profile `https://letterboxd.com/<user>/` and find
   the favorites section in the HTML. Record the selector and the attribute
   that holds the **film slug**.
3. Fetch that user's `/<user>/following/` and `/<user>/followers/` (and
   `/page/2/`) and record how usernames appear. Also try
   `https://letterboxd.com/members/popular/` as a seed source.
4. Fetch one film page `https://letterboxd.com/film/<slug>/` and check that a
   TMDB id is in the HTML (e.g. a `data-tmdb-id` attribute) along with the
   title and year.
5. Check for blocking: status codes, Cloudflare challenge pages, and whether
   the content is in the raw HTML or rendered by JavaScript.
6. Write `parse.py` functions against the saved fixtures, with pytest tests:
   - `parse_favorites(html) -> list[str]` (0–4 slugs, in order)
   - `parse_usernames(html) -> list[str]` (followers/following/popular pages)
   - `parse_film(html) -> {title, year, tmdb_id}`
   - `is_private_or_missing(html/status) -> bool`

**Checkpoint:**
- **Go:** plain `httpx` gets real HTML with a realistic User-Agent → Phase 2.
- **Blocked (403 / challenge page):** try `curl_cffi` with browser
  impersonation in `http.py` only (same interface). If that fails too, fall
  back to a smaller hand-collected user list and cut the target to 2–5k.
- **Robots disallows profile/followers paths:** stop and decide together
  before going further.

## Phase 2: Neo4j in Docker (~45 min)

1. `docker-compose.yml`:
   - image `neo4j:5-community`, `NEO4J_PLUGINS='["graph-data-science"]'`
   - auth from `.env`
   - ports `127.0.0.1:7474:7474` and `127.0.0.1:7687:7687` (localhost only)
   - named volume for `/data`
2. `ingest/schema.cypher`, applied by a `uv run python -m ingest.schema`
   command:
   ```cypher
   CREATE CONSTRAINT user_id IF NOT EXISTS FOR (u:User) REQUIRE u.user_id IS UNIQUE;
   CREATE CONSTRAINT film_slug IF NOT EXISTS FOR (f:Film) REQUIRE f.slug IS UNIQUE;
   ```
3. Check: `docker compose up -d`, open `http://localhost:7474`, and confirm
   the constraints with `SHOW CONSTRAINTS` and GDS with `RETURN gds.version()`.

## Phase 3: Loader (~1 hr)

`loader.py`: `load_user(username, favorites: list[str])`, all in one write
transaction:
```cypher
MERGE (u:User {user_id: $user_id})
SET u.scraped_at = datetime()
WITH u
OPTIONAL MATCH (u)-[old:FAVORITED]->()
DELETE old
WITH DISTINCT u
UNWIND range(0, size($slugs) - 1) AS i
MERGE (f:Film {slug: $slugs[i]})
MERGE (u)-[:FAVORITED {position: i + 1}]->(f)
```
- `user_id` = SHA-256 of the lowercased username plus a salt from `.env`
  (`USER_HASH_SALT`), so handles can't be reversed by hashing known names.
- Users with 0 favorites are **not** loaded (no edges to add), only marked
  done in the queue.
- If film pages are fetched later, `title/year/tmdb_id` go on the Film node.
  Don't fetch film pages during the user crawl (see Phase 4 note).
- Check: load the spike user twice, confirm exactly 4 `FAVORITED` edges in
  Neo4j Browser. Then hand-load ~10 users and look at the graph.

## Phase 4: Crawl queue + snowball crawl (~2 hrs)

1. `queue.py`, SQLite table as in the design doc:
   `crawl_queue(username PK, status, attempts, last_attempt, discovered_from)`
   with `status ∈ pending | done | failed | private`.
   - `add_many(usernames, source)` with `INSERT OR IGNORE`
   - `next_batch(n)`: pending users, plus failed users with `attempts < 3`
   - `mark(username, status)`
2. `http.py`, throttled client:
   - one request at a time, **≥1.0 s between requests**, plus a little random
     jitter
   - honest User-Agent naming it as an academic project
   - on 429/503: exponential backoff (30 s → 60 s → 120 s …). After 5 in a row,
     **stop the crawl** and log it instead of hammering the site.
   - on-disk cache keyed by URL so nothing is fetched twice
3. `crawl.py` loop, run with `uv run python -m ingest.crawl --target 10000`:
   - seed: the popular members page(s) the first time it runs
   - for each user: fetch profile → parse favorites → `load_user` → mark done
   - **discovery is lazy:** only fetch `following` page 1 (and maybe
     `followers` page 1) while `pending` < ~2,000, to save requests. Each
     profile then costs about 1 request, so 10k users ≈ 3–4 hours.
   - stop when `done` with ≥1 favorite reaches `--target`
   - progress line every 50 users: done / pending / failed / private /
     requests per minute
   - Ctrl-C safe: each user is its own transaction, so a rerun just picks up
     where it left off
4. Trial run: `--target 500`. Spot-check in Neo4j Browser:
   ```cypher
   MATCH (u:User) RETURN count(u);
   MATCH (f:Film)<-[:FAVORITED]-(u) RETURN f.slug, count(u) AS fans ORDER BY fans DESC LIMIT 25;
   ```
   Look for sensible top films and no duplicate slugs.
5. **Start the long run before Wed Nov 25**, with `caffeinate -i` so the
   laptop doesn't sleep: `caffeinate -i uv run python -m ingest.crawl --target 10000`.

## Phase 5 (optional): TMDB enricher (~1.5 hrs, can be done over break)

1. Get the TMDB id for each film from its Letterboxd film page (one request
   per unique film, about 8–10k films, same throttled client). Store
   `title`, `year`, `tmdb_id`.
2. Call TMDB `/movie/{id}` with the read token (Bearer header) to get
   `poster_path`, `genres` (names), `popularity`. Keep under ~40 req/s.
3. Process only films where `tmdb_id IS NULL` or `poster_path IS NULL`, so
   reruns are cheap and resumable.
4. Attribution: add TMDB's required "This product uses the TMDB API but is not
   endorsed or certified by TMDB" notice to the README/UI later.

---

## Done when
- [ ] `.env` in use, `secrets.json` removed, nothing secret tracked by git
- [ ] Parse tests pass against saved fixtures
- [ ] `docker compose up -d` starts Neo4j + GDS on localhost only
- [ ] Loading the same user twice leaves exactly their 1–4 edges
- [ ] 500-user trial run completes. Top-films query looks sensible
- [ ] 10k crawl running unattended before Wed Nov 25
- [ ] Project log updated

## Risks to watch while it runs
- Rising 429s → raise the delay to 2–3 s or lower the target (the fallback we
  agreed on).
- Snowball bias: popular members' networks lean toward "film Twitter"
  favorites. That's fine for the MVP, but worth mentioning in the presentation.
- If the laptop is closed, the crawl pauses. Just rerun the same command.
