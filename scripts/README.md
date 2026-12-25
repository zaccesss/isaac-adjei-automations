# Scripts

The actual work behind each [workflow](../.github/workflows/README.md). Every script is
self-contained and takes all of its runtime settings from environment variables (injected from GitHub
Actions secrets), so nothing configurable is committed and the repo can stay public. The Node scripts
are `.mjs` with no dependencies (global `fetch`); the Python scripts install from
[`requirements.txt`](requirements.txt). The tests install [`requirements-dev.txt`](requirements-dev.txt),
which adds pytest.

## What each script does

| Script | Lang | Runs from | Purpose |
| --- | --- | --- | --- |
| [`wakatime-sync.py`](wakatime-sync.py) | Python | wakatime-sync, daily-coding-summary | Fetches WakaTime daily totals, per-hour durations, categories, machines, dependencies and extra coding metrics and upserts them into `wakatime_daily` (`on_conflict=date`, so re-runs are safe) |
| [`daily-coding-summary.mjs`](daily-coding-summary.mjs) | Node | daily-coding-summary | Posts the Discord coding recap for the day that just ended, comparing it to the 30-day average |
| [`routine.mjs`](routine.mjs) | Node | routine | Reads the day's habits and streaks and posts a morning checklist to Discord |
| [`send-streak-reminder.mjs`](send-streak-reminder.mjs) | Node | streak-reminder | Posts which active streaks are not yet logged today |
| [`vault-expiry-check.mjs`](vault-expiry-check.mjs) | Node | vault-expiry-check | Alerts when vault or `inventory_items` entries are near their expiry date and when the dashboard's own daily check has stopped |
| [`prune-control-history.mjs`](prune-control-history.mjs) | Node | none (errors go to `#errors`) | Deletes Ops history older than 90 days from `control_job_runs` and `control_check_snapshots`. `DRY_RUN=1` only reports counts |
| [`daily-alerts.mjs`](daily-alerts.mjs) | Node | none (errors go to `#errors`) | University deadline reminders at 7, 3 and 1 days, open deadlines past their date (daily for a week, then every 14 days) and library return reminders |
| [`daily-analytics.mjs`](daily-analytics.mjs) | Node | daily-analytics | Posts a per-page analytics summary (Applications, Posts, Fitness, Music) to each dashboard analytics channel for the day that just ended |
| [`medication-reminders.mjs`](medication-reminders.mjs) | Node | reminders (shared with reminders.mjs) | Sends due medication reminders to Discord, email or SMS, de-duplicated against a dose log |
| [`reminders.mjs`](reminders.mjs) | Node | reminders | Sends one-off appointment and meeting reminders at their lead times, each stamped so none repeats |
| [`spotify-history.mjs`](spotify-history.mjs) | Node | spotify-history | Records recent Spotify plays into `listening_history` for the listening analytics. Reads with the dashboard's sign-in first |
| [`presence-sample.mjs`](presence-sample.mjs) | Node | presence-sample | Records Discord presence from Lanyard into `presence_samples` and `presence_sessions` for the Presence analytics |
| [`github-contributions-sync.mjs`](github-contributions-sync.mjs) | Node | github-contributions-sync | Tops up the current year's row in `github_contributions_days`/`_years` between the portfolio's own once-daily sync |
| [`control-status-sync.mjs`](control-status-sync.mjs) | Node | control-status-sync | Snapshots every dispatchable job's GitHub Actions runs and every Healthchecks check's status into the portfolio's `control_job_runs`/`control_check_snapshots` tables, so `/dashboard/ops` can chart real history |
| [`backfill-control-history.mjs`](backfill-control-history.mjs) | Node | backfill-control-history | Manual-only deep backfill of the same two tables, paging further back than the regular sync ever sees |
| [`geocode-locations.mjs`](geocode-locations.mjs) | Node | none (see STATUS.md) | Geocodes new `applications.location` strings through OpenCage (Nominatim fallback) into the portfolio's `location_geocodes` cache, feeding the Applications map |
| [`recategorise.py`](recategorise.py) | Python | recategorise | Re-categorises "Software Engineering" catch-all applications with the AI (dry-run by default on manual runs). It reads and writes only scraped rows that have not been verified and takes its category list and model ids from the scraper package |
| [`fix_scraped_types.py`](fix_scraped_types.py) | Python | fix-scraped-types (manual only) | Retypes scraped rows from their titles and reports ghost, duplicate and stale rows. Dry run by default. It never reads, retypes or deletes a verified row |
| [`job-scraper.py`](job-scraper.py) | Python | job-scraper | A thin shim for the [`jobs/scraper`](../jobs/scraper) package, which the workflow runs as `python -m scraper`: a daily data sync |
| [`push-vitafolio-jobs.py`](push-vitafolio-jobs.py) | Python | vitafolio-jobs | Sends the fresh UK roles from employers' own hiring systems (Greenhouse, Lever, Ashby, Recruitee and Personio) to Vitafolio's Jobs page after each scrape. Job-board rows are never sent, since their terms do not allow republishing. Each link is checked before it goes |

