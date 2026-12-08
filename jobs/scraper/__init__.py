# scrape tech internships and placements from around 40 sources and upsert them into Supabase so the application tracker stays fresh without manual searching.
"""Job scraper package - runs daily via GitHub Actions as python -m scraper (one
dispatched run of two parallel jobs; the same job arriving from two sources under
different links is one row with the most direct link, the other listing stored
against it with duplicate_of).

Sources (api-mode run in the fast job, browser-mode in the Playwright/Camoufox job):
  - The Trackr         (api.the-trackr.com programmes JSON, all UK Tech tabs: internships,
    placements, graduate schemes, spring weeks, insight programmes and events)
  - RateMyPlacement    (embedded search JSON on higherin.com: placements, internships,
    insight schemes and insight days, each from its own route)
  - Greenhouse JSON API  (companies list)
  - Lever JSON API       (companies list)
  - Ashby REST API       (companies list)
  - SmartRecruiters      (JSON API, live tenants)
  - Eightfold            (public /api/apply jobs, e.g. STMicroelectronics)
  - Oracle Recruiting    (recruitingCEJobRequisitions REST, JPMorgan + Texas Instruments)
  - Workable             (widget API - Arondite, ALL.SPACE, IONATE and other UK deep-tech)
  - Recruitee            (offers API - Lucid Games, DeepHealth and other UK tenants)
  - Personio             (XML feed - Quantum Motion)
  - Teamtailor           (jobs RSS feed - mid-size UK hardware and engineering employers)
  - Pinpoint             (postings JSON - public-sector technology consultancies)
  - Jibe/iCIMS           (careers API - AMD, UK-scoped)
  - Amazon, Apple, Microsoft (custom JSON APIs)
  - Workday CXS API      (NVIDIA, Intel, Morgan Stanley, Analog Devices, Micron,
    NXP, Marvell, Broadcom, HPE)
  - Reed, Adzuna, Jooble, Remotive, Arbeitnow, Jobicy (job board APIs)
  - LinkedIn             (keyless guest search API, tight weekly student queries;
    cross-posts fold onto the ATS row so it only fills gaps)
  - StudentJob, E4S      (server-rendered HTML and embedded Apollo JSON)
  - Gradcracker, Bright Network, Milkround (curl_cffi HTML, Scrapling Camoufox
    fallback that solves the Cloudflare challenge from a data-centre IP)
  - Prospects, TARGETjobs (Scrapling Camoufox render - Prospects challenges every
    client and TARGETjobs builds its listings client-side)
  - Goldman Sachs        (Scrapling Camoufox render of higher.gs.com)
  - Company career sites (Playwright - ARM via its sitemap; Google/Meta/Goldman/
    JPMorgan legacy passes now superseded by the sources above)

What is kept: UK internships, placements, spring and insight weeks, careers events
and graduate schemes in technology and engineering, plus full-time computing roles
for the Jobs tab. Apprenticeships and roles outside the recruitment cycle are kept
off by the gate in db.py. A student role abroad is kept for the Abroad tab.

What a run may write (db.py holds the rules):
  - a new row for a role not seen before;
  - a refresh of a scraped row: what the source itself states, plus a judgement
    field (category, CV and cover letter answers, sponsorship, pay, work mode,
    dates) only while nothing is stored there;
  - nothing at all on a row the owner has progressed;
  - on a row that has been verified (verified_at set), only the last_scraped_at
    stamp and archiving once it has closed.

Deduplicates by URL when present, falls back to company+role.
"""
