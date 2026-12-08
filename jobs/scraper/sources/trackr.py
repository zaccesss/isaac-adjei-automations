"""Source: The Trackr (JSON API).

The Trackr is an Angular SPA backed by api.the-trackr.com. The old scraper drove
a headless browser and read the rendered table, so a programme whose apply link
sat one hop away - on the company page, reached by clicking the company name
rather than the row - came through link-less. That was the whole FAANG
missing-links problem: the real posting URL was never in the row the browser read.

The public programmes endpoint returns every field the table shows as clean
JSON, including the direct apply `url` and, where that is blank, the company
`careersSite`. Both are real external destinations, never a the-trackr.com page,
so I query the API directly. No browser, no missing links and the per-role CV /
cover-letter / written-answer / visa flags and the opening and closing dates all
arrive structured instead of being scraped out of table cells.

I discovered the contract from the Angular bundle and the API's own 422 body:
GET /programmes?region=UK&industry=Tech&season=2026&type=summer-internships
with an app.the-trackr.com Origin. region, industry and season are validated
enums; type is the tab slug. I pull every tab and both live cycles.
"""
import re
import time
from collections import defaultdict
from datetime import date, datetime, timezone
from urllib.parse import quote

from ..db import insert_job
from ..filters import CATEGORIES, _SENIOR_ROLE_RE, detect_category
from ..http import HEADERS, SESSION
from ..stats import record_stat

API = "https://api.the-trackr.com/programmes"

# the Trackr splits UK Tech into these tabs; each tab is a `type` value on the
# API. Every one is requested so nothing is missed - Summer Internships, Industrial
# placements, Graduate Schemes, Spring Weeks, Pre-Uni and Events. A tab with no
# entries for a season simply returns an empty list, so listing the two that are
# empty this cycle (insight-programmes, pre-uni) costs nothing and future-proofs
# the source for when the Trackr populates them.
TYPE_TO_CATEGORY = {
    "summer-internships":    "Internship",
    "industrial-placements": "Industrial Placement",
    "graduate-programmes":   "Graduate",
    "spring-weeks":          "Spring Week",
    "insight-programmes":    "Event",
    "events":                "Event",
    "pre-uni":               "Event",
}

# the endpoint rejects calls without the app Origin, so it is always sent. The
# API scopes the whole feed to UK Tech already, so there is no re-filter by location
# or tech keyword here - the tab decides the type and insert_job's gate does the rest.
_API_HEADERS = {
    **HEADERS,
    "Accept": "application/json",
    "Origin": "https://app.the-trackr.com",
    "Referer": "https://app.the-trackr.com/",
}


def _iso_date(value) -> "str | None":
    """Return the YYYY-MM-DD slice of an ISO timestamp or None."""
    if isinstance(value, str) and len(value) >= 10 and value[4] == "-":
        return value[:10]
    return None


def _yes_no(value) -> "str | None":
    """Normalise the API's mixed booleans and labels to the app's text values.

    cv arrives as a real bool; coverLetter and writtenAnswers arrive as
    "Yes"/"No"/"Optional" strings; sponsorsVisa is a bool. The app stores all of
    them as text labels, so I map booleans and pass existing labels through.
    """
    if value is True:
        return "Yes"
    if value is False:
        return "No"
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _locations(value) -> str:
    """Join the locations array whether it holds strings or {name/city} dicts."""
    if not isinstance(value, list):
        return ""
    parts = []
    for item in value:
        if isinstance(item, str):
            parts.append(item)
        elif isinstance(item, dict):
            parts.append(item.get("name") or item.get("city") or "")
    return ", ".join(p for p in parts if p)


def _programmes(data) -> list:
    """The programme list from a response in either shape the API has used.

    It answered with a bare list until late 2026 and now wraps it as
    {"programmes": [...], "groups": [...]}. Reading only the old shape returned nothing
    for every tab, which silently emptied this source.
    """
    if isinstance(data, dict):
        data = data.get("programmes")
    return [p for p in data if isinstance(p, dict)] if isinstance(data, list) else []


_MONTHS = {m: i for i, m in enumerate(
    ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), start=1)}
# "26 Jan 26", "5 Oct 2026", "16 - 17 Apr", "22-23 Nov": the first day, the month and a year when given
_EVENT_DATE_RE = re.compile(
    r"^\s*(\d{1,2})(?:st|nd|rd|th)?(?:\s*-\s*\d{1,2}(?:st|nd|rd|th)?)?\s+([A-Za-z]{3})[A-Za-z]*\.?(?:\s+(\d{4}|\d{2}))?\s*$"
)


