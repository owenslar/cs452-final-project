"""Read-only Cypher queries, returning plain dicts/lists (JSON-ready for the API).

Rules for everything in this module:
  - Runs through read(), which uses a READ-mode transaction, so Neo4j itself
    rejects any accidental write.
  - User input is only ever passed as query parameters, never formatted into
    Cypher strings (no Cypher injection). Search text is reduced to plain
    words before it becomes a Lucene query (no Lucene syntax injection).
  - Hashed user_ids never leave this module. Fans are anonymous in results.
"""

from collections import Counter
from typing import Any, LiteralString

from neo4j import Driver, RoutingControl

from ingest.match import normalize

MAX_SEEDS = 4
MAX_LIMIT = 50

# Words the full-text analyzer drops. A required clause on one would match nothing.
_STOPWORDS = set("a an and are as at be but by for if in into is it no not of on or such "
                 "that the their then there these they this to was will with".split())

FILM_FIELDS = ".slug, .title, .year, .poster_path, .genres, .fan_count"


class InvalidRequest(ValueError):
    """Bad input from the caller (unknown seed, alpha out of range, ...). The API maps this to 400."""


def read(driver: Driver, cypher: LiteralString, **params: Any) -> list[dict]:
    """Run a parameterized query in a READ transaction and return rows as dicts."""
    records, _, _ = driver.execute_query(cypher, parameters_=params, routing_=RoutingControl.READ)
    return [record.data() for record in records]


# --- search -------------------------------------------------------------------

def lucene_query(text: str) -> str | None:
    """Turn what the user typed into a safe Lucene query that requires every word.

    "Three Colors: Re" -> "+three +colors +(re re*)". The last word also matches
    as a prefix, so results appear while typing. normalize() strips accents and
    punctuation, so no Lucene operators survive. Returns None if nothing is left.
    """
    words = normalize(text).split()
    if not words:
        return None
    *head, last = words
    clauses = [f"+{w}" for w in head if w not in _STOPWORDS]
    if last not in _STOPWORDS or not clauses:
        clauses.append(f"+({last} {last}*)")
    return " ".join(clauses)


_SEARCH = f"""
CALL db.index.fulltext.queryNodes('film_titles', $query) YIELD node, score
RETURN node {{ {FILM_FIELDS} }} AS film, score
ORDER BY score DESC, node.fan_count DESC, node.title
LIMIT $limit
"""


def search_films(driver: Driver, text: str, limit: int = 10) -> list[dict]:
    """Films in the graph whose titles match `text`, best match first."""
    query = lucene_query(text)
    if query is None:
        return []
    limit = max(1, min(limit, MAX_LIMIT))
    return [row["film"] for row in read(driver, _SEARCH, query=query, limit=limit)]


# --- recommendations (v1 taste overlap + v2 niche dial) ----------------------

# Seeds come back with diagnostics: how many films they share a fan with
# (neighbors) and the size of their connected group (component_size).
_SEEDS = f"""
MATCH (f:Film) WHERE f.slug IN $slugs
RETURN f {{ {FILM_FIELDS}, neighbors: COUNT {{ (f)-[:CO_FAVORITED]-() }},
            component_size: coalesce(f.component_size, 1) }} AS film
"""

SMALL_COMPONENT = 100   # groups smaller than this are cut off from the main graph (3,919 films)
TWO_HOP_PATHS_SHOWN = 3
TWO_HOP_MAX_MIDS = 30     # in-between films walked per seed in the 2-hop fill

