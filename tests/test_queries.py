"""backend.queries tests against the real local Neo4j. Skipped if Neo4j isn't running.

Recommendation tests use the design doc's example (user_a/b/c), loaded as
"zz-test-q-" films and users and removed afterwards. Real data is never touched.
"""

import pytest
from neo4j.exceptions import ClientError

from backend.queries import InvalidRequest, lucene_query, neighborhood, read, recommend, search_films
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


def test_niche_score_formula(graph):
    # niche_score = score / (fan_count + 5)^alpha
    by_slug = lambda a: {r["film"]["slug"][len(P):]: r["niche_score"]
                         for r in recommend(graph, [P + "stalker", P + "heat"], alpha=a)["results"]}
    assert by_slug(0)["paddington-2"] == 6                        # alpha 0 = raw v1 score
    assert by_slug(1)["paddington-2"] == round(6 / (3 + 5), 4)    # 6 points, 3 fans
    assert by_slug(1)["jeanne-dielman"] == round(4 / (1 + 5), 4)  # 4 points, 1 fan
    assert by_slug(0.5)["jeanne-dielman"] == round(4 / 6 ** 0.5, 4)


def test_alpha_pushes_popular_films_down(graph):
    # Paddington 2 (3 fans) vs Ratatouille (2 fans): the gap in niche_score shrinks as alpha rises.
    def ratio(a):
        s = {r["film"]["slug"][len(P):]: r["niche_score"] for r in recommend(graph, [P + "stalker", P + "heat"], alpha=a)["results"]}
        return s["paddington-2"] / s["ratatouille"]
    assert ratio(0) > ratio(0.5) > ratio(1)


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


# --- Phase 3: diagnostics, 2-hop fill, empty results ----------------------------

def test_seed_diagnostics(graph):
    seeds = {s["slug"][len(P):]: s for s in recommend(graph, [P + "stalker", P + "loner", P + "island-1"])["seeds"]}
    assert (seeds["stalker"]["neighbors"], seeds["stalker"]["component_size"]) == (5, 7)
    assert (seeds["loner"]["neighbors"], seeds["loner"]["component_size"]) == (0, 1)
    assert (seeds["island-1"]["neighbors"], seeds["island-1"]["component_size"]) == (1, 2)


def test_two_hop_fill_after_one_hop(graph):
    # Alien's only fan (user_c) also loves heat, ratatouille, paddington-2 (1 hop).
    # Stalker, Jeanne Dielman, Mulholland Dr. are one more step out (2 hops).
    result = recommend(graph, [P + "alien"], alpha=0, limit=10)
    hops = [(r["film"]["slug"][len(P):], r["hops"]) for r in result["results"]]
    assert [h for _, h in hops] == [1, 1, 1, 2, 2, 2]
    assert {s for s, h in hops if h == 2} == {"stalker", "jeanne-dielman", "mulholland-dr"}
    stalker = result["results"][3]
    # Paths alien-heat-stalker (1x1), alien-paddington-stalker (1x2), alien-ratatouille-stalker (1x1).
    assert (stalker["film"]["slug"], stalker["score"]) == (P + "stalker", 4)
    assert stalker["through"][0]["slug"] == P + "paddington-2"  # strongest path first
    assert stalker["through"][0]["seed_title"] == "Zzqtest Alien"
    assert (stalker["shared_fans"], stalker["via"]) == (0, [])
    assert [r["rank"] for r in result["results"]] == [1, 2, 3, 4, 5, 6]


def test_no_two_hop_when_one_hop_fills_limit(graph):
    result = recommend(graph, [P + "alien"], alpha=0, limit=3)
    assert [r["hops"] for r in result["results"]] == [1, 1, 1]


def test_isolated_seed_gives_reason_not_error(graph):
    result = recommend(graph, [P + "loner"])
    assert result["results"] == []
    assert "nothing to recommend" in result["reason"]
    assert "can't lead to other films" in result["warnings"][0]


