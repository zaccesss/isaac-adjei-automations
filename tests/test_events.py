# events, insight days and spring weeks: kept when the title names technology or engineering, when the
# employer is a technology or engineering employer or when the feed lists technology programmes only.
# The bare word "events" no longer rejects a row that is itself an event and the day it runs is stored.
from datetime import date, datetime, timedelta, timezone

import pytest

from scraper import config, db, filters
from scraper.context import RunContext
from scraper.sources import ratemyplacement as rmp
from scraper.sources import trackr

from .fakes import FakeClient


def event(role, company="Acme", type_="Event", source="The Trackr", **extra):
    return {"role": role, "company": company, "type": type_, "source": source, "location": "London", **extra}


def test_an_event_needs_no_job_title_word_from_a_technology_feed():
    assert db.gate(event("Spring Week 2027", type_="Spring Week", tech_feed=True)) is None
    assert db.gate(event("Discover Day", tech_feed=True)) is None
    # the same row from a board that carries every discipline is not known to be a technology event
    assert db.gate(event("Discover Day", source="Bright Network")) == "not a tech or engineering role"


def test_a_technology_employer_keeps_its_events_whatever_the_title():
    assert filters.is_tech_employer("Arm") and filters.is_tech_employer("Cloudflare")
    assert db.gate(event("Spring Insight Week", company="Cloudflare", type_="Spring Week", source="Greenhouse")) is None
    assert db.gate(event("Open Day", company="Raspberry Pi", source="Workable")) is None
    # an employer that is not one of them needs the title to say so
    assert db.gate(event("Open Day", company="Acme Biscuits", source="Workable")) == "not a tech or engineering role"


def test_employer_names_match_whole_words_only():
    assert not filters.is_tech_employer("Pharma Holdings")  # "arm" inside another word
    assert not filters.is_tech_employer("Block Print Studio")  # an everyday word, left off the list
    assert not filters.is_tech_employer("")


def test_a_bank_or_audit_firm_event_needs_a_technology_word():
    assert not filters.is_tech_employer("Goldman Sachs") and not filters.is_tech_employer("PwC")
    assert db.gate(event("Spring Week", company="Barclays", type_="Spring Week", source="Bright Network")) == "not a tech or engineering role"
    assert db.gate(event("Technology Spring Week", company="Barclays", type_="Spring Week", source="Bright Network")) is None


def test_the_title_can_name_a_related_field():
    # an event for one gender only is left out, however well the field fits
    assert db.gate(event("Women in STEM Insight Day", source="Bright Network")) is not None
    for title in ("STEM Insight Day", "Autumn Hackathon", "Coding Taster Day", "Engineering Insight Evening",
                  "Cyber Security Open Day", "Computer Science Insight Week"):
        assert db.gate(event(title, source="Bright Network")) is None, title


def test_the_bare_word_events_no_longer_rejects_an_event_row():
    assert db.gate(event("Technology Insight Events", source="Bright Network")) is None
    assert db.gate(event("Software Engineering Events Programme", type_="Event", source="Bright Network")) is None
    # a role in an events team is still not a technology role
    assert db.gate(event("Events Intern", type_="Internship", source="Bright Network")) == "not a tech or engineering role"
    assert db.gate(event("Technology Events Intern", type_="Internship", source="Bright Network")) == "not a tech or engineering role"


def test_a_commercial_word_still_rejects_an_event():
    assert db.gate(event("Sales Insight Day", company="Cloudflare", tech_feed=True)) == "not a tech or engineering role"
    assert db.gate(event("Investment Banking Spring Week", type_="Spring Week", tech_feed=True)) == "not a tech or engineering role"


def test_a_technology_feed_needs_no_technology_word_on_a_placement_either():
    placement = {"role": "Industrial Placement Programme 2027", "company": "Acme", "type": "Industrial Placement",
                 "source": "The Trackr", "location": ""}
    assert db.gate({**placement, "tech_feed": True}) is None
    assert db.gate(placement) == "not a tech or engineering role"
    # the commercial reject list still applies to the feed
    assert db.gate({**placement, "role": "Marketing Placement 2027", "tech_feed": True}) == "not a tech or engineering role"


def test_employer_page_events_pass_the_source_filter():
    assert filters.is_relevant("Spring Insight Week 2027", "Cloudflare", "London")
    assert filters.is_relevant("Engineering Open Day", "Acme", "London")
    assert not filters.is_relevant("Open Day", "Acme Biscuits", "London")
    assert filters.infer_type("Insight Session for First Years") == "Event"
    assert filters.infer_type("Engineering Taster Day") == "Event"


def _ctx(monkeypatch):
    monkeypatch.setattr(db, "is_url_alive", lambda url: True)
    monkeypatch.setattr(config, "DRY_RUN", False)
    ctx = RunContext.bare()
    ctx.supabase = FakeClient()
    return ctx