# v1: everyone who favorited a seed; overlap = how many seeds they share with you.
#     Each of their other favorites earns overlap^2 points, so one person who
#     shares two of your seeds counts more than two people who each share one.
# v2: niche_score = score / fan_count^alpha (alpha 0 = raw v1, 1 = fully niche).
# hits keeps, per fan, which seeds they share, so each result can say why.
_RECOMMEND = f"""
MATCH (seed:Film)<-[:FAVORITED]-(u:User)
WHERE seed.slug IN $seeds
WITH u, collect(seed.slug) AS hit
MATCH (u)-[:FAVORITED]->(rec:Film)
WHERE NOT rec.slug IN $seeds
WITH rec, sum(size(hit) * size(hit)) AS score, count(u) AS shared_fans, collect(hit) AS hits
WHERE shared_fans >= $min_shared
WITH rec, score, shared_fans, hits,
     toFloat(score) / (toFloat(coalesce(rec.fan_count, 1)) ^ $alpha) AS niche_score
// Ties are common (most films have 1 fan). Break them by fewer fans, then the
// better-known film (TMDB popularity), so ties aren't decided alphabetically.
ORDER BY niche_score DESC, rec.fan_count ASC, coalesce(rec.tmdb_popularity, -1) DESC, rec.title ASC
LIMIT $limit
RETURN rec {{ {FILM_FIELDS} }} AS film, score, niche_score, shared_fans, hits
"""


def get_seeds(driver: Driver, slugs: list[str]) -> list[dict]:
    """Validate seed slugs and return their films, in the order given."""
    if not isinstance(slugs, list) or not all(isinstance(s, str) for s in slugs):
        raise InvalidRequest("seeds must be a list of film slugs")
    slugs = list(dict.fromkeys(slugs))  # drop duplicates, keep order
    if not 1 <= len(slugs) <= MAX_SEEDS:
        raise InvalidRequest(f"pick 1 to {MAX_SEEDS} seed films")
    found = {row["film"]["slug"]: row["film"] for row in read(driver, _SEEDS, slugs=slugs)}
    missing = [s for s in slugs if s not in found]
    if missing:
        raise InvalidRequest(f"films not in the graph: {', '.join(missing)}")
    return [found[s] for s in slugs]


# 2-hop fill: films two CO_FAVORITED steps from a seed, for when 1-hop runs out
# (niche seeds). Excludes anything directly linked to a seed, since those are
# 1-hop results. score = sum over paths of (seed-mid weight x mid-rec weight).
# Each seed only walks through its $max_mids strongest neighbors: niche seeds
# have fewer than that anyway, and it keeps popular seeds (La La Land has
# ~400 neighbors) from touching the whole graph (2 s -> well under 100 ms).
_TWO_HOP = f"""
MATCH (seed:Film)-[c1:CO_FAVORITED]-(mid:Film)
WHERE seed.slug IN $seeds AND NOT mid.slug IN $seeds
WITH seed, mid, c1.weight AS w1 ORDER BY w1 DESC, mid.fan_count ASC
WITH seed, collect({{mid: mid, w1: w1}})[..$max_mids] AS mids
UNWIND mids AS m
WITH seed, m.mid AS mid, m.w1 AS w1
MATCH (mid)-[c2:CO_FAVORITED]-(rec:Film)
WHERE NOT rec.slug IN $seeds
  AND NOT EXISTS {{ (rec)-[:CO_FAVORITED]-(s:Film) WHERE s.slug IN $seeds }}
WITH rec, seed, mid, w1 * c2.weight AS strength
ORDER BY strength DESC, mid.fan_count ASC
WITH rec, sum(strength) AS score,
     collect({{seed: seed.slug, slug: mid.slug, title: mid.title}})[..$paths_shown] AS through
WITH rec, score, through,
     toFloat(score) / (toFloat(coalesce(rec.fan_count, 1)) ^ $alpha) AS niche_score
ORDER BY niche_score DESC, rec.fan_count ASC, coalesce(rec.tmdb_popularity, -1) DESC, rec.title ASC
LIMIT $limit
RETURN rec {{ {FILM_FIELDS} }} AS film, score, niche_score, through
"""


