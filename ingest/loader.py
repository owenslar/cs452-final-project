"""Writes scraped favorites into Neo4j.

The graph only ever stores a salted hash of a username, never the handle itself.
"""

import hashlib

from neo4j import Driver

from ingest import config
from ingest.parse import FavoriteFilm

# Replaces the user's FAVORITED edges in one transaction, so re-scraping a user
# never double counts. Film title/year are only filled in if missing, so data
# written later by the TMDB enricher is never overwritten by the scraper.
_LOAD_USER = """
MERGE (u:User {user_id: $user_id})
SET u.scraped_at = datetime()
WITH u
OPTIONAL MATCH (u)-[old:FAVORITED]->()
DELETE old
WITH DISTINCT u
UNWIND $films AS film
MERGE (f:Film {slug: film.slug})
SET f.title = coalesce(f.title, film.title),
    f.year  = coalesce(f.year,  film.year)
CREATE (u)-[:FAVORITED {position: film.position}]->(f)
"""

# A user with no favorites adds nothing to the graph, so if they had favorites
# before (and removed them), drop the user node and its edges entirely.
_REMOVE_USER = """
MATCH (u:User {user_id: $user_id})
DETACH DELETE u
"""


def hash_username(username: str) -> str:
    """Salted SHA-256 of the lowercased username. Stable across runs; not reversible without the salt."""
    data = f"{config.USER_HASH_SALT}:{username.strip().lower()}".encode()
    return hashlib.sha256(data).hexdigest()


def load_user(driver: Driver, username: str, favorites: list[FavoriteFilm]) -> str:
    """Store (or replace) one user's top 4. Returns the user_id hash."""
    user_id = hash_username(username)
    if not favorites:
        driver.execute_query(_REMOVE_USER, user_id=user_id)
        return user_id
    films = [
        {"slug": f.slug, "title": f.title, "year": f.year, "position": i}
        for i, f in enumerate(favorites[:4], start=1)
    ]
    driver.execute_query(_LOAD_USER, user_id=user_id, films=films)
    return user_id
