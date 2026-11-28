"""TMDB enricher: add tmdb_id, poster, genres, popularity to Film nodes.

Usage:
  uv run python -m ingest.enrich                 # enrich every film not yet enriched
  uv run python -m ingest.enrich --limit 50      # try a few first
  uv run python -m ingest.enrich --retry-none    # also retry films that previously found no match
  uv run python -m ingest.enrich --all           # redo every film (after changing match rules)
  uv run python -m ingest.enrich --report        # match-quality report only (no API calls)

Makes no requests to Letterboxd. Films are looked up by title + year:
  1. /search/movie with the year   (most films match here; also tries the title
                                    without punctuation, and the part before ':' or ',')
  2. /search/movie without a year  (catches release years off by one)
  3. /search/tv, with then without the year (miniseries, specials, etc.)
Each film gets tmdb_match = 'exact' | 'fuzzy' | 'none', so doubtful matches can be reviewed.
Hand-checked fixes live in ingest/tmdb_overrides.json (tmdb_match = 'manual', or 'none'
for a cleared match). Edited overrides are re-applied automatically on the next run.
Resumable: films already enriched are skipped. Letterboxd title/year are never overwritten.
"""

import argparse
import json
import time
from pathlib import Path

from ingest.db import get_driver
from ingest.match import best_match, query_variants
from ingest.tmdb import TMDBClient

BATCH_SIZE = 50
OVERRIDES_PATH = Path(__file__).with_name("tmdb_overrides.json")

_TODO = """
MATCH (f:Film)
WHERE $redo_all OR f.enriched_at IS NULL OR ($retry_none AND f.tmdb_match = 'none' AND f.tmdb_override IS NULL)
   // override added or edited since it was last applied (-1 stands for "no match")
   OR (f.slug IN keys($overrides) AND (f.tmdb_override IS NULL OR coalesce(f.tmdb_id, -1) <> $overrides[f.slug]))
RETURN f.slug AS slug, f.title AS title, f.year AS year
ORDER BY COUNT { (f)<-[:FAVORITED]-() } DESC, f.slug
"""

_WRITE = """
UNWIND $rows AS row
MATCH (f:Film {slug: row.slug})
SET f.enriched_at     = datetime(),
    f.tmdb_match      = row.match,
    f.tmdb_id         = row.tmdb_id,
    f.tmdb_type       = row.tmdb_type,
    f.tmdb_title      = row.tmdb_title,
    f.original_title  = row.original_title,
    f.release_date    = row.release_date,
    f.poster_path     = row.poster_path,
    f.genres          = row.genres,
    f.tmdb_popularity = row.popularity,
    f.overview        = row.overview,
    f.tmdb_override   = row.override
"""


def lookup(tmdb: TMDBClient, title: str, year: int | None) -> tuple[dict | None, str, str]:
    """Returns (result, quality, tmdb_type).

    Ranks across ALL searches: an exact match anywhere (movie or TV) beats any
    fuzzy match, which beats a sole-result guess. Without this, a TV miniseries
    like "Normal People" would match a similarly named movie ("Older Normal
    People") before the TV search that finds the exact show ever ran.
    Most films match exactly on the first search, so this rarely costs extra requests.
    """
    # (kind, search, year_filtered, allow_sole)
    searches = []
    if year is not None:
        for query, allow_sole in query_variants(title):
            searches.append(("movie", lambda q=query: tmdb.search_movie(q, year), True, allow_sole))
    searches.append(("movie", lambda: tmdb.search_movie(title), False, False))
    if year is not None:
        searches.append(("tv", lambda: tmdb.search_tv(title, year), True, True))
    searches.append(("tv", lambda: tmdb.search_tv(title), False, False))

    fuzzy = sole = None
    for kind, search, year_filtered, allow_sole in searches:
        results = search()
        result, quality = best_match(title, year, results, year_filtered)
        if quality == "exact":
            return result, "exact", kind
        if quality == "fuzzy" and fuzzy is None:
            fuzzy = (result, "fuzzy", kind)
        if sole is None and allow_sole and year_filtered and len(results) == 1:
            sole = (results[0], "fuzzy", kind)
    return fuzzy or sole or (None, "none", "")


def load_overrides(path: Path = OVERRIDES_PATH) -> dict[str, dict]:
    data = json.loads(path.read_text())
    return {slug: o for slug, o in data.items() if not slug.startswith("_")}


def override_row(slug: str, override: dict, tmdb: TMDBClient, genre_names: dict[int, str]) -> dict:
    """Row for a hand-checked film: TMDB details for the given id, then any fields set in the override."""
    if override.get("id") is None:
        return {**to_row(slug, None, "none", "", genre_names), "override": True}
    result = tmdb.details(override["type"], override["id"])
    row = to_row(slug, result, "manual", override["type"], genre_names)
    for field in ("poster_path", "genres"):
        if field in override:
            row[field] = override[field]
    return {**row, "override": True}


