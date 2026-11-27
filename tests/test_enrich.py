"""lookup() tests with a fake TMDB client (no network)."""

from ingest.enrich import lookup


def r(title, date, id):
    return {"id": id, "title": title, "original_title": title, "release_date": date}


class FakeTMDB:
    def __init__(self, movie_with_year=None, movie=None, tv=None):
        self.data = {"movie_year": movie_with_year or {}, "movie": movie or {}, "tv": tv or {}}
        self.calls = []

    def search_movie(self, title, year=None):
        self.calls.append(("movie", title, year))
        return self.data["movie_year" if year else "movie"].get(title, [])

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
