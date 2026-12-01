"""Four Degrees API: a thin, read-only HTTP layer over backend.queries.

Run (localhost only):
  uv run uvicorn backend.app:app --host 127.0.0.1 --port 8000 --reload
Then open http://localhost:8000/docs for interactive docs.

Built in phases (plans/03-api.md): lifespan + errors + /health + /meta (Phase 1),
search / recommend / neighborhood routes (Phase 2), CORS + hardening (Phase 3).
"""

from fastapi import FastAPI

app = FastAPI(title="Four Degrees", summary="Movie recommendations from other people's top 4.")
