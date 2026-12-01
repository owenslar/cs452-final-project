"""API tests with FastAPI's TestClient (no server process needed).

Error-path tests use fake drivers, so they run even without Neo4j. Tests that
need real data use the shared `graph` fixture from conftest.py (skipped if
Neo4j isn't running).
"""

import pytest
from fastapi.testclient import TestClient
from neo4j.exceptions import ServiceUnavailable

from backend import queries
from backend.app import TMDB_ATTRIBUTION, create_app


class FakeDriver:
    """Stands in for neo4j.Driver: every query raises `error`."""

    def __init__(self, error: Exception):
        self.error = error
        self.closed = False

    def execute_query(self, *args, **kwargs):
        raise self.error

    def close(self):
        self.closed = True


def client_with(driver, **kwargs) -> TestClient:
    return TestClient(create_app(driver_factory=lambda: driver, warm=False), **kwargs)


# --- no database needed -----------------------------------------------------------

def test_meta_has_ui_settings_and_no_secrets():
    with client_with(FakeDriver(RuntimeError("unused"))) as client:
        body = client.get("/meta").json()
    assert body["default_alpha"] == queries.DEFAULT_ALPHA == 0.75
    assert (body["max_seeds"], body["max_limit"]) == (4, 50)
    assert body["poster_base_url"].startswith("https://image.tmdb.org/")
    assert body["attribution"] == TMDB_ATTRIBUTION
    from ingest import config
    text = str(body)
    for secret in (config.TMDB_API_KEY, config.TMDB_READ_TOKEN, config.NEO4J_PASSWORD, config.USER_HASH_SALT):
        assert not secret or secret not in text


def test_database_down_is_503_with_a_hint():
    with client_with(FakeDriver(ServiceUnavailable("connection refused"))) as client:
        response = client.get("/health")
    assert response.status_code == 503
    assert "docker compose start" in response.json()["detail"]


def test_unexpected_error_is_generic_500():
    with client_with(FakeDriver(RuntimeError("secret internals: bolt://...")), raise_server_exceptions=False) as client:
        response = client.get("/health")
    assert response.status_code == 500
    assert response.json() == {"detail": "Internal server error"}  # no stack trace or message leaked


def test_starts_without_database_and_reports_503(monkeypatch):
    # Neo4j unreachable at startup: the app still starts and /health explains.
    from ingest import config
    from ingest.db import Neo4jNotRunning

    def down():
        raise Neo4jNotRunning("Can't reach Neo4j")

    monkeypatch.setattr(config, "NEO4J_URI", "bolt://localhost:7699")  # nothing listens here
    with TestClient(create_app(driver_factory=down)) as client:
        response = client.get("/health")
        assert response.status_code == 503
        assert client.get("/meta").status_code == 200  # non-database routes still work


def test_driver_closed_on_shutdown():
    driver = FakeDriver(RuntimeError("unused"))
    with client_with(driver):
        assert not driver.closed
    assert driver.closed


def test_docs_available():
    with client_with(FakeDriver(RuntimeError("unused"))) as client:
        assert client.get("/docs").status_code == 200
        assert client.get("/openapi.json").json()["info"]["title"] == "Four Degrees"


# --- real Neo4j -------------------------------------------------------------------------

def test_health_with_real_database(graph):
    with TestClient(create_app(warm=False)) as client:
        response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok" and response.json()["films"] > 0


def test_warm_up_runs_against_real_data(graph):
    from backend.app import warm_up
    assert warm_up(graph) > 0


# --- Phase 2 routes, against the shared test graph -------------------------------------

from tests.conftest import P  # noqa: E402


@pytest.fixture
def api(graph):
    with TestClient(create_app(warm=False)) as client:
        yield client


def test_search_route(api):
    films = api.get("/films/search", params={"q": "zzqtest paddi"}).json()
    assert [f["slug"] for f in films] == [P + "paddington-2"]
    assert set(films[0]) == {"slug", "title", "year", "poster_path", "genres", "fan_count"}
    assert api.get("/films/search", params={"q": ""}).status_code == 422
    assert api.get("/films/search", params={"q": "x" * 101}).status_code == 422
    assert api.get("/films/search", params={"q": "?!*"}).json() == []


def test_film_route(api):
    body = api.get(f"/films/{P}stalker").json()
    assert (body["fan_count"], body["neighbors"], body["component_size"]) == (2, 5, 7)
    missing = api.get(f"/films/{P}nope")
    assert missing.status_code == 404 and "not in the graph" in missing.json()["detail"]


def test_recommend_route_matches_queries(api):
    response = api.post("/recommend", json={"seeds": [P + "stalker", P + "heat"], "alpha": 0})
    assert response.status_code == 200
    scores = {r["film"]["slug"][len(P):]: r["score"] for r in response.json()["results"]}
    assert scores == {"paddington-2": 6, "jeanne-dielman": 4, "ratatouille": 2, "mulholland-dr": 1, "alien": 1}


def test_recommend_route_two_hop_and_empty_reason(api):
    results = api.post("/recommend", json={"seeds": [P + "alien"], "alpha": 0}).json()["results"]
    assert [r["hops"] for r in results] == [1, 1, 1, 2, 2, 2]
    assert results[3]["through"][0]["slug"] == P + "paddington-2"
    lonely = api.post("/recommend", json={"seeds": [P + "loner"]}).json()
    assert lonely["results"] == [] and "nothing to recommend" in lonely["reason"]