def to_row(slug: str, result: dict | None, quality: str, kind: str, genre_names: dict[int, str]) -> dict:
    if result is None:
        return {"slug": slug, "match": "none", "tmdb_id": None, "tmdb_type": None, "tmdb_title": None,
                "original_title": None, "release_date": None, "poster_path": None, "genres": None,
                "popularity": None, "overview": None, "override": None}
    return {
        "slug": slug,
        "match": quality,
        "tmdb_id": result["id"],
        "tmdb_type": kind,
        "tmdb_title": result.get("title"),
        "original_title": result.get("original_title"),
        "release_date": result.get("release_date") or None,
        "poster_path": result.get("poster_path"),
        "genres": [genre_names[g] for g in result.get("genre_ids", []) if g in genre_names],
        "popularity": result.get("popularity"),
        "overview": result.get("overview") or None,
        "override": None,
    }


def enrich(limit: int | None, retry_none: bool, redo_all: bool = False) -> None:
    with get_driver() as driver, TMDBClient() as tmdb:
        overrides = load_overrides()
        override_ids = {slug: (o.get("id") if o.get("id") is not None else -1) for slug, o in overrides.items()}
        todo, _, _ = driver.execute_query(_TODO, retry_none=retry_none, redo_all=redo_all, overrides=override_ids)
        todo = todo[:limit] if limit else todo
        print(f"{len(todo)} films to enrich")
        if not todo:
            return
        genre_names = tmdb.genre_names()
        counts = {"exact": 0, "fuzzy": 0, "manual": 0, "none": 0}
        rows: list[dict] = []
        started = time.monotonic()
        try:
            for i, film in enumerate(todo, start=1):
                if film["slug"] in overrides:
                    row = override_row(film["slug"], overrides[film["slug"]], tmdb, genre_names)
                else:
                    result, quality, kind = lookup(tmdb, film["title"], film["year"])
                    row = to_row(film["slug"], result, quality, kind, genre_names)
                counts[row["match"]] += 1
                rows.append(row)
                if len(rows) >= BATCH_SIZE:
                    driver.execute_query(_WRITE, rows=rows)
                    rows = []
                if i % 250 == 0 or i == len(todo):
                    elapsed = time.monotonic() - started
                    print(f"  {i}/{len(todo)} | exact {counts['exact']} | fuzzy {counts['fuzzy']} | "
                          f"manual {counts['manual']} | none {counts['none']} | {tmdb.requests} API requests | {elapsed:.0f}s", flush=True)
        except KeyboardInterrupt:
            print("stopped by Ctrl-C; progress saved, rerun to continue")
        finally:
            if rows:
                driver.execute_query(_WRITE, rows=rows)


def report() -> None:
    with get_driver() as driver:
        q = lambda cypher: driver.execute_query(cypher)[0]
        print("Films by match quality:")
        for r in q("MATCH (f:Film) RETURN coalesce(f.tmdb_match, 'not enriched') AS m, count(*) AS n ORDER BY n DESC"):
            print(f"  {r['m']:>13}: {r['n']}")
        r = q("""MATCH (f:Film) WHERE f.tmdb_id IS NOT NULL
                 RETURN count(*) AS matched, count(f.poster_path) AS posters,
                        sum(CASE WHEN size(f.genres) > 0 THEN 1 ELSE 0 END) AS with_genres""")[0]
        print(f"Of {r['matched']} matched: {r['posters']} have posters, {r['with_genres']} have genres")
        print("\nSample fuzzy matches (Letterboxd -> TMDB), most-favorited first:")
        for r in q("""MATCH (f:Film {tmdb_match: 'fuzzy'})
                      RETURN f.title AS t, f.year AS y, f.tmdb_title AS tt, f.release_date AS d, f.tmdb_type AS k
                      ORDER BY COUNT { (f)<-[:FAVORITED]-() } DESC LIMIT 15"""):
            print(f"  {r['t']} ({r['y']})  ->  {r['tt']} ({(r['d'] or '????')[:4]}) [{r['k']}]")
        print("\nHand-checked (ingest/tmdb_overrides.json):")
        for r in q("""MATCH (f:Film) WHERE f.tmdb_override
                      RETURN f.title AS t, f.year AS y, f.tmdb_title AS tt, f.tmdb_type AS k ORDER BY f.title"""):
            print(f"  {r['t']} ({r['y']})  ->  {r['tt'] or 'no match'}" + (f" [{r['k']}]" if r['k'] else ""))
        print("\nUnmatched, most-favorited first:")
        for r in q("""MATCH (f:Film {tmdb_match: 'none'})
                      RETURN f.title AS t, f.year AS y, COUNT { (f)<-[:FAVORITED]-() } AS fans
                      ORDER BY fans DESC LIMIT 15"""):
            print(f"  {r['t']} ({r['y']}) - {r['fans']} fans")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--limit", type=int, help="only enrich this many films")
    parser.add_argument("--retry-none", action="store_true", help="retry films that previously had no match")
    parser.add_argument("--report", action="store_true", help="print match-quality report and exit")
    parser.add_argument("--all", action="store_true", help="re-enrich every film (e.g. after improving matching)")
    args = parser.parse_args()
    if args.report:
        report()
    else:
        enrich(args.limit, args.retry_none, args.all)


if __name__ == "__main__":
    main()
