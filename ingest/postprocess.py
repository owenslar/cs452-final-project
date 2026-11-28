"""Post-processor: derived data the recommendation queries need.

Usage:
  uv run python -m ingest.postprocess

Rerun after any crawl or enrich; every step rebuilds from FAVORITED, so it's
idempotent. Steps:
  1. schema        apply ingest/schema.cypher (incl. the film_titles full-text index)
  2. fan_count     Film.fan_count = number of users who favorited it
  3. co_favorited  (:Film)-[:CO_FAVORITED {weight}]->(:Film), one edge per pair of
                   films that share a fan, stored with a.slug < b.slug and queried
                   undirected. weight = number of users who favorited both.
  4. components    Film.component / Film.component_size via GDS WCC over
                   CO_FAVORITED, so the UI can tell when a film is cut off from the
                   main graph ("only connected to 3 other films").

`prefix` (tests only) limits steps 2-4 to films whose slug starts with it, so
tests never rebuild the real data.
"""

import time

from neo4j import Driver

from ingest.db import get_driver
from ingest.schema import SCHEMA_FILE, statements

_IN_SCOPE = "($prefix IS NULL OR f.slug STARTS WITH $prefix)"

_FAN_COUNT = f"""
MATCH (f:Film) WHERE {_IN_SCOPE}
SET f.fan_count = COUNT {{ (f)<-[:FAVORITED]-(:User) }}
RETURN count(f) AS films, sum(f.fan_count) AS favorites
"""

_DELETE_CO = f"""
MATCH (f:Film)-[c:CO_FAVORITED]->(:Film) WHERE {_IN_SCOPE}
DELETE c
"""

_BUILD_CO = f"""
MATCH (f:Film)<-[:FAVORITED]-(u:User)-[:FAVORITED]->(b:Film)
WHERE {_IN_SCOPE} AND f.slug < b.slug
WITH f, b, count(u) AS weight
CREATE (f)-[:CO_FAVORITED {{weight: weight}}]->(b)
RETURN count(*) AS edges, max(weight) AS max_weight,
       sum(CASE WHEN weight >= 2 THEN 1 ELSE 0 END) AS edges_2plus
"""

_PROJECT = f"""
MATCH (f:Film) WHERE {_IN_SCOPE}
OPTIONAL MATCH (f)-[:CO_FAVORITED]->(b:Film)
RETURN gds.graph.project($graph, f, b, {{}}, {{undirectedRelationshipTypes: ['*']}}) AS g
"""

_WCC = """
CALL gds.wcc.stream($graph) YIELD nodeId, componentId
WITH gds.util.asNode(nodeId) AS f, componentId
WITH componentId, collect(f) AS films
UNWIND films AS f
SET f.component = componentId, f.component_size = size(films)
RETURN count(DISTINCT componentId) AS components, max(size(films)) AS largest,
       sum(CASE WHEN size(films) = 1 THEN 1 ELSE 0 END) AS isolated
"""

GRAPH_NAME = "postprocess-wcc"


def apply_schema(driver: Driver) -> None:
    for stmt in statements(SCHEMA_FILE.read_text()):
        driver.execute_query(stmt)
    # A new full-text index builds in the background; wait so search works right away.
    driver.execute_query("CALL db.awaitIndexes(300)")


def fan_count(driver: Driver, prefix: str | None = None) -> dict:
    return driver.execute_query(_FAN_COUNT, prefix=prefix)[0][0].data()


def co_favorited(driver: Driver, prefix: str | None = None) -> dict:
    driver.execute_query(_DELETE_CO, prefix=prefix)
    return driver.execute_query(_BUILD_CO, prefix=prefix)[0][0].data()


def components(driver: Driver, prefix: str | None = None) -> dict:
    name = f"{GRAPH_NAME}-{prefix}" if prefix else GRAPH_NAME
    driver.execute_query("CALL gds.graph.drop($graph, false) YIELD graphName RETURN graphName", graph=name)
    try:
        driver.execute_query(_PROJECT, graph=name, prefix=prefix)
        return driver.execute_query(_WCC, graph=name)[0][0].data()
    finally:
        driver.execute_query("CALL gds.graph.drop($graph, false) YIELD graphName RETURN graphName", graph=name)


def main() -> None:
    started = time.monotonic()
    with get_driver() as driver:
        apply_schema(driver)
        print("schema:       applied (film_titles full-text index ready)")
        r = fan_count(driver)
        print(f"fan_count:    {r['films']} films, {r['favorites']} favorites counted")
        r = co_favorited(driver)
        print(f"co_favorited: {r['edges']} edges ({r['edges_2plus']} with weight >= 2), max weight {r['max_weight']}")
        r = components(driver)
        print(f"components:   {r['components']} groups, largest {r['largest']} films, "
              f"{r['isolated']} films with no CO_FAVORITED edges")
    print(f"done in {time.monotonic() - started:.1f}s")


if __name__ == "__main__":
    main()
