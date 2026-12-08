# the two December 2026 listings that need no login: Step's opportunity search and the UKESF scholarship
# scheme's employer pages. Each parser is pinned against a compact sample cut from the live page it was
# written on (8 December 2026) and each reader is driven end to end with the network replaced.
from datetime import datetime, timezone

import pytest

from scraper import config, db
from scraper.context import RunContext
from scraper.sources import SOURCES, eightfold, step, ukesf
from scraper.sources.ratemyplacement import start_day

from .fakes import FakeClient

# ─── Step ───────────────────────────────────────────────────────────────────

STEP_PAGE = """
<div class="columnOne">
            <article class="job">
    <div>
        <h2>Made Smarter East of England Digital Internships 26/27 - Expression of Interest</h2>
        <p class="salary">£ to  per </p>
        <div class="details">
            <p class="location">UK wide&nbsp;&nbsp;|&nbsp;&nbsp;Internship</p>
            <!--<p class="ref">Ref: 726624</p>-->
        </div>
    </div>
    <a href="/job/726624/made-smarter-east-of-england-digital-internships-26-27-expression-of-interest">More info</a>
</article>
            <article class="job">
    <div>
        <h2>Graduate Business Operations Analyst</h2>
        <p class="salary">£27000 to 30000 per Year</p>
        <div class="details">
            <p class="location">Nottinghamshire&nbsp;&nbsp;|&nbsp;&nbsp;Permanent</p>
        </div>
    </div>
    <a href="/job/726164/graduate-business-operations-analyst">More info</a>
</article>
            <article class="job">
    <div>
        <h2>Digital Engineering Internship - Electrical Design &amp; Automation</h2>
        <p class="salary">£2065 to 2065 per Month</p>
        <div class="details">
            <p class="location">Lincolnshire&nbsp;&nbsp;|&nbsp;&nbsp;Internship</p>
            <!--<div class="summary">Digital Engineering Internship - Electrical Design &amp; Automation Crowland...</div>-->
        </div>
    </div>
    <a href="/job/725035/digital-engineering-internship-electrical-design-automation">More info</a>
</article>
</div>
<ul class="pagination"><li><a href="/opportunity-search/?thepage=1">1</a></li><li><a href="/opportunity-search/?thepage=2">2</a></li></ul>
"""

STEP_PAGE_TWO = """
<article class="job">
    <div>
        <h2>Embedded Software Engineer</h2>
        <p class="salary">£24000 to 26000 per Year</p>
        <div class="details"><p class="location">Derbyshire&nbsp;&nbsp;|&nbsp;&nbsp;Sandwich Placement</p></div>
    </div>
    <a href="/job/720001/embedded-software-engineer">More info</a>
</article>
<a href="/opportunity-search/?thepage=1">1</a><a href="/opportunity-search/?thepage=2">2</a>
"""


class _Reply:
    status_code = 200

    def __init__(self, text=""):
        self.text = text


@pytest.fixture
def ctx(monkeypatch):
    monkeypatch.setattr(db, "is_url_alive", lambda url: True)
    monkeypatch.setattr(db, "_ai_fill", lambda c, j: None)
    monkeypatch.setattr(config, "DRY_RUN", False)
    context = RunContext.bare()
    context.supabase = FakeClient()
    return context


def test_a_step_search_page_is_read_into_listings():
    jobs = step.parse_listings(STEP_PAGE)
    assert [j["title"] for j in jobs] == [
        "Made Smarter East of England Digital Internships 26/27 - Expression of Interest",
        "Graduate Business Operations Analyst",
        "Digital Engineering Internship - Electrical Design & Automation",
    ]
    assert jobs[2] == {
        "title": "Digital Engineering Internship - Electrical Design & Automation",
        "url": "https://www.step.org.uk/job/725035/digital-engineering-internship-electrical-design-automation",
        "location": "Lincolnshire", "kind": "Internship", "salary": "£2,065 per month",
    }
    assert jobs[0]["location"] == "UK wide" and jobs[0]["salary"] == ""
    assert jobs[1]["kind"] == "Permanent" and jobs[1]["salary"] == "£27,000 to £30,000 per year"
    assert step.last_page(STEP_PAGE) == 2
    assert step.parse_listings("<html><body>No opportunities</body></html>") == []
    assert step.last_page("") == 1