def _event_date(value, anchor: "str | None" = None, today: "date | None" = None) -> "str | None":
    """The day an event starts as YYYY-MM-DD, from the Trackr's free-text eventDate.

    A range gives its first day. When the text carries no year the event is taken to be the first
    such day on or after the anchor (the day applications opened or closed), since an event runs
    after its own sign-up; with no anchor it is the next such day from today. Anything that does
    not read as a day and a month returns None instead of a guess.
    """
    if not isinstance(value, str):
        return None
    if len(value) >= 10 and value[4] == "-":
        return _iso_date(value)
    m = _EVENT_DATE_RE.match(value)
    if not m:
        return None
    day, month = int(m.group(1)), _MONTHS.get(m.group(2).lower())
    if not month:
        return None
    try:
        if m.group(3):
            year = int(m.group(3))
            return date(year + 2000 if year < 100 else year, month, day).isoformat()
        start = date.fromisoformat(anchor) if anchor else (today or datetime.now(timezone.utc).date())
        candidate = date(start.year, month, day)
        if candidate < start:
            candidate = date(start.year + 1, month, day)
        return candidate.isoformat()
    except ValueError:
        return None


def _event_notes(prog: dict) -> str:
    """Who an event is for and how it runs, as one short line for the row's notes."""
    parts = []
    if isinstance(prog.get("eligibility"), str) and prog["eligibility"].strip():
        parts.append(f"Open to: {prog['eligibility'].strip()}")
    if isinstance(prog.get("format"), str) and prog["format"].strip():
        parts.append(f"Format: {prog['format'].strip()}")
    if isinstance(prog.get("eventDate"), str) and prog["eventDate"].strip():
        parts.append(f"Runs: {prog['eventDate'].strip()}")
    return ". ".join(parts)


# the Trackr's own division labels, as the dashboard names the same tabs
_DIVISION_CATEGORY = {
    "software engineering": "Software Engineering",
    "data science": "Data Science",
    "quantitative developer": "Quant Developer",
    "cyber security": "Cyber Security",
    "ai & machine learning": "AI and Machine Learning",
    "it": "IT",
    "devops & infrastructure": "DevOps and Infrastructure",
    "tech consulting": "Tech Consulting",
}


def _division_category(company: str, role: str, divisions) -> "str | None":
    """The dashboard tab the Trackr's own divisions name, when the title alone says nothing.

    The title rule stays in charge whenever it finds something specific (an accessibility role, a
    FAANG+ employer, "Embedded Intern"). Only a title that falls through to the Software
    Engineering catch-all ("Industrial Placement Programme 2027") takes the first division the
    Trackr files it under, unless the Trackr also files it under software engineering.
    """
    if detect_category(company, role) != "Software Engineering" or not isinstance(divisions, list):
        return None
    named = []
    for division in divisions:
        if not isinstance(division, str):
            continue
        # "Tech|Software Engineering|Back-end": the part after the industry is the division
        parts = [p.strip().lower() for p in division.split("|")]
        label = parts[1] if len(parts) > 1 and parts[0] == "tech" else parts[0]
        if label in _DIVISION_CATEGORY:
            named.append(_DIVISION_CATEGORY[label])
    if not named or "Software Engineering" in named:
        return None
    return named[0] if named[0] in CATEGORIES else None


def _seasons() -> "list[str]":
    """The current recruiting cycle and the next one.

    The Trackr labels a cycle by its intake year and keeps two live at once
    (verified July 2026: 2026 and 2027 both return data). Pulling the current
    year and the year after tracks the roll-over without a code change and the
    owner - a second year hunting a 2027 year-long placement - needs the later
    cycle as much as the current one.
    """
    year = datetime.now(timezone.utc).year
    return [str(year), str(year + 1)]


def fetch_programmes(season: str, type_slug: str) -> list:
    """GET one tab of one cycle as JSON or [] on any non-200 or error."""
    try:
        resp = SESSION.get(
            API,
            params={
                "region": "UK",
                "industry": "Tech",
                "season": season,
                "type": type_slug,
            },
            headers=_API_HEADERS,
            timeout=20,
        )
        if resp.status_code != 200:
            print(f"  Trackr {type_slug} {season}: HTTP {resp.status_code}")
            return []
        return _programmes(resp.json())
    except Exception as e:
        print(f"  Error Trackr {type_slug} {season}: {e}")
        return []


