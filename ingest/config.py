"""Loads settings from .env at the repo root. Import values from here, not os.environ."""

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"

load_dotenv(ROOT / ".env")


def _require(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"Missing {name} in .env (see .env.example)")
    return value


TMDB_API_KEY = _require("TMDB_API_KEY")
TMDB_READ_TOKEN = _require("TMDB_READ_TOKEN")

NEO4J_URI = os.environ.get("NEO4J_URI", "bolt://localhost:7687")
NEO4J_USER = os.environ.get("NEO4J_USER", "neo4j")
NEO4J_PASSWORD = _require("NEO4J_PASSWORD")

USER_HASH_SALT = _require("USER_HASH_SALT")

CRAWL_DB_PATH = DATA_DIR / "crawl.db"
PAGE_CACHE_DIR = DATA_DIR / "page_cache"
