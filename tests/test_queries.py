"""backend.queries tests against the real local Neo4j. Skipped if Neo4j isn't running.

Recommendation tests use the design doc's example (user_a/b/c), loaded as
"zz-test-q-" films and users and removed afterwards. Real data is never touched.
"""

import pytest
from neo4j.exceptions import ClientError

from backend.queries import InvalidRequest, lucene_query, read, recommend, search_films
from ingest.loader import hash_username, load_user
from ingest.parse import FavoriteFilm
from ingest.postprocess import fan_count

P = "zz-test-q-"
TITLES = {"stalker": "Zzqtest Stalker", "paddington-2": "Zzqtest Paddington 2", "jeanne-dielman": "Zzqtest Jeanne Dielman",
          "heat": "Zzqtest Heat", "mulholland-dr": "Zzqtest Mulholland Dr.", "ratatouille": "Zzqtest Ratatouille",
          "alien": "Zzqtest Alien"}
GENRES = {"stalker": ["Science Fiction", "Drama"], "alien": ["Science Fiction", "Horror"], "heat": ["Crime"]}
USERS = {
    "zz-test-q-user-a": ["stalker", "paddington-2", "jeanne-dielman", "heat"],
    "zz-test-q-user-b": ["stalker", "paddington-2", "mulholland-dr", "ratatouille"],
    "zz-test-q-user-c": ["heat", "ratatouille", "paddington-2", "alien"],
}


@pytest.fixture
def driver():
    try:
        from ingest.db import get_driver

        drv = get_driver()
    except Exception as exc:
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
    yield driver
    driver.execute_query(cleanup, ids=ids, p=P)


def titles(result):
    return [r["film"]["slug"][len(P):] for r in result["results"]]


# --- read() ---------------------------------------------------------------------

def test_read_returns_dicts(driver):
    assert read(driver, "RETURN $x AS x", x=42) == [{"x": 42}]


def test_read_refuses_writes(driver):
    with pytest.raises(ClientError):
        read(driver, "CREATE (:Film {slug: 'zz-test-read-only'})")
    assert read(driver, "MATCH (f:Film {slug: 'zz-test-read-only'}) RETURN f") == []


# --- search -------------------------------------------------------------------

@pytest.mark.parametrize("text, expected", [
    ("stalk", "+(stalk stalk*)"),
    ("Three Colors: Re", "+three +colors +(re re*)"),
    ("in the mood", "+(mood mood*)"),          # stopwords dropped
    ("the", "+(the the*)"),                    # ...unless nothing else is left
    ("Amélie", "+(amelie amelie*)"),
    ('title:x OR "y" AND -z~ \\', "+title +x +y +(z z*)"),  # Lucene syntax and operators stripped
    ("?!* ", None),
])
def test_lucene_query(text, expected):
    assert lucene_query(text) == expected


def test_search_requires_every_word(graph):
    found = [f["slug"] for f in search_films(graph, "zzqtest paddi")]
    assert found == [P + "paddington-2"]


def test_search_ignores_accents_and_empty_input(graph):
    assert [f["slug"] for f in search_films(graph, "zzqtést stálker")] == [P + "stalker"]
    assert search_films(graph, "   ") == []


# --- recommend ------------------------------------------------------------------

def test_v1_single_seed(graph):
    result = recommend(graph, [P + "stalker"], alpha=0)
    # user_a and user_b both favorite Stalker; both also favorite Paddington 2.
    assert titles(result)[0] == "paddington-2"
    top = result["results"][0]
    assert (top["score"], top["shared_fans"]) == (2, 2)
    assert top["via"] == [{"slug": P + "stalker", "title": "Zzqtest Stalker", "people": 2}]
    assert P + "stalker" not in [r["film"]["slug"] for r in result["results"]]  # seeds excluded


def test_overlap_squared_rewards_people_who_share_two_seeds(graph):
    # user_a shares both seeds (overlap 2 -> 4 points per film); b and c share one each.
    scores = {r["film"]["slug"][len(P):]: r["score"] for r in recommend(graph, [P + "stalker", P + "heat"], alpha=0)["results"]}
    assert scores == {"paddington-2": 6, "jeanne-dielman": 4, "ratatouille": 2, "mulholland-dr": 1, "alien": 1}


def test_alpha_reorders_toward_niche(graph):
    seeds = [P + "stalker", P + "heat"]
    assert titles(recommend(graph, seeds, alpha=0))[0] == "paddington-2"     # 6 points, 3 fans
    assert titles(recommend(graph, seeds, alpha=1))[0] == "jeanne-dielman"   # 4/1 beats 6/3


def test_via_counts_people_per_seed(graph):
    result = recommend(graph, [P + "stalker", P + "heat"], alpha=0)
    paddington = next(r for r in result["results"] if r["film"]["slug"] == P + "paddington-2")
    assert {v["title"]: v["people"] for v in paddington["via"]} == {"Zzqtest Stalker": 2, "Zzqtest Heat": 2}
    assert paddington["shared_fans"] == 3  # user_a counted once even though they share both


def test_shared_genres(graph):
    result = recommend(graph, [P + "heat"], alpha=0)
    by_slug = {r["film"]["slug"][len(P):]: r for r in result["results"]}
    assert by_slug["alien"]["shared_genres"] == []  # Horror/Sci-Fi vs Crime: a surprising pick


def test_min_shared_and_limit(graph):
    assert titles(recommend(graph, [P + "stalker", P + "heat"], alpha=0, min_shared=2)) == ["paddington-2", "ratatouille"]
    assert len(recommend(graph, [P + "stalker"], alpha=0, limit=1)["results"]) == 1


@pytest.mark.parametrize("kwargs, message", [
    ({"seeds": []}, "pick 1 to 4"),
    ({"seeds": ["a", "b", "c", "d", "e"]}, "pick 1 to 4"),
    ({"seeds": "stalker"}, "list of film slugs"),
    ({"seeds": [P + "does-not-exist"]}, "not in the graph"),
    ({"seeds": [P + "stalker"], "alpha": 1.5}, "alpha"),
    ({"seeds": [P + "stalker"], "limit": 0}, "limit"),
    ({"seeds": [P + "stalker"], "min_shared": 0}, "min_shared"),
])
def test_invalid_requests(graph, kwargs, message):
    with pytest.raises(InvalidRequest, match=message):
        recommend(graph, **kwargs)


def test_duplicate_seeds_are_merged(graph):
    result = recommend(graph, [P + "stalker", P + "stalker"], alpha=0)
    assert [s["slug"] for s in result["seeds"]] == [P + "stalker"]
