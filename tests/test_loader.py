"""Loader tests against the real local Neo4j. Skipped if Neo4j isn't running.

Uses made-up usernames and film slugs prefixed with "zz-test-", and deletes
them afterwards, so real crawl data is never touched.
"""

import pytest

from ingest.loader import hash_username, load_user
from ingest.parse import FavoriteFilm

USER = "zz-test-user"
FILMS = [FavoriteFilm(f"zz-test-film-{c}", f"Test Film {c.upper()}", 2000 + i) for i, c in enumerate("abcdef")]


@pytest.fixture
def driver():
    try:
        from ingest.db import get_driver

        drv = get_driver()
    except (Exception, SystemExit) as exc:  # SystemExit: ingest.db.Neo4jNotRunning
        pytest.skip(f"Neo4j not reachable: {exc}")
    cleanup = "MATCH (n) WHERE n.user_id = $uid OR n.slug STARTS WITH 'zz-test-' DETACH DELETE n"
    drv.execute_query(cleanup, uid=hash_username(USER))
    yield drv
    drv.execute_query(cleanup, uid=hash_username(USER))
    drv.close()


def favorites_of(driver, username):
    records, _, _ = driver.execute_query(
        "MATCH (:User {user_id: $uid})-[r:FAVORITED]->(f:Film) RETURN f.slug AS slug, r.position AS pos ORDER BY pos",
        uid=hash_username(username),
    )
    return [(r["slug"], r["pos"]) for r in records]


def test_hash_is_stable_case_insensitive_and_not_the_name():
    assert hash_username("SomeUser") == hash_username("someuser")
    assert "someuser" not in hash_username("someuser")
    assert len(hash_username("someuser")) == 64


def test_load_creates_four_ordered_edges(driver):
    load_user(driver, USER, FILMS[:4])
    assert favorites_of(driver, USER) == [(f.slug, i) for i, f in enumerate(FILMS[:4], start=1)]


def test_loading_twice_does_not_duplicate(driver):
    load_user(driver, USER, FILMS[:4])
    load_user(driver, USER, FILMS[:4])
    assert len(favorites_of(driver, USER)) == 4
    records, _, _ = driver.execute_query("MATCH (u:User {user_id: $uid}) RETURN count(u) AS n", uid=hash_username(USER))
    assert records[0]["n"] == 1


def test_changed_favorites_replace_old_ones(driver):
    load_user(driver, USER, FILMS[:4])
    load_user(driver, USER, FILMS[2:6])
    assert [slug for slug, _ in favorites_of(driver, USER)] == [f.slug for f in FILMS[2:6]]


def test_no_favorites_removes_user(driver):
    load_user(driver, USER, FILMS[:4])
    load_user(driver, USER, [])
    records, _, _ = driver.execute_query("MATCH (u:User {user_id: $uid}) RETURN count(u) AS n", uid=hash_username(USER))
    assert records[0]["n"] == 0


def test_existing_film_title_is_not_overwritten(driver):
    load_user(driver, USER, FILMS[:1])
    driver.execute_query("MATCH (f:Film {slug: $s}) SET f.title = 'Enriched Title'", s=FILMS[0].slug)
    load_user(driver, USER, [FavoriteFilm(FILMS[0].slug, "Scraped Title", 2000)])
    records, _, _ = driver.execute_query("MATCH (f:Film {slug: $s}) RETURN f.title AS t", s=FILMS[0].slug)
    assert records[0]["t"] == "Enriched Title"
