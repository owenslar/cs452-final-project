"""Read side of Four Degrees: search, recommendations, graph-view data.

Shared by the CLI (backend.recommend_cli) now and the FastAPI app later, so
every query is written once. Everything here is read-only; writes live in ingest/.
"""
