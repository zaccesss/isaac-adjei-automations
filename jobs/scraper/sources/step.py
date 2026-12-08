"""Source: Step (step.org.uk opportunity search).

Step places students and graduates with small and medium UK firms that do not run a careers
site of their own. Its opportunity search is a plain server-rendered page: each listing is one
article with the title, pay, the county and the kind of role (Internship, Sandwich Placement,
Permanent) and a link to the listing's own page. No login is needed to read it and the site's
robots file allows it. Step does not name the employer until a candidate applies, so every row
is filed under Step itself. Added December 2026; capped and guarded as a newer source.
"""
import html
import re
import time

from ..budget import over_budget
from ..db import insert_job
from ..filters import passes_new_source_guard, resolve_type
from ..http import HEADERS, SESSION
from ..stats import record_stat

BASE = "https://www.step.org.uk"
SEARCH = f"{BASE}/opportunity-search/"
COMPANY = "Step"
# the search has run to two pages; the limit only stops a change in the page from looping
MAX_PAGES = 10
# a pause between pages: this is a small site and nothing here is urgent
PAUSE_SECONDS = 2.0
NOTE = "Advertised by Step for a small or medium UK firm. Step names the employer during the application."

_ARTICLE_RE = re.compile(r'<article class="job">(.*?)</article>', re.S)
_TITLE_RE = re.compile(r"<h2[^>]*>(.*?)</h2>", re.S)
_SALARY_RE = re.compile(r'<p class="salary">(.*?)</p>', re.S)
_PLACE_RE = re.compile(r'<p class="location">(.*?)</p>', re.S)
_LINK_RE = re.compile(r'<a href="(/job/\d+/[^"#?]*)"')
_PAGE_RE = re.compile(r"[?&]thepage=(\d+)")
_PAY_RE = re.compile(r"£\s*([\d,.]+)\s+to\s+([\d,.]+)\s+per\s+(\w+)", re.I)


def _text(fragment: str) -> str:
    """The words inside a piece of markup, with entities decoded and spacing tidied."""
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment or "")).split())


def pay_text(value: str) -> str:
    """Step's pay line as one tidy phrase; empty when the listing gives no figures ("£ to per")."""
    m = _PAY_RE.search(value or "")
    if not m:
        return ""
    try:
        low, high = (round(float(n.replace(",", ""))) for n in m.group(1, 2))
    except ValueError:
        return ""
    if low <= 0 and high <= 0:
        return ""
    low, high = min(low, high) or high, max(low, high)
    amount = f"£{low:,}" if low == high else f"£{low:,} to £{high:,}"
    return f"{amount} per {m.group(3).lower()}"


def parse_listings(page: str) -> list[dict]:
    """The listings on one search page as plain dicts: title, link, county, kind of role and pay."""
    jobs = []
    for block in _ARTICLE_RE.findall(page or ""):
        title, link = _TITLE_RE.search(block), _LINK_RE.search(block)
        if not title or not link:
            continue
        place = _text((_PLACE_RE.search(block) or [None, ""])[1])
        # the county and the kind of role share one line: "Lincolnshire | Internship"
        county, _, kind = (part.strip() for part in place.partition("|"))
        salary = _SALARY_RE.search(block)
        jobs.append({
            "title":    _text(title.group(1)),
            "url":      BASE + link.group(1),
            "location": county,
            "kind":     kind.strip(" |"),
            "salary":   pay_text(_text(salary.group(1)) if salary else ""),
        })
    return jobs


def last_page(page: str) -> int:
    """The highest page number the search links to, never beyond MAX_PAGES."""
    numbers = [int(n) for n in _PAGE_RE.findall(page or "")]
    return min(max(numbers, default=1), MAX_PAGES)


def uk_location(county: str) -> str:
    """Step lists UK roles only and gives a county or "UK wide", so the country is added for the UK check."""
    county = (county or "").strip()
    if not county or county.lower() == "uk wide":
        return "United Kingdom"
    return f"{county}, United Kingdom"


def scrape_step(ctx) -> int:
    count = 0
    pages = 1
    page_no = 1
    while page_no <= pages:
        if over_budget(ctx):
            print("  [budget] skipping remaining Step pages")
            break
        resp = SESSION.get(SEARCH, params={"thepage": page_no}, headers=HEADERS, timeout=20)
        if resp.status_code != 200:
            print(f"  Step page {page_no}: HTTP {resp.status_code}")
            break
        if page_no == 1:
            pages = last_page(resp.text)
        jobs = parse_listings(resp.text)
        if not jobs:
            break
        for job in jobs:
            location = uk_location(job["location"])
            # the kind of role stands in for a department, so a "Sandwich Placement" whose title
            # names no student word still reads as a student role
            kinds = [job["kind"]] if job["kind"] else None
            if not passes_new_source_guard(job["title"], COMPANY, location, None, kinds):
                continue
            if insert_job(ctx, {
                "company":      COMPANY,
                "role":         job["title"],
                "type":         resolve_type(job["title"], dept_names=kinds),
                "dept_names":   kinds,
                "url":          job["url"],
                "location":     location,
                "salary_range": job["salary"],
                "notes":        NOTE,
                "source":       "Step",
                "cap_key":      "Step",
            }):
                count += 1
        page_no += 1
        if page_no <= pages:
            time.sleep(PAUSE_SECONDS)
    if count:
        print(f"  Added {count} from Step")
    return count


def run(ctx) -> int:
    print("\n--- Step ---")
    try:
        n = scrape_step(ctx)
        record_stat(ctx, "Step", n)
        return n
    except Exception as e:
        print(f"  Error Step: {e}")
        record_stat(ctx, "Step", 0, str(e))
        return 0
