import pytest

from ingest.match import best_match, normalize, query_variants


def r(title, date, original=None, id=1):
    return {"id": id, "title": title, "original_title": original or title, "release_date": date}


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("Amélie", "amelie"),
        ("Mad Max: Fury Road", "mad max fury road"),
        ("Romeo + Juliet", "romeo juliet"),
        ("Fast & Furious", "fast and furious"),
        ("  Spaced   Out ", "spaced out"),
    ],
)
def test_normalize(raw, expected):
    assert normalize(raw) == expected


def test_exact_title_and_year():
    results = [r("Cure", "1997-12-27", original="キュア", id=36095)]
    assert best_match("Cure", 1997, results) == (results[0], "exact")


def test_original_title_counts_as_exact():
    results = [r("Wings of Desire", "1987-09-23", original="Der Himmel über Berlin")]
    assert best_match("Der Himmel uber Berlin", 1987, results)[1] == "exact"


def test_picks_right_remake_by_year():
    old, new = r("Suspiria", "1977-02-01", id=1), r("Suspiria", "2018-10-26", id=2)
    assert best_match("Suspiria", 1977, [new, old])[0]["id"] == 1
    assert best_match("Suspiria", 2018, [old, new])[0]["id"] == 2


def test_year_off_by_one_is_fuzzy():
    results = [r("Insiang", "1977-01-01")]
    assert best_match("Insiang", 1976, results) == (results[0], "fuzzy")


def test_similar_title_same_year_is_fuzzy():
    results = [r("Mulholland Drive", "2001-05-16")]
    assert best_match("Mulholland Dr.", 2001, results) == (results[0], "fuzzy")


def test_different_film_same_year_is_rejected():
    assert best_match("Cure", 1997, [r("Gattaca", "1997-09-07")]) == (None, "none")


def test_same_title_far_year_is_rejected():
    assert best_match("Suspiria", 1977, [r("Suspiria", "2018-10-26")]) == (None, "none")


def test_exact_beats_fuzzy_even_if_ranked_lower():
    fuzzy, exact = r("Heat", "1996-01-01", id=1), r("Heat", "1995-12-15", id=2)
    assert best_match("Heat", 1995, [fuzzy, exact])[0]["id"] == 2


def test_no_year_known_accepts_title_match():
    results = [r("Untitled", "")]
    assert best_match("Untitled", None, results)[1] == "exact"


def test_empty_results():
    assert best_match("Anything", 2000, []) == (None, "none")


# --- rules added after the first full run (Nov 25) ---------------------------

def test_year_filtered_search_confirms_year_even_if_release_date_differs():
    # TMDB release_date is often the US release; the year=1981 filter already confirmed a 1981 release.
    evil_dead = r("The Evil Dead", "1983-01-16", id=764)
    assert best_match("The Evil Dead", 1981, [evil_dead]) == (None, "none")
    assert best_match("The Evil Dead", 1981, [evil_dead], year_filtered=True) == (evil_dead, "exact")


def test_exact_title_beats_similar_title():
    the_fall, the_falling = r("The Fall", "2008-01-03", id=1), r("The Falling", "2006-01-01", id=2)
    assert best_match("The Fall", 2006, [the_falling, the_fall], year_filtered=True)[0]["id"] == 1


def test_sole_year_filtered_result_is_fuzzy_only_when_allowed():
    nausicaa = r("Warriors of the Wind", "1984-03-11", original="風の谷のナウシカ")
    title = "Nausicaä of the Valley of the Wind"
    assert best_match(title, 1984, [nausicaa], year_filtered=True, allow_sole=True) == (nausicaa, "fuzzy")
    assert best_match(title, 1984, [nausicaa], year_filtered=True, allow_sole=False) == (None, "none")
    assert best_match(title, 1984, [nausicaa, r("Other", "1984-01-01")], year_filtered=True, allow_sole=True)[1] == "none"


def test_query_variants():
    assert query_variants("Cure") == [("Cure", True)]
    assert query_variants("Jeanne Dielman, 23, quai du Commerce, 1080 Bruxelles") == [
        ("Jeanne Dielman, 23, quai du Commerce, 1080 Bruxelles", True),
        ("jeanne dielman 23 quai du commerce 1080 bruxelles", True),
        ("Jeanne Dielman", False),
    ]
    # Shortened title never gets the sole-result rule.
    assert ("Kill Bill", False) in query_variants("Kill Bill: The Whole Bloody Affair")
