"""Neo4j driver helper. Use `with get_driver() as driver:` in scripts."""

from neo4j import Driver, GraphDatabase

from ingest import config


def get_driver() -> Driver:
    driver = GraphDatabase.driver(
        config.NEO4J_URI,
        auth=(config.NEO4J_USER, config.NEO4J_PASSWORD),
        # Hide "property key does not exist" warnings, expected before a property is first written.
        notifications_disabled_classifications=["UNRECOGNIZED"],
    )
    driver.verify_connectivity()
    return driver
