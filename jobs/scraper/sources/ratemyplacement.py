"""Source: RateMyPlacement (embedded JSON).

RateMyPlacement (part of the Higher In platform) is a placements and internships
board that server-renders its results and embeds the whole page of jobs as JSON
in a `window.__RMP_SEARCH_RESULTS_INITIAL_STATE__` assignment. No browser is
needed: I request the search route, read that JSON and page through it.

The board mixes every discipline, so I pull the job types that matter for a
placement year, an internship or an insight scheme and filter each page down to
genuine tech roles with the shared classifier. The links point straight at the
individual role on higherin.com, which is exactly the direct per-role link the
careers-page-only Trackr rows lack - this is a source of specific apply links,
not landing pages.

The board moved to higherin.com in late 2026 and each job type became a route of
its own (/search-jobs/placements). The old ?type= query on the old host is now
ignored and answers with the whole board, so every slug used to return the same
1,900 rows and stamp them with whichever type was asked for first.
"""
import json
import re
import time
from datetime import datetime

from ..db import insert_job
from ..filters import _NON_TECH_ROLE_RE, _SENIOR_ROLE_RE, _has_tech_keyword, event_is_relevant
from ..http import HEADERS, SESSION
from ..locations import normalize_location
from ..stats import record_stat

BASE = "https://higherin.com/search-jobs"

# the embedded state is a single JSON object assigned before the closing script
# tag; capturing up to that tag stops a later inline script swallowing it.
_STATE_RE = re.compile(
    r"window\.__RMP_SEARCH_RESULTS_INITIAL_STATE__\s*=\s*(\{.*?\})\s*</script>",
    re.S,
)
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}")
# early in the cycle the board is mostly "Register Your Interest - <role>"
# pre-registration listings. Those are worth keeping (registering early is the
# right move for a placement year), but the prefix clutters the stored title and
# blunts the tech filter, so it is stripped and the real role underneath is classified.
# the class names the hyphen and both longer dashes by code point, since boards type any of the three.
_PREREG_PREFIX_RE = re.compile(r"^register your interest\s*[-\u2013\u2014:]\s*", re.I)

# (route, the type the app files it under, how the board's own jobTypeName starts). Each route is a
# job type the server really filters by (checked December 2026: placements 435 rows, internships 156,
# insights 66, insight days 5). The jobTypeName check is the safety net: if a route ever stops
# filtering again, rows of another type are dropped instead of being stamped with this one. Graduate
# schemes are left to the Trackr, which already covers them.
TYPE_ROUTES = [
    ("placements",  "Industrial Placement", "placement"),
    ("internships", "Internship",           "internship"),
    ("insights",    "Spring Week",          "insight"),
    ("insight-day", "Event",                "insight day"),
]
# the types that are events and insight schemes, kept by the event rule instead of a title word
_EVENT_TYPES = {"Spring Week", "Event"}
_ORDINAL_RE = re.compile(r"(\d+)(?:st|nd|rd|th)\b", re.I)
_LONG_DATE_RE = re.compile(r"(\d{1,2})\s+([A-Za-z]{3,9})\b(?:.*?\b(20\d\d)\b)?")


