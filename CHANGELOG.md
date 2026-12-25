# Changelog

All notable changes to these automation jobs are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

---

## [Unreleased]

### Added

- Vault expiry check: it also reports to the errors channel when the dashboard's own daily check has not run for 30 hours.

### Changed

- Spotify history: it reads with the sign-in kept by the dashboard and falls back to its own secret. Spotify ends a sign-in six months after it was approved, which used to need the secret replaced by hand.

## [0.6.1] - 2026-12-08

### Changed

- Job scraper: a role, programme or event open only to women or to another group defined by gender is no longer saved.

## [0.6.0] - 2026-12-08

### Added

- One shared card for every Discord message, in Node and Python. Each card has a header with the title, the area and a tone word, one line saying what happened, one compact row of figures, short sections of one item to a row that fold a long list into "and N more" and link buttons. It is sent as Discord's layout components, with an embed as the fallback when Discord refuses them or `DISCORD_CARD_FORM=embed` is set.
- Links from each card to the dashboard page for its area when `DASHBOARD_URL` is set. Roles and applications link straight to their adverts.
- An optional logo beside each card's title when `DISCORD_BRAND_BASE` is set. Without it the cards carry no pictures.
- A shared layout for the reminder and medication emails with a header, a clear button link and a plain-text version.
- `scripts/preview-messages.mjs`, which builds every message from made-up data and prints them as JSON for a preview page. It sends nothing.
- Tests for the card, the email layout and every message builder.
- Rows that have been verified against the employer's own advert (`verified_at` set) are locked. The job scraper, the nightly re-sort and the type fix script only stamp such a row as seen and archive it once it has closed. Every write is also filtered on `verified_at` in the database, so a row verified part way through a run is still left alone. No script deletes one.
- The same role found on two boards is kept as one row. The more direct link stays on that row. The other listing is stored against it with `duplicate_of` and is never announced as a new job.
- Events, insight days and spring weeks are kept when the title names technology, engineering or a related field, when the employer is a technology or engineering employer or when the feed lists technology programmes only. The bare word "events" no longer rejects a row that is itself an event. The day an event runs is stored in `event_date` when the source gives it. An event that has already run is not stored.
- Two more hiring systems are read: Teamtailor's jobs feed and Pinpoint's postings feed.
- 78 more UK employers, each checked live through the endpoint its source reads and matched to the employer before it was added:
  - Accessibility: AbilityNet, RNIB, Everway (the company Texthelp became) and Siteimprove.
  - Public-sector technology and research: UK Atomic Energy Authority, Connected Places Catapult, Made Tech, Zaizi, Transform, Opencast, AND Digital, PA Consulting and Amiqus.
  - Semiconductors, electronics and hardware: Pragmatic Semiconductor, Nordic Semiconductor, Oxford Ionics, Roku, Ceres, 42 Technology, Marshall Group, Automata, myenergi, Kensa, Pod Point, Field and Oxford Metrics.
  - Engineering, automotive, aerospace and space: Assystem, Rotork, Sagentia Innovation, Cosworth, Lotus Cars, Aston Martin F1, Hybrid Air Vehicles, Cambridge Aerospace, Open Cosmos and Spire Global.
  - Security: NCC Group, Immersive, Panaseer and Ravelin.
  - Software, data and AI around the UK: Speechmatics, PolyAI, Redgate, Gearset, Frontier Developments, Rockstar Games, Healx, Cambridge Cognition, Cambridge Intelligence, Hadean, Acturis, Intercity Technology, 3 Sided Cube, Auto Trader, Kaluza, OVO Energy, Accurx, ZOE, Aveni, Signal AI, Sylvera, Beamery, Moonpig, Zuto, CityFibre and Three UK.
  - Graduate technology programmes: Sparta Global, Kubrick Group and mthree.
  - Financial technology: Form3, Modulr, Dojo, Codat, TrueLayer, Zego, Freetrade, Griffin and Smart Pension.
- More accessibility search phrases for the LinkedIn, Adzuna and Reed searches.
- Two more sources that need no login: Step's opportunity search (placements and internships at small and medium UK firms) and the UKESF scholarship scheme's employer pages (electronics placements, with who may apply kept in the notes). Each request is spaced out, UKESF is read twice a week and both are capped.
- Rows that did not come from the scraper (a source named in `OUTSIDE_SOURCES` or one starting `agent:` or `import:`) are never archived for going unseen and never relabelled by a refresh. They are archived once their deadline has passed.
- Tests for the lock on every write path, the refresh and category rules, events, second listings, unarchiving and the new feeds. Whole runs are tested against a stand-in that keeps the table and applies every filter and write. CI now compiles `jobs` and runs the tests on every push and pull request.

### Changed

- The new roles alert is grouped by type with the priority places first in each group. A big run is split across several cards so every role keeps its link.
- Daily analytics, deadline, library, coding, routine, streak, expiry, reminder and medication messages all use the shared card. So do the failure reports and the note for skipped job sources.
- Text from a table row or a job listing is escaped in every message, so it cannot turn into a link, a mention or formatting. No card can ping anyone.
- A reminder of the "deadline" kind is labelled Deadline.
- A refresh of a scraped row writes what the source itself states. A field that was worked out (category, CV and cover letter answers, sponsorship, pay, work mode and dates) is filled only while it is empty. A row that has been progressed by hand is never changed.
- The category read from an advert is kept when a new row is stored. It used to be replaced by the title rule at once.
- The category list is held in one place and matches the dashboard's tabs. The advert reader and the title rule both answer from it, so "Startups" and "Other Engineering" are valid in both.
- The nightly re-sort takes its category list and its model ids from the scraper package. The ids sit in one marked block in `jobs/scraper/ai.py`.
- SmartRecruiters employers have every UK posting read, not only the first hundred of all their postings.
- The Workable reader spaces its requests and tries a rate-limited employer once more.
- A second listing of a role is left out of the Vitafolio feed.
- A source gets one second listing per row, so a board that gives one posting a new link on every visit no longer adds a row a run. The row that is shown takes the dates its second listing states: an empty date is filled and a closing date the source itself states can move later.
- Once a row has closed (deadline passed or the advert found closed), the same title under a new link is stored as a new advert. This holds for a verified row too: its company and role stand for it only while it is live. Its own links are still only stamped.
- A row hidden by hand gains no visible twin when another board lists the same role.
- A scraped row whose advert was found closed is archived whether or not it has been verified.
- A link that is not a web address is never stored.
- Adzuna adverts are stored under the advert's own link without its tracking parameters.
- Marshmallow and Oxa are read from Ashby, where they now publish.

### Fixed

