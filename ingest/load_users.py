"""Hand-load specific Letterboxd users into Neo4j (Phase 3 testing tool).

Usage:
  uv run python -m ingest.load_users <username> [<username> ...]
  uv run python -m ingest.load_users --from-popular 10

Prints film titles but never usernames, so output is safe to paste/share.
"""

import argparse

from ingest.db import get_driver
from ingest.http import PoliteClient
from ingest.loader import load_user
from ingest.parse import parse_favorites, parse_usernames

BASE = "https://letterboxd.com"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("usernames", nargs="*")
    parser.add_argument("--from-popular", type=int, default=0, metavar="N", help="load the first N popular members")
    args = parser.parse_args()

    with PoliteClient() as client, get_driver() as driver:
        usernames = [u.lower() for u in args.usernames]
        if args.from_popular:
            page = client.get(f"{BASE}/members/popular/")
            usernames += parse_usernames(page.text)[: args.from_popular]

        for n, username in enumerate(usernames, start=1):
            page = client.get(f"{BASE}/{username}/")
            if page.status == 404:
                print(f"{n:>3}. (not found, skipped)")
                continue
            favorites = parse_favorites(page.text)
            user_id = load_user(driver, username, favorites)
            titles = ", ".join(f.title for f in favorites) or "(no favorites, not stored)"
            source = "cache" if page.from_cache else "web"
            print(f"{n:>3}. user {user_id[:10]}… [{source}] {titles}")

        print(f"\nnetwork requests this run: {client.network_requests}")


if __name__ == "__main__":
    main()