def test_step_pay_and_place_are_tidied():
    assert step.pay_text("£ to  per ") == ""
    assert step.pay_text("£0 to 0 per Year") == ""
    assert step.pay_text("£12.71 to 12.71 per Hour") == "£13 per hour"
    assert step.uk_location("UK wide") == "United Kingdom"
    assert step.uk_location("") == "United Kingdom"
    assert step.uk_location("Lincolnshire") == "Lincolnshire, United Kingdom"
    # a page that started linking to hundreds of pages is still read a few pages deep at most
    assert step.last_page('<a href="?thepage=400">400</a>') == step.MAX_PAGES


def test_step_keeps_the_engineering_student_roles_and_walks_every_page(monkeypatch, ctx):
    asked, pauses = [], []

    def fake_get(url, params=None, **kwargs):
        asked.append((url, params["thepage"]))
        return _Reply(STEP_PAGE if params["thepage"] == 1 else STEP_PAGE_TWO)

    monkeypatch.setattr(step.SESSION, "get", fake_get)
    monkeypatch.setattr(step.time, "sleep", pauses.append)
    assert step.scrape_step(ctx) == 2
    assert asked == [(step.SEARCH, 1), (step.SEARCH, 2)]
    # one polite pause between the two pages and none after the last
    assert pauses == [step.PAUSE_SECONDS] and step.PAUSE_SECONDS >= 1
    first, second = (s.payload for s in ctx.supabase.of("insert"))
    assert first["role"] == "Digital Engineering Internship - Electrical Design & Automation"
    assert first["company"] == "Step" and first["source"] == "Step" and first["type"] == "Internship"
    assert first["location"] == "Lincolnshire, United Kingdom" and first["salary_range"] == "£2,065 per month"
    assert first["url"].startswith("https://www.step.org.uk/job/725035/") and first["notes"] == step.NOTE
    # a sandwich placement with no student word in its title is typed by the kind Step gives it
    assert second["role"] == "Embedded Software Engineer" and second["type"] == "Industrial Placement"


def test_step_is_capped(monkeypatch, ctx):
    monkeypatch.setattr(step.SESSION, "get",
                        lambda url, params=None, **k: _Reply(STEP_PAGE_TWO if params["thepage"] == 1 else ""))
    monkeypatch.setattr(step.time, "sleep", lambda s: None)
    monkeypatch.setitem(config.MAX_NEW_PER_SOURCE, "Step", 0)
    assert step.scrape_step(ctx) == 0 and ctx.supabase.of("insert") == []
    assert ctx.gate_rejects == {"over its source cap": 1}


def test_a_step_page_that_fails_stores_nothing(monkeypatch, ctx):
    class Down(_Reply):
        status_code = 503

    monkeypatch.setattr(step.SESSION, "get", lambda *a, **k: Down())
    assert step.run(ctx) == 0 and ctx.supabase.writes == []

    def broken(*a, **k):
        raise ConnectionError("reset")

    monkeypatch.setattr(step.SESSION, "get", broken)
    assert step.run(ctx) == 0


# ─── UKESF ──────────────────────────────────────────────────────────────────

UKESF_SITEMAP = """<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<url><loc>https://www.ukesf.org/company/amd-cambridge/</loc><lastmod>2026-11-02T10:00:00+00:00</lastmod></url>
<url><loc>https://www.ukesf.org/company/proserv/</loc><lastmod>2026-12-02T14:20:47+00:00</lastmod></url>
<url><loc>https://www.ukesf.org/company/amd-cambridge/</loc></url>
<url><loc>https://www.ukesf.org/scholarship-scheme/</loc></url>
</urlset>"""