- A failed post of the skipped-sources note no longer prints the error text, which could include the webhook address.
- The Trackr source had been reading nothing since its API began wrapping the programme list in an object. It reads both shapes now.
- RateMyPlacement moved to a new address and its old type filter returned the whole board for every type. Each type is read from its own route and its dates are read in the form the board now sends.
- Trackr programmes that share one careers page no longer overwrite one another. Each keeps a row of its own.
- The browser job stamps the rows it saw. Roles that only its boards carry were being archived as stale after 14 days while still listed.
- A role that was archived for going unseen comes back when it is listed again, unless its deadline has passed.
- A listing whose address only changed shape moves its stored row to the new address. Trackr rows stored before each programme had its own link are moved, not doubled.
- The alert carries the employer's link when a role is first seen on a board and then on the employer's own site in the same run.
- A start day that states its own year is no longer pushed a year on when it falls before the deadline.
- Eightfold roles accepted through their department take the department's type.
- Rows read from an employer's own careers site carry a source and are stamped as seen.
- A student role accepted through its department ("University Recruiting") is no longer stored as a full-time job.
- The four descriptions of the re-sort's schedule now match its workflow.

## [0.5.0] - 2026-12-06

### Changed

- The job scraper covers a wider range of student roles and sorts them into finer categories.
- The nightly re-sort uses the same categories as the scraper.

### Fixed

- The fork sync no longer fails when GitHub cannot compare a very large fork with its upstream or refuses its sync call. It compares the upstream's tip with the branch inside the fork, which also works for a fork with commits of its own. It moves the branch forward itself, never forced.

## [0.4.0] - 2026-11-27

### Changed

- The control status sync reuses the portfolio's job list for up to 6 hours, kept in the portfolio's `config` table, instead of asking for it every 15 minutes. That was 96 function runs a day on the portfolio's host for a list that only changes when it deploys.
- The README is a short summary of the repository and the other READMEs describe each job in less detail.
- The README drops its flowchart. The release badge is a fixed image updated with each release. The badge that looked up the latest release through shields.io often failed to load on GitHub.

## [0.3.1] - 2026-11-13

### Added

- A README in `jobs` that says what the folder holds and how a job there runs.

### Changed

- Routine dependency updates.

## [0.3.0] - 2026-11-11

### Changed

- The job scraper package moved from `scraper` at the top of the repo to `jobs/scraper`, so the front page shows the
  jobs rather than one job's source. The module name is still `scraper`: the workflow, the scripts that import it and
  the tests put `jobs` on the Python path, so `python -m scraper` runs as before.
- The READMEs no longer list backup cron times for `job-scraper`. That workflow is `workflow_dispatch` only and an
  outside scheduler starts it at 03:00 UK. The paths they show point at `jobs/scraper`.
- Dependabot checks every Sunday at 18:00 UK time instead of every Monday morning. The Python dependencies are
  grouped, so one run opens at most one pull request for them.

### Fixed

- One-off reminders no longer arrive as "Medication Reminder": both jobs shared one sender secret and one Discord webhook name. Reminder mail now comes from `automation@isaacadjei.me` as Reminders, medication mail as Medication Reminder. Each Discord post names its sender. A general reminder's subject reads "Reminder: ..." instead of "Reminder reminder: ...".

## [0.2.0] - 2026-11-06

### Added

- Gradcracker's electronic-electrical placements, internships and graduate jobs are read alongside the computing listings.
  Avionics, defence systems and controls roles count there while purely mechanical, civil and chemical ones are left out.
- Thales UK on Workday, searched for internships, placements and graduate roles in the UK only.
- Imagination Technologies from its careers feed and Raspberry Pi on Workable.
- UKESF partner companies with a public job feed: Collins Aerospace, Teledyne, Sensata and Spectrum Control on Workday,
  Infinitesima on Greenhouse, Codasip, EnSilica and Cosmic Semiconductor on BambooHR, Infineon and Qualcomm on
  Eightfold's newer search plus Blighter, CML Micro, Viper Innovations and MK Test Systems from their own careers pages.
- These newer sources keep UK student roles only, need an electronics or computing word in the title and skip roles
  whose closing date has passed. Every role that passes is kept: `MAX_NEW_PER_SOURCE` lists these sources with no limit
  and only applies a cap where a number is set.
- The new-roles Discord alert lists a FAANG+ role in London first, then London, then Birmingham, Stevenage and Milton
  Keynes. Each of those lines starts with a written label as well as sitting higher in the list.

### Changed

- Routine tidy-up.
- Arm roles are read from the careers site's sitemap rather than its search results page, which the site asks crawlers
  not to use.

### Fixed

- The scraper saves one label per work mode (Hybrid, Remote or Onsite) whatever spelling a board sends, so the app no longer
  counts "hybrid" and "Hybrid" as two modes. A job with no type saves as "Internship" rather than "internship".

## [0.1.0] - 2026-11-03

### Added

- CI, CodeQL, Gitleaks, Markdown Lint, release and licence badges and a diagram of how a job runs.

### Changed

- Routine tidy-up.

## [0.0.2] - 2026-11-03

### Changed