@pytest.mark.parametrize("body, status", [
    ({"seeds": []}, 422),
    ({"seeds": ["a", "b", "c", "d", "e"]}, 422),
    ({"seeds": [P + "stalker"], "alpha": 1.5}, 422),
    ({"seeds": [P + "stalker"], "limit": 51}, 422),
    ({"seeds": [P + "stalker"], "unexpected": True}, 422),
    ({"seeds": "not a list"}, 422),
    ({"seeds": ["x" * 201]}, 422),
    ({"seeds": [P + "does-not-exist"]}, 400),
])
def test_recommend_validation(api, body, status):
    response = api.post("/recommend", json=body)
    assert response.status_code == status
    assert "Traceback" not in response.text


def test_neighborhood_route(api):
    recs = [r["film"]["slug"] for r in api.post("/recommend", json={"seeds": [P + "alien"], "alpha": 0}).json()["results"]]
    response = api.post("/graph/neighborhood", json={"seeds": [P + "alien"], "recs": recs})
    assert response.status_code == 200
    g = response.json()
    kinds = {n["kind"] for n in g["nodes"]}
    assert kinds == {"film", "fan"}
    assert all(paths for paths in g["paths"].values())  # every recommendation has a path to highlight
    fan = next(n for n in g["nodes"] if n["kind"] == "fan")
    assert set(fan) == {"id", "kind", "films"}  # nothing else about a fan leaves the server
    assert api.post("/graph/neighborhood", json={"seeds": [P + "alien"], "recs": ["r"] * 51}).status_code == 422
    assert api.post("/graph/neighborhood", json={"seeds": [P + "alien"], "max_fans_per_seed": 0}).status_code == 422


# --- Phase 3: hardening -----------------------------------------------------------------

def test_cors_allows_only_the_vite_dev_server():
    with client_with(FakeDriver(RuntimeError("unused"))) as client:
        for origin in ("http://localhost:5173", "http://127.0.0.1:5173"):
            ok = client.get("/meta", headers={"Origin": origin})
            assert ok.headers["access-control-allow-origin"] == origin
        evil = client.get("/meta", headers={"Origin": "https://evil.example"})
        assert "access-control-allow-origin" not in evil.headers
        # Browser preflight for a JSON POST from the frontend
        preflight = client.options("/recommend", headers={
            "Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type"})
        assert preflight.status_code == 200
        assert "access-control-allow-credentials" not in preflight.headers
        blocked = client.options("/recommend", headers={
            "Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
        assert blocked.status_code == 400


def every_endpoint(api):
    """Call every endpoint once, the way the frontend would. Yields responses."""
    seeds = [P + "stalker", P + "alien"]
    yield api.get("/health")
    yield api.get("/meta")
    yield api.get("/films/search", params={"q": "zzqtest"})
    yield api.get(f"/films/{P}stalker")
    rec = api.post("/recommend", json={"seeds": seeds, "alpha": 0})
    yield rec
    yield api.post("/graph/neighborhood", json={"seeds": seeds, "recs": [r["film"]["slug"] for r in rec.json()["results"]]})


def counts(driver):
    q = "MATCH (n) WITH count(n) AS nodes MATCH ()-[r]->() RETURN nodes, count(r) AS rels"
    return driver.execute_query(q)[0][0].data()


def test_api_never_changes_the_database(graph, api):
    before = counts(graph)
    for response in every_endpoint(api):
        assert response.status_code == 200
    assert counts(graph) == before


def test_no_user_identity_in_any_response(graph, api):
    from ingest.loader import hash_username
    from tests.conftest import USERS
    for response in every_endpoint(api):
        text = response.text
        assert "user_id" not in text
        for user in USERS:
            assert user not in text and hash_username(user) not in text


# --- Phase 4: gaps found when checking the plan's test list ----------------------------

def test_session_expired_is_also_503():
    from neo4j.exceptions import SessionExpired
    with client_with(FakeDriver(SessionExpired("connection dropped"))) as client:
        assert client.get("/health").status_code == 503


def test_warm_up_skips_when_data_not_post_processed():
    from backend.app import warm_up

    class EmptyDriver(FakeDriver):
        def execute_query(self, *args, **kwargs):
            return [], None, None  # no films with fan_count yet

    assert warm_up(EmptyDriver(RuntimeError("unused"))) == 0.0


def test_neighborhood_unknown_rec_is_400(api):
    response = api.post("/graph/neighborhood", json={"seeds": [P + "stalker"], "recs": [P + "nope"]})
    assert response.status_code == 400 and "not in the graph" in response.json()["detail"]


def test_film_slug_too_long_is_422(api):
    assert api.get("/films/" + "x" * 201).status_code == 422


def test_missing_genres_come_back_as_empty_list(api):
    # Test films without GENRES in conftest have genres = null in Neo4j.
    film = api.get(f"/films/{P}paddington-2").json()
    assert film["genres"] == []
    results = api.post("/recommend", json={"seeds": [P + "stalker"], "alpha": 0}).json()["results"]
    assert all(isinstance(r["film"]["genres"], list) for r in results)


def test_duplicate_and_padded_seeds_are_cleaned(api):
    body = api.post("/recommend", json={"seeds": [P + "stalker", f"  {P}stalker "], "alpha": 0}).json()
    assert [s["slug"] for s in body["seeds"]] == [P + "stalker"]


def test_concurrent_requests_share_one_driver(api):
    from concurrent.futures import ThreadPoolExecutor
    seeds = [[P + "stalker"], [P + "alien"], [P + "heat"], [P + "island-1"]] * 3
    with ThreadPoolExecutor(max_workers=6) as pool:
        statuses = list(pool.map(lambda s: api.post("/recommend", json={"seeds": s}).status_code, seeds))
    assert statuses == [200] * len(seeds)