def test_the_day_an_event_runs_is_stored(monkeypatch):
    ctx = _ctx(monkeypatch)
    runs = (datetime.now(timezone.utc).date() + timedelta(days=30)).isoformat()
    assert db.insert_job(ctx, event("Discover Day", url="https://acme.example/events/1", tech_feed=True, event_date=runs)) is True
    row = ctx.supabase.of("insert")[0].payload
    assert row["event_date"] == runs and row["type"] == "Event"


def test_an_event_that_has_already_run_is_not_stored(monkeypatch):
    ctx = _ctx(monkeypatch)
    ran = (datetime.now(timezone.utc).date() - timedelta(days=3)).isoformat()
    assert db.insert_job(ctx, event("Discover Day", url="https://acme.example/events/1", tech_feed=True, event_date=ran)) is False
    assert ctx.supabase.writes == [] and ctx.gate_rejects == {"event already run": 1}


def test_a_refresh_writes_a_moved_event_date(monkeypatch):
    ctx = _ctx(monkeypatch)
    url = "https://acme.example/events/1"
    ctx.existing_urls.add(url)
    runs = (datetime.now(timezone.utc).date() + timedelta(days=45)).isoformat()
    db.insert_job(ctx, event("Discover Day", url=url, tech_feed=True, event_date=runs))
    assert ctx.supabase.of("update")[0].payload["event_date"] == runs


# ─── The Trackr ─────────────────────────────────────────────────────────────

def test_the_trackr_response_is_read_in_both_shapes():
    programme = {"name": "Spring Week 2027", "company": {"name": "Acme"}}
    assert trackr._programmes([programme]) == [programme]
    # the shape the API moved to, which the old reader took for an empty tab
    assert trackr._programmes({"programmes": [programme], "groups": [{"id": "g"}]}) == [programme]
    assert trackr._programmes({"programmes": None}) == [] and trackr._programmes(None) == []
    assert trackr._programmes({"error": "bad season"}) == []


@pytest.mark.parametrize("text, anchor, expected", [
    ("26 Jan 26", None, "2026-01-26"),
    ("5 Oct 2026", None, "2026-10-05"),
    ("2 Feb 27", "2026-10-07", "2027-02-02"),
    # no year: the first such day after sign-up opened or closed
    ("16 - 17 Apr", "2026-03-15", "2026-04-16"),
    ("22-23 Nov", "2026-11-06", "2026-11-22"),
    ("14 Jan", "2026-11-06", "2027-01-14"),
    ("2027-03-04T00:00:00.000Z", None, "2027-03-04"),
    ("TBC", None, None),
    ("Various dates", None, None),
    ("31 Feb", "2026-01-01", None),
    (None, None, None),
])
def test_the_trackrs_event_date_text_is_read_or_left_empty(text, anchor, expected):
    assert trackr._event_date(text, anchor) == expected


def test_a_yearless_event_date_with_no_anchor_is_the_next_such_day():
    assert trackr._event_date("11 Jun", None, today=date(2026, 12, 8)) == "2027-06-11"
    assert trackr._event_date("11 Dec", None, today=date(2026, 12, 8)) == "2026-12-11"


def test_the_trackrs_divisions_sort_a_title_that_says_nothing():
    assert trackr._division_category("Acme", "Industrial Placement Programme 2027", ["Tech|Cyber Security"]) == "Cyber Security"
    assert trackr._division_category("Acme", "Summer Internship 2027", ["Tech|AI & Machine Learning", "Tech|Data Science"]) == "AI and Machine Learning"
    assert trackr._division_category("Acme", "Summer Internship 2027", ["Tech|DevOps & Infrastructure"]) == "DevOps and Infrastructure"
    # a specific title, a FAANG+ employer and a software division all leave the title rule in charge
    assert trackr._division_category("Acme", "Embedded Intern", ["Tech|Data Science"]) is None
    assert trackr._division_category("Google", "Summer Internship 2027", ["Tech|Data Science"]) is None
    assert trackr._division_category("Acme", "Summer Internship 2027", ["Tech|Software Engineering|Back-end", "Tech|IT"]) is None
    assert trackr._division_category("Acme", "Summer Internship 2027", None) is None
    assert trackr._division_category("Acme", "Summer Internship 2027", ["Tech|Product Management"]) is None


def test_the_trackr_passes_events_through_with_their_date(monkeypatch):
    runs = (datetime.now(timezone.utc).date() + timedelta(days=20))
    feed = {"events": [{
        "name": "Discover tech-driven trading", "company": {"name": "Optiver"}, "url": "https://optiver.example/events/1",
        "eventDate": runs.strftime("%-d %b %y"), "format": "Remote", "eligibility": "First/Penultimate",
        "openingDate": "2026-10-07T00:00:00.000Z", "locations": ["London"], "cv": False,
    }]}
    monkeypatch.setattr(trackr, "fetch_programmes", lambda season, slug: feed.get(slug, []) if season == trackr._seasons()[0] else [])
    monkeypatch.setattr(trackr.time, "sleep", lambda s: None)
    ctx = _ctx(monkeypatch)
    assert trackr.scrape_trackr_all(ctx) == 1
    row = ctx.supabase.of("insert")[0].payload
    assert row["type"] == "Event" and row["event_date"] == runs.isoformat()
    assert row["notes"].startswith("Open to: First/Penultimate. Format: Remote. Runs: ")
    assert row["cv_required"] == "No" and row["category"] == "Quant Developer"


