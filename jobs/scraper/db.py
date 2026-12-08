"""Supabase access: dedupe keys, existing-row loading, the insert-or-refresh upsert and the freshness stamp.

Three rules hold on every write path here. A row that has been verified against the employer's own
advert (verified_at set) is locked: it is stamped as seen and archived once closed, nothing else. A
row the owner has progressed (any status but scraped) is never changed. A refresh of a scraped row
writes what the source itself states and fills a judgement field only while nothing is stored.
"""

import os
import re

from . import config
from datetime import datetime, timedelta, timezone
from .ai import _ai_fill
from .dates import CYCLE_CUTOFF, JOB_CUTOFF, is_date_relevant
from .filters import (
    CATEGORIES, _NON_TECH_ROLE_RE, _has_tech_keyword, department_type, detect_category,
    event_is_relevant, infer_type, is_event_row, is_student_role,
)
from .http import is_url_alive
from .locations import is_abroad, is_uk, normalize_location
from .roles import classify, in_cycle

# boards send the work mode in their own spelling ("hybrid", "on-site", "ONSITE"), which the app then counts as
# different modes. Every row is saved with one label per mode; anything unrecognised is kept as sent.
_WORK_MODES = {
    "hybrid": "Hybrid", "remote": "Remote", "onsite": "Onsite", "on-site": "Onsite", "on_site": "Onsite",
    "on site": "Onsite", "in-office": "Onsite", "in office": "Onsite", "office": "Onsite",
}


def normalize_work_mode(value: str | None) -> str:
    text = (value or "").strip()
    return _WORK_MODES.get(text.lower(), text)



# ─── DEDUPLICATION ──────────────────────────────────────────────────────────

def dedupe_key(company: str, role: str, url: str = "") -> str:
    # prefer URL-based deduplication so the same job posting scraped from
    # two different sources is never inserted twice. Trailing slashes are stripped
    # because the same URL can appear with and without one.
    if url and url.startswith("http"):
        # normalise both Greenhouse URL domains to the old format so rows
        # inserted before the domain change (boards.greenhouse.io) and rows
        # inserted after (job-boards.greenhouse.io) hash to the same key and
        # never trigger a 23505 unique constraint violation.
        url = url.replace("job-boards.greenhouse.io", "boards.greenhouse.io")
        raw = url.strip().rstrip("/")
    else:
        # fall back to company+role when there is no URL. Both fields are lower-cased and
        # stripped so "Google" and "google" hash identically.
        # the employer's cleaned name, so "Barclays" and "Barclays Bank Plc" are one company
        raw = f"{company_key(company)}|{re.sub(r'[^a-z0-9]+', ' ', role.lower()).strip()}"
    # the normalised text is the key itself. Keys only live in memory and are rebuilt from the table each run, so there is
    # nothing to hash: a plain string compares exactly, cannot collide and is not sensitive data being run through a hash.
    return raw


# boards and aggregators: their links point at their own posting page, not the
# employer's application page, so a direct ATS or company link always beats one.
_AGGREGATOR_RE = re.compile(
    r"linkedin\.com|milkround\.com|totaljobs\.com|studentjob\.co\.uk|"
    r"e4s\.co\.uk|targetjobs\.co\.uk|prospects\.ac\.uk|gradcracker\.com|"
    r"brightnetwork\.co\.uk|ratemyplacement\.co\.uk|higherin\.com|reed\.co\.uk|adzuna|"
    r"jooble|jobicy\.com|remotive\.(?:com|io)|arbeitnow\.com|indeed\.com",
    re.I,
)


def url_rank(url: str) -> int:
    """2 for a direct company or ATS link, 1 for a board or aggregator page, 0 for none.

    Used to decide which link a job keeps when two sources carry the same role
    under different URLs: the one that lands on the employer's own application
    page wins over one that lands on a board's posting page.
    """
    if not url or not url.startswith("http"):
        return 0
    return 1 if _AGGREGATOR_RE.search(url) else 2


# the fields a model or a keyword rule may have decided rather than the source: the category, the CV and
# cover letter answers, sponsorship, pay, work mode and the two dates. A refresh fills one of these only
# while the stored value is empty, so yesterday's answer is never replaced by today's guess.
JUDGEMENT_FIELDS = (
    "category", "cv_required", "cover_letter_required", "sponsors_visa", "salary_range", "work_mode",
    "deadline", "opening_date",
)
_BASE_COLUMNS = "id,company,role,url,status,source,archived,last_scraped_at," + ",".join(JUDGEMENT_FIELDS)
# the verification columns
_LOCK_COLUMNS = "verified_at,employer_url,duplicate_of,advert_open,event_date"
# how long a scraped row may go unseen before it is archived as stale
STALE_DAYS = 14

# rows the scraper did not find: boards read by hand and anything an agent or an import added. No
# board the scraper reads lists them, so going unseen says nothing about them. The hand-read boards
# are named in OUTSIDE_SOURCES (a comma-separated list), read on each call so a run always uses the
# current value.
_OUTSIDE_PREFIXES = ("agent:", "import:")


def _outside_sources() -> set:
    return {name.strip().lower() for name in os.environ.get("OUTSIDE_SOURCES", "").split(",") if name.strip()}


def is_outside_source(source) -> bool:
    """True when a row's source says it did not come from the scraper."""
    text = (source or "").strip().lower()
    return text in _outside_sources() or text.startswith(_OUTSIDE_PREFIXES)


def _today() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def _stale_cutoff() -> str:
    return (datetime.now(timezone.utc) - timedelta(days=STALE_DAYS)).isoformat()


def _has_closed(row: dict) -> bool:
    """True when a stored row's advert has closed: its deadline has passed or a check found it closed."""
    deadline = row.get("deadline")
    return bool(deadline and str(deadline)[:10] < _today()) or row.get("advert_open") is False


