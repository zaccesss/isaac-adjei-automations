# the two hiring-system feeds added in December 2026 (Teamtailor's jobs RSS and Pinpoint's postings
# JSON) and the checks that keep the employer lists tidy.
import pytest

from scraper import config, db
from scraper.context import RunContext
from scraper.data import companies
from scraper.sources import SOURCES, pinpoint, smartrecruiters, teamtailor

from .fakes import FakeClient

FEED = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:tt="https://teamtailor.com/locations">
  <channel>
    <title>Acme Silicon</title>
    <item>
      <title>Embedded Software Intern (R&amp;D)</title>
      <description>&lt;p&gt;Join our firmware team. A cover letter is required. We are unable to sponsor visas.&lt;/p&gt;</description>
      <pubDate>Thu, 22 Oct 2026 07:40:14 +0100</pubDate>
      <link>https://careers.acme-silicon.example/jobs/101-embedded-software-intern</link>
      <remoteStatus>hybrid</remoteStatus>
      <tt:locations>
        <tt:location>
          <tt:name>Sedgefield</tt:name>
          <tt:city>Stockton-on-Tees</tt:city>
          <tt:country>United Kingdom</tt:country>
        </tt:location>
        <tt:location>
          <tt:name>Durham</tt:name>
          <tt:city>Durham</tt:city>
          <tt:country>United Kingdom</tt:country>
        </tt:location>
      </tt:locations>
      <tt:department>Early Careers</tt:department>
      <tt:role/>
    </item>
    <item>
      <title>Process Engineer</title>
      <description>text</description>
      <pubDate>not a date</pubDate>
      <link>https://careers.acme-silicon.example/jobs/102-process-engineer</link>
      <tt:locations>
        <tt:location><tt:name>Head office</tt:name><tt:city></tt:city><tt:country>Norway</tt:country></tt:location>
      </tt:locations>
    </item>
  </channel>
