"""Try search and recommendations from the terminal (no API or UI needed).

Usage:
  uv run python -m backend.recommend_cli stalker "paddington 2"        # 1-4 seeds
  uv run python -m backend.recommend_cli stalker --alpha 0 --limit 30
  uv run python -m backend.recommend_cli --search "three colors"
  uv run python -m backend.recommend_cli stalker --limit 5 --graph    # + graph-view data summary

Each seed can be a film slug or search text; the CLI uses the top search hit
and prints which film it picked. --alpha is the niche dial: 0 = raw taste
overlap (popular films win), 1 = fully niche.
"""

import argparse
import sys

from backend.queries import DEFAULT_ALPHA, InvalidRequest, get_seeds, neighborhood, recommend, search_films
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
    parser.add_argument("--alpha", type=float, default=DEFAULT_ALPHA, help=f"niche dial, 0-1 (default {DEFAULT_ALPHA})")
    parser.add_argument("--min-shared", type=int, default=1, help="minimum people linking a result to your seeds")
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--graph", action="store_true", help="also summarize the graph-view data (neighborhood)")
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
            graph = neighborhood(driver, seeds, [r["film"]["slug"] for r in result["results"]]) if args.graph else None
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
    if graph:
        print_graph(graph)


def print_graph(graph: dict) -> None:
    titles = {n["slug"]: n["title"] for n in graph["nodes"] if n["kind"] == "film"}
    roles = [n.get("role") for n in graph["nodes"]]
    print(f"\ngraph view: {roles.count('seed')} seeds, {roles.count('rec')} recs, "
          f"{roles.count('via')} in-between films, {sum(n['kind'] == 'fan' for n in graph['nodes'])} fans, "
          f"{len(graph['edges'])} edges")
    for seed, hidden in graph["fans_hidden"].items():
        if hidden:
            print(f"  {titles[seed]}: {hidden} more fans not drawn")
    for rec, paths in graph["paths"].items():
        for p in paths:
            route = f"{titles[p['seed']]} -> {titles[p['through']]} -> " if p["through"] else f"{titles[p['seed']]} -> "
            print(f"  highlight {route}{titles[rec]}: {', '.join(p['fans'])}")


if __name__ == "__main__":
    main()
