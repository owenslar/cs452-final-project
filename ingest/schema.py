"""Apply ingest/schema.cypher to Neo4j and report what's installed.

Usage: uv run python -m ingest.schema
"""

from pathlib import Path

from ingest.db import get_driver

SCHEMA_FILE = Path(__file__).with_name("schema.cypher")


def statements(text: str) -> list[str]:
    lines = [ln for ln in text.splitlines() if not ln.strip().startswith("//")]
    return [s.strip() for s in "\n".join(lines).split(";") if s.strip()]


def main() -> None:
    with get_driver() as driver:
        for stmt in statements(SCHEMA_FILE.read_text()):
            driver.execute_query(stmt)
        constraints, _, _ = driver.execute_query("SHOW CONSTRAINTS YIELD name RETURN name ORDER BY name")
        indexes, _, _ = driver.execute_query(
            "SHOW INDEXES YIELD name, type WHERE type <> 'LOOKUP' RETURN name ORDER BY name"
        )
        gds, _, _ = driver.execute_query("RETURN gds.version() AS v")
        print("constraints:", [r["name"] for r in constraints])
        print("indexes:    ", [r["name"] for r in indexes])
        print("GDS version:", gds[0]["v"])


if __name__ == "__main__":
    main()