def _restorable(row: dict) -> bool:
    """True for an archived row that only archive_stale can have hidden, so a new sighting brings it back.

    That is a scraped, unverified row from a scraper source that is still open and whose last
    sighting, as read before this run wrote anything, is older than the staleness window. A row
    archived by hand while it was still listed has a recent sighting and stays archived.
    """
    if not row.get("archived") or row.get("status", "scraped") != "scraped" or row.get("verified"):
        return False
    if _has_closed(row) or is_outside_source(row.get("source")):
        return False
    last_seen = row.get("last_seen")
    return bool(last_seen) and str(last_seen) < _stale_cutoff()


def _missing_column(error: Exception) -> bool:
    """True when the database says a selected column does not exist (a table from before the verification columns)."""
    text = str(error).lower()
    return "42703" in text or ("does not exist" in text and "column" in text)


def _remember_row(ctx, r: dict) -> None:
    """Record one stored row in the run context: its keys, its link and whether it is locked."""
    company, role = r.get("company") or "", r.get("role") or ""
    url = r.get("url") or ""
    key = dedupe_key(company, role, url)
    bare = dedupe_key(company, role, "")
    verified = bool(r.get("verified_at"))
    row = {
        "id": r.get("id"),
        "status": r.get("status") or "scraped",
        "source": r.get("source") or "",
        "archived": bool(r.get("archived")),
        "verified": verified,
        "duplicate_of": r.get("duplicate_of"),
        "empty": {f for f in JUDGEMENT_FIELDS if r.get(f) in (None, "")},
        # read before this run writes anything, so the unarchive pass can still tell a row hidden
        # for going unseen from one hidden by hand
        "last_seen": r.get("last_scraped_at"),
        "deadline": r.get("deadline"),
        "opening_date": r.get("opening_date"),
        "event_date": r.get("event_date"),
        "advert_open": r.get("advert_open"),
    }
    scraped = row["status"] == "scraped"
    # a scraped row whose advert has closed is last cycle's: it no longer speaks for its company
    # and role, so the same title under a new link is a new advert and gets a row of its own
    spent = scraped and _has_closed(row)
    if spent:
        ctx.closed_bare_keys.add(bare)
    if url or not spent:
        ctx.existing_keys.add(key)
    if row["id"]:
        ctx.rows_by_id[row["id"]] = row
    if r.get("duplicate_of"):
        ctx.second_sources.setdefault(r["duplicate_of"], set()).add(row["source"])
    if verified:
        # how this row is stamped as seen: by its link or, when it has none, by id
        ref = {"url": url, "id": r.get("id")}
        if url:
            ctx.verified_keys[key] = ref
        # the company and role stand for the verified row only while its advert is open. Once
        # it has closed, the same title under a new link is next cycle's advert. A verified row
        # hidden by hand while still open keeps its title, so no twin appears beside it.
        if not _has_closed(row):
            ctx.verified_keys[bare] = ref
        for link in (url, r.get("employer_url") or ""):
            if link:
                ctx.verified_links[link] = ref
    if not url:
        return
    # remember which URLs already exist so insert_job updates them in place rather than skipping.
    ctx.existing_urls.add(url)
    ctx.rows_by_url[url] = row
    # and the best link already stored per company+role, so the same job
    # arriving from another source under a different URL is recognised
    # instead of inserted again. A second listing never stands in for the row it points at; a
    # verified row is matched by the lock instead and a closed row stands for nothing.
    if not r.get("duplicate_of") and not verified and not spent and \
            url_rank(url) > url_rank(ctx.url_by_bare_key.get(bare, "")):
        ctx.url_by_bare_key[bare] = url


def _load_rows(ctx, columns: str) -> None:
    for start in range(0, 200_000, 1000):
        res = ctx.supabase.table("applications").select(columns).range(start, start + 999).execute()
        rows = res.data or []
        for r in rows:
            _remember_row(ctx, r)
        if len(rows) < 1000:
            break


def load_existing_keys(ctx) -> None:
    # load all existing keys at the start of each run so every insert check
    # is an O(1) set lookup rather than a DB query per row. PostgREST caps a
    # single response at 1000 rows and this table passed that long ago, so the
    # read pages in batches - a bare select silently stopped at the first 1000,
    # which made every older row look brand new on every run (a wasted liveness
    # check and AI call each, saved only by the 23505 fallback).
    try:
        try:
            _load_rows(ctx, f"{_BASE_COLUMNS},{_LOCK_COLUMNS}")
        except Exception as e:
            if not _missing_column(e):
                raise
            # a table from before the verification columns: nothing can be verified yet, so the run
            # carries on without the lock filters instead of failing every write on a missing column
            print("Note: the verification columns are not in the table yet - running without the lock.")
            ctx.has_lock_columns = False
            _load_rows(ctx, _BASE_COLUMNS)
        # every place the map has already pinned in Great Britain counts as UK, which covers the
        # towns no fixed list can (Fleet, Bracknell's villages, a business park's own name)
        for start in range(0, 50_000, 1000):
            res = ctx.supabase.table("location_geocodes").select("location,country_code").not_.is_(
                "country_code", "null"
            ).range(start, start + 999).execute()
            places = res.data or []
            for r in places:
                key = (r.get("location") or "").strip().lower()
                (ctx.uk_places if r.get("country_code") == "GB" else ctx.abroad_places).add(key)
            if len(places) < 1000:
                break
        if not ctx.existing_keys:
            # warn here because an empty result on a populated DB usually
            # means RLS is blocking the SELECT - the upsert below will still
            # prevent duplicates at the DB level so this is non-fatal.
            print("WARNING: 0 existing rows loaded - RLS may be blocking reads. Continuing with upsert deduplication.")
    except Exception as e:
        # log and continue rather than crashing - the upsert strategy means
        # no duplicates are created even if this pre-load fails. The lock still holds without
        # the pre-load: every write below filters on verified_at in the database itself.
        print(f"Warning: could not load existing keys: {e}")


# ─── INSERT ─────────────────────────────────────────────────────────────────



# columns the scraper owns and may write to an existing scraped row. Everything else (status, notes,
# starred, applied_date) is user-owned and is NEVER touched on an update. Within these, the
# JUDGEMENT_FIELDS above are filled only while empty; the rest are what the source itself states
# (title, place, link source, advert text) and are refreshed on every run.
SCRAPER_FIELDS = {
    "company", "role", "type", "location", "deadline", "opening_date",
    "salary_range", "work_mode", "source", "sponsors_visa", "category", "last_scraped_at",
    "last_year_opening", "housing_location", "cv_required", "cover_letter_required",
    "written_answers", "abroad", "description", "event_date",
}


