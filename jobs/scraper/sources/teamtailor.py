"""Source: Teamtailor (public jobs feed).

Teamtailor is the hiring system many mid-size UK hardware and engineering employers use
(Pragmatic Semiconductor, Nordic Semiconductor, Ceres). Every careers site it hosts publishes
its open roles as one keyless RSS feed at /jobs.rss: title, link, publication date, the
department and each office with its city and country. The link is the role's own page on the
employer's careers site. The seeded list is in data/companies.py; the shared classifier does
the filtering and insert_job's gate keeps UK roles only.
"""
import html
import re
import time
from email.utils import parsedate_to_datetime

from ..budget import over_budget
from ..data.companies import TEAMTAILOR_COMPANIES
from ..db import insert_job
from ..detect import _strip_html, detect_cover_letter_required, detect_sponsors_visa
from ..filters import is_relevant, is_relevant_job, resolve_type
from ..http import HEADERS, SESSION
from ..stats import record_stat

_ITEM_RE = re.compile(r"<item>(.*?)</item>", re.S)
_LOCATION_RE = re.compile(r"<tt:location>(.*?)</tt:location>", re.S)
_WORK_MODES = {"onsite": "Onsite", "hybrid": "Hybrid", "remote": "Remote", "fully": "Remote"}


def _field(block: str, tag: str) -> str:
    m = re.search(rf"<{tag}>\s*(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?\s*</{tag}>", block, re.S)
    return html.unescape(m.group(1).strip()) if m else ""


def _published(value: str) -> "str | None":
    """An RSS pubDate ("Thu, 22 Oct 2026 07:40:14 +0100") as a plain date."""
    try:
        return parsedate_to_datetime(value).date().isoformat()
    except (TypeError, ValueError):
        return None


def parse_feed(xml: str) -> list[dict]:
    """The roles in one Teamtailor jobs feed as plain dicts.

    A role open at several offices lists each one; they are joined so a UK office among
    offices abroad still counts as a UK role.
    """
    jobs = []
    for block in _ITEM_RE.findall(xml or ""):
        places = []
        for loc in _LOCATION_RE.findall(block):
            city = _field(loc, "tt:city") or _field(loc, "tt:name")
            country = _field(loc, "tt:country")
            place = ", ".join(p for p in (city, country) if p)
            if place and place not in places:
                places.append(place)
        jobs.append({
            "title":       _field(block, "title"),
            "url":         _field(block, "link"),
            "location":    "; ".join(places),
            "department":  _field(block, "tt:department"),
            "opening":     _published(_field(block, "pubDate")),
            "work_mode":   _WORK_MODES.get(_field(block, "remoteStatus").lower(), ""),
            "description": _strip_html(_field(block, "description")),
        })
    return jobs


def scrape_teamtailor(ctx, slug: str, company_name: str) -> int:
    """Read one Teamtailor careers site's feed and keep the UK student tech roles."""
    count = 0
    try:
        resp = SESSION.get(f"https://{slug}.teamtailor.com/jobs.rss", headers=HEADERS, timeout=15)
        if resp.status_code != 200:
            print(f"  Teamtailor {company_name}: HTTP {resp.status_code}")
            return 0
        jobs = parse_feed(resp.text)
    except Exception as e:
        print(f"  Error Teamtailor {company_name}: {e}")
        return 0
    for job in jobs:
        title, location = job["title"], job["location"]
        if not title or not job["url"]:
            continue
        depts = [job["department"]] if job["department"] else None
        row = {
            "company":      company_name,
            "role":         title,
            "url":          job["url"],
            "location":     location,
            "work_mode":    job["work_mode"],
            "source":       "Teamtailor",
            "opening_date": job["opening"],
            "sponsors_visa":         detect_sponsors_visa(job["description"]),
            "cover_letter_required": detect_cover_letter_required(job["description"]),
            "description":  job["description"],
        }
        if is_relevant(title, company_name, location, depts):
            if insert_job(ctx, {**row, "type": resolve_type(title, dept_names=depts), "dept_names": depts}):
                count += 1
        elif is_relevant_job(title, company_name, location):
            if insert_job(ctx, {**row, "type": "Full-time Job"}):
                count += 1
    if count:
        print(f"  Added {count} from {company_name} (Teamtailor)")
    return count


def run(ctx) -> int:
    print("\n--- Teamtailor ---")
    total = 0
    for slug, name in TEAMTAILOR_COMPANIES:
        if over_budget(ctx):
            print("  [budget] skipping remaining Teamtailor companies")
            break
        total += scrape_teamtailor(ctx, slug, name)
        time.sleep(0.4)
    record_stat(ctx, "Teamtailor", total)
    return total