# the page as it stood on the day: every employer was closed or under review
UKESF_CLOSED = """
<header><div class="col-lg-7">
    <h1>AMD (Cambridge)</h1>
<h2>Company Profile</h2>
</div></header>
<div class="main-content pagebuilder company single-company">
    <h2 class="blue-text">AMD Cambridge</h2>
    <div class="status-container">
        <label class="alert-info">Not currently accepting applications</label>
    </div>
    <div class="card"><div class="row">
        <div class="col-lg-4"><div class="card__body">
            <h3>Placement Location</h3>
            <p>Cambridge</p>
        </div></div>
        <div class="col-lg-4"><div class="card__body">
            <h3>Type of Placements Offered</h3>
            <p>•\tSummer placements only</p>
        </div></div>
        <div class="col-lg-4"><div class="card__body border-right-0">
            <h3>Restrictions/Notes</h3>
            <p>(1) Students must be in the penultimate year of their degree; (2) Candidates should specify which role they are interested in</p>
        </div></div>
    </div></div>
    <ul id="menu"><li><a href="https://www.ukesf.org/scholarship-scheme/apply-here/">Apply Here</a></li></ul>
</div>
"""

# no employer was open on the day, so the open page is the same markup with the apply link the scheme's
# own "how to apply" page describes ("click 'Apply for this vacancy' at the top of the page")
UKESF_OPEN = """
<h1>Proserv</h1>
<h2>Company Profile</h2>
<div class="status-container">
    <label class="alert-success">New this year</label>
</div>
<p class="button"><a class="btn" href="https://apply.example/ukesf/vacancy/123">Apply for this vacancy</a></p>
<h3>Placement Location</h3>
<p>Cumbernauld (Scotland), with occasional onsite visits</p>
<h3>Type of Placements Offered</h3>
<p>•\t12-month placements \n•\t6-month MEng placement</p>
<h3>Restrictions/Notes</h3>
<p>(1) Open only to British citizens (no dual nationals); (2) Students must demonstrate an interest in control systems  </p>
"""


def test_the_ukesf_sitemap_gives_each_employer_page_once():
    assert ukesf.parse_sitemap(UKESF_SITEMAP) == [
        "https://www.ukesf.org/company/amd-cambridge/", "https://www.ukesf.org/company/proserv/",
    ]
    assert ukesf.parse_sitemap("") == []


def test_a_closed_ukesf_page_is_read_and_is_not_open():
    company = ukesf.parse_company(UKESF_CLOSED)
    assert company["company"] == "AMD" and company["site"] == "Cambridge"
    assert company["location"] == "Cambridge" and company["placements"] == "Summer placements only"
    assert company["labels"] == ["Not currently accepting applications"]
    # the menu's "Apply Here" link is on every page and does not make an employer open
    assert company["open"] is False


def test_an_open_ukesf_page_is_read_with_who_may_apply():
    company = ukesf.parse_company(UKESF_OPEN)
    assert company["company"] == "Proserv" and company["site"] == "" and company["open"] is True
    assert company["placements"] == "12-month placements ; 6-month MEng placement"
    assert ukesf.role_for("") == "UKESF Electronics Scholarship Placement"
    assert ukesf.role_for("Cambridge") == "UKESF Electronics Scholarship Placement (Cambridge)"
    notes = ukesf.notes_for(company)
    assert "Open only to British citizens (no dual nationals)" in notes and "12-month placements" in notes


@pytest.mark.parametrize("label", ["Applications under review", "Applications closed", "Not currently accepting applications"])
def test_a_ukesf_page_with_a_closed_label_is_not_open_even_with_an_apply_link(label):
    page = UKESF_OPEN.replace("New this year", label)
    assert ukesf.parse_company(page)["open"] is False


def test_ukesf_stores_only_the_employers_taking_applications(monkeypatch, ctx):
    asked, pauses = [], []
    pages = {
        ukesf.SITEMAP: UKESF_SITEMAP,
        "https://www.ukesf.org/company/amd-cambridge/": UKESF_CLOSED,
        "https://www.ukesf.org/company/proserv/": UKESF_OPEN,
    }

    def fake_get(url, **kwargs):
        asked.append(url)
        return _Reply(pages[url])

    monkeypatch.setattr(ukesf.SESSION, "get", fake_get)
    monkeypatch.setattr(ukesf.time, "sleep", pauses.append)
    assert ukesf.scrape_ukesf(ctx) == 1
    assert asked == list(pages)
    # a pause before every employer page
    assert pauses == [ukesf.PAUSE_SECONDS] * 2 and ukesf.PAUSE_SECONDS >= 1
    row = ctx.supabase.of("insert")[0].payload
    assert row["company"] == "Proserv" and row["role"] == "UKESF Electronics Scholarship Placement"
    assert row["type"] == "Industrial Placement" and row["source"] == "UKESF"
    # the public employer page is the link, never the application system behind a login
    assert row["url"] == "https://www.ukesf.org/company/proserv/"
    assert "British citizens" in row["notes"] and "Cumbernauld" in row["location"]