def _cover_letter_label(v):
    # scrapers pass True/False/None (or occasionally a string); the app stores the text labels
    # "Yes"/"No"/"Optional", so normalise to that rather than a Python bool that becomes "true".
    if v is True:
        return "Yes"
    if v is False:
        return "No"
    if isinstance(v, str) and v.strip():
        return v
    return None


# the kinds of role kept for the Abroad tab when they are outside the UK
STUDENT_KINDS = {"internship", "placement", "insight", "graduate"}

# boards that list UK roles only, so a listing with no location from them is still a UK role
UK_ONLY_BOARDS = {
    "Gradcracker", "TARGETjobs", "Milkround", "RateMyPlacement", "Prospects", "Bright Network",
    "The Trackr", "StudentJob", "E4S", "Reed", "Adzuna", "Jooble", "Step", "UKESF",
}
# a title that names a country or city abroad outranks a London location field
_TITLE_ABROAD = re.compile(
    r"\b(united states|usa|u\.s\.|new york|san francisco|seattle|boston|chicago|texas|california|canada|"
    r"toronto|vancouver|australia|sydney|melbourne|ireland|dublin|india|bangalore|singapore|hong kong|"
    r"germany|berlin|munich|france|paris|netherlands|amsterdam|spain|madrid|switzerland|zurich|poland|"
    r"warsaw|japan|tokyo|china|shanghai|brazil|sao paulo|mexico|dubai)\b",
    re.IGNORECASE,
)
_TITLE_UK = re.compile(r"\b(uk|united kingdom|london|england|scotland|wales|northern ireland|glasgow|edinburgh|manchester|belfast)\b", re.IGNORECASE)


def company_key(company: str) -> str:
    """An employer's name without case, punctuation or endings: "Barclays Bank Plc" is "barclays"."""
    name = re.sub(r"[^a-z0-9 ]+", " ", (company or "").lower())
    name = re.sub(r"\b(plc|ltd|limited|llp|llc|inc|corp|corporation|group|holdings|company|co|the|uk|ireland|"
                  r"bank|international|technologies|technology|semiconductors|industries|lp|l p)\b", " ", name)
    return re.sub(r"\s+", " ", name).strip()


def salary_text(job: dict) -> str:
    """A tidy annual salary from a source's own minimum and maximum; its own text when it has one.

    Figures under 5,000 are daily or hourly rates the boards do not label, so they are left out.
    """
    if job.get("salary_range"):
        return job["salary_range"]
    vals = []
    for k in ("salary_min", "salary_max"):
        try:
            v = float(job.get(k) or 0)
        except (TypeError, ValueError):
            v = 0
        if v >= 5000:
            vals.append(round(v))
    if not vals:
        return ""
    lo, hi = min(vals), max(vals)
    return f"£{lo:,}" if lo == hi else f"£{lo:,} to £{hi:,}"


def plain_date(value):
    """An ISO date from the forms sources use (2026-10-08, 2026-10-08T... and 08/10/2026)."""
    if not value:
        return None
    v = str(value).strip()
    m = re.match(r"^(\d{2})/(\d{2})/(\d{4})$", v)
    if m:
        return f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
    return v[:10] if re.match(r"^\d{4}-\d{2}-\d{2}", v) else None


def gate(job: dict, uk_places=frozenset(), abroad_places=frozenset()):
    """The reason a role is kept off the dashboard; None when it may be stored.

    The same rules Vitafolio applies: no apprenticeships, nothing outside the recruitment cycle
    and UK roles only. A blank location is trusted only from a UK-only board.
    """
    role = job.get("role", "")
    if is_event_row(role, job.get("type") or ""):
        # an event, insight day or spring week seldom names a discipline in its title, so it is
        # judged by the employer and the feed as well as the title
        if not event_is_relevant(role, job.get("company", ""), bool(job.get("tech_feed"))):
            return "not a tech or engineering role"
    elif _NON_TECH_ROLE_RE.search(role):
        return "not a tech or engineering role"
    elif not job.get("tech_feed") and not _has_tech_keyword(role.lower()):
        # a feed that lists technology programmes only ("Industrial Placement Programme 2027" on the
        # Trackr's UK Tech tabs) needs no technology word in the title; every other source does
        return "not a tech or engineering role"
    if classify(role) == "apprenticeship":
        return "apprenticeship"
    if not in_cycle(role):
        return "outside the cycle"
    location = job.get("location") or ""
    title_abroad = _TITLE_ABROAD.search(re.sub(r"northern ireland", " ", role, flags=re.IGNORECASE))
    if title_abroad and not _TITLE_UK.search(role):
        location = title_abroad.group(0)
    known_uk = location.strip().lower() in uk_places
    if is_uk(location) or known_uk or (not location.strip() and job.get("source") in UK_ONLY_BOARDS):
        return None
    # abroad needs positive evidence: a country, a state code, a known foreign city or a place the
    # map has already pinned outside the UK
    if is_abroad(location) or location.strip().lower() in abroad_places:
        return "abroad" if classify(role) in STUDENT_KINDS else "outside the UK"
    # a remote or region label, a "2 Locations" placeholder or a place with no evidence either way
    # (Belgrade, Hanoi, Montevideo) stays off rather than being guessed into the UK
    return "outside the UK"


def cap_reached(ctx, job: dict) -> bool:
    """True when the job's capped source has already inserted its quota of new rows this run.

    Only jobs carrying a cap_key with a number set are capped; None and every other source are unlimited.
    """
    cap_key = job.get("cap_key")
    limit = config.MAX_NEW_PER_SOURCE.get(cap_key) if cap_key else None
    if limit is None:
        return False
    return ctx.new_by_cap.get(cap_key, 0) >= limit


def _count_capped_insert(ctx, job: dict) -> None:
    cap_key = job.get("cap_key")
    if cap_key:
        ctx.new_by_cap[cap_key] = ctx.new_by_cap.get(cap_key, 0) + 1


