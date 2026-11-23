import re
from pathlib import Path

import pytest

from ingest.parse import (
    FavoriteFilm,
    FilmPage,
    _split_name,
    has_next_page,
    parse_favorites,
    parse_film,
    parse_usernames,
)

FIXTURES = Path(__file__).parent / "fixtures"


def load(name: str) -> str:
    # Fixtures are gitignored (real user data); see tests/fixtures/README.md.
    path = FIXTURES / f"{name}.html"
    if not path.exists():
        pytest.skip(f"fixture {path.name} not present locally")
    return path.read_text()


def test_favorites_in_order_with_title_and_year():
    assert parse_favorites(load("profile_with_favorites")) == [
        FavoriteFilm("lady-vengeance", "Lady Vengeance", 2005),
        FavoriteFilm("cure", "Cure", 1997),
        FavoriteFilm("eyes-wide-shut", "Eyes Wide Shut", 1999),
        FavoriteFilm("insiang", "Insiang", 1976),
    ]


def test_profile_without_favorites_returns_empty():
    # This page has other films (recent activity) but none in the favourites section.
    assert parse_favorites(load("profile_no_favorites")) == []


def test_404_page_returns_empty():
    assert parse_favorites(load("missing_user")) == []


@pytest.mark.parametrize(
    "fixture, count",
    [
        ("members_popular", 30),
        ("following", 25),
        ("followers_p2", 25),
    ],
)
def test_usernames_from_list_pages(fixture, count):
    # No real usernames in this file: it's committed, the fixtures aren't.
    names = parse_usernames(load(fixture))
    assert len(names) == count
    assert len(set(names)) == len(names)
    assert all(re.fullmatch(r"[a-z0-9_]+", n) for n in names)
    assert "pro" not in names  # nav links like /pro/ must not be picked up


def test_list_pages_have_next():
    assert has_next_page(load("following"))
    assert not has_next_page(load("profile_with_favorites"))


def test_film_page_has_tmdb_id():
    assert parse_film(load("film")) == FilmPage("Cure", 1997, 36095)


@pytest.mark.parametrize(
    "name, expected",
    [
        ("Cure (1997)", ("Cure", 1997)),
        ("Mad Max: Fury Road (2015)", ("Mad Max: Fury Road", 2015)),
        ("Fantasia (2000) (1999)", ("Fantasia (2000)", 1999)),
        ("Untitled Project", ("Untitled Project", None)),
    ],
)
def test_split_name(name, expected):
    assert _split_name(name) == expected