def _parse_date(value, default_year: "int | None" = None) -> "str | None":
    """An ISO date from the forms the board uses; None for "Ongoing" and anything else unreadable.

    It sends "2027-04-14", "23/03/2027", "31st December 2026" and, for the day a scheme starts,
    "Monday 28 June - Friday 2 July 2027" (the first day counts, the year is the one at the end).
    """
    if not isinstance(value, str) or not value.strip():
        return None
    v = value.strip()
    if _ISO_DATE_RE.match(v):
        return v[:10]
    m = re.match(r"^(\d{2})/(\d{2})/(\d{4})$", v)
    if m:
        return f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
    m = _LONG_DATE_RE.search(_ORDINAL_RE.sub(r"\1", v))
    if not m:
        return None
    year = m.group(3) or (str(default_year) if default_year else None)
    if not year:
        return None
    for fmt in ("%d %B %Y", "%d %b %Y"):
        try:
            return datetime.strptime(f"{m.group(1)} {m.group(2)} {year}", fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def start_day(value, deadline: "str | None") -> "str | None":
    """The day a scheme starts. A day the board gives with its year is taken as written.

    Only a day with no year of its own takes the deadline's year and a scheme cannot start
    before its own applications close, so one of those that lands earlier is the next year's.
    """
    stated = _parse_date(value)
    if stated or not deadline:
        return stated
    guessed = _parse_date(value, int(deadline[:4]))
    if guessed and guessed < deadline:
        guessed = f"{int(guessed[:4]) + 1}{guessed[4:]}"
    return guessed


def _first_location(names: str) -> str:
    """Return the first city from RateMyPlacement's comma-joined location list."""
    if not names:
        return ""
    return names.split(",")[0].strip()


def _clean_deadline(value) -> "str | None":
    """Return an ISO date deadline or None - the feed often has no deadline ("Ongoing")."""
    return _parse_date(value)


def fetch_page(route: str, page: int) -> "tuple[list, int]":
    """Return (jobs, last_page) for one page of a job-type route or ([], 1) on failure."""
    try:
        resp = SESSION.get(
            f"{BASE}/{route}",
            params={"page": page},
            headers=HEADERS,
            timeout=20,
        )
        if resp.status_code != 200:
            print(f"  RateMyPlacement {route} p{page}: HTTP {resp.status_code}")
            return [], 1
        m = _STATE_RE.search(resp.text)
        if not m:
            return [], 1
        data = json.loads(m.group(1))
        jobs = data.get("data") or []
        last = (
            (data.get("meta") or {}).get("pagination", {}).get("lastPage", 1)
        )
        return jobs, int(last or 1)
    except Exception as e:
        print(f"  Error RateMyPlacement {route} p{page}: {e}")
        return [], 1


def keeps(role: str, company: str, job_type: str) -> bool:
    """Whether one listing on this all-discipline board is a tech role worth a row.

    A placement or internship needs a tech word in its title and no commercial one. The job type
    already says it is a student role, so no intern word is needed the way the ATS sources need one.
    An insight scheme or insight day is judged as an event: its title or its employer has to be
    technology or engineering, which is what keeps the law firms' vacation schemes out.
    """
    if _SENIOR_ROLE_RE.search(role):
        return False
    if job_type in _EVENT_TYPES:
        return event_is_relevant(role, company)
    return _has_tech_keyword(role.lower()) and not _NON_TECH_ROLE_RE.search(role)


def scrape_ratemyplacement(ctx) -> int:
    """Pull every tech placement, internship, insight scheme and insight day on the board."""
    print("\nScraping RateMyPlacement...")
    total = 0
    for route, job_type, type_prefix in TYPE_ROUTES:
        count = 0
        first_jobs, last_page = fetch_page(route, 1)
        # cap the page walk at the reported last page so a change in the
        # response can never spin this into an unbounded loop.
        for page in range(1, min(last_page, 40) + 1):
            jobs = first_jobs if page == 1 else fetch_page(route, page)[0]
            if not jobs:
                break
            for job in jobs:
                role = _PREREG_PREFIX_RE.sub("", (job.get("jobTitle") or "").strip()).strip()
                company = (job.get("companyName") or "").strip()
                if not role or not company:
                    continue
                if not (job.get("jobTypeName") or "").strip().lower().startswith(type_prefix):
                    continue
                if not keeps(role, company, job_type):
                    continue
                deadline = _clean_deadline(job.get("deadline"))
                starts = start_day(job.get("employmentStartDate"), deadline)
                if insert_job(ctx, {
                    "company":      company,
                    "role":         role,
                    "type":         job_type,
                    "url":          (job.get("url") or "").strip(),
                    "location":     normalize_location(
                        _first_location(job.get("jobLocationNames", ""))
                    ),
                    "deadline":     deadline,
                    # for an insight scheme the start date is the day it runs
                    "event_date":   starts if job_type in _EVENT_TYPES else None,
                    "salary_range": (job.get("salary") or "").strip(),
                    "source":       "RateMyPlacement",
                }):
                    count += 1
            time.sleep(0.5)
        if count:
            print(f"  {route}: {count} new")
        total += count
    print(f"  RateMyPlacement total: {total} new")
    return total


def run(ctx) -> int:
    print("\n--- RateMyPlacement ---")
    try:
        n = scrape_ratemyplacement(ctx)
        record_stat(ctx, "RateMyPlacement", n)
        return n
    except Exception as e:
        print(f"  Error RateMyPlacement: {e}")
        record_stat(ctx, "RateMyPlacement", 0, str(e))
        return 0