def _unlocked(ctx, query):
    """Narrow a write to rows that have not been verified. The filter runs in the database, so the lock
    holds even for a row the pre-load never saw."""
    return query.is_("verified_at", "null") if ctx.has_lock_columns else query


def _verified_match(ctx, url: str, key: str, bare_key: str):
    """How to stamp the verified row this listing belongs to; None when it belongs to no verified row.

    A listing is a verified row's when it carries that row's own link. A link stored on a
    different, unverified row is that row's own listing, even when a verified row recorded the same
    address as the employer's link: the stored row is refreshed as itself and the verified row is
    stamped as seen beside it. After that, the employer's link a verification recorded or the
    same company and role as a live verified row is the same advert on another board.
    """
    own = ctx.rows_by_url.get(url) if url else None
    if own and own.get("verified"):
        return ctx.verified_links.get(url) or {"url": url, "id": own.get("id")}
    if url and url in ctx.existing_urls:
        return None
    if url and url in ctx.verified_links:
        return ctx.verified_links[url]
    return ctx.verified_keys.get(key) or ctx.verified_keys.get(bare_key)


def _stamp(ctx, ref: dict) -> None:
    if ref.get("url"):
        ctx.seen_urls.add(ref["url"])
    elif ref.get("id"):
        ctx.seen_ids.add(ref["id"])


def _fill_url(ctx, job: dict, url: str) -> None:
    """Give the matching url-less scraped row its link. Progressed and verified rows are left out."""
    if config.DRY_RUN:
        ctx.dry_run_actions.append(("fill-url", job["company"], job["role"]))
        print(f"  [dry run] would fill url for {job['company']} | {job['role']}")
        return
    try:
        _unlocked(ctx, ctx.supabase.table("applications").update({"url": url}).eq(
            "company", job["company"]
        ).eq("role", job["role"]).eq("status", "scraped").is_("url", "null")).execute()
    except Exception as e:
        print(f"  ~ url fill failed {job['company']}: {type(e).__name__}")


def _build_record(ctx, job: dict, url: str) -> dict:
    record = {
        "company":  job["company"],
        "role":     job["role"],
        "type":     job.get("type") or "Internship",
        # use "scraped" so auto-discovered roles can be filtered from ones
        # added by hand in the app.
        "status":       "scraped",
        "url":          url or None,
        "location":     normalize_location(job.get("location", "")),
        "notes":        job.get("notes", ""),
        # leave applied_date as None because scraped roles have not been
        # applied to yet - they sit in "scraped" status until someone pursues them.
        "applied_date": None,
        "deadline":     plain_date(job.get("deadline")),
        "opening_date": plain_date(job.get("opening_date")),
        "last_year_opening": job.get("last_year_opening"),
        "housing_location":  normalize_location(job.get("housing_location", "")) or None,
        "salary_range": salary_text(job),
        "work_mode":    normalize_work_mode(job.get("work_mode")),
        "source":       job.get("source", ""),
        # default starred to False; interesting roles are starred by hand later.
        "starred":      False,
        "last_scraped_at": datetime.now(timezone.utc).isoformat(),
        "sponsors_visa": job.get("sponsors_visa", None),
        # the category read from the advert wins when it is one of the dashboard's tabs; the title
        # rule is the fallback for a row that had no advert text to read
        "category":     job["category"] if job.get("category") in CATEGORIES
                        else detect_category(job["company"], job["role"]),
        # the app stores these as the text labels "Yes"/"No"/"Optional", so the scraper writes matching
        # strings rather than a Python bool that PostgREST would coerce to "true".
        "cv_required":            _cover_letter_label(job.get("cv_required")) or "Yes",
        "cover_letter_required":  _cover_letter_label(job.get("cover_letter_required")),
        "written_answers":        job.get("written_answers"),
        "abroad":       bool(job.get("abroad")),
        # the advert as the source gives it, capped so one row never carries a whole careers site
        "description":  (job.get("description") or "")[:20000] or None,
    }
    # the day an event or spring week runs. The column arrived with the verification columns, so a
    # table from before them is not sent a field it does not have.
    if ctx.has_lock_columns:
        record["event_date"] = plain_date(job.get("event_date"))
    return record


def _refresh_patch(ctx, record: dict, job: dict, url: str, known: bool = True) -> dict:
    """What a refresh may write to an existing scraped row.

    Only scraper-owned columns and never an empty value over a stored one. A judgement field is
    included only while the stored value is empty; when the stored row is not known (a conflict
    the pre-load missed) none of them is. The one exception is a date from a source that carries
    no advert text: no model ever read that row, so its dates are the source's own and a moved
    deadline must still reach the dashboard.
    """
    row = ctx.rows_by_url.get(url) if known else None
    empty = row["empty"] if row else set()
    source_dates = not job.get("description")
    # the source label of a row an import or an agent added is what keeps it out of the stale
    # sweep, so a board that also lists it never relabels it; nor is a row relabelled unseen
    keep_source = row is None or is_outside_source(row.get("source"))
    patch = {}
    for k, v in record.items():
        if k not in SCRAPER_FIELDS or v in (None, "", []):
            continue
        if k == "source" and keep_source:
            continue
        if k in JUDGEMENT_FIELDS and k not in empty:
            if not (source_dates and k in ("deadline", "opening_date")):
                continue
        patch[k] = v
    return patch


# one advert on Adzuna keeps its number while the tracking part of its link changes per request
_ADZUNA_AD_RE = re.compile(r"adzuna\.[a-z.]+/(?:jobs/)?(?:land/ad|details)/(\d+)", re.I)


def _same_listing(url: str, prev_url: str) -> bool:
    """True when two different links are one listing on one site whose address changed shape.

    A page link that gained or lost a fragment (the Trackr gives each programme on a shared
    careers page its own fragment) and an Adzuna advert with the same number under different
    tracking parameters. The stored link is moved in place instead of becoming a second listing.
    """
    if url.split("#", 1)[0] == prev_url.split("#", 1)[0]:
        return True
    a, b = _ADZUNA_AD_RE.search(url), _ADZUNA_AD_RE.search(prev_url)
    return bool(a and b and a.group(1) == b.group(1))


