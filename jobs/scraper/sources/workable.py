"""Source: Workable (public widget API).

Workable hosts the small UK deep-tech startups - defence AI, satcom terminals,
power electronics - that never post on the big boards. Its careers widget is
backed by a public JSON endpoint that needs no key: one GET per company returns
every published job with its title, department, employment type and location,
plus the specific application URL. I read the seeded company list and keep only
UK student tech roles with the shared classifier.
"""
import time

from .. import config
from ..budget import over_budget
from ..data.companies import WORKABLE_COMPANIES
from ..db import insert_job
from ..filters import is_relevant, is_relevant_job, passes_new_source_guard, resolve_type
from ..http import HEADERS, SESSION
from ..stats import record_stat


def _location(job: dict) -> str:
    """Build a readable location from the widget's split fields."""
    parts = [job.get("city") or "", job.get("country") or ""]
    loc = ", ".join(p for p in parts if p)
    if not loc and job.get("telecommuting"):
        loc = "Remote"
    return loc


# the widget endpoint allows only a handful of requests a minute from one address and answers the rest
# with 429. A limited tenant is tried once more after a pause and tenants are spaced out, so the ones
# late in the list are read on the same night instead of being skipped every run.
RETRY_AFTER_SECONDS = 20
TENANT_GAP_SECONDS = 2.5


def _get(url: str):
    resp = SESSION.get(
        url,
        params={"details": "false"},
        headers={**HEADERS, "Accept": "application/json"},
        timeout=15,
    )
    if resp.status_code == 429:
        time.sleep(RETRY_AFTER_SECONDS)
        resp = SESSION.get(
            url,
            params={"details": "false"},
            headers={**HEADERS, "Accept": "application/json"},
            timeout=15,
        )
    return resp


def scrape_workable(ctx, slug: str, company_name: str) -> int:
    """Read one Workable tenant's published jobs and keep the UK student tech roles."""
    url = f"https://apply.workable.com/api/v1/widget/accounts/{slug}"
    count = 0
    try:
        resp = _get(url)
        if resp.status_code != 200:
            print(f"  Workable {company_name}: HTTP {resp.status_code}")
            return 0
        jobs = resp.json().get("jobs", [])
    except Exception as e:
        print(f"  Error Workable {company_name}: {e}")
        return 0
    for job in jobs:
        title = job.get("title", "")
        location = _location(job)
        job_url = job.get("url") or job.get("application_url") or ""
        depts = [job.get("department", "")] if job.get("department") else None
        # the newer, capped employers keep UK student electronics and computing roles only
        if company_name in config.MAX_NEW_PER_SOURCE:
            if passes_new_source_guard(title, company_name, location, None, depts):
                if insert_job(ctx, {
                    "company":  company_name,
                    "role":     title,
                    "type":     resolve_type(title, dept_names=depts),
                    "dept_names": depts,
                    "url":      job_url,
                    "location": location,
                    "source":   "Workable",
                    "cap_key":  company_name,
                }):
                    count += 1
            continue
        if is_relevant(title, company_name, location, depts):
            if insert_job(ctx, {
                "company":  company_name,
                "role":     title,
                "type":     resolve_type(title, dept_names=depts),
                "dept_names": depts,
                "url":      job_url,
                "location": location,
                "source":   "Workable",
            }):
                count += 1
        elif is_relevant_job(title, company_name, location):
            if insert_job(ctx, {
                "company":  company_name,
                "role":     title,
                "type":     "Full-time Job",
                "url":      job_url,
                "location": location,
                "source":   "Workable",
            }):
                count += 1
    if count:
        print(f"  Added {count} from {company_name} (Workable)")
    return count


def run(ctx) -> int:
    print("\n--- Workable ---")
    total = 0
    for slug, name in WORKABLE_COMPANIES:
        if over_budget(ctx):
            print("  [budget] skipping remaining Workable companies")
            break
        total += scrape_workable(ctx, slug, name)
        time.sleep(TENANT_GAP_SECONDS)
    record_stat(ctx, "Workable", total)
    return total