def test_small_group_warning(graph):
    result = recommend(graph, [P + "island-1"])
    assert [r["film"]["slug"] for r in result["results"]] == [P + "island-2"]
    assert result["reason"] is None
    assert "small group of 2 films" in result["warnings"][0]


def test_one_fan_seed_warning(graph):
    # Every test film is in a small group, so check the one-fan wording directly.
    from backend.queries import seed_warnings
    seed = {"title": "X", "fan_count": 1, "neighbors": 3, "component_size": 3919}
    assert "one person's taste" in seed_warnings([seed])[0]
    assert seed_warnings([{**seed, "fan_count": 20}]) == []


# --- Phase 4: graph view data -------------------------------------------------

def node(graph_data, slug):
    return next(n for n in graph_data["nodes"] if n["id"] == f"film:{P}{slug}")


def fan_links(graph_data):
    """{fan id: set of film slugs (without prefix)}"""
    links = {}
    for e in graph_data["edges"]:
        links.setdefault(e["source"], set()).add(e["target"][len("film:") + len(P):])
    return links


def test_neighborhood_one_hop(graph):
    result = recommend(graph, [P + "stalker"], alpha=0)
    recs = [r["film"]["slug"] for r in result["results"] if r["hops"] == 1]  # Alien (2-hop) tested below
    g = neighborhood(graph, [P + "stalker"], recs)
    assert node(g, "stalker")["role"] == "seed"
    assert {n["role"] for n in g["nodes"] if n["kind"] == "film"} == {"seed", "rec"}
    # Stalker's fans are user_a and user_b; their favorites among shown films:
    assert sorted(map(sorted, fan_links(g).values())) == [
        ["heat", "jeanne-dielman", "paddington-2", "stalker"],
        ["mulholland-dr", "paddington-2", "ratatouille", "stalker"],
    ]
    paddington = g["paths"][P + "paddington-2"]
    assert len(paddington) == 1 and paddington[0]["through"] is None and len(paddington[0]["fans"]) == 2
    assert g["fans_hidden"] == {P + "stalker": 0}


def test_neighborhood_never_exposes_user_ids(graph):
    import json
    recs = [r["film"]["slug"] for r in recommend(graph, [P + "paddington-2"], alpha=0)["results"]]
    text = json.dumps(neighborhood(graph, [P + "paddington-2"], recs))
    for user in USERS:
        assert hash_username(user) not in text and user not in text
    assert "user_id" not in text


def test_neighborhood_prefers_fans_linked_to_recs_and_reports_hidden(graph):
    # Paddington 2 has 3 fans; only user_c also loves Alien.
    g = neighborhood(graph, [P + "paddington-2"], [P + "alien"], max_fans_per_seed=1)
    assert [sorted(v) for v in fan_links(g).values()] == [["alien", "paddington-2"]]
    assert g["fans_hidden"] == {P + "paddington-2": 2}


def test_neighborhood_bridges_two_hop_recs(graph):
    # Alien -> Stalker is 2 hops; strongest in-between is Paddington 2 (1 x 2).
    g = neighborhood(graph, [P + "alien"], [P + "stalker"])
    assert node(g, "paddington-2")["role"] == "via"
    (path,) = g["paths"][P + "stalker"]
    assert path["through"] == P + "paddington-2"
    links = fan_links(g)
    assert any({"alien", "paddington-2"} <= links[f] for f in path["fans"])
    assert any({"paddington-2", "stalker"} <= links[f] for f in path["fans"])


def test_neighborhood_validation(graph):
    with pytest.raises(InvalidRequest, match="not in the graph"):
        neighborhood(graph, [P + "stalker"], [P + "nope"])
    with pytest.raises(InvalidRequest, match="max_fans_per_seed"):
        neighborhood(graph, [P + "stalker"], [], max_fans_per_seed=0)
    g = neighborhood(graph, [P + "stalker"], [P + "stalker"])  # a seed passed as a rec is ignored
    assert [n["role"] for n in g["nodes"] if n["kind"] == "film"] == ["seed"]