def _move_link(ctx, job: dict, url: str, prev_url: str, bare_key: str, key: str) -> bool:
    """Give a stored scraped row its listing's new address. False when the row was left as it is."""
    kept = ctx.rows_by_url.get(prev_url) or {}
    if kept.get("status", "scraped") != "scraped":
        ctx.seen_urls.add(prev_url)
        return False
    if config.DRY_RUN:
        ctx.dry_run_actions.append(("move-url", job["company"], job["role"]))
        print(f"  [dry run] would move the link for {job['company']} | {job['role']}")
    else:
        try:
            moved = _unlocked(ctx, ctx.supabase.table("applications").update({"url": url}).eq(
                "url", prev_url
            ).eq("status", "scraped")).execute()
        except Exception as e:
            print(f"  ~ link move failed {job['company']}: {type(e).__name__}")
            ctx.seen_urls.add(prev_url)
            return False
        if not (moved.data or []):
            # verified or progressed since the pre-load: left exactly as it is
            ctx.seen_urls.add(prev_url)
            return False
    if prev_url in ctx.rows_by_url:
        ctx.rows_by_url[url] = ctx.rows_by_url.pop(prev_url)
    ctx.existing_urls.discard(prev_url)
    ctx.existing_urls.add(url)
    ctx.existing_keys.add(key)
    ctx.url_by_bare_key[bare_key] = url
    for alerted in ctx.new_jobs:
        if alerted.get("url") == prev_url:
            alerted["url"] = url
    return True


def _pass_dates_to_kept(ctx, kept_id, record: dict, job: dict) -> None:
    """Let a second listing keep the dates of the row it points at up to date.

    Every later sighting of a second listing lands on its own hidden row, so without this the
    row the dashboard shows would keep the dates it was first stored with and be archived on a
    closing date the employer has since moved. A date is filled while the kept row has none. A
    closing date is also moved later when the source states it itself (no advert text a model
    could have read it from), never earlier, so two boards that disagree cannot flip it each run.
    """
    kept = ctx.rows_by_id.get(kept_id) if kept_id else None
    if not kept or kept.get("status", "scraped") != "scraped" or kept.get("verified"):
        return
    patch = {}
    for field in ("deadline", "opening_date", "event_date"):
        value = record.get(field)
        if not value:
            continue
        stored_value = kept.get(field)
        if not stored_value:
            patch[field] = value
        elif field == "deadline" and not job.get("description") and value > str(stored_value)[:10]:
            patch[field] = value
    if not patch:
        return
    if config.DRY_RUN:
        ctx.dry_run_actions.append(("update-kept", job["company"], job["role"]))
        return
    try:
        res = _unlocked(ctx, ctx.supabase.table("applications").update(patch).eq(
            "id", kept_id
        ).eq("status", "scraped")).execute()
    except Exception as e:
        print(f"  ~ kept row not updated for {job['company']}: {type(e).__name__}")
        return
    if res.data or []:
        kept.update(patch)
        kept["empty"] = set(kept.get("empty") or ()) - set(patch)


def _second_listing(ctx, job: dict, url: str, prev_url: str, bare_key: str, key: str) -> bool:
    """The same company and role as a stored row, under a different link: one role, two listings.

    One row is kept and shown. The more direct link (url_rank) becomes its url and the other
    listing is stored as a row of its own with duplicate_of pointing at the kept row, so the
    dashboard folds the two together. The second listing is never counted or alerted as a new
    job. A row the owner has progressed is never changed and never gains a second listing.
    """
    kept = ctx.rows_by_url.get(prev_url) or {}
    if kept.get("status", "scraped") != "scraped":
        ctx.seen_urls.add(prev_url)
        return False
    kept_id = kept.get("id")
    upgrade = url_rank(url) > url_rank(prev_url)

    if not kept_id or not ctx.has_lock_columns:
        # the kept row's id or the duplicate_of column is not available, so the listing cannot be
        # stored against it: the link is upgraded in place or the row is only marked as seen
        if upgrade:
            if config.DRY_RUN:
                ctx.dry_run_actions.append(("upgrade-url", job["company"], job["role"]))
                print(f"  [dry run] would upgrade url for {job['company']} | {job['role']}")
            else:
                try:
                    _unlocked(ctx, ctx.supabase.table("applications").update({"url": url}).eq(
                        "url", prev_url
                    ).eq("status", "scraped")).execute()
                except Exception as e:
                    print(f"  ~ url upgrade failed {job['company']}: {type(e).__name__}")
            ctx.url_by_bare_key[bare_key] = url
            ctx.existing_keys.add(key)
            ctx.existing_urls.add(url)
            ctx.seen_urls.add(url)
        else:
            ctx.seen_urls.add(prev_url)
        return False

    record = _build_record(ctx, job, url)
    record["duplicate_of"] = kept_id
    record["archived"] = False
    # the kept row carries the advert text; a second copy on every other listing of the same role
    # would only grow the table
    record["description"] = None
    if config.DRY_RUN:
        if upgrade:
            ctx.dry_run_actions.append(("upgrade-url", job["company"], job["role"]))
        ctx.dry_run_actions.append(("duplicate", job["company"], job["role"]))
        print(f"  [dry run] would store a second listing for {job['company']} | {job['role']} {url}")
    elif upgrade:
        # the new link is the more direct one: it moves onto the kept row and the old link becomes
        # the second listing. The kept row changes first, since two rows cannot share a link.
        try:
            new_source = record["source"] or kept.get("source") or ""
            if is_outside_source(kept.get("source")):
                new_source = kept.get("source")
            moved = _unlocked(ctx, ctx.supabase.table("applications").update(
                {"url": url, "source": new_source}
            ).eq("id", kept_id).eq("status", "scraped")).execute()
        except Exception as e:
            print(f"  ~ url upgrade failed {job['company']}: {type(e).__name__}")
            ctx.seen_urls.add(prev_url)
            return False
        if not (moved.data or []):
            # verified or progressed since the pre-load: left exactly as it is
            ctx.seen_urls.add(prev_url)
            return False
        # a role first seen earlier in this run is still waiting in the alert with the board's
        # link: the alert carries the link the row now has
        for alerted in ctx.new_jobs:
            if alerted.get("url") == prev_url:
                alerted["url"] = url
                alerted["source"] = new_source
        record["url"] = prev_url
        record["source"] = kept.get("source") or ""
        try:
            ctx.supabase.table("applications").insert(record).execute()
        except Exception as e:
            print(f"  ~ second listing not stored for {job['company']}: {type(e).__name__}")
    else:
        try:
            ctx.supabase.table("applications").insert(record).execute()
        except Exception as e:
            print(f"  ~ second listing not stored for {job['company']}: {type(e).__name__}")

    # the kept row takes the dates this listing states, under the rules of a refresh
    _pass_dates_to_kept(ctx, kept_id, _build_record(ctx, job, url), job)
    second = {"id": None, "status": "scraped", "source": record["source"], "archived": False,
              "verified": False, "duplicate_of": kept_id, "empty": set()}
    ctx.second_sources.setdefault(kept_id, set()).add(record["source"])
    if upgrade:
        if not config.DRY_RUN:
            kept["source"] = new_source
        ctx.rows_by_url[url] = kept
        ctx.rows_by_url[prev_url] = second
        ctx.url_by_bare_key[bare_key] = url
    else:
        ctx.rows_by_url[url] = second
    ctx.existing_keys.add(key)
    ctx.existing_urls.add(url)
    # both listings were seen today, so the kept row stays fresh whichever board it came from
    ctx.seen_urls.add(url)
    ctx.seen_urls.add(prev_url)
    return False


