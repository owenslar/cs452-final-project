"""Phase 1 spike: politely fetch a few Letterboxd pages and save them as test fixtures.

Usage: uv run python scripts/spike_fetch.py <name>=<url> [<name>=<url> ...]
Saves each page to tests/fixtures/<name>.html and prints a short report.
"""

import sys
import time
from pathlib import Path

import httpx

FIXTURES = Path(__file__).resolve().parent.parent / "tests" / "fixtures"
USER_AGENT = "FourDegrees/0.1 (academic class project; low-rate, non-commercial)"
DELAY_SECONDS = 3.0


def main() -> None:
    FIXTURES.mkdir(parents=True, exist_ok=True)
    with httpx.Client(headers={"User-Agent": USER_AGENT}, follow_redirects=True, timeout=30) as client:
        for i, arg in enumerate(sys.argv[1:]):
            name, url = arg.split("=", 1)
            if i:
                time.sleep(DELAY_SECONDS)
            r = client.get(url)
            text = r.text
            challenge = "cf-chl" in text or "Just a moment" in text[:2000]
            (FIXTURES / f"{name}.html").write_text(text)
            print(f"{name}: {r.status_code} {len(text):>7} bytes final={r.url} challenge={challenge}")


if __name__ == "__main__":
    main()