- Community files follow the [AI policy](https://github.com/zaccesss/ai-policy): pull requests declare AI use and issue forms ask whether AI helped, with the dropdown wording GitHub accepts. Security reports go to security@isaacadjei.me.

## [0.0.1] - 2026-10-22

### Changed

- The WakaTime sync reads with an OAuth access token (`WAKATIME_ACCESS_TOKEN`) instead of the API key, which WakaTime limits to sending activity from 1 November 2026. A rejected token now fails the run instead of syncing nothing. The token lasts a year and is renewed by authorising the app again.

### Added

- A Prune Control History workflow that keeps `control_job_runs` and `control_check_snapshots` to the last 90 days. It ships disabled and is turned on only when the database needs the room. A manual run is a dry run unless told otherwise
- Daily Alerts lists university deadlines still open after their date: every day for the first week, then every 14 days until each is marked done, submitted or graded. The title counts overdue and upcoming separately.
- The scripts README and `.env.example` cover `push-vitafolio-jobs.py`: what it sends, the `VITAFOLIO_JOBS_URL` and `VITAFOLIO_JOBS_TOKEN` it needs and the `VITAFOLIO_DRY_RUN` flag.
- About 160 more employers, each checked live against its job board: quant and trading firms, UK banks and fintechs, semiconductors and electronics, defence and aerospace, energy and cyber security. Lever falls back to its EU server for European employers.
- Salary, posted date and the full advert are stored for every role whose source gives them (Greenhouse, Lever, Ashby, Recruitee, Adzuna and Reed), so the dashboard can show and chart them.
- Student roles outside the UK (internships, placements, spring weeks and graduate schemes) are kept with `abroad` set for the dashboard's Abroad tab. Full-time jobs abroad, multi-location placeholders and a bare "Remote" are still kept out.
- `scraper/roles.py`, the shared role rules also used by Vitafolio: whole-word terms, staff and senior titles left out, year-long internships counted as placements, spring weeks and insight events, bank programmes and the 2026 to 2027 cycle with year ranges counted by their first year.
- A final gate in `insert_job`: apprenticeships, roles outside the cycle and anything outside the UK never reach the dashboard. A blank location is trusted only from a UK-only board and any place already pinned in Great Britain counts as UK.
- Workday postings that only say "2 Locations" are looked up for their real cities.
- Each API run archives scraped roles that have closed or that no scrape has seen for 14 days. Worked rows are never touched and nothing is deleted.
- The Vitafolio Jobs workflow, which sends fresh UK roles from Greenhouse, Lever, Ashby, Recruitee and Personio to Vitafolio after each scrape, with each advert for its CV check. Ashby roles marked unlisted are never sent. Only student roles are sent; full-time jobs stay on the dashboard.
- A `sync-forks` job, every six hours, fast-forwards the main branch of every fork on my account to its upstream, so a new contribution starts from the current code. Branches behind open pull requests are never touched. A fork whose main has commits of its own is left alone with a warning

### Changed

- The Vitafolio push runs after any finished scrape, not only a fully successful one, since a run cut off at its time limit has already saved what it found.
- Both UK and abroad need evidence. UK means a UK town, county, London borough, postcode or a place the map has pinned in Great Britain. Abroad means a country, a US, Canadian or Australian state code, a known foreign city or a place the map has pinned outside the UK. A remote label, a region label and a place with no evidence either way all stay off. Northern Ireland is the UK.
- Every workflow job has a time limit and Workday reads at most 200 results per employer.
- One rule set decides every role, whatever the source. A role must name computing, electronics, data, quant or engineering work. Commercial, people and back-office roles (HR, compliance, investment banking, sales, editing, supply chain and similar) are kept out. Civil, mechanical, aerospace and energy student roles are kept under a new Other Engineering category, while full-time jobs stay computing and electronics only.
- The tab comes from the title: only a UK student board may call an untitled role an internship. "Campus - Full Time" listings are graduate roles. Categories are recomputed on every scrape so a refresh corrects older ones, with whole-word matching and the most specific category first.
- Workday links no longer double their `/job` path, which sent every Workday role to an error page.
- Employer names are matched without case or endings (plc, Ltd, Group, Bank, UK, Ireland), so the same role from "Barclays" and "Barclays Bank Plc" is one row. "New York" no longer gains a UK suffix and a title naming another country files the role as abroad.
- Civil, structural, bridge, traffic, highways, water, drainage, planning, surveying and architectural roles are no longer tech roles for the dashboard. "Quant" matches whole words, so quantum research is not filed as Quant Developer.
- The dashboard is UK only. Europe and priority companies' foreign offices are no longer accepted.
- Tidied code comments and the repository docs.

## 2026-09-26

### Added

- A Daily Alerts job that posts university deadlines closing in 7, 3 and 1 days and library books due back within 3 days or overdue. The Bible verse is left to the BibleBot already in its channel. Each goes to its own channel and is skipped until that channel's webhook is set

## 2026-09-25

### Fixed

- The scraper's duplicate check no longer runs job links through a hash. The key is the normalised link or company and role text itself, which is only ever held in memory, so behaviour is unchanged and the code scanning alert about hashing sensitive data is closed.

### Removed

- The `portfolio-site-up` job, its script and its Healthchecks check. Better Stack now watches the site's health route from outside and alerts to Slack and email, so this 15 minute job only duplicated it. The freed Healthchecks slot goes to the PS5 presence Worker's own heartbeat check.

---

## 2026-09-24

### Changed

- wakatime-sync stores extra coding metrics (categories, machines and per-day totals from the durations feed) and backfills older rows in capped batches, including their categories and machines. A manual run can widen the backfill window.

---

## 2026-09-18

### Added

- CODEOWNERS and SUPPORT.md.
- Markdown lint CI workflow with its own `.markdownlint.json`, added to the workflows README.
- YAML issue forms for bug reports and feature requests plus a pull request template.
- `.github/ISSUE_TEMPLATE/config.yml` disabling blank issues.

### Changed

- Rewrote CODE_OF_CONDUCT.md from a closed-to-external-input notice to the standard interaction guidelines used across my other repositories.

---

## 2026-09-08

### Fixed

- `geocode-locations.mjs` only ever stored a raw lat/lng per location, so the portfolio's Applications map and Top 10 cities charts displayed the exact scraped location string verbatim - some of which are genuinely uninformative (semiconductor fab/site codes, a job board's own "N Locations" placeholder for a multi-site listing) rather than just inconsistently formatted. The job now also extracts city and a country code from the same OpenCage/Nominatim response already used for lat/lng (isaac-adjei-portfolio migration 054), plus reverse-geocodes every previously-cached coordinate once to backfill those two new fields without re-running the original messy text through a forward geocode a second time, which could otherwise return a different match than the pin already on the map. The backfill pass (roughly 1,450 locations) reuses the same chunked-flush and OpenCage quota-exceeded handling the main geocoding loop already has, since a run that size is close enough to the workflow's 10-minute timeout to need it
- The backfill pass above stopped outright the first time it ran, since OpenCage's account was still recovering from the daily overage this same session already fixed elsewhere. Its backlog is a fixed, one-time historical debt rather than an open-ended stream though, unlike the main geocoding loop's own new-location backlog - so once OpenCage's quota is exhausted, the backfill now falls through to a Nominatim reverse-geocode fallback for the remainder instead of stopping, accepting Nominatim's slower 1-request-per-second pace as a bounded one-time cost spread across a few hourly runs if needed
- Running the backfill above surfaced a real, worse bug: job-listing metadata with no real place name in it at all (a board's own "2 Locations" through "35 Locations" placeholders, "Remote"/"Remote (US)"/"US-Remote" variants, stray requisition IDs like "JR102715") had all been geocoded to SOME coordinate anyway - every "N Locations" string landed on the exact same random Kenyan ward, every bare "Remote" variant landed on an actual unincorporated place literally named Remote, Oregon, since that real place name happens to match the word. Once the portfolio's own city/country_code merge combined same-label points, this compounded into "Nguutani ward, Kenya" and "Coos County, US" ranking as two of the top applications-map locations, standing in for over 1,300 applications with no real location between them. Added an `isPlaceholderLocation()` check that skips geocoding this class of text entirely going forward (digits, "location(s)", remote-work filler words and business-region acronyms like EMEA/APAC stripped, then checked for any real 3+ letter word remaining) plus a one-time correction pass that cleared 84 already-cached rows matching the same pattern back to unresolved
- The correction pass above never actually ran on a quota-exhausted day, since the main geocoding loop's own quota-exceeded handling returned out of the whole job before reaching it - the correction pass makes no API calls at all, so a quota exhaustion on brand new locations should never have blocked it. Confirmed live: a run right after shipping the fix hit exactly this, 12 new locations pending on a quota-exhausted account meant the correction pass never fired at all. Removed the early return, it now always runs

## 2026-08-15

### Added

- `geocode-locations.mjs`, a new hourly job that geocodes any `applications.location` string not yet cached in the portfolio's new `location_geocodes` table, feeding a real interactive map on the Applications analytics page. OpenCage is the primary geocoder; a location it fails to resolve gets one retry through Nominatim (free, no key) before being cached as unresolved (null lat/lng) so it is never retried forever. No Healthchecks check of its own - a missed run is low-stakes (some map pins stay stale a bit longer), genuine crashes already reach `#errors` through every job's shared `guard()`, plus a missed cron-ops dispatch is cron-ops's own reliability to catch

## 2026-08-13

### Fixed

- `ai.py` and `recategorise.py` carried the same stale AI references the portfolio dashboard had before this session's model catalog refresh: Gemini pinned to `gemini-2.5-flash`, OpenRouter's free fallback pointed at `meta-llama/llama-3.3-70b-instruct:free` (confirmed gone from OpenRouter's free tier). Both files also still called GitHub Models (retired 2026-07-30) as a fourth provider. Removed the GitHub Models provider entirely from both files plus `GH_MODELS_TOKEN` from config, workflow env blocks and docs. Moved Gemini to `gemini-3.6-flash` and replaced the dead OpenRouter fallback with a confirmed-live free model

### Changed

- Groq and OpenRouter each try several free models in turn now (`llama-3.3-70b-versatile` then `gpt-oss-120b` then `gpt-oss-20b` for Groq; `nemotron-3-ultra-550b-a55b` then `ling-3.0-flash` then two Poolside Laguna models for OpenRouter) instead of one fixed model each, so a single model being rate-limited or temporarily pulled from a provider's free tier no longer benches that whole provider for the rest of the run
- `control-status-sync.mjs` no longer prunes rows past a retention window. The data is small (short rows, no blobs), so there is no real reason to delete good history. The portfolio Ops page's "all" period option should mean all, not "the last 90 days" wearing an all label

### Added

- `backfill-control-history.mjs`, a manual-only (`workflow_dispatch`) deep backfill for the two history tables the regular sync only ever sees a shallow slice of: it pages GitHub's Actions API past the last-30-runs cap the regular sync uses. It also replays Healthchecks' pings history (up to 100 events per check on the free plan) into check-status snapshots. Best-effort on the Healthchecks side - pings only record self-reported success/fail, not a silently missed check-in, so it under-counts real downtime compared to what the regular sync's own live reads capture going forward
- `portfolio-site-up.mjs`, a new job that checks isaacadjei.me's own `/api/health` route from the outside every 15 minutes and pings a dedicated check in the Portfolio Website Health project, which had zero real checks in it before now. No separate meta-monitoring check for the workflow itself: the account is at its 20-check free-plan cap. One is not needed anyway since a dead workflow already shows up as missed pings on the same check

## 2026-08-12

### Added

- A new `control-status-sync.mjs` job, dispatched every 15 minutes via cron-ops, snapshots every dispatchable job's recent GitHub Actions runs and every Healthchecks check's status into the portfolio's `control_job_runs`/`control_check_snapshots` tables. Neither GitHub's Actions API (last ~20-100 runs per workflow) nor Healthchecks (current status only) can answer a real period query on their own, so this fills the gap for the portfolio's merged `/dashboard/ops` page. Reads the job list from the portfolio's own `CONTROL_JOBS` via a new `control-jobs` route rather than keeping a separate copy that could drift

### Changed

- `medication-reminders.yml` now shares its Healthchecks check with `reminders.yml` (both `reminders` slug) instead of having its own. Freed a check slot to make room for `control-status-sync` on the free Healthchecks plan's cap. Both jobs run on the same 15-minute cadence and post a user-visible message (Discord, email or SMS) on success, so a silent failure of either is obvious anyway without a dedicated check

## 2026-08-05

### Security

- Four exception-logging sites in db.py's Supabase update and insert paths printed the raw exception on failure. If the underlying client ever stringified request or response detail into that exception, the Supabase service role key could have landed in Actions logs. Each now logs only the exception type
- CodeQL kept reopening those same 4 alerts on every main scan since a dismissal only applies to one alert instance, not future scans of the same line. An inline lgtm suppression comment did not help either, GitHub's default setup does not honour that legacy syntax. Switched this repo from default setup to a repo-owned advanced setup workflow with a config file that excludes the query at scan time, which is permanent

## 2026-07-25

### Added

- A new `github-contributions-sync.mjs` job, dispatched every 3 hours, tops up the current year's row in `github_contributions_days`/`_years`. The portfolio's own sync only runs once a day (a Vercel Hobby cron limit), so the dashboard's contribution calendar previously only reflected a day's commits after the next 05:00 London run. Mirrors `spotify-history.mjs`'s own direct-Supabase-write pattern, including the same future-date-padding guard the portfolio's own sync needed for GitHub's contribution calendar API

### Changed

- `wakatime-sync` moves from every 6 hours to every 3 hours, paired with the new `github-contributions-sync` job's cadence above, so the coding dashboard reflects the day sooner too

## 2026-07-23

### Fixed

- spotify-history retries its two Spotify fetch calls (the token refresh and the recently-played read) with a short backoff before giving up. The job had failed twice in two days: a transient 403 "Insufficient client scope" and a bare `fetch failed`. Neither repeated on the very next run with the same credentials, so both were one-off blips rather than a real scope or secrets problem and the job was treating a single failed call as fatal. `recently-played` returns the last 50 plays and the job runs hourly, so nothing is actually lost when a call blips; retrying beats paging #errors for a non-issue (#90)

## 2026-07-17

### Added

- Ten new sources land in one wave, closing out the scraper track. Prospects and TARGETjobs render through the Scrapling Camoufox browser: Prospects serves its Cloudflare interstitial to every client including a real browser fingerprint, while TARGETjobs is a Gatsby app that only builds its listings client-side, so each reads its cards from the populated DOM with the role's own posting page as the link (TARGETjobs cards even carry a days-to-apply line that becomes a real deadline). StudentJob parses as plain server-rendered HTML and E4S ships its jobs inside each category page's embedded Apollo GraphQL cache with an ISO expiration I keep as the deadline; both boards are mostly gig and survey noise, so they carry the widest reject lists and the shared tech classifier does the real work.
- Four new ATS families join the API job, each a keyless public endpoint read like the existing Greenhouse pattern: Workable (the UK deep-tech startups the big boards never carry - Arondite, ALL.SPACE, IONATE, Micro:bit Foundation, Homey, Marshmallow and Oxa), Recruitee (Lucid Games, DeepHealth, BCN Group and four more UK tenants), Personio (Quantum Motion, a London cryogenic silicon qubit company) and Jibe/iCIMS (AMD, whose former Xilinx design centres post their UK student roles seasonally). Every slug was probed live before joining the list so none are the dead tenants a guessed list leaves behind. Broadcom and HPE join the existing Workday source as plain tenant rows, HPE covering Juniper since the acquisition.
- LinkedIn joins through its keyless guest search endpoint - the one its logged-out job search runs on - so no account and no cookie is involved and there is nothing to ban. The source stays deliberately small: six tight student queries scoped to the UK and the last week, one page each, stopping quietly on a rate limit. Most results are cross-posts of ATS listings other sources already carry, which the new cross-source dedupe collapses onto the existing row, so LinkedIn only ever fills genuine gaps. I evaluated the JobSpy library for this and rejected it: it drags in pandas and a pinned numpy for two endpoints I can read directly and its Indeed coverage would mostly duplicate what Reed, Adzuna and Jooble already deliver.
- The dead ends are recorded so they are not re-litigated: UKHired's domain is parked and serves an ad router, Qualcomm's Workday tenant answers 422 to every plain payload because it wants the front-end's session tokens, Synopsys and Juniper run no public Workday tenant of their own, BambooHR hosts no UK tech tenants worth a scraper and Otta sits behind a login while aggregating the same ATS wells I now read directly.

### Changed

- The GitHub Actions cron backups are slimmed now the cron-ops worker has soaked. Since the worker took over it dispatches every job at its exact UK time and the wide cron windows (six to eight tries a day for each windowed job) were mostly redundant runs that spent Actions minutes only to lose the claim race to the worker. Each daily job now keeps a backup pair of two tries inside its UK window instead of a full window sweep, Spotify's backup drops from every thirty minutes to hourly and WakaTime's from every three hours to every six, matching its primary cadence. Every job keeps a live backup so a worker outage still degrades to the old single-path behaviour rather than silence; nothing about the worker dispatch times changes. The two reminder jobs deliberately keep their half-hourly backup so their tight health checks stay honest, so no monitoring retune was needed.
- The same job arriving from two sources under two different links never creates two rows any more. The insert path now recognises a company and role it has already stored under another URL, keeps the row and upgrades its link in place when the new one is more direct - a company ATS page beats a board or aggregator posting page - touching only scraped rows and only the URL, so my own edits and progressed applications are never disturbed. With LinkedIn, two rendered boards and four ATS families joining in one wave, this guard is what keeps the applications table clean instead of collecting a lookalike row per source.

### Changed

- JPMorgan moves into a new generic Oracle Recruiting Cloud source and Texas Instruments joins it. Both run their careers site on Oracle, whose REST API returns jobs with a plain request once the expand parameter is supplied, so each is one (host, site, name) entry with no browser needed. It runs in the fast API job now that it is off the render path and more Oracle employers can join as I verify each host and site number. TI is a semiconductor maker with a UK site at Northampton; it shows no matching UK tech role today but will fill in seasonally the same way STMicro does. JLR stays out because its careers run on SuccessFactors, which gates its search behind a session rather than a plain API (#71)

### Added

- Goldman Sachs and JPMorgan join the scraper, two of the FAANG-plus career sites whose old Playwright scrapers returned zero. Goldman runs a JavaScript app with an obfuscated backing fetch, so I render its roles results with Scrapling's Camoufox browser and read the UK tech cards out of the populated DOM, each linking to the specific role. JPMorgan runs on Oracle Recruiting Cloud, whose REST API is reachable with a plain request once the expand parameter is supplied (without it the keyword search returns a count but an empty list), so it needs no browser; I keep the UK early-careers tech roles by their location. Google and Meta are deliberately left out: Google's results app serves its job list only intermittently to an automated browser and Meta keeps its listings behind a Relay GraphQL query whose persisted id rotates, so both would be fragile and their internships already arrive through the Trackr (#71)

### Fixed

- The student boards reach Cloudflare from CI now. curl_cffi clears Cloudflare's TLS-fingerprint check but not its IP-reputation layer and GitHub's shared runner IPs are flagged, so Bright Network and Milkround returned 403 in Actions while working from a home IP. The fetch helper now falls back, only on that 403, to Scrapling's StealthyFetcher, a real Camoufox browser that solves the managed Turnstile challenge; a dispatch experiment confirmed it reaches both boards from an Actions runner with no proxy and no external VM. curl_cffi stays the fast first attempt (it is enough for Gradcracker), so only the boards Cloudflare hard-challenges pay the browser cost. Gradcracker, Bright Network and Milkround move to the browser job, which installs the Camoufox browser next to Playwright and caches it (#65)

### Added

- STMicroelectronics joins the scraper through a new Eightfold source. Eightfold is an ATS platform whose careers widget is backed by a public JSON endpoint (/api/apply/v2/jobs) that needs no browser and no key; each position carries its own canonical role URL, location and full description, so I read it like the other ATS families and scope the query to the UK, since these global chipmakers would otherwise flood the Jobs tab with fab roles I cannot take a placement at. STMicro is a major semiconductor maker with a UK design centre in Edinburgh, exactly the hardware placements I am hunting; the source is generic, so more Eightfold tenants can join as I verify each one's slug (#65)

- Gradcracker, Bright Network and Milkround join the scraper, three student boards that sit behind Cloudflare. Plain requests gets a 403 from all three on its TLS fingerprint alone, but each server-renders its listings as ordinary HTML, so I fetch them with curl_cffi replaying a real Chrome fingerprint (far cheaper and steadier than a headless browser, which Cloudflare blocks anyway from a data-centre IP). Gradcracker is the main UK STEM board: I read its computing-technology discipline, take the employer from each logo, the deadline, salary and location from the labelled card and the type from the role's own URL segment. Bright Network and Milkround parse the same way off their result cards, with the specific role page as the link every time. All three mix disciplines, so the shared whole-word classifier keeps only genuine tech roles and Milkround carries the widest reject list because totaljobs floods a technology search with recruitment reposts and unrelated sectors. The fetch helper degrades to zero rows if curl_cffi is ever absent rather than taking the run down (#65)
- Eight more direct-API companies, each probed for live listings before adding so none are the dead slugs a guessed list leaves behind: Lightmatter, PsiQuantum, Figure and Agility Robotics on Greenhouse; Axelera AI, Etched and Physical Intelligence on Ashby; Dexterity on Lever. They lean silicon, quantum and robotics for the hardware placements I am hunting and their software roles come through the same tech filter too. Axelera, PsiQuantum and Lightmatter also join the priority list so their UK and unlabelled roles are kept (#65)

### Changed

- The recategorise script reads the scraper package's own category set and company lists instead of keeping a second copy that could drift from what the scraper stamps on insert. filters and ai import nothing heavier than requests, so the recategorise workflow needs no new dependency (#67)

### Fixed

- The retype report no longer counts Full-time Job rows as "no longer relevant". A full-time role is not a student role, so the student filter rightly rejects it, but testing every row against that filter counted the whole Jobs tab as failing and inflated the number; the report now skips Full-time Job rows (#65)
- source-stats.md is git-ignored. It is the per-source summary the workflow writes and cats each run, a build artifact rather than source (#65)

- RateMyPlacement joins the scraper as a browserless source. The board (part of the Higher In platform) server-renders its results and embeds the whole page of jobs as JSON in a window assignment, so I read that directly and page through it, no browser needed. I pull the three job-type slugs the site actually filters on (placements, internships and insight or vacation schemes) across every page, keep only genuine tech roles with the shared whole-word classifier and file each under its type. The links point straight at the individual role on higherin.com, which is exactly the specific per-role link the careers-page-only Trackr rows lack, so this adds a source of direct apply links for the placement year I am hunting. Early in the cycle most listings are "Register Your Interest" pre-registration entries, which are worth keeping (registering early is the right move); I strip that prefix so the stored title is clean and classifies correctly and real open roles fill in on later pages as the season opens (#65)

## 2026-07-16

### Fixed

- The Trackr scraper reads the api.the-trackr.com programmes JSON directly instead of driving a headless browser over the rendered table. The old scrape only saw each table row, so a programme whose apply link lived one hop away on the company page (reached by clicking the company name, not the row) came through link-less: that was the whole FAANG missing-links problem, the real posting URL was never in the row the browser read. The API returns the direct apply link for every programme, the company careers site where the Trackr has not set a direct link yet and the per-role CV, cover-letter, written-answer and visa-sponsorship flags with the opening and closing dates as structured fields. Across both live cycles and all six tabs (Summer Internships, Industrial Placements, Graduate Schemes, Spring Weeks, Pre-Uni and Events) that is over 1,600 rows with zero missing links, up from a single 307-row table and it runs in the fast API job now that no browser is involved. I confirmed every other source (Greenhouse, Lever, Ashby, SmartRecruiters, Amazon, Apple, Microsoft, Workday, ARM and the aggregators) already emits the real posting link, so this was the only source with the problem (#65)
- The URL heal matches on company and role now: the fallback link changes the url-based dedupe key, so the first healing pass inserted linked twins next to the old url-less rows instead of filling them. The one-off workflow cleans those twins up and, separately approved, purges scraped rows no scrape has stamped in 14 days - dead listings like the job-not-found Google link. Rows I have progressed are never touched by either (#65)
- A scraped row whose title carries no student signal at all resolves to the Jobs tab now, whatever it was stamped with before: the new resolve_type sits behind every source and the retype workflow, so "Networking Architect" and friends can never keep an Internship or Event label. The senior-title pattern also learns Sr, Architect and roman numeral grades, which is what let those rows keep hiding (#65)
- Rows that were inserted while the parser could not read their apply link heal themselves now: when a scrape meets a known company-and-role row that carries no URL, it fills the link in place, so the linkless Trackr rows from before the parser fix pick their links up on the next run (#65)
- The retype workflow also reports, without touching anything, the rows todays filters would no longer accept and the rows no scrape has seen in 14 days - the evidence base for a separately approved clean-up of listings that are gone from the boards (#65)
- Every job in the Discord alert links somewhere again. Trackr rows without an external apply link (the very rows the old parser used to mangle) posted as plain text once they parsed correctly; they now carry the Trackr company page as their link, fragment-tagged per programme so each URL stays unique for dedupe and in-place refreshes (#65)

### Added

- Thirteen live-verified companies join the scraper, leaning embedded and hardware for my placement hunt: Tenstorrent, Riverlane, Nothing, Helsing, Ocado Group and Anduril on Greenhouse; Cerebras, Cognition and Ramp on Ashby; Analog Devices, Micron, NXP and Marvell on Workday - four semiconductor majors the tracker never saw before. The priority list learns the embedded and semiconductor names, placement-year department names now count as student pipelines and Reed, Adzuna and Jooble each gain embedded, electronics and hardware placement searches alongside their untouched existing ones (#65)

### Fixed

- A full live sweep of every configured source (every ATS slug, every API, every browser career site) caught what had quietly died: Atlassian left Greenhouse, seven Ashby boards vanished, Perplexity renamed its slug and every single SmartRecruiters identifier returned an empty envelope, so that whole source had been contributing nothing - rebuilt around five tenants that verifiably return postings, Version 1 and Experian among them (#65)
- ARM's scraper works again and no longer needs a browser: the old Coveo search page 404s now and their Radancy careers site answers plain JSON, so the roles come straight from that endpoint with the city read out of each job's path (#65)
- The Trackr scraper parses the current table correctly. A new My Status column had shifted every cell right, so rows without an external apply link stored the company name as the role; the company and programme columns are now read by header name, a row whose programme equals its company is skipped as the old failure mode and each row's type comes from its own title - the four category routes all serve the same 307-row table now, so one page load replaces four passes that each stamped rows with the wrong type (#65)
- The classification layer matches whole words now, because substring matching had been filing things in the wrong tabs everywhere: "replacement" and "outplacement" counted as placements, "Workshop Engineer" and networking-engineering roles looked like careers events, "Repair Technician" passed the tech check through the bare letters "ai" and a senior title could still win a placement label. Commercial roles (sales, account executive, business development, recruiting, marketing and friends) are rejected outright, which stops the noise priority companies washed in and a senior title with no intern word always types as a full-time job. Every case comes straight from the verification runs and each one is now a test (#65)
- A dispatch-only one-off workflow moves the already-scraped rows to their correct tabs, recomputing each type from the row's own title with its current value as the fallback so titles without a real signal keep what they have. It lists the unrecoverable ghost rows whose role equals their company and deletes them only when explicitly asked; rows with a URL also self-heal on every normal scrape now that the update path writes the corrected type (#65)

- The scraper's existing-row pre-load now pages past PostgREST's 1000-row cap. A bare select silently stopped at the first 1000 rows once the table outgrew that, so every older listing looked brand new on every run: a wasted liveness check and AI enrichment call each, saved from duplication only by the unique-constraint fallback. The first packaged run printed "Found 999 existing applications" against a table several times that size, which is what gave it away (#69)

---

## 2026-07-15

### Changed

- The job scraper is a proper Python package now (`scraper/`, run as `python -m scraper`) instead of one 3,200-line script: one module per responsibility, one file per source with an ordered registry, the static company and keyword lists under `data/` and a RunContext object carrying the per-run state instead of module globals. Behaviour is identical from the database's point of view; a thin shim keeps the old script path working and the workflow, secrets and Healthchecks wiring are untouched (#64)
- The internship cycle cutoff moved up to January 2026: the 2025/26 season is over, so roles with a 2025 closing date are stale (#64)

### Added

- A pure-logic test suite (pytest) covering the relevance filters, location rules, date cutoffs and parsers, dedupe keys and the AI validator, with the cases lifted from the inline comments they protect (#64)
- The AI enrichment also derives the opening date and whether a CV is required, alongside the salary, work mode, closing date, visa sponsorship and cover letter it already extracted; an ATS-provided value still always wins (#64)
- A rate-limited AI provider is benched for the rest of the run, so every later extraction goes straight to the providers still answering instead of queueing behind a known-dead limit (#64)
- `SCRAPER_DRY_RUN=1` rehearses a full run, printing would-be inserts and updates instead of writing and one shared HTTP session now carries the API sources' calls (#64)

---

## 2026-07-14

### Changed

- The job scraper now leans London without narrowing anything: Reed, Adzuna and Jooble each run London-targeted passes alongside their untouched UK-wide searches (Reed with a 20 mile Greater London radius) and the location filter recognises the London districts postings actually name, from Kings Cross to Hammersmith, so a London role is never dropped for being labelled by neighbourhood (#63)
- The daily analytics posts now carry the detail behind the counts. Fitness reports yesterday alone instead of a rolling week - each activity with its sport, distance, moving time, heart rate, calories and climb, plus day totals or a rest-day note. Music adds total listening time, top artists and the top album. Posts split opens by post type and count finished reads. Applications list the roles applied to yesterday with company, category, work mode and location, break the live pipeline down by category and flag deadlines due in the next week, including openings not yet applied to (#61)
- Job health alerts moved to a dedicated `#automation-errors` Discord channel, so cron noise and website monitoring never mix in `#uptime` again; medication reminders also raise a Linear incident. Every Healthchecks check was re-tuned to the scheduler-era cadence at the same time - the reminder jobs now alarm within the hour of a real stall instead of four and the daily jobs within two hours of their slot - safe because the windowed GitHub crons stay on as a second trigger path (#60)

---

## 2026-07-13

### Added

- A "dose failed to deliver" alert on the medication reminders job. When a dose is due and every configured channel fails, it now posts the reminder, its label, the time and the channels it tried to the private #errors channel, instead of only writing an id-only line to the public run log where nobody would see it. The dose stays unlogged so the next run retries delivery and the alert surfaces the failure in the meantime (#54)
- An evening pass for the routine checklist and the streak reminder, at 20:00 UK. Each script now runs an am and a pm slot with its own once-a-day claim: the morning posts stay exactly as they were and the evening run chases only what is still unlogged - habits and streaks left unticked, with time to save the chain - staying completely silent when everything is already done. A `slot` input on both workflows overrides the choice for manual runs and the evening cron windows ride as GitHub backup alongside the scheduler (#58)

### Changed

- The coding recap and the daily analytics now post just after midnight instead of mid-morning - the recap from 00:30 UK, the analytics from 01:00 UK - so the day that just ended is summarised while it is fresh rather than after breakfast. The backup windows, gate steps and docs moved with them; the recap window opens at 00:30 so the final WakaTime heartbeats of the day settle before the sync reads them (#56)
- A manual run of a daily job no longer bypasses the once-a-day claim by default. The five daily workflows take a `force` tickbox instead of hard-wiring FORCE=1 on every dispatch, so a dispatch fired at the right time claims the day like a scheduled run and cannot double-post against the backup window, while ticking `force` still re-sends for testing. This clears the way for dispatch-driven scheduling (#56)

### Fixed

- The job-scraper docstring still said the scrape runs every two days; it has been daily since late June (#56)

---

## 2026-07-12

### Security

- Run logs now carry ids, counts and times only. The reminder, medication and vault jobs no longer print item detail, provider error logging is reduced to the status code and the scraper's Discord alert failure prints the error class alone, so public run logs stay free of personal detail. This is the standing pattern for every future job (#44)
- The job-scraper now reads its database key from `SUPABASE_SERVICE_ROLE_KEY` like every other job, retiring the mislabelled anon-key variable (#44)
- Workflow secrets are scoped to the script steps that need them instead of being visible to every step in the job (#44)
- Every first-party action is pinned to a full commit SHA that Dependabot keeps fresh and the gitleaks binary download is verified against its published checksum before it runs (#44)
- The Gemini key now travels in the `x-goog-api-key` header rather than the request URL, so no exception text can ever carry it (#51)

### Added

- A `pip` block in Dependabot so the scraper's Python dependencies get weekly update PRs like the Actions already do (#44)

### Fixed

- Hardened the scheduled jobs so a failed run can no longer pass for a success. The daily-day claim now throws on a database error instead of returning "already ran", so a blip surfaces through the #errors guard and the Healthchecks /fail ping rather than exiting quietly; daily-analytics releases its claim and exits non-zero when every section fails, so the day is retried instead of marked done with nothing posted and it pages its applications query with the scraped rows filtered out server-side, so the counts cover every real application rather than a truncated first 1000 that the scraped rows had evicted; and spotify-history drops the local catch that was swallowing its failures, so a crash now reaches #errors in full through the shared guard (#52)

---

## 2026-07-11

### Added

- Full failure reporting on every job. When a job crashes it now posts the complete error, the stack trace plus a link to the exact Actions run, to the `#errors` Discord channel, through shared reporters (`scripts/lib/report-failure.mjs` for the Node jobs and `scripts/lib/report_failure.py` for the Python ones). Best-effort, so a webhook problem never masks the original error, which still goes to the run log. All eleven jobs are wired and `DISCORD_WEBHOOK_ERRORS` is passed to each workflow (#28)
- `STATUS.md`, a live status page with a Healthchecks badge for each job, its cadence and one line on what it does. The single README badge links to it so the README stays clean and the per-job breakdown is one click away (#28)

### Changed

- Each job now has its own dedicated Healthchecks check with its own cadence, grace and badge, tagged so they can be pulled as a group. The high-frequency reminder jobs use a period check rather than a strict per-slot schedule so a single late or dropped GitHub Actions run does not false-alarm: reminders and medication-reminders alert after 60 minutes of silence, Spotify history after three hours, while the windowed and daily jobs keep their exact cron schedule. Down and late alerts route to the `#uptime` Discord channel (#28)

---

## 2026-07-09

### Added

- Healthchecks.io monitoring on every scheduled job. A shared composite action (`.github/actions/healthcheck`) pings `hc-ping.com/<key>/<slug>` on start, success and fail, one slug per job, so a job that stops running, fails or hangs raises an alert instead of failing silently for days. Guarded on the `HEALTHCHECK_PING_KEY` secret: with no key set every ping is a no-op and the jobs run unchanged. The job-scraper reports success only when both its parallel jobs succeed (#16)

---

## 2026-07-08

### Added

- Daily analytics summary - a new job posts a per-page summary (Applications, Posts, Fitness, Music) to each dashboard analytics Discord channel for the day that just ended, each channel optional and skipped if its webhook is unset (#15)

### Changed

- Reliable scheduling for every daily job. GitHub Actions drops scheduled runs, worst at the top of the hour, so each daily job now fires every 30 minutes across a morning window at off-peak minutes rather than from one slot, gates to its target UK hour and claims the day in `cron_runs` so it acts exactly once whenever a run lands. The routine checklist and daily analytics join the coding recap, streak reminder and vault check in claiming the day. WakaTime sync runs every 3 hours (idempotent) and the job-scraper fires from two off-peak tries (#15)

### Fixed

- Medication reminders catch up on any dose that came due while runs were being dropped, rather than only firing inside a fixed window, so a delayed run still sends and the per-dose dedup keeps it from repeating (#15)

---

## 2026-07-05

### Added

- Spotify history job - a 30-minute job records my recently-played tracks into the `listening_history` table, de-duplicated by `played_at`, so the analytics can show real play counts and active hours (the Spotify API alone only returns top-N and the last 50 plays). It skips cleanly until the Spotify secrets are set (#5)
- Scraper failure alert - a notify-failure job runs when either scraper job fails and posts the run link to the `#errors` Discord channel, so a broken scrape surfaces at once instead of days later (#4)
- GitHub Models added as a fourth AI fallback for the scraper and re-categorisation chain (Groq, then Gemini, then OpenRouter, then GitHub Models), so a Groq rate limit no longer stalls a run; whatever a single run cannot categorise is retried by the nightly schedule. The prompt also routes robotics roles to Embedded and PCB roles to Hardware
- Midday WakaTime sync at 12:30 Europe/London so the coding stats reflect the morning's hours during the day, alongside the end-of-day sync that now runs inside the coding recap
- Cron idempotency guard - the jobs that post to Discord (coding recap, streak reminder, vault expiry) claim the day in the shared `cron_runs` table (portfolio migration 043) before sending, so a run that GitHub delayed into its target hour cannot double-post. A manual `workflow_dispatch` sets `FORCE=1` to bypass both the gate and the guard
- Documentation - a README for the workflows folder (every workflow, its schedule and the UK-time two-cron pattern), a README for the scripts folder (each script and the secrets it needs), a root `.env.example` listing every secret name with placeholders and a workflow guide in `.github` describing how changes are made here (#4, #6, #7)

### Changed

- All scheduled jobs now hold a fixed UK wall-clock time year round. GitHub Actions is UTC only and does not observe British Summer Time, so each time-of-day job fires from two crons (a GMT branch and a BST branch one hour apart) and a gate step (`TZ=Europe/London date`) runs it only at the intended local hour. A shared `scripts/lib/uk-cron.mjs` provides the London-time helpers and a `cron_runs` idempotency claim. Retimed to true UK time: the streak reminder to 08:00, the vault expiry check to 08:00 and the nightly re-categorisation to 06:00, each with a `:10`/`:12` minute offset so a delayed run still lands inside the target hour (#3)
- Coding recap consolidated into one workflow at 00:30 Europe/London - it syncs WakaTime first (after midnight, so the previous day is complete) then posts the summary, which now reports the day that just ended rather than the UTC "today". This removes the timing race between the old separate 23:00 sync and 23:30 summary (#3)

### Fixed

- The GitHub Models secret is read as `GH_MODELS_TOKEN`, because GitHub Actions reserves the `GITHUB_` prefix for its own secrets (#2)

## 2026-07-04

### Added

- Reminders delivery job - sends one-off appointment, meeting and general reminders from the `reminders` table (portfolio migration 042) every 30 minutes. A reminder can carry several lead times and each fires once when its moment arrives, to any of Discord, email and SMS, recorded in `sent_leads` so none repeats. Reuses the Resend, Discord webhook and Twilio setup from the medication reminders job and a `workflow_dispatch` with `test_email` or `test_to` sends one test message (#1)

### Changed

- The re-categorisation now runs nightly to mop up any "Software Engineering" catch-all rows the daily scrape adds. It is idempotent, so it changes nothing once everything is already sorted and a scheduled run applies for real (dry-run only defaults on the manual trigger)

### Fixed

- The daily re-scrape no longer reverts the AI categories and enrichment. A refresh had rebuilt `category` from the regex and blanked salary and work mode, because the AI enrichment only runs for brand-new rows, so it washed out the categorisation every day. The refresh now leaves `category` untouched and never overwrites an existing value with an empty one

## 2026-06-25

### Added

- AI field extraction and categorisation for the job scraper - a role that carries a description is sent to an LLM (Groq first, then Gemini, then OpenRouter) that picks the correct category tab and fills any missing salary, work mode, deadline, visa sponsorship or cover letter. It only fills empty scraper-owned fields, keeps the reliable company-based FAANG+ and Quant categories from the regex and never touches user-owned columns like status or notes. A `workflow_dispatch` `ai_test` input runs a quick self-test
- One-off AI re-categorisation backfill - re-sorts existing scraped applications with the same Groq to Gemini to OpenRouter chain, from title and company since old rows have no stored description. It updates only the `category` column and defaults to a dry run (the old regex put 74% of roles in Software Engineering and never produced the Hardware or Startups tabs)

### Changed

- The job scraper runs daily at 00:00 UTC instead of every two days, now that it is on the free public repo. Adzuna stays well under its 1000-request monthly trial limit at roughly 420 a month
- The backfill re-categorises only the "Software Engineering" catch-all and leaves any already-sorted row untouched, so a correct category can never change; batch size widened to 40 for fewer AI calls per run

### Fixed

- The AI fallback uses `gemini-2.5-flash`. The retired `gemini-1.5-flash` endpoint returned 404, so when Groq hit its rate limit the fallback was dead. The backfill also waits longer between batches to stay within the free-tier rate limits

## 2026-06-24

### Added

- Repository scaffold - gitleaks secret scanning, Dependabot for the action versions, a security policy, a code of conduct and a PolyForm Noncommercial licence
- Morning routine job - reads the day's habits and streaks from the database and posts a checklist to Discord at 07:00 Europe/London, with a British Summer Time guard so it fires at the right local hour year round
- Medication reminders job - sends due medication reminders every 30 minutes, de-duplicated against a dose log and firing at the right local time through BST and GMT. A reminder can go to Discord, email and SMS at once via a channels array (email through Resend, SMS through Twilio) and a `workflow_dispatch` with `TEST_TO` or `TEST_EMAIL` sends one test message
- Migrated the scheduled data jobs from the portfolio repo - the WakaTime sync, the daily coding summary, the morning streak reminder, the vault and inventory expiry check and the job scraper, each a workflow wrapping a self-contained script. The three Node scripts were rewritten dependency-free to match the routine and medication style and the Python jobs share one requirements file
- Repo hygiene workflows - a CI compile-check (`python compileall` and `node --check`) on every push and pull request, Dependabot auto-merge once checks pass and a scheduled Repo maintenance job that deletes merged branches the merge did not clean up

### Fixed

- Strip whitespace from the credential environment variables in the Python jobs - a trailing newline in the `SUPABASE_URL` secret broke httpx (it rejects a newline in a URL, while the Node fetch parser silently stripped it)