def insert_job(ctx, job: dict) -> bool:
    reason = gate(job, ctx.uk_places, ctx.abroad_places)
    job["abroad"] = reason == "abroad"
    # the tab comes from the title; a role that is a student role only through its department takes
    # the department's type and only a UK student board may call an untitled role an internship
    titled = infer_type(job["role"], default="")
    depts = job.get("dept_names")
    if titled:
        job["type"] = titled
    elif depts and is_student_role(job["role"], depts):
        job["type"] = department_type(depts)
    elif job.get("source") not in UK_ONLY_BOARDS:
        job["type"] = "Full-time Job"
    if reason == "abroad":
        reason = None
    if reason:
        ctx.gate_rejects[reason] = ctx.gate_rejects.get(reason, 0) + 1
        return False
    # the date cutoff differs by type (both sit at Jan 2026 this season)
    cutoff = JOB_CUTOFF if job.get("type") == "Full-time Job" else CYCLE_CUTOFF
    if not is_date_relevant(job.get("deadline"), cutoff):
        return False
    # an event that has already run is not worth a row
    event_day = plain_date(job.get("event_date"))
    if event_day and event_day < datetime.now(timezone.utc).date().isoformat():
        ctx.gate_rejects["event already run"] = ctx.gate_rejects.get("event already run", 0) + 1
        return False

    url = (job.get("url", "") or "").strip()
    # a link is stored and later shown as a link on the dashboard and in the alert, so anything
    # that is not a web address (a script link from an employer-written feed, a bare path) is
    # refused here, once, for every source
    if url and not re.match(r"https?://", url, re.I):
        ctx.gate_rejects["not a web link"] = ctx.gate_rejects.get("not a web link", 0) + 1
        return False
    key = dedupe_key(job["company"], job["role"], url)
    bare_key = dedupe_key(job["company"], job["role"], "")

    # the lock. A listing that belongs to a verified row is stamped as seen and nothing else: no
    # refresh, no link fill or upgrade, no second listing and no insert beside it.
    locked = _verified_match(ctx, url, key, bare_key)
    if locked is not None:
        _stamp(ctx, locked)
        ctx.locked_skips += 1
        return False
    # an unverified row's own link that a verified row also recorded as the employer's: the
    # stored row is refreshed below as itself and the verified row counts as seen too
    if url and url in ctx.verified_links:
        _stamp(ctx, ctx.verified_links[url])

    # the same company and role as a row that has closed, under a link the table has never held:
    # a new advert unless this listing says it has closed as well (a board still showing last
    # cycle's advert), which is not worth a row
    if bare_key in ctx.closed_bare_keys and url not in ctx.existing_urls:
        listed_deadline = plain_date(job.get("deadline"))
        if listed_deadline and listed_deadline < _today():
            ctx.gate_rejects["already closed"] = ctx.gate_rejects.get("already closed", 0) + 1
            return False

    # the same company and role already stored under another link
    prev_url = ctx.url_by_bare_key.get(bare_key, "") if url and key not in ctx.existing_keys else ""
    if prev_url == url:
        prev_url = ""
    same_listing = bool(prev_url) and _same_listing(url, prev_url)
    if prev_url:
        kept = ctx.rows_by_url.get(prev_url) or {}
        # a row archived by hand stays hidden and gains no visible twin: it is only marked as seen
        if kept.get("archived") and not _restorable(kept):
            ctx.seen_urls.add(prev_url)
            return False
        # one second listing per source for each kept row. A board that gives one posting a new
        # link on every visit (a repost under a new number, a tracking link) would otherwise
        # store a row a run, each after a liveness check, with no cap to stop it.
        if not same_listing and url_rank(url) <= url_rank(prev_url) and kept.get("id") and \
                kept.get("status", "scraped") == "scraped" and \
                (job.get("source") or "") in ctx.second_sources.get(kept["id"], ()):
            ctx.seen_urls.add(prev_url)
            _pass_dates_to_kept(ctx, kept["id"], _build_record(ctx, job, url), job)
            return False

    # a capped source that is full skips a role the table has never seen before any
    # liveness check or AI call is spent on it; a known URL or company+role still
    # takes the refresh paths below.
    if cap_reached(ctx, job) and url not in ctx.existing_urls and \
            key not in ctx.existing_keys and \
            bare_key not in ctx.existing_keys and \
            bare_key not in ctx.url_by_bare_key:
        ctx.gate_rejects["over its source cap"] = ctx.gate_rejects.get("over its source cap", 0) + 1
        return False
    # skip dead links before touching the DB, but only for genuinely new URLs.
    # re-HEAD-checking the thousands of already-stored URLs every run was the main
    # thing eating the time budget and a known URL is never deleted even if it
    # 404s now, so that check was wasted work.
    if url and url not in ctx.existing_urls and not is_url_alive(url):
        return False

    # an existing url-less row with this company and role gets its URL filled in
    # place instead of gaining a linked lookalike: a fallback URL changes the
    # url-based key, so the plain key match below would never see the old row.
    if url and key not in ctx.existing_keys:
        if bare_key in ctx.existing_keys and url not in ctx.existing_urls:
            _fill_url(ctx, job, url)
            ctx.existing_keys.add(key)
            ctx.existing_urls.add(url)
            ctx.seen_urls.add(url)
            return False

    # the same company+role stored under a different link is the same posting
    # seen through another source - a board, LinkedIn and the employer's ATS
    # each carry their own URL for one job. It is never shown as a second job.
    if prev_url:
        if not same_listing:
            return _second_listing(ctx, job, url, prev_url, bare_key, key)
        # the listing's own address changed shape: the stored row moves to it and is then
        # refreshed below like any known link
        if not _move_link(ctx, job, url, prev_url, bare_key, key):
            return False

    # known URL -> refresh the scraper-owned fields in place. Nothing is deleted or duplicated.
    # status/notes/starred/applied_date stay exactly as they were left in the app.
    if url and url in ctx.existing_urls:
        row = ctx.rows_by_url.get(url) or {}
        ctx.seen_urls.add(url)
        # a second listing keeps the row it points at fresh too, its dates included
        if row.get("duplicate_of"):
            ctx.seen_ids.add(row["duplicate_of"])
            if row.get("status", "scraped") == "scraped":
                _pass_dates_to_kept(ctx, row["duplicate_of"], _build_record(ctx, job, url), job)
        # a row the owner has progressed keeps every field exactly as it is
        if row.get("status", "scraped") != "scraped":
            return False
        if config.DRY_RUN:
            ctx.dry_run_actions.append(("update", job["company"], job["role"]))
            print(f"  [dry run] would update {job['company']} | {job['role']}")
        else:
            patch = _refresh_patch(ctx, _build_record(ctx, job, url), job, url)
            try:
                _unlocked(ctx, ctx.supabase.table("applications").update(patch).eq(
                    "url", url
                ).eq("status", "scraped")).execute()
            except Exception as e:
                print(f"  ~ update failed {job['company']}: {e}")
        return False

    # URL-less duplicate already seen this run (no DB unique constraint protects these).
    if key in ctx.existing_keys:
        if url:
            ctx.seen_urls.add(url)
            # a row inserted back when this job carried no URL sits linkless forever
            # otherwise (the update path matches by URL, which it does not have).
            # fill the URL onto the matching url-less scraped row; user-owned fields
            # stay untouched and progressed rows are excluded by status.
            if url not in ctx.existing_urls:
                _fill_url(ctx, job, url)
                ctx.existing_urls.add(url)
        return False

    if cap_reached(ctx, job):
        ctx.gate_rejects["over its source cap"] = ctx.gate_rejects.get("over its source cap", 0) + 1
        return False

    # a genuinely new role with advert text: let the model pick the tab and fill what the source left
    # empty (bounded by AI_BUDGET, never overriding a source value or touching user-owned columns). It
    # runs here, after every path that ends without a new row, so no call is spent on a known role.
    if url and job.get("description"):
        _ai_fill(ctx, job)

    record = _build_record(ctx, job, url)

    if config.DRY_RUN:
        ctx.existing_keys.add(key)
        if url:
            ctx.existing_urls.add(url)
            ctx.seen_urls.add(url)
            if url_rank(url) > url_rank(ctx.url_by_bare_key.get(bare_key, "")):
                ctx.url_by_bare_key[bare_key] = url
        if record.get("type") != "Full-time Job":
            ctx.new_jobs.append(job)
        _count_capped_insert(ctx, job)
        ctx.dry_run_actions.append(("insert", job["company"], job["role"]))
        print(f"  [dry run] would insert {job['company']} | {job['role']} {url}")
        return True

    try:
        # a genuinely new row. Plain insert (not upsert-ignore) so a pre-load miss does not silently
        # drop the refresh - the 23505 path below turns a surprise URL conflict into a field update.
        res = ctx.supabase.table("applications").insert(record).execute()
        ctx.existing_keys.add(key)
        if url:
            ctx.existing_urls.add(url)
            ctx.seen_urls.add(url)
            new_id = ((getattr(res, "data", None) or [{}])[0] or {}).get("id")
            new_row = {"id": new_id, "status": "scraped", "source": record["source"],
                       "archived": False, "verified": False, "duplicate_of": None, "empty": set(),
                       "deadline": record.get("deadline"), "opening_date": record.get("opening_date"),
                       "event_date": record.get("event_date"), "last_seen": None, "advert_open": None}
            ctx.rows_by_url[url] = new_row
            if new_id:
                ctx.rows_by_id[new_id] = new_row
            if url_rank(url) > url_rank(ctx.url_by_bare_key.get(bare_key, "")):
                ctx.url_by_bare_key[bare_key] = url
        if record.get("type") != "Full-time Job":
            ctx.new_jobs.append(job)
        _count_capped_insert(ctx, job)
        print(f"  + {job['company']} | {job['role']} {url}")
        return True
    except Exception as e:
        # 23505 = the URL already exists but the pre-load missed it (e.g. an RLS hiccup). Refresh the
        # source's own fields instead of dropping the row on the floor. The stored row is unknown here,
        # so no judgement field is sent and the database filters keep a verified or progressed row out.
        if url and "23505" in str(e):
            try:
                _unlocked(ctx, ctx.supabase.table("applications").update(
                    _refresh_patch(ctx, record, job, url, known=False)
                ).eq("url", url).eq("status", "scraped")).execute()
            except Exception:
                pass
            ctx.existing_urls.add(url)
            ctx.seen_urls.add(url)
            return False
        print(f"  ! Failed to insert {job['company']}: {type(e).__name__}")
        return False


