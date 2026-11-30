"""Post-processor tests against the real local Neo4j, scoped to "zz-test-" films.

Uses the design doc's example (user_a/b/c) plus one isolated film. Every step
runs with prefix="zz-test-", so real data is never rebuilt. Skipped if Neo4j
isn't running.
"""

import pytest

from ingest.loader import load_user
from ingest.parse import FavoriteFilm
from ingest.postprocess import co_favorited, components, fan_count

P = "zz-test-pp-"
USERS = {
    "zz-test-pp-user-a": ["stalker", "paddington-2", "jeanne-dielman", "heat"],
    "zz-test-pp-user-b": ["stalker", "paddington-2", "mulholland-dr", "ratatouille"],
    "zz-test-pp-user-c": ["heat", "ratatouille", "paddington-2", "alien"],
    "zz-test-pp-user-d": ["loner"],  # one favorite -> film with no CO_FAVORITED edges
}


@pytest.fixture
def driver():
    try:
        from ingest.db import get_driver

        drv = get_driver()
    except (Exception, SystemExit) as exc:  # SystemExit: ingest.db.Neo4jNotRunning
        pytest.skip(f"Neo4j not reachable: {exc}")
    from ingest.loader import hash_username

    ids = [hash_username(u) for u in USERS]
    cleanup = "MATCH (n) WHERE n.user_id IN $ids OR n.slug STARTS WITH $p DETACH DELETE n"
    drv.execute_query(cleanup, ids=ids, p=P)
    for user, slugs in USERS.items():
        load_user(drv, user, [FavoriteFilm(P + s, s.title(), 2000) for s in slugs])
    yield drv
    drv.execute_query(cleanup, ids=ids, p=P)
    drv.close()


def weights(driver):
    rows = driver.execute_query(
        "MATCH (a:Film)-[c:CO_FAVORITED]->(b:Film) WHERE a.slug STARTS WITH $p "
        "RETURN a.slug AS a, b.slug AS b, c.weight AS w", p=P)[0]
    return {frozenset((r["a"][len(P):], r["b"][len(P):])): r["w"] for r in rows}


def test_fan_count(driver):
    assert fan_count(driver, P) == {"films": 8, "favorites": 13}
    rows = driver.execute_query("MATCH (f:Film) WHERE f.slug STARTS WITH $p RETURN f.slug AS s, f.fan_count AS n", p=P)[0]
    counts = {r["s"][len(P):]: r["n"] for r in rows}
    assert counts["paddington-2"] == 3 and counts["stalker"] == 2 and counts["alien"] == 1 and counts["loner"] == 1


def test_co_favorited_weights_match_hand_count(driver):
    result = co_favorited(driver, P)
    w = weights(driver)
    assert w[frozenset(("stalker", "paddington-2"))] == 2       # user_a + user_b, as in the design doc
    assert w[frozenset(("paddington-2", "heat"))] == 2          # user_a + user_c
    assert frozenset(("stalker", "alien")) not in w             # no one favorites both
    assert result["edges"] == len(w) == 15                      # 3 users x 6 pairs = 18, minus 3 shared pairs
    assert result["max_weight"] == 2


def test_co_favorited_is_idempotent_and_one_edge_per_pair(driver):
    co_favorited(driver, P)
    first = weights(driver)
    co_favorited(driver, P)
    assert weights(driver) == first
    dupes = driver.execute_query(
        "MATCH (a:Film)-[c:CO_FAVORITED]-(b:Film) WHERE a.slug STARTS WITH $p "
        "WITH a, b, count(c) AS n WHERE n > 1 RETURN count(*) AS d", p=P)[0][0]["d"]
    assert dupes == 0


def test_components(driver):
    co_favorited(driver, P)
    result = components(driver, P)
    assert result == {"components": 2, "largest": 7, "isolated": 1}
    loner = driver.execute_query("MATCH (f:Film {slug: $s}) RETURN f.component_size AS n", s=P + "loner")[0][0]["n"]
    assert loner == 1
