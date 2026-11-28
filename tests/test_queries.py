"""backend.queries tests against the real local Neo4j. Skipped if Neo4j isn't running."""

import pytest
from neo4j.exceptions import ClientError

from backend.queries import read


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


def test_read_returns_dicts(driver):
    assert read(driver, "RETURN $x AS x", x=42) == [{"x": 42}]


def test_read_refuses_writes(driver):
    with pytest.raises(ClientError):
        read(driver, "CREATE (:Film {slug: 'zz-test-read-only'})")
    assert read(driver, "MATCH (f:Film {slug: 'zz-test-read-only'}) RETURN f") == []
