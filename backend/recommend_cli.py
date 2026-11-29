"""Try search and recommendations from the terminal (no API or UI needed).

Usage:
  uv run python -m backend.recommend_cli stalker "paddington 2"        # 1-4 seeds
  uv run python -m backend.recommend_cli stalker --alpha 0 --limit 30
  uv run python -m backend.recommend_cli --search "three colors"

Each seed can be a film slug or search text; the CLI uses the top search hit
and prints which film it picked. --alpha is the niche dial: 0 = raw taste
overlap (popular films win), 1 = fully niche.
"""

import argparse
import sys

from backend.queries import InvalidRequest, get_seeds, recommend, search_films
from ingest.db import get_driver


def resolve(driver, text: str) -> dict | None:
    try:
        return get_seeds(driver, [text])[0]  # exact slug
    except InvalidRequest:
        hits = search_films(driver, text, limit=1)
        return hits[0] if hits else None


def label(film: dict) -> str:
    return f"{film['title']} ({film['year']})"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("seeds", nargs="*", help="1-4 film slugs or titles")
    parser.add_argument("--search", help="just search film titles")
    parser.add_argument("--alpha", type=float, default=0.5, help="niche dial, 0-1 (default 0.5)")
    parser.add_argument("--min-shared", type=int, default=1, help="minimum people linking a result to your seeds")
    parser.add_argument("--limit", type=int, default=20)
    args = parser.parse_args()

    with get_driver() as driver:
        if args.search:
            for f in search_films(driver, args.search, args.limit):
                print(f"  {label(f):55} {f['fan_count']:>4} fans   {f['slug']}")
            return
        if not args.seeds:
            parser.error("give 1-4 seed films, or --search")
        seeds = []
        for text in args.seeds:
            film = resolve(driver, text)
            if film is None:
                sys.exit(f"no film in the graph matches {text!r}")
            print(f"seed: {text!r} -> {label(film)}, {film['fan_count']} fans")
            seeds.append(film["slug"])
        try:
            result = recommend(driver, seeds, alpha=args.alpha, min_shared=args.min_shared, limit=args.limit)
        except InvalidRequest as e:
            sys.exit(str(e))

    for warning in result["warnings"]:
        print(f"note: {warning}")
    if result["reason"]:
        print(f"\n{result['reason']}")
        return
    one_hop = sum(r["hops"] == 1 for r in result["results"])
    print(f"\nalpha {args.alpha}: {len(result['results'])} recommendations "
          f"({one_hop} share a fan with your seeds, {len(result['results']) - one_hop} are one step further)\n")
    for r in result["results"]:
        film = r["film"]
        print(f"{r['rank']:>3}. {label(film)}  [{film['fan_count']} fans, score {r['score']}]")
        if r["hops"] == 1:
            via = ", ".join(f"{v['people']} who love{'s' if v['people'] == 1 else ''} {v['title']}" for v in r["via"])
            total = f" ({r['shared_fans']} people in all)" if len(r["via"]) > 1 else ""
            print(f"     {via}{total}")
        else:
            paths = "; ".join(f"{t['seed_title']} -> {t['title']} -> this" for t in r["through"])
            print(f"     2 steps: {paths}")
        print(f"     shared genres: {', '.join(r['shared_genres']) or 'none (surprise!)'}")

if __name__ == "__main__":
    main()