def test_ukesf_is_read_twice_a_week(monkeypatch, ctx):
    monday, tuesday, thursday = (datetime(2026, 12, day, 6, tzinfo=timezone.utc) for day in (7, 8, 10))
    assert ukesf.due_today(monday) and ukesf.due_today(thursday) and not ukesf.due_today(tuesday)
    asked = []
    monkeypatch.setattr(ukesf.SESSION, "get", lambda url, **k: asked.append(url) or _Reply(""))
    monkeypatch.setattr(ukesf, "due_today", lambda today=None: False)
    assert ukesf.run(ctx) == 0 and asked == []


def test_ukesf_is_capped(monkeypatch, ctx):
    pages = {ukesf.SITEMAP: UKESF_SITEMAP, "https://www.ukesf.org/company/amd-cambridge/": UKESF_CLOSED,
             "https://www.ukesf.org/company/proserv/": UKESF_OPEN}
    monkeypatch.setattr(ukesf.SESSION, "get", lambda url, **k: _Reply(pages[url]))
    monkeypatch.setattr(ukesf.time, "sleep", lambda s: None)
    monkeypatch.setitem(config.MAX_NEW_PER_SOURCE, "UKESF", 0)
    assert ukesf.scrape_ukesf(ctx) == 0 and ctx.supabase.of("insert") == []


def test_both_listings_are_registered_capped_and_uk_only():
    registered = {name: (mode, gated) for name, mode, gated, _run in SOURCES}
    assert registered["Step"] == ("api", True) and registered["UKESF"] == ("api", True)
    assert isinstance(config.MAX_NEW_PER_SOURCE["Step"], int) and isinstance(config.MAX_NEW_PER_SOURCE["UKESF"], int)
    assert {"Step", "UKESF"} <= db.UK_ONLY_BOARDS


# ─── Eightfold departments ──────────────────────────────────────────────────

def test_an_eightfold_role_kept_through_its_department_is_not_a_full_time_job(monkeypatch, ctx):
    class Json(_Reply):
        def json(self):
            return {"count": 1, "positions": [{
                "name": "Software Engineer", "location": "Bristol, United Kingdom",
                "canonicalPositionUrl": "https://acme.eightfold.ai/careers/job/1",
                "job_description": "<p>Join the team.</p>", "department": "University Recruiting",
            }]}

    monkeypatch.setattr(eightfold.SESSION, "get", lambda *a, **k: Json())
    monkeypatch.setattr(eightfold.time, "sleep", lambda s: None)
    assert eightfold.scrape_eightfold(ctx, "acme", "acme.com", "Acme") == 1
    assert ctx.supabase.of("insert")[0].payload["type"] == "Graduate"


# ─── RateMyPlacement start days ─────────────────────────────────────────────

def test_a_start_day_that_states_its_year_is_taken_as_written():
    # before this the day was pushed a year on whenever it fell before the deadline
    assert start_day("2027-01-20", "2027-01-25") == "2027-01-20"
    assert start_day("Wednesday 20 January 2027", "2027-01-25") == "2027-01-20"
    assert start_day("20/01/2027", "2027-01-25") == "2027-01-20"


def test_a_start_day_with_no_year_takes_the_deadlines_and_rolls_over_when_it_must():
    assert start_day("Friday 11th June", "2027-03-01") == "2027-06-11"
    assert start_day("Monday 12 January", "2026-11-30") == "2027-01-12"
    assert start_day("Friday 11th June", None) is None
    assert start_day(None, "2027-03-01") is None
