"""lookup() tests with a fake TMDB client (no network)."""

from ingest.enrich import OVERRIDES_PATH, load_overrides, lookup, override_row


def r(title, date, id):
    return {"id": id, "title": title, "original_title": title, "release_date": date}


class FakeTMDB:
    def __init__(self, movie_with_year=None, movie=None, tv=None):
        self.data = {"movie_year": movie_with_year or {}, "movie": movie or {}, "tv": tv or {}}
        self.calls = []

    def search_movie(self, title, year=None):
        self.calls.append(("movie", title, year))
        return self.data["movie_year" if year else "movie"].get(title, [])

    def details(self, kind, tmdb_id):
        self.calls.append(("details", kind, tmdb_id))
        return {"id": tmdb_id, "title": "Twin Peaks (2017)", "original_title": "Twin Peaks (2017)",
                "release_date": "2017-05-21", "poster_path": None, "genre_ids": []}

    def search_tv(self, title, year=None):
        self.calls.append(("tv", title, year))
        return self.data["tv"].get(title, [])


def test_exact_movie_match_needs_one_request():
    tmdb = FakeTMDB(movie_with_year={"Cure": [r("Cure", "1997-12-27", 36095)]})
    result, quality, kind = lookup(tmdb, "Cure", 1997)
    assert (result["id"], quality, kind) == (36095, "exact", "movie")
    assert len(tmdb.calls) == 1


def test_exact_tv_show_beats_fuzzy_movie():
    tmdb = FakeTMDB(
        movie_with_year={"Normal People": [r("Older Normal People", "2020-05-01", 1)]},
        tv={"Normal People": [r("Normal People", "2020-04-26", 2)]},
    )
    result, quality, kind = lookup(tmdb, "Normal People", 2020)
    assert (result["id"], quality, kind) == (2, "exact", "tv")


def test_sole_result_used_only_as_last_resort():
    tmdb = FakeTMDB(movie_with_year={"Nausicaä of the Valley of the Wind": [r("Warriors of the Wind", "1984-03-11", 81)]})
    result, quality, kind = lookup(tmdb, "Nausicaä of the Valley of the Wind", 1984)
    assert (result["id"], quality, kind) == (81, "fuzzy", "movie")


def test_nothing_found():
    assert lookup(FakeTMDB(), "Paint Drying", 2016) == (None, "none", "")


def test_override_uses_given_id_and_fills_missing_fields():
    override = {"type": "tv", "id": 342451, "poster_path": "/p.jpg", "genres": ["Drama"]}
    row = override_row("twin-peaks-the-return", override, FakeTMDB(), {})
    assert (row["match"], row["tmdb_id"], row["tmdb_type"]) == ("manual", 342451, "tv")
    assert (row["poster_path"], row["genres"], row["override"]) == ("/p.jpg", ["Drama"], True)


def test_null_override_clears_match_without_api_calls():
    tmdb = FakeTMDB()
    row = override_row("absolutely", {"id": None}, tmdb, {})
    assert (row["match"], row["tmdb_id"], row["poster_path"], row["override"]) == ("none", None, None, True)
    assert tmdb.calls == []


def test_committed_overrides_file_is_valid():
    for slug, o in load_overrides(OVERRIDES_PATH).items():
        assert o["id"] is None or (o["type"] in ("movie", "tv") and isinstance(o["id"], int)), slug
