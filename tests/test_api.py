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