def _archive_ids(ctx, ids: list, narrow) -> int:
    """Archive the given rows in batches. narrow adds the sweep's own filters, so a row that changed
    since it was read (seen again, verified, progressed) is left alone by the database itself."""
    done = 0
    for i in range(0, len(ids), 100):
        res = narrow(ctx.supabase.table("applications").update({"archived": True}).in_(
            "id", ids[i:i + 100]
        ).eq("status", "scraped").eq("archived", False)).execute()
        done += len(res.data or [])
    return done


def _sweep_candidates(ctx, narrow) -> list:
    """The ids a sweep may archive: scraped, unarchived rows passing narrow, minus rows from outside the scraper.

    The source is read and judged here, not in the filter, because the rule (two named boards
    and two prefixes, with empty and missing sources still swept) is clearer and safer in code
    than as a negated pattern in a query string.
    """
    ids = []
    for start in range(0, 200_000, 1000):
        res = narrow(ctx.supabase.table("applications").select("id,source").eq(
            "status", "scraped").eq("archived", False)).order("id").range(start, start + 999).execute()
        rows = res.data or []
        ids += [r["id"] for r in rows if r.get("id") and not is_outside_source(r.get("source"))]
        if len(rows) < 1000:
            break
    return ids


def archive_stale(ctx) -> None:
    """Archive scraped roles that have closed or that no scrape has seen for 14 days.

    Archiving hides a row without deleting it. Rows that have been worked on (any status other
    than scraped) are never touched. Three sweeps run:

    - unseen for 14 days: unverified rows the scraper itself found. A verified row may hold a link
      no board carries and a row from a board read by hand, an agent or an import was never
      on a board the scraper reads, so going unseen says nothing about either.
    - past its deadline: every scraped row, verified or not and whatever its source. This is the
      one way a verified row or a row from outside the scraper is archived by date.
    - found closed by a check of the advert (advert_open false): rows the scraper found, verified
      or not. Rows from outside the scraper wait for their deadline.
    """
    if config.DRY_RUN:
        print("[dry run] would archive stale and closed scraped roles.")
        return
    cutoff = _stale_cutoff()
    today = _today()
    try:
        def unseen(q):
            return _unlocked(ctx, q.lt("last_scraped_at", cutoff))

        stale = _archive_ids(ctx, _sweep_candidates(ctx, unseen), unseen)
        closed = ctx.supabase.table("applications").update({"archived": True}).eq("status", "scraped") \
            .eq("archived", False).lt("deadline", today).execute()
        found_closed = 0
        if ctx.has_lock_columns:
            def shut(q):
                return q.is_("advert_open", "false")

            found_closed = _archive_ids(ctx, _sweep_candidates(ctx, shut), shut)
        print(f"Archived {stale} stale, {len(closed.data or [])} past their deadline "
              f"and {found_closed} roles found closed.")
    except Exception as e:
        print(f"Warning: archiving stale roles failed: {type(e).__name__}")