## Shared helper

[`lib/uk-cron.mjs`](lib/uk-cron.mjs) provides the UK-time helpers the message-sending jobs share:
`londonHour()` / `londonDate()` for the gate and `alreadyRanToday(job)`, which claims `(job, run_date)`
in the `cron_runs` table so a delayed run cannot double-post. `FORCE=1` (set on a manual
`workflow_dispatch`) bypasses the claim. See the
[workflows README](../.github/workflows/README.md#uk-time-and-the-windowed-schedule) for the full pattern.

## Messages

Every Discord message and email is built in [`lib`](lib), so they all share one look.

- [`lib/discord-format.mjs`](lib/discord-format.mjs) and [`lib/discord_format.py`](lib/discord_format.py) build
  the same card for the Node and Python jobs: a header with the logo, the title and one line naming the area,
  the tone in words (Update, Good news, Needs you, Problem or Routine) and the time, then one sentence, one
  compact row of figures, short sections with a rule between them and a row of link buttons. Each row of a
  section is one item, a bold label then its value. A section shows three rows and folds the rest into one
  "and N more" line. The job alert shows the top four roles of each type. The tone word means the meaning never rests on the accent colour. A
  routine message takes a calm colour. Text that comes from a table row or a job listing is escaped, so it
  cannot turn into a link, a mention or formatting.
- A card is sent as Discord's layout components first, to the webhook address with `with_components=true`. If
  Discord answers 400 the same card is posted once more as an embed, so a layout problem never costs the
  message. Both forms are fitted to Discord's limits before they are sent.
- [`lib/messages.mjs`](lib/messages.mjs) holds the card and email for each Node job, built from plain data.
  The job alert's card is in [`jobs/scraper/notify.py`](../jobs/scraper/notify.py) and the failure cards are in
  [`lib/report-failure.mjs`](lib/report-failure.mjs) and [`lib/report_failure.py`](lib/report_failure.py).
- [`lib/email-shell.mjs`](lib/email-shell.mjs) is the layout for the reminder and medication emails. Each one
  has a plain-text twin.
- [`preview-messages.mjs`](preview-messages.mjs) builds every message from made-up data and prints them as
  JSON, each Discord card in both forms beside its earlier design: `node scripts/preview-messages.mjs`. It sends
  nothing. The dashboard repo's preview script runs it and draws the result on one page.

Links and pictures are optional and come from the environment, so no address is written in this repo:

| Variable | What it does | When unset |
| --- | --- | --- |
| `DASHBOARD_URL` | The dashboard's home address (https). Cards link to the page for their area under it | Cards carry no dashboard links |
| `DISCORD_BRAND_BASE` | The https address of a brand folder holding `png/favicon-180.png` and `png/app-icon-512.png`, used for the logo beside each card's title | Cards carry no pictures |
| `DISCORD_BRAND_BANNER` | A file name under that folder for a wide picture above a card that asks for one. It is kept for a summary of a whole day or week, so no card these jobs send uses it yet | No card has a banner |
| `DISCORD_CARD_FORM` | Set to `embed` to send every card as an embed and skip the layout components | Cards go out as components, with the embed as the fallback |
| `EMAIL_BRAND_BASE` | The brand folder for the email header logo (`png/script-mark-email.png`). Falls back to `DISCORD_BRAND_BASE` | The header shows the name in words |

The tests for all of this are in [`../tests-node`](../tests-node) (`node --test tests-node/*.test.mjs`) and
[`../tests/messages_format_test.py`](../tests/messages_format_test.py) (`python -m pytest tests`).

## Environment

Every script reads its config from the environment. The full list of secret names, with placeholders,
is in [`.env.example`](../.env.example); real values live only as GitHub Actions secrets and are never
committed. Common to almost all scripts: `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` (the
service-role key bypasses RLS). The secrets each script additionally needs:

| Script | Additional secrets |
| --- | --- |
| `wakatime-sync.py` | `WAKATIME_ACCESS_TOKEN` |
| `daily-coding-summary.mjs` | `DISCORD_WEBHOOK_CODING` |
| `routine.mjs` | `DISCORD_WEBHOOK_ROUTINE` |
| `send-streak-reminder.mjs` | `DISCORD_WEBHOOK_STREAKS` |
| `vault-expiry-check.mjs` | `DISCORD_WEBHOOK_VAULT` (`DISCORD_WEBHOOK_ERRORS` for the daily check) |
| `daily-alerts.mjs` | `DISCORD_WEBHOOK_DEADLINES`, `DISCORD_WEBHOOK_LIBRARY` (each optional) |
| `daily-analytics.mjs` | `DISCORD_WEBHOOK_APPLICATIONS`, `DISCORD_WEBHOOK_POSTS`, `DISCORD_WEBHOOK_FITNESS`, `DISCORD_WEBHOOK_MUSIC` (each optional; a channel is skipped if its webhook is unset) |
| `medication-reminders.mjs`, `reminders.mjs` | `DISCORD_WEBHOOK_REMINDERS`, `RESEND_API_KEY` (mail goes from automation@isaacadjei.me, as Reminders or Medication Reminder) and `TWILIO_ACCOUNT_SID` / `TWILIO_AUTH_TOKEN` / `TWILIO_FROM_NUMBER` for SMS |
| `spotify-history.mjs` | `SPOTIFY_CLIENT_ID`, `SPOTIFY_CLIENT_SECRET`. `SPOTIFY_REFRESH_TOKEN` is the fallback sign-in |
| `presence-sample.mjs` | `DISCORD_USER_ID` |
| `github-contributions-sync.mjs` | `GH_PAT` |
| `control-status-sync.mjs` | `GH_PAT`, `CRON_SECRET`, `PORTFOLIO_URL` (optional, defaults to isaacadjei.me), `HEALTHCHECKS_API_KEY`, `HEALTHCHECKS_FLEET_API_KEY`, `HEALTHCHECKS_PORTFOLIO_API_KEY` |
| `backfill-control-history.mjs` | same as `control-status-sync.mjs`, but all 3 Healthchecks keys need read/write (the regular sync only needs read-only) |
| `geocode-locations.mjs` | `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `OPENCAGE_API_KEY` |
| `recategorise.py` | one of `GROQ_API_KEY` / `GOOGLE_AI_API_KEY` / `OPENROUTER_API_KEY` |
| `job-scraper.py` | the keys its workflow passes in, an AI key (as above) and `DISCORD_WEBHOOK_URL` for the run summary |
| `push-vitafolio-jobs.py` | `VITAFOLIO_JOBS_URL`, `VITAFOLIO_JOBS_TOKEN` (without both the script does nothing) |

Some scripts also read **optional behaviour flags** that are not secrets and that you do not provision:
the workflows set them and the code has sensible defaults. These are `SCRAPER_MODE` /
`SCRAPER_BUDGET_MIN` / `SCRAPER_AI_BUDGET` / `SCRAPER_AI_TEST` (job-scraper), `RECATEGORISE_DRY_RUN`
(recategorise), `VITAFOLIO_DRY_RUN` (push-vitafolio-jobs prints what it would send), `FORCE` (bypasses the UK-hour gate and idempotency on a manual run) and `TEST_EMAIL` /
`TEST_TO` (a one-off test send from the reminder jobs). They are listed, commented, at the bottom of
[`.env.example`](../.env.example). The authoritative environment for each job is the `env:` block in its
[workflow](../.github/workflows/README.md).

Monitoring is handled at the workflow level, not in the scripts: each workflow pings Healthchecks.io on
start, success and fail through the shared [`../.github/actions/healthcheck`](../.github/actions/healthcheck/action.yml)
action, guarded on the `HEALTHCHECK_PING_KEY` secret. See
[Monitoring](../.github/workflows/README.md#monitoring).

## Running one locally

Export the variables above (or source them from a local env file that is never committed) and run the
script directly, for example `node scripts/routine.mjs` or `python scripts/wakatime-sync.py`. Set
`FORCE=1` to bypass the UK-hour gate and idempotency on the jobs that support it.
