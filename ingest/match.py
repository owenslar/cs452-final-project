"""Pick the TMDB search result that corresponds to a Letterboxd film. Pure functions, no network.

Letterboxd's film data comes from TMDB, so most films match exactly on title and
year. The rest are small differences: punctuation ("Mulholland Dr." vs
"Mulholland Drive"), accents, or a release year off by one.
"""

import re
import unicodedata
from difflib import SequenceMatcher

FUZZY_SIMILARITY = 0.8  # min title similarity (0-1) to accept a non-identical title


def normalize(title: str) -> str:
    """Lowercase, strip accents and punctuation, '&' -> 'and', collapse spaces."""
    text = unicodedata.normalize("NFKD", title or "")
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = text.casefold().replace("&", " and ")
    text = re.sub(r"[^\w\s]", " ", text)
    return " ".join(text.split())


def _year(result: dict) -> int | None:
    date = result.get("release_date") or ""
    return int(date[:4]) if date[:4].isdigit() else None


def _similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b).ratio()


def best_match(
    title: str,
    year: int | None,
    results: list[dict],
    year_filtered: bool = False,
    allow_sole: bool = False,
) -> tuple[dict | None, str]:
    """Return (result, quality) where quality is 'exact', 'fuzzy', or 'none'.

    year_filtered: results came from a TMDB search with year=<year>, so TMDB has
        already confirmed each result had *some* release that year, even if its
        release_date (often the US release) is later, e.g. The Evil Dead 1981 vs 1983.
    allow_sole: the search used the full title, so if it returned exactly one
        result in that year, accept it as fuzzy (e.g. Nausicaa, whose TMDB
        English title is "Warriors of the Wind").

    exact: same normalized title (English or original) and same year, or
           no year known, or year confirmed by a year-filtered search.
    fuzzy: same title with year off by one; a very similar title
           (>= FUZZY_SIMILARITY) within a year; or the sole year-filtered result.
    Among equally good candidates, TMDB's own ranking (result order) wins.
    """
    want = normalize(title)
    exact, fuzzy = [], []
    for rank, r in enumerate(results):
        names = {normalize(r.get("title", "")), normalize(r.get("original_title", ""))}
        ry = _year(r)
        year_diff = abs(ry - year) if (ry is not None and year is not None) else None
        same_title = want in names
        if same_title and (year_diff in (0, None) or year_filtered):
            exact.append(r)
        elif same_title and year_diff == 1:
            fuzzy.append((0, rank, r))
        elif year_diff is not None and year_diff <= 1:
            sim = max(_similarity(want, n) for n in names)
            if sim >= FUZZY_SIMILARITY:
                fuzzy.append((1 - sim, rank, r))
    if exact:
        return exact[0], "exact"
    if fuzzy:
        return min(fuzzy, key=lambda t: (t[0], t[1]))[2], "fuzzy"
    if year_filtered and allow_sole and len(results) == 1:
        return results[0], "fuzzy"
    return None, "none"


def query_variants(title: str) -> list[tuple[str, bool]]:
    """Search strings to try, each with whether the sole-result rule may apply.

    TMDB search can return nothing for punctuation-heavy titles
    ("Jeanne Dielman, 23, quai du Commerce, ..."), so also try the title without
    punctuation, then the part before the first ':' or ','. The shortened query
    must not use the sole-result rule ("Kill Bill" alone would find Vol. 2).
    """
    variants = [(title, True)]
    plain = normalize(title)
    if plain and plain != title.casefold():
        variants.append((plain, True))
    head = re.split(r"[:,]", title, maxsplit=1)[0].strip()
    if head != title and len(head) >= 4:
        variants.append((head, False))
    return variants
