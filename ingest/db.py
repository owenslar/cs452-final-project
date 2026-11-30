"""Neo4j driver helper. Use `with get_driver() as driver:` in scripts."""

from neo4j import Driver, GraphDatabase
from neo4j.exceptions import ServiceUnavailable

from ingest import config


class Neo4jNotRunning(SystemExit):
    """Raised (as a clean exit, no traceback) when Neo4j can't be reached."""


def get_driver() -> Driver:
    driver = GraphDatabase.driver(
        config.NEO4J_URI,
        auth=(config.NEO4J_USER, config.NEO4J_PASSWORD),
        # Hide "property key does not exist" warnings, expected before a property is first written.
        notifications_disabled_classifications=["UNRECOGNIZED"],
    )
    try:
        driver.verify_connectivity()
    except ServiceUnavailable:
        driver.close()
        raise Neo4jNotRunning(
            f"Can't reach Neo4j at {config.NEO4J_URI}. Is Docker Desktop open? Then run: docker compose start "
            "(it takes ~20 s to become healthy; check with: docker compose ps)"
        ) from None
    return driver
