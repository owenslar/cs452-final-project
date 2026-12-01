"""Shared fixtures for tests that need the local Neo4j (skipped if it isn't running).

`graph` loads a small test graph: the design doc's example (user_a/b/c) plus a
one-favorite user and a 2-film island. Everything is "zz-test-q-" prefixed,
post-processed with that prefix only, and removed afterwards, so real data is
never touched. Used by test_queries.py and test_api.py.
"""

import pytest

from ingest.loader import hash_username, load_user
from ingest.parse import FavoriteFilm
from ingest.postprocess import co_favorited, components, fan_count

P = "zz-test-q-"
TITLES = {"stalker": "Zzqtest Stalker", "paddington-2": "Zzqtest Paddington 2", "jeanne-dielman": "Zzqtest Jeanne Dielman",
          "heat": "Zzqtest Heat", "mulholland-dr": "Zzqtest Mulholland Dr.", "ratatouille": "Zzqtest Ratatouille",
          "alien": "Zzqtest Alien", "loner": "Zzqtest Loner", "island-1": "Zzqtest Island One",
          "island-2": "Zzqtest Island Two"}
GENRES = {"stalker": ["Science Fiction", "Drama"], "alien": ["Science Fiction", "Horror"], "heat": ["Crime"]}
USERS = {
    "zz-test-q-user-a": ["stalker", "paddington-2", "jeanne-dielman", "heat"],
    "zz-test-q-user-b": ["stalker", "paddington-2", "mulholland-dr", "ratatouille"],
    "zz-test-q-user-c": ["heat", "ratatouille", "paddington-2", "alien"],
    "zz-test-q-user-d": ["loner"],                    # only favorite -> no CO_FAVORITED edges
    "zz-test-q-user-e": ["island-1", "island-2"],     # 2-film group cut off from the rest
}


@pytest.fixture
def driver():
    try:
        from ingest.db import get_driver

        drv = get_driver()
    except (Exception, SystemExit) as exc:  # SystemExit: ingest.db.Neo4jNotRunning
        pytest.skip(f"Neo4j not reachable: {exc}")
    yield drv
    drv.execute_query("MATCH (n:Film) WHERE n.slug STARTS WITH 'zz-test-' DETACH DELETE n")
    drv.close()


@pytest.fixture
def graph(driver):
    ids = [hash_username(u) for u in USERS]
    cleanup = "MATCH (n) WHERE n.user_id IN $ids OR n.slug STARTS WITH $p DETACH DELETE n"
    driver.execute_query(cleanup, ids=ids, p=P)
    for user, slugs in USERS.items():
        load_user(driver, user, [FavoriteFilm(P + s, TITLES[s], 2000) for s in slugs])
    for s, genres in GENRES.items():
        driver.execute_query("MATCH (f:Film {slug: $s}) SET f.genres = $g", s=P + s, g=genres)
    fan_count(driver, P)
    co_favorited(driver, P)
    components(driver, P)
    yield driver
    driver.execute_query(cleanup, ids=ids, p=P)
