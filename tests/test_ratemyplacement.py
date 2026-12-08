# the RateMyPlacement source parses an embedded JSON blob, so the pure helpers
# (prefix strip, first-location, ISO deadline guard) are the parts worth pinning.
from scraper.sources.ratemyplacement import (
    BASE,
    TYPE_ROUTES,
    _clean_deadline,
    _first_location,
    _parse_date,
    _PREREG_PREFIX_RE,
)


def _strip(title: str) -> str:
    return _PREREG_PREFIX_RE.sub("", title.strip()).strip()


def test_prereg_prefix_is_stripped_for_every_dash():
    assert _strip("Register Your Interest - Engineering Placement 2027") == "Engineering Placement 2027"
    assert _strip("Register Your Interest - Industrial Placement") == "Industrial Placement"
    assert _strip("Register Your Interest: Software Engineer Intern") == "Software Engineer Intern"
    # case-insensitive and only the leading prefix is removed.
    assert _strip("REGISTER YOUR INTEREST - Data Placement") == "Data Placement"


def test_real_titles_are_left_untouched():
    assert _strip("Software Engineering Placement 2027") == "Software Engineering Placement 2027"
    # "register" mid-title must not be mistaken for the prefix.
    assert _strip("Cash Register Systems Intern") == "Cash Register Systems Intern"


def test_first_location_takes_the_leading_city():
    assert _first_location("Liverpool, Edinburgh, Cambridge") == "Liverpool"
    assert _first_location("London") == "London"
    assert _first_location("") == ""


def test_clean_deadline_reads_the_boards_date_forms():
    assert _clean_deadline("2026-01-31") == "2026-01-31"
    assert _clean_deadline("2026-01-31T00:00:00.000Z") == "2026-01-31"
    # the form the board moved to in late 2026
    assert _clean_deadline("31st December 2026") == "2026-12-31"
    assert _clean_deadline("1st February 2027") == "2027-02-01"
    assert _clean_deadline(None) is None
    assert _clean_deadline("") is None
    assert _clean_deadline("rolling") is None
    assert _clean_deadline("Ongoing") is None


def test_a_start_day_is_read_from_every_form_the_board_sends():
    assert _parse_date("2027-04-14") == "2027-04-14"
    assert _parse_date("23/03/2027") == "2027-03-23"
    assert _parse_date("Monday 28 June - Friday 2 July 2027") == "2027-06-28"
    assert _parse_date("Thursday 4 March 2027") == "2027-03-04"
    # no year of its own: only readable with the year of the deadline beside it
    assert _parse_date("Friday 11th June") is None
    assert _parse_date("Friday 11th June", 2027) == "2027-06-11"
    assert _parse_date("March 23 & 24 OR June 30 & July 1", 2027) is None


def test_the_prefix_is_stripped_after_a_longer_dash_too():
    assert _strip("Register Your Interest \u2013 Data Placement") == "Data Placement"
    assert _strip("Register Your Interest \u2014 Data Placement") == "Data Placement"


def test_each_job_type_is_read_from_its_own_route():
    # the old ?type= query is ignored now and answers with the whole board; these are the routes
    # the server filters by, each with the start of the board's own name for that type
    assert BASE == "https://higherin.com/search-jobs"
    assert [(route, kind) for route, kind, _ in TYPE_ROUTES] == [
        ("placements", "Industrial Placement"), ("internships", "Internship"),
        ("insights", "Spring Week"), ("insight-day", "Event"),
    ]
    assert "Placement (10 Months+)".lower().startswith(TYPE_ROUTES[0][2])
    assert "Insight / Vacation Scheme (< 4 Weeks)".lower().startswith(TYPE_ROUTES[2][2])
    assert "Insight Day".lower().startswith(TYPE_ROUTES[3][2])