def seed_warnings(seed_films: list[dict]) -> list[str]:
    """Plain-language notes about seeds with little data, for the CLI and UI."""
    warnings = []
    for f in seed_films:
        if f["neighbors"] == 0:
            warnings.append(f"Nobody who loves {f['title']} listed any other favorite we know, "
                            "so it can't lead to other films.")
        elif f["component_size"] < SMALL_COMPONENT:
            warnings.append(f"{f['title']} is in a small group of {f['component_size']} films that isn't "
                            "connected to the rest of our data.")
        elif f["fan_count"] == 1:
            warnings.append(f"Only 1 person in our data has {f['title']} in their top 4, so its "
                            "picks come from one person's taste.")
    return warnings


def recommend(driver: Driver, seeds: list[str], alpha: float = 0.5,
              min_shared: int = 1, limit: int = 20) -> dict:
    """Ranked recommendations for 1-4 seed films, each with an explanation.

    Returns {"seeds", "results", "warnings", "reason"}:
      seeds     the seed films, plus neighbors (films sharing a fan) and component_size
      results   1-hop results first, then a 2-hop fill if there are fewer than `limit`
      warnings  plain-language notes about seeds with little data
      reason    why results is empty, else None. Never an error for a valid seed.

    Each result has:
      film          slug, title, year, poster_path, genres, fan_count
      hops          1 = shares a fan with a seed; 2 = one film further out
      score         1-hop: v1 taste-overlap score; 2-hop: sum of path weights
      niche_score   score / fan_count^alpha (what results are ranked by, within each hop)
      shared_fans   1-hop: people linking it to your seeds (2-hop: 0)
      via           1-hop: [{slug, title, people}] people per seed, e.g. 4 who love Stalker
      through       2-hop: [{seed, slug, title}] the in-between films, strongest first
      shared_genres genres it has in common with your seeds ([] = surprising)
    """
    seed_films = get_seeds(driver, seeds)
    if not 0 <= alpha <= 1:
        raise InvalidRequest("alpha must be between 0 and 1")
    if not 1 <= limit <= MAX_LIMIT:
        raise InvalidRequest(f"limit must be between 1 and {MAX_LIMIT}")
    if min_shared < 1:
        raise InvalidRequest("min_shared must be at least 1")

    slugs = [f["slug"] for f in seed_films]
    titles = {f["slug"]: f["title"] for f in seed_films}
    seed_genres = {g for f in seed_films for g in (f["genres"] or [])}

    def shared_genres(film: dict) -> list[str]:
        return sorted(seed_genres & set(film["genres"] or []))

    results = []
    for row in read(driver, _RECOMMEND, seeds=slugs, alpha=float(alpha), min_shared=min_shared, limit=limit):
        per_seed = Counter(slug for hit in row["hits"] for slug in hit)
        results.append({
            "film": row["film"], "hops": 1, "score": row["score"],
            "niche_score": round(row["niche_score"], 4), "shared_fans": row["shared_fans"],
            "via": [{"slug": s, "title": titles[s], "people": per_seed[s]} for s in slugs if per_seed[s]],
            "through": [], "shared_genres": shared_genres(row["film"]),
        })

    if len(results) < limit:
        for row in read(driver, _TWO_HOP, seeds=slugs, alpha=float(alpha), limit=limit - len(results),
                        paths_shown=TWO_HOP_PATHS_SHOWN, max_mids=TWO_HOP_MAX_MIDS):
            results.append({
                "film": row["film"], "hops": 2, "score": row["score"],
                "niche_score": round(row["niche_score"], 4), "shared_fans": 0, "via": [],
                "through": [{**t, "seed_title": titles[t["seed"]]} for t in row["through"]],
                "shared_genres": shared_genres(row["film"]),
            })

    for rank, r in enumerate(results, start=1):
        r["rank"] = rank

    reason = None
    if not results:
        if all(f["neighbors"] == 0 for f in seed_films):
            reason = "No one who loves these films listed another favorite we know about, so there's nothing to recommend yet."
        else:
            reason = "No films match these settings. Try lowering min_shared."
    return {"seeds": seed_films, "results": results, "warnings": seed_warnings(seed_films), "reason": reason}


# Phase 4: neighborhood, paths