# ─── RateMyPlacement ────────────────────────────────────────────────────────

def test_ratemyplacement_judges_insight_schemes_as_events():
    # the insights route carries every discipline: law firms' vacation schemes stay out
    assert rmp.keeps("Spring into Quant Finance Insight 2027", "G-Research", "Spring Week")
    assert rmp.keeps("Risk & Controls Consulting Summer Vacation Scheme - Cyber 2027 - London", "Deloitte", "Spring Week")
    assert not rmp.keeps("First Year Insight Scheme 2027", "Macfarlanes", "Spring Week")
    assert not rmp.keeps("IT Audit Summer Vacation Scheme 2027 - Reading", "Deloitte", "Spring Week")
    assert not rmp.keeps("Bristol Law Insight Event", "RPC", "Event")
    # placements and internships still need a technology word in the title
    assert rmp.keeps("Software Engineering Placement 2027", "Cummins", "Industrial Placement")
    assert not rmp.keeps("Supply Planning Placement", "Church & Dwight", "Industrial Placement")
    assert not rmp.keeps("Senior Software Engineer", "Acme", "Internship")


def test_ratemyplacement_drops_rows_of_another_type_if_a_route_stops_filtering(monkeypatch):
    pages = {"insights": [
        {"jobTitle": "Technology Spring Insight 2027", "companyName": "Acme", "jobTypeName": "Insight / Vacation Scheme (< 4 Weeks)",
         "url": "https://higherin.com/jobs/1/acme/technology-spring-insight", "deadline": "31st January 2027",
         "employmentStartDate": "Monday 12 April - Friday 16 April 2027", "jobLocationNames": "London, Leeds"},
        # the whole board came back: a graduate scheme must not be filed as a spring week
        {"jobTitle": "Software Engineering Graduate Programme 2027", "companyName": "Acme", "jobTypeName": "Graduate Scheme",
         "url": "https://higherin.com/jobs/2/acme/software-graduate", "deadline": "Ongoing", "jobLocationNames": "London"},
    ]}
    monkeypatch.setattr(rmp, "fetch_page", lambda route, page: (pages.get(route, []) if page == 1 else [], 1))
    monkeypatch.setattr(rmp.time, "sleep", lambda s: None)
    ctx = _ctx(monkeypatch)
    assert rmp.scrape_ratemyplacement(ctx) == 1
    row = ctx.supabase.of("insert")[0].payload
    assert row["role"] == "Technology Spring Insight 2027" and row["type"] == "Spring Week"
    assert row["deadline"] == "2027-01-31" and row["event_date"] == "2027-04-12"


def test_trackr_programmes_that_share_a_page_each_keep_their_own_row(monkeypatch):
    page = "https://jobs.acme.example/early-careers"
    feed = {
        "summer-internships": [
            {"name": "Data Intern", "company": {"name": "Acme", "careersSite": page}},
            {"name": "Software Engineer Intern", "company": {"name": "Acme", "careersSite": page}},
            # a programme with a page of its own keeps the plain link
            {"name": "Embedded Intern", "company": {"name": "Beta"}, "url": "https://beta.example/jobs/7"},
        ],
        # the same page again from another tab
        "industrial-placements": [{"name": "Software Placement", "company": {"name": "Acme", "careersSite": page}}],
    }
    monkeypatch.setattr(trackr, "fetch_programmes", lambda season, slug: feed.get(slug, []) if season == trackr._seasons()[0] else [])
    monkeypatch.setattr(trackr.time, "sleep", lambda s: None)
    ctx = _ctx(monkeypatch)
    assert trackr.scrape_trackr_all(ctx) == 4
    rows = {r.payload["role"]: r.payload["url"] for r in ctx.supabase.of("insert")}
    assert rows == {
        "Data Intern": page + "#Data%20Intern",
        "Software Engineer Intern": page + "#Software%20Engineer%20Intern",
        "Software Placement": page + "#Software%20Placement",
        "Embedded Intern": "https://beta.example/jobs/7",
    }
    # nothing overwrote anything: four inserts and no update
    assert ctx.supabase.of("update") == []


def test_a_trackr_link_used_by_one_programme_is_left_as_it_is():
    assert trackr.own_link("https://a.example/careers", "Data Intern", shared=False) == "https://a.example/careers"
    assert trackr.own_link("", "Data Intern", shared=True) == ""
    assert trackr.own_link("https://a.example/careers", "C++ / FPGA Intern", shared=True) == "https://a.example/careers#C%2B%2B%20%2F%20FPGA%20Intern"
