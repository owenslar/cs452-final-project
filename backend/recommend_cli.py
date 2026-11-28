"""Try recommendations from the terminal before any API or UI exists.

Usage (filled in during Phase 5 of plans/02-recommendations.md):
  uv run python -m backend.recommend_cli "stalker" "paddington 2" --alpha 0.5
  uv run python -m backend.recommend_cli --search "three colors"
"""

import argparse

from backend.queries import read
from ingest.db import get_driver


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.parse_args()
    with get_driver() as driver:
        row = read(driver, "MATCH (f:Film) RETURN count(f) AS films, count(f.fan_count) AS with_fan_count")[0]
    print(f"Connected (read-only). {row['films']} films, {row['with_fan_count']} with fan_count "
          "(0 until the post-processor runs). Recommendations come in Phase 2.")


if __name__ == "__main__":
    main()
