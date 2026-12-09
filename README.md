# Four Degrees

> ## 📄 [Read the Final Report →](FINAL_REPORT.md)
> Summary, diagrams, demo video, learnings, and design notes.

Pick up to four films you love. Four Degrees finds films loved by the
people who love yours, using thousands of public Letterboxd "top 4"
favorites stored as a graph in Neo4j. A niche dial trades popular picks for
weird ones, and a graph view shows the anonymous fans connecting each
recommendation to your films.

CS 452 final project. 

## Run it

You need Docker Desktop, [uv](https://docs.astral.sh/uv/), and Node 20.19+ (or 22.12+).

**First time only:**

```bash
cp .env.example .env        # then fill it in (Neo4j password, TMDB key, hash salt)
uv sync                     # Python deps
docker compose up -d        # Neo4j + Graph Data Science (localhost only)
(cd frontend && npm install)
```

**Every time**, in three terminals from the repo root:

```bash
docker compose start                 # 1. database (~20 s until it's ready)
uv run python -m backend             # 2. API on http://127.0.0.1:8000 (docs at /docs)
cd frontend && npm run dev           # 3. app on http://localhost:5173
```

If one of them isn't running, the app shows a banner saying which command to
run, and it recovers on its own once that piece is up.

## The data

The graph isn't in this repo. It's built from public Letterboxd profiles, and
that stays on this machine. To build it, see the plans:
- [plans/01-ingest-pipeline.md](plans/01-ingest-pipeline.md): crawl, load
  and TMDB enrichment
- [plans/02-recommendations.md](plans/02-recommendations.md):
  `uv run python -m ingest.postprocess` (fan counts, co-favorite edges,
  components)

The graph keeps only each person's top 4 favorites. Usernames are stored as
salted hashes, and the API never returns them: fans are just "fan-1",
"fan-2", … in each response.

## Tests

```bash
uv run pytest               # ingest, queries and API (DB tests skip if Neo4j is down)
cd frontend && npm test     # explain / graph / api helpers
```

## Layout

| Path | What |
|---|---|
| `ingest/` | crawler, loader, TMDB enrichment, post-processing |
| `backend/` | recommendation queries (`queries.py`) + FastAPI app |
| `frontend/` | React + Vite app, Sigma.js graph view |
| `plans/` | build plans, with what was actually done in each phase |
| `project-initial-design.md` | the original design doc |

## Credits

<img src="frontend/public/tmdb-logo.svg" alt="TMDB" height="12">

This product uses the TMDB API but is not endorsed or certified by TMDB. Film
data and posters come from [TMDB](https://www.themoviedb.org/), and favorites
from public [Letterboxd](https://letterboxd.com/) profiles.
