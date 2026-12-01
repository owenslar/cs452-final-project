"""Start the API on localhost only:  uv run python -m backend [--port 8000] [--no-reload]

Binds to 127.0.0.1, like the Neo4j ports, so nothing else on the network can reach it.
"""

import argparse

import uvicorn


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--no-reload", action="store_true", help="don't restart on code changes")
    args = parser.parse_args()
    uvicorn.run("backend.app:app", host="127.0.0.1", port=args.port, reload=not args.no_reload)


if __name__ == "__main__":
    main()