def _link(prog: dict) -> str:
    """The direct apply link first; the company careers site when the Trackr has no
    per-programme link yet. Both are real external pages - this is the fix for the
    company-name-only links."""
    return (prog.get("url") or (prog.get("company") or {}).get("careersSite") or "").strip()


def _role(prog: dict) -> str:
    return (prog.get("name") or "").strip()


def own_link(url: str, role: str, shared: bool) -> str:
    """A link that belongs to one programme only.

    Several programmes often point at one page: a company's careers site or one search page
    for its data and software internships. A row is found again by its link, so the programmes
    behind a shared link used to overwrite one another's title on every run and only the last
    one read was left. Each gets the page's address with its own title as the fragment, which
    opens the same page and is a different link per programme.
    """
    return f"{url}#{quote(role, safe='')}" if url and shared else url


def scrape_trackr_all(ctx) -> int:
    """Pull every UK Tech tab across the live cycles straight from the API."""
    print("\nScraping The Trackr (JSON API)...")
    # every tab is read before any row is stored, since a link is only known to be shared once
    # all the programmes that use it have been seen (an internship and a placement tab can both
    # point at the same page).
    batches = []
    roles_by_link = defaultdict(set)
    for season in _seasons():
        for type_slug, category in TYPE_TO_CATEGORY.items():
            programmes = fetch_programmes(season, type_slug)
            # the endpoint rate-limits a rapid burst (429 after ~6 fast calls),
            # so the tab requests are spaced out.
            time.sleep(2)
            if not programmes:
                continue
            batches.append((season, type_slug, category, programmes))
            for prog in programmes:
                if _link(prog) and _role(prog):
                    roles_by_link[_link(prog)].add(_role(prog).lower())

    total = 0
    for season, type_slug, category, programmes in batches:
        count = 0
        for prog in programmes:
            company_obj = prog.get("company") or {}
            company = (company_obj.get("name") or "").strip()
            role = _role(prog)
            if not company or not role:
                continue
            # senior or lead titles are never a student programme even when
            # the Trackr files one under an early-careers tab, so they are dropped
            # rather than store a role the owner cannot apply to.
            if _SENIOR_ROLE_RE.search(role):
                continue

            url = _link(prog)
            url = own_link(url, role, len(roles_by_link[url]) > 1)

            opening = _iso_date(prog.get("openingDate"))
            closing = _iso_date(prog.get("closingDate"))
            is_event = category in ("Event", "Spring Week")
            if insert_job(ctx, {
                "company":                company,
                "role":                   role,
                "type":                   category,
                "url":                    url,
                "source":                 "The Trackr",
                # every tab read here is the Trackr's UK Tech industry, so an event or spring
                # week is a technology one even when its title names no discipline
                "tech_feed":              True,
                "category":               _division_category(company, role, prog.get("divisions")),
                "event_date":             _event_date(prog.get("eventDate"), closing or opening) if is_event else None,
                "notes":                  _event_notes(prog) if is_event else "",
                "location":               _locations(prog.get("locations")),
                "housing_location":       company_obj.get("ukHousingLocation") or "",
                "opening_date":           opening,
                "deadline":               closing,
                "last_year_opening":      _iso_date(prog.get("lastYearOpening")),
                "cv_required":            _yes_no(prog.get("cv")),
                "cover_letter_required":  _yes_no(prog.get("coverLetter")),
                "written_answers":        _yes_no(prog.get("writtenAnswers")),
                "sponsors_visa":          _yes_no(company_obj.get("sponsorsVisa")),
            }):
                count += 1
        if count:
            print(f"  {type_slug} {season}: {count} new")
        total += count
    print(f"  The Trackr total: {total} new")
    return total


def run(ctx) -> int:
    # guard the call site because an uncaught error here would abort the whole
    # run - fetch_programmes already swallows per-request failures, but a bad
    # season loop or a JSON change should degrade to zero, not crash the scraper.
    try:
        n = scrape_trackr_all(ctx)
        record_stat(ctx, "The Trackr", n)
        return n
    except Exception as e:
        print(f"  Error The Trackr: {e}")
        record_stat(ctx, "The Trackr", 0, str(e))
        return 0
