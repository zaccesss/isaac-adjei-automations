"""Source: UKESF Scholarship Scheme (ukesf.org company pages).

The UK Electronics Skills Foundation pairs electronics undergraduates with employers: a
scholar is sponsored through the degree and works paid placements with that employer. Each
employer in the scheme has a public page that says where the placements are, what kind they
are (summer, 12 month), who may apply and whether it is taking applications. The site's
sitemap lists every page, no login is needed to read one and the robots file allows it.

A row is stored only while an employer's page offers its apply link and carries no closed
label, so outside the application window this source stores nothing. The pages are read twice
a week, not daily: there are over a hundred of them on a small site, the scheme opens once a
year and a sighting every few days is enough to keep a stored row from going stale.
Added December 2026; capped and guarded as a newer source.
"""
import html
import re
import time
from datetime import datetime, timezone

from ..budget import over_budget
from ..db import insert_job
from ..filters import passes_new_source_guard, resolve_type
from ..http import HEADERS, SESSION
from ..locations import is_uk
from ..stats import record_stat

SITEMAP = "https://www.ukesf.org/wp-sitemap-posts-company-1.xml"
# Monday and Thursday (UTC)
RUN_WEEKDAYS = {0, 3}
# one page a second and a half: polite to a small site, about three minutes for the whole scheme
PAUSE_SECONDS = 1.5
MAX_PAGES = 200
ROLE = "UKESF Electronics Scholarship Placement"

_PAGE_LINK_RE = re.compile(r"<loc>\s*(https://www\.ukesf\.org/company/[^<\s]+)\s*</loc>")
_NAME_RE = re.compile(r"<h1[^>]*>(.*?)</h1>", re.S)
_LABEL_RE = re.compile(r'<label class="alert-[a-z]+">(.*?)</label>', re.S)
_CARD_RE = re.compile(r"<h3>(.*?)</h3>\s*<p>(.*?)</p>", re.S)
_ANCHOR_RE = re.compile(r'<a\b[^>]*href="([^"]+)"[^>]*>(.*?)</a>', re.S)
_APPLY_RE = re.compile(r"apply for this (vacancy|scholarship)", re.I)
_CLOSED_RE = re.compile(r"not currently accepting|under review|closed|no longer", re.I)
_SITE_RE = re.compile(r"^(.*?)\s*\(([^)]+)\)\s*$")


def _text(fragment: str) -> str:
    """The words inside a piece of markup, with entities, bullets and spacing tidied."""
    words = html.unescape(re.sub(r"<[^>]+>", " ", fragment or "")).replace("•", "; ")
    return " ".join(words.split()).strip("; ")


def due_today(today=None) -> bool:
    """Whether the pages are read on this day."""
    return (today or datetime.now(timezone.utc)).weekday() in RUN_WEEKDAYS


def parse_sitemap(xml_text: str) -> list[str]:
    """Every employer page the sitemap lists, in its order and without repeats."""
    return list(dict.fromkeys(_PAGE_LINK_RE.findall(xml_text or "")))


def parse_company(page: str) -> dict:
    """One employer page as a plain dict: who, where, what kind of placement, who may apply and whether it is open."""
    heading = _text((_NAME_RE.search(page or "") or [None, ""])[1])
    # an employer with several sites has one page each: "AMD (Cambridge)"
    m = _SITE_RE.match(heading)
    name, site = (m.group(1), m.group(2)) if m else (heading, "")
    cards = {_text(k).lower(): _text(v) for k, v in _CARD_RE.findall(page or "")}
    labels = [_text(label) for label in _LABEL_RE.findall(page or "")]
    apply_link = ""
    for href, words in _ANCHOR_RE.findall(page or ""):
        if _APPLY_RE.search(_text(words)):
            apply_link = html.unescape(href)
            break
    return {
        "company":    name,
        "site":       site,
        "location":   cards.get("placement location", ""),
        "placements": cards.get("type of placements offered", ""),
        "notes":      cards.get("restrictions/notes", ""),
        "labels":     labels,
        # open means the page offers its apply link and says nothing to the contrary
        "open":       bool(apply_link) and not any(_CLOSED_RE.search(label) for label in labels),
    }


def role_for(site: str) -> str:
    """The row's title. The site is part of it so an employer's sites are separate rows."""
    return f"{ROLE} ({site})" if site else ROLE


def notes_for(company: dict) -> str:
    """What the page says about the placements and who may apply, kept with the row.

    The restrictions often carry the nationality or clearance rule ("Open only to British
    citizens"), which decides whether the scholarship can be applied for at all.
    """
    parts = ["UKESF Scholarship Scheme: sponsorship through the degree with paid placements."]
    if company.get("placements"):
        parts.append(f"Placements: {company['placements']}.")
    if company.get("notes"):
        parts.append(f"Restrictions: {company['notes']}.")
    return " ".join(parts)


def scrape_ukesf(ctx) -> int:
    resp = SESSION.get(SITEMAP, headers=HEADERS, timeout=20)
    if resp.status_code != 200:
        print(f"  UKESF sitemap: HTTP {resp.status_code}")
        return 0
    count = 0
    open_pages = 0
    for link in parse_sitemap(resp.text)[:MAX_PAGES]:
        if over_budget(ctx):
            print("  [budget] skipping remaining UKESF pages")
            break
        time.sleep(PAUSE_SECONDS)
        try:
            page = SESSION.get(link, headers=HEADERS, timeout=20)
        except Exception as e:
            print(f"  Error UKESF {link}: {type(e).__name__}")
            continue
        if page.status_code != 200:
            continue
        company = parse_company(page.text)
        if not company["company"] or not company["open"]:
            continue
        open_pages += 1
        role = role_for(company["site"])
        # every placement in the scheme is in the UK; a place the UK check does not know
        # ("Cumbernauld") is given its country so the guard reads it as one
        location = company["location"] or company["site"]
        if not is_uk(location):
            location = f"{location}, United Kingdom" if location else "United Kingdom"
        if not passes_new_source_guard(role, company["company"], location):
            continue
        if insert_job(ctx, {
            "company":  company["company"],
            "role":     role,
            "type":     resolve_type(role, fallback="Industrial Placement"),
            "url":      link,
            "location": location,
            "notes":    notes_for(company),
            "source":   "UKESF",
            "cap_key":  "UKESF",
        }):
            count += 1
    print(f"  UKESF: {open_pages} employers taking applications, {count} new")
    return count


def run(ctx) -> int:
    print("\n--- UKESF Scholarship Scheme ---")
    if not due_today():
        print("  read on Mondays and Thursdays only - skipped today")
        return 0
    try:
        n = scrape_ukesf(ctx)
        record_stat(ctx, "UKESF", n)
        return n
    except Exception as e:
        print(f"  Error UKESF: {e}")
        record_stat(ctx, "UKESF", 0, str(e))
        return 0
