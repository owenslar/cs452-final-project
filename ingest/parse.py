"""Pure HTML -> data functions for Letterboxd pages. No network access here.

Selectors were found by inspecting saved pages in tests/fixtures/ (Phase 1 spike, Nov 23 2026).
If Letterboxd changes its markup, re-save fixtures and update the selectors here.
"""

import re
from dataclasses import dataclass

from selectolax.lexbor import LexborHTMLParser as HTMLParser

# "Cure (1997)" -> ("Cure", 1997). Titles may themselves contain parentheses.
_NAME_YEAR = re.compile(r"^(?P<title>.*?)\s*\((?P<year>\d{4})\)$")
_USERNAME_HREF = re.compile(r"^/([A-Za-z0-9_]+)/$")


@dataclass(frozen=True)
class FavoriteFilm:
    slug: str
    title: str
    year: int | None


@dataclass(frozen=True)
class FilmPage:
    title: str
    year: int | None
    tmdb_id: int | None


def _split_name(name: str) -> tuple[str, int | None]:
    m = _NAME_YEAR.match(name.strip())
    if m:
        return m["title"], int(m["year"])
    return name.strip(), None


def parse_favorites(html: str) -> list[FavoriteFilm]:
    """A profile page's top-4 favorites, in display order (0-4 films)."""
    tree = HTMLParser(html)
    section = tree.css_first("section#favourites")
    if section is None:
        return []
    films: list[FavoriteFilm] = []
    for node in section.css("[data-item-slug]"):
        slug = node.attributes.get("data-item-slug")
        if not slug or any(f.slug == slug for f in films):
            continue
        title, year = _split_name(node.attributes.get("data-item-name") or slug)
        films.append(FavoriteFilm(slug=slug, title=title, year=year))
    return films[:4]


def parse_usernames(html: str) -> list[str]:
    """Usernames listed on /members/popular/, /<user>/following/, or /<user>/followers/."""
    tree = HTMLParser(html)
    seen: dict[str, None] = {}
    for a in tree.css("a.name"):
        m = _USERNAME_HREF.match(a.attributes.get("href") or "")
        if m:
            seen.setdefault(m.group(1).lower(), None)
    return list(seen)


def has_next_page(html: str) -> bool:
    """True if a list page links to a further page."""
    return HTMLParser(html).css_first("a.next") is not None


def parse_film(html: str) -> FilmPage:
    """Title, year, and TMDB id from a /film/<slug>/ page."""
    tree = HTMLParser(html)
    og = tree.css_first('meta[property="og:title"]')
    title, year = _split_name(og.attributes.get("content", "") if og else "")
    tmdb_node = tree.css_first('[data-tmdb-id][data-tmdb-type="movie"]')
    tmdb_raw = tmdb_node.attributes.get("data-tmdb-id") if tmdb_node else None
    tmdb_id = int(tmdb_raw) if tmdb_raw and tmdb_raw.isdigit() else None
    return FilmPage(title=title, year=year, tmdb_id=tmdb_id)
