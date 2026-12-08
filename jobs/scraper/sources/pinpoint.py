"""Source: Pinpoint (public postings feed).

Pinpoint is the hiring system several UK public-sector technology consultancies and research
bodies use (Made Tech, Zaizi, Connected Places Catapult). Every careers site it hosts publishes
its open roles as one keyless JSON document at /postings.json: title, the role's own page,
location, department, pay when the employer shows it and the closing date. The seeded list is
in data/companies.py; the shared classifier does the filtering and insert_job's gate keeps UK
roles only.
"""
import html
import time

from ..budget import over_budget
from ..data.companies import PINPOINT_COMPANIES
from ..db import insert_job
from ..detect import _strip_html, detect_cover_letter_required, detect_sponsors_visa
from ..filters import is_relevant, is_relevant_job, resolve_type
from ..http import HEADERS, SESSION
from ..stats import record_stat

_WORK_MODES = {"hybrid": "Hybrid", "remote": "Remote", "onsite": "Onsite", "on_site": "Onsite"}


def parse_postings(payload: dict) -> list[dict]:
    """The roles in one postings document as plain dicts."""
    jobs = []
    for post in (payload or {}).get("data") or []:
        if not isinstance(post, dict):
            continue
        location = post.get("location") or {}
        department = ((post.get("job") or {}).get("department") or {}).get("name") or ""
        # pay is sent only when the employer has chosen to show it
        pay = post.get("compensation") if post.get("compensation_visible") else ""
        text = " ".join(_strip_html(post.get(k) or "") for k in
                        ("description", "key_responsibilities", "skills_knowledge_expertise"))
        jobs.append({
            "title":       (post.get("title") or "").strip(),
            "url":         (post.get("url") or "").strip(),
            "location":    (location.get("name") or "").strip(),
            "department":  department.strip(),
            "deadline":    (post.get("deadline_at") or "")[:10] or None,
            "salary":      (pay or "").strip(),
            "work_mode":   _WORK_MODES.get((post.get("workplace_type") or "").lower(), ""),
            "description": " ".join(html.unescape(text).split()),
        })
    return jobs


def scrape_pinpoint(ctx, slug: str, company_name: str) -> int:
    """Read one Pinpoint careers site's postings and keep the UK student tech roles."""
    count = 0
    try:
        resp = SESSION.get(
            f"https://{slug}.pinpointhq.com/postings.json",
            headers={**HEADERS, "Accept": "application/json"},
            timeout=15,
        )
        if resp.status_code != 200:
            print(f"  Pinpoint {company_name}: HTTP {resp.status_code}")
            return 0
        jobs = parse_postings(resp.json())
    except Exception as e:
        print(f"  Error Pinpoint {company_name}: {e}")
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
            "source":       "Pinpoint",
            "deadline":     job["deadline"],
            "salary_range": job["salary"],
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
        print(f"  Added {count} from {company_name} (Pinpoint)")
    return count


def run(ctx) -> int:
    print("\n--- Pinpoint ---")
    total = 0
    for slug, name in PINPOINT_COMPANIES:
        if over_budget(ctx):
            print("  [budget] skipping remaining Pinpoint companies")
            break
        total += scrape_pinpoint(ctx, slug, name)
        time.sleep(0.4)
    record_stat(ctx, "Pinpoint", total)
    return total