</rss>"""

POSTINGS = {"data": [
    {
        "title": "Software Engineering Placement", "url": "https://acme.pinpointhq.com/en/postings/abc",
        "compensation": "£24,000 / year", "compensation_visible": True, "deadline_at": "2027-01-31T23:59:00Z",
        "description": "<div>Build services for the public sector.&nbsp;A cover letter is welcome.</div>",
        "key_responsibilities": "<p>Write code</p>", "skills_knowledge_expertise": None,
        "workplace_type": "hybrid", "job": {"department": {"name": "Technology"}},
        "location": {"name": "Any UK Office Hub (Bristol / London / Manchester / Swansea)"},
    },
    {"title": "Data Engineer", "url": "https://acme.pinpointhq.com/en/postings/def", "compensation": "£60,000 / year",
     "compensation_visible": False, "deadline_at": None, "description": None, "job": None, "location": None},
    "not a posting",
]}


def test_a_teamtailor_feed_is_read_into_roles():
    first, second = teamtailor.parse_feed(FEED)
    assert first == {
        "title": "Embedded Software Intern (R&D)",
        "url": "https://careers.acme-silicon.example/jobs/101-embedded-software-intern",
        # every office is kept, so a UK office among offices abroad still counts
        "location": "Stockton-on-Tees, United Kingdom; Durham, United Kingdom",
        "department": "Early Careers",
        "opening": "2026-10-22",
        "work_mode": "Hybrid",
        "description": first["description"],
    }
    assert "cover letter is required" in first["description"] and "<p>" not in first["description"]
    # an office with no city falls back to its name; an unreadable date is left empty
    assert second["location"] == "Head office, Norway" and second["opening"] is None and second["department"] == ""
    assert teamtailor.parse_feed("") == [] and teamtailor.parse_feed(None) == []


def test_pinpoint_postings_are_read_into_roles():
    first, second = pinpoint.parse_postings(POSTINGS)
    assert first["title"] == "Software Engineering Placement" and first["department"] == "Technology"
    assert first["deadline"] == "2027-01-31" and first["salary"] == "£24,000 / year" and first["work_mode"] == "Hybrid"
    assert first["location"].startswith("Any UK Office Hub")
    assert first["description"] == "Build services for the public sector. A cover letter is welcome. Write code"
    # pay the employer chose not to show is not stored
    assert second["salary"] == "" and second["location"] == "" and second["deadline"] is None
    assert pinpoint.parse_postings({}) == [] and pinpoint.parse_postings(None) == []


class _Reply:
    status_code = 200

    def __init__(self, text="", payload=None):
        self.text, self._payload = text, payload

    def json(self):
        return self._payload


@pytest.fixture
def ctx(monkeypatch):
    monkeypatch.setattr(db, "is_url_alive", lambda url: True)
    monkeypatch.setattr(db, "_ai_fill", lambda c, j: None)
    monkeypatch.setattr(config, "DRY_RUN", False)
    context = RunContext.bare()
    context.supabase = FakeClient()
    return context


def test_teamtailor_keeps_the_uk_student_role_and_fills_its_fields(monkeypatch, ctx):
    monkeypatch.setattr(teamtailor.SESSION, "get", lambda *a, **k: _Reply(text=FEED))
    assert teamtailor.scrape_teamtailor(ctx, "acme", "Acme Silicon") == 1
    row = ctx.supabase.of("insert")[0].payload
    assert row["role"] == "Embedded Software Intern (R&D)" and row["type"] == "Internship"
    assert row["source"] == "Teamtailor" and row["opening_date"] == "2026-10-22" and row["work_mode"] == "Hybrid"
    assert row["cover_letter_required"] == "Yes" and row["sponsors_visa"] is False
    assert row["category"] == "Embedded"


def test_pinpoint_keeps_the_uk_student_role_and_fills_its_fields(monkeypatch, ctx):
    monkeypatch.setattr(pinpoint.SESSION, "get", lambda *a, **k: _Reply(payload=POSTINGS))
    assert pinpoint.scrape_pinpoint(ctx, "acme", "Acme") == 1
    row = ctx.supabase.of("insert")[0].payload
    assert row["role"] == "Software Engineering Placement" and row["type"] == "Industrial Placement"
    assert row["source"] == "Pinpoint" and row["deadline"] == "2027-01-31" and row["salary_range"] == "£24,000 / year"


def test_a_feed_that_fails_costs_nothing(monkeypatch, ctx):
    class Down(_Reply):
        status_code = 503

    monkeypatch.setattr(teamtailor.SESSION, "get", lambda *a, **k: Down())
    monkeypatch.setattr(pinpoint.SESSION, "get", lambda *a, **k: Down())
    assert teamtailor.scrape_teamtailor(ctx, "acme", "Acme") == 0
    assert pinpoint.scrape_pinpoint(ctx, "acme", "Acme") == 0
    assert ctx.supabase.writes == []


def test_smartrecruiters_reads_every_uk_page_then_the_first_page_of_everything(monkeypatch):
    calls = []

    def fake_get(url, params=None, **kwargs):
        calls.append(dict(params))
        if params.get("country") == "gb":
            start = params["offset"]
            page = [{"id": f"uk-{i}", "name": "Role", "location": {"city": "Bolton", "country": "gb"}} for i in range(start, min(start + 100, 250))]
            return _Reply(payload={"totalFound": 250, "content": page})
        # the unfiltered first page overlaps the UK pages; a posting is never returned twice
        return _Reply(payload={"totalFound": 1006, "content": [
            {"id": "uk-0", "name": "Role", "location": {"city": "Bolton", "country": "gb"}},
            {"id": "fr-1", "name": "Role", "location": {"city": "Paris", "country": "fr"}},
        ]})

    monkeypatch.setattr(smartrecruiters.SESSION, "get", fake_get)
    monkeypatch.setattr(smartrecruiters.time, "sleep", lambda s: None)
    postings = smartrecruiters.fetch_postings("Acme", "Acme")
    assert [c.get("offset") for c in calls] == [0, 100, 200, None]
    assert len(postings) == 251 and len({p["id"] for p in postings}) == 251


def test_a_smartrecruiters_uk_role_names_its_country():
    assert smartrecruiters._location({"location": {"city": "Culham", "country": "gb"}}) == "Culham, UK"
    assert smartrecruiters._location({"location": {"country": "gb"}}) == "UK"
    assert smartrecruiters._location({"location": {"city": "Paris", "country": "fr"}}) == "Paris"
    assert smartrecruiters._location({}) == ""
    assert db.gate({"role": "Software Engineering Intern", "location": "Culham, UK", "source": "SmartRecruiters"}) is None


def test_both_feeds_are_registered_in_the_api_job():
    registered = {name: mode for name, mode, _gated, _run in SOURCES}
    assert registered["Teamtailor"] == "api" and registered["Pinpoint"] == "api"


BOARDS = ["GREENHOUSE_COMPANIES", "LEVER_COMPANIES", "ASHBY_COMPANIES", "WORKABLE_COMPANIES", "RECRUITEE_COMPANIES",
          "PERSONIO_COMPANIES", "SMARTRECRUITERS_COMPANIES", "TEAMTAILOR_COMPANIES", "PINPOINT_COMPANIES"]


@pytest.mark.parametrize("board", BOARDS)
def test_no_board_lists_a_slug_or_an_employer_twice(board):
    entries = getattr(companies, board)
    slugs = [slug.lower() for slug, _ in entries]
    names = [name.lower() for _, name in entries]
    assert len(slugs) == len(set(slugs)), sorted(s for s in slugs if slugs.count(s) > 1)
    assert len(names) == len(set(names)), sorted(n for n in names if names.count(n) > 1)
    for slug, name in entries:
        assert slug == slug.strip() and name == name.strip() and slug and name


def test_the_accessibility_employers_are_on_a_board_list():
    listed = {name.lower() for board in BOARDS for _, name in getattr(companies, board)}
    for employer in ("abilitynet", "siteimprove", "made tech"):
        assert employer in listed, employer


def test_event_employer_names_leave_out_banks_and_everyday_words():
    names = companies.TECH_EMPLOYER_NAMES
    assert {"arm", "cloudflare", "raspberry pi"} <= names
    assert not {"goldman sachs", "barclays", "pwc", "block", "linear", "wise"} & names