def unarchive_seen(ctx) -> None:
    """Bring back a role that was archived for going unseen and is listed again.

    Which rows qualify is decided from what the pre-load read, before this run wrote anything:
    a refresh stamps last_scraped_at as it goes, so by now the database can no longer say which
    rows had gone unseen. Only a scraped, unverified row from a scraper source whose last
    sighting was older than the 14 day staleness window qualifies, which is exactly the set
    archive_stale hides: a row archived by hand while it was still listed had a recent sighting
    and stays archived. A role past its deadline stays archived too. The update repeats the
    status, archive, lock and deadline filters so a row changed during the run is left alone.
    """
    rows = [ctx.rows_by_url.get(u) for u in ctx.seen_urls] + [ctx.rows_by_id.get(i) for i in ctx.seen_ids]
    ids = sorted({r["id"] for r in rows if r and r.get("id") and _restorable(r)})
    if not ids:
        return
    if config.DRY_RUN:
        print(f"[dry run] would unarchive up to {len(ids)} roles that are listed again.")
        return
    today = _today()
    restored = 0
    try:
        for i in range(0, len(ids), 100):
            res = _unlocked(ctx, ctx.supabase.table("applications").update({"archived": False}).in_(
                "id", ids[i:i + 100]
            ).eq("status", "scraped").eq("archived", True).or_(
                f"deadline.is.null,deadline.gte.{today}"
            )).execute()
            for r in res.data or []:
                row = ctx.rows_by_id.get(r.get("id"))
                if row:
                    row["archived"] = False
            restored += len(res.data or [])
        if restored:
            print(f"Unarchived {restored} roles that are listed again.")
    except Exception as e:
        print(f"Warning: unarchiving re-listed roles failed: {type(e).__name__}")


def refresh_seen_timestamps(ctx) -> None:
    # batch-update last_scraped_at for all entries seen this run so freshness
    # is always visible per-row, even though scraped applications are kept
    # permanently and never deleted. Only last_scraped_at is touched - all other
    # columns (status, notes, starred etc.) remain exactly as the user left them.
    # this is the one write a verified row takes, so it carries no lock filter.
    if not ctx.seen_urls and not ctx.seen_ids:
        return
    if config.DRY_RUN:
        unarchive_seen(ctx)
        print(f"[dry run] would refresh timestamps for {len(ctx.seen_urls) + len(ctx.seen_ids)} existing entries.")
        return
    unarchive_seen(ctx)
    now = datetime.now(timezone.utc).isoformat()
    BATCH = 100
    try:
        for column, seen in (("url", list(ctx.seen_urls)), ("id", list(ctx.seen_ids))):
            for i in range(0, len(seen), BATCH):
                ctx.supabase.table("applications").update(
                    {"last_scraped_at": now}
                ).in_(column, seen[i:i + BATCH]).execute()
        print(f"Refreshed timestamps for {len(ctx.seen_urls) + len(ctx.seen_ids)} existing entries.")
    except Exception as e:
        print(f"Warning: timestamp refresh failed: {e}")
