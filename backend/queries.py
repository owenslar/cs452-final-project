"""Read-only Cypher queries, returning plain dicts/lists (JSON-ready for the API).

Rules for everything in this module:
  - Runs through read(), which uses a READ-mode transaction, so Neo4j itself
    rejects any accidental write.
  - User input is only ever passed as query parameters, never formatted into
    Cypher strings (no Cypher injection).
  - Hashed user_ids never leave this module. Fans are anonymous in results.
"""

from typing import Any, LiteralString

from neo4j import Driver, RoutingControl


def read(driver: Driver, cypher: LiteralString, **params: Any) -> list[dict]:
    """Run a parameterized query in a READ transaction and return rows as dicts."""
    records, _, _ = driver.execute_query(cypher, parameters_=params, routing_=RoutingControl.READ)
    return [record.data() for record in records]


# Phase 2: search_films, recommend
# Phase 3: seed diagnostics, 2-hop fill
# Phase 4: neighborhood, paths
