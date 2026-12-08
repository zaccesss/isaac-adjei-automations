"""Source: smartrecruiters."""

import time
from ..db import insert_job
from ..filters import resolve_type, is_relevant
from ..http import HEADERS
from ..budget import over_budget
from ..data.companies import SMARTRECRUITERS_COMPANIES
from ..stats import record_stat
from ..http import SESSION

# ─── SMARTRECRUITERS ─────────────────────────────────────────────────────────

# a tenant's UK roles are read in full, up to this many pages of 100. The API returns a large employer's
# roles in no useful order, so the first page alone held mostly roles abroad (Assystem lists over a
# thousand, three hundred of them in the UK).
UK_PAGES = 5


def _location(job: dict) -> str:
    """The city, with the country spelt out for a UK role so the gate needs no list of UK towns."""
    loc = job.get("location") or {}
    city, country = loc.get("city", "") or "", (loc.get("country", "") or "").lower()
    if country == "gb":
        return f"{city}, UK" if city else "UK"
    # try city first then country as a fallback because many employers set city not country.
    return city or loc.get("country", "") or ""


def fetch_postings(company_id: str, company_name: str) -> list[dict]:
    """A tenant's postings: every UK one first, then the first page of all of them for roles abroad."""
    base = f"https://api.smartrecruiters.com/v1/companies/{company_id}/postings"
    postings, seen = [], set()

    def read(params: dict) -> int:
        resp = SESSION.get(base, params=params, headers=HEADERS, timeout=15)
        if resp.status_code != 200:
            print(f"  SmartRecruiters {company_name}: HTTP {resp.status_code}")
            return 0
        data = resp.json()
        for job in data.get("content", []):
            if job.get("id") not in seen:
                seen.add(job.get("id"))
                postings.append(job)
        return int(data.get("totalFound") or 0)

    for page in range(UK_PAGES):
        total = read({"limit": 100, "offset": page * 100, "country": "gb"})
        if total <= (page + 1) * 100:
            break
        time.sleep(0.3)
    # the first page with no country filter, as before: student roles abroad are kept for the Abroad tab
    read({"limit": 100})
    return postings


def scrape_smartrecruiters(
    ctx, company_id: str, company_name: str
) -> int:
    """SmartRecruiters public API - used by KPMG, Vodafone and others.

    I use the v1 postings endpoint with limit=100 because SmartRecruiters
    defaults to a smaller page size and many large employers have hundreds
    of open roles.
    """
    count = 0
    try:
        for job in fetch_postings(company_id, company_name):
            title = job.get("name", "")
            location = _location(job)
            # construct the URL from company_id and job_id because
            # SmartRecruiters does not always include a direct link in
            # the API response.
            job_url = (
                f"https://jobs.smartrecruiters.com"
                f"/{company_id}/{job.get('id', '')}"
            )

            if not is_relevant(title, company_name, location):
                continue

            if insert_job(ctx, {
                "company":  company_name,
                "role":     title,
                "type":     resolve_type(title),
                "url":      job_url,
                "location": location,
                "source":   "SmartRecruiters",
            }):
                count += 1

        time.sleep(0.5)
    except Exception as e:
        print(f"  Error SmartRecruiters {company_name}: {e}")
    return count


def run(ctx) -> int:
    print("\n--- SmartRecruiters ---")
    total = 0
    for company_id, name in SMARTRECRUITERS_COMPANIES:
        if over_budget(ctx):
            print("  [budget] skipping remaining SmartRecruiters companies")
            break
        n = scrape_smartrecruiters(ctx, company_id, name)
        if n:
            print(f"  {name}: {n}")
        total += n
    record_stat(ctx, "SmartRecruiters", total)
    return total
