# Workflows

Every job is a GitHub Actions workflow here, wrapping a script in [`../../scripts`](../../scripts).
The scheduled jobs are split into two groups: the scheduled jobs that do the actual work and the
repo-automation workflows that keep the repository itself healthy.

## Scheduled jobs

Every scheduled job except `job-scraper` has two trigger paths. The primary is a **dispatch from the scheduler worker**, which
lands at the job's exact UK wall-clock time. Behind it sits a thin **GitHub Actions cron backup** in the
workflow file, kept because a worker outage should never silence a job. GitHub Actions is UTC only, does
not observe British Summer Time and delays or drops scheduled runs (worst at the top of the hour), so the
cron is the safety net rather than the primary. Whichever path fires first gates itself to the intended
UK hour and claims the day, so the job acts exactly once. See
[UK time and the windowed schedule](#uk-time-and-the-windowed-schedule).

The table lists both times: the worker dispatch (UK) and the GitHub Actions backup cron (UTC, since that
is what the workflow file holds).

| Workflow | Worker (UK) | GHA backup (UTC) | Script | Purpose |
| --- | --- | --- | --- | --- |
| [daily-coding-summary](daily-coding-summary.yml) | 00:30 | 01:07 + 01:37 | [`wakatime-sync.py`](../../scripts/wakatime-sync.py) then [`daily-coding-summary.mjs`](../../scripts/daily-coding-summary.mjs) | Syncs the just-ended day's WakaTime data then posts a Discord recap comparing it to the 30-day average |
| [wakatime-sync](wakatime-sync.yml) | every 3 hours | every 3 hours (:19) | [`wakatime-sync.py`](../../scripts/wakatime-sync.py) | Keeps the coding stats fresh through the day (idempotent, so a dropped run is harmless) |
| [routine](routine.yml) | 07:00 + 20:00 | 07:09/07:39 + 20:09/20:39 | [`routine.mjs`](../../scripts/routine.mjs) | Posts the morning habit and streak checklist to Discord; the evening pass chases only what is still unlogged and stays silent when the day is done |
| [streak-reminder](streak-reminder.yml) | 08:00 + 20:00 | 08:13/08:43 + 20:13/20:43 | [`send-streak-reminder.mjs`](../../scripts/send-streak-reminder.mjs) | Reminds me on Discord which streaks are not yet logged today; the evening pass posts only while something is still unlogged |
| [vault-expiry-check](vault-expiry-check.yml) | 08:00 | 08:17 + 08:47 | [`vault-expiry-check.mjs`](../../scripts/vault-expiry-check.mjs) | Alerts on Discord when vault or inventory items are near their expiry date |
| [prune-control-history](prune-control-history.yml) | Sunday 03:40 UTC, **disabled** | native schedule only | [`prune-control-history.mjs`](../../scripts/prune-control-history.mjs) | Keeps the Ops history tables to 90 days. Disabled until the database needs the room; a manual run is a dry run by default |
| [daily-alerts](daily-alerts.yml) | 07:00-10:00 | 06:17 + 06:47 + 07:17 + 07:47 | [`daily-alerts.mjs`](../../scripts/daily-alerts.mjs) | Posts university deadlines closing in and library books due back, each to its own channel |
| [daily-analytics](daily-analytics.yml) | 01:00 | 02:23 + 02:53 | [`daily-analytics.mjs`](../../scripts/daily-analytics.mjs) | Posts a per-page analytics summary (Applications, Posts, Fitness, Music) to each dashboard analytics channel |
| [recategorise](recategorise.yml) | 05:00 | 06:11 + 06:41 | [`recategorise.py`](../../scripts/recategorise.py) | Re-categorises "Software Engineering" catch-all applications with the AI (idempotent mop-up). The backup cron is gated to 06:00-09:59 UK and applies for real; a dispatch is a dry run unless it sends `dry_run` as false. Verified rows are never read or written |
| [medication-reminders](medication-reminders.yml) | every 15 min | every 30 min | [`medication-reminders.mjs`](../../scripts/medication-reminders.mjs) | Sends due medication reminders to Discord, email or SMS, de-duplicated against a dose log |
| [reminders](reminders.yml) | every 15 min | every 30 min | [`reminders.mjs`](../../scripts/reminders.mjs) | Sends one-off appointment and meeting reminders at their lead times, stamped so none repeats |
| [spotify-history](spotify-history.yml) | every 30 min | hourly (:23) | [`spotify-history.mjs`](../../scripts/spotify-history.mjs) | Records my Spotify plays into `listening_history` so the analytics build up real history |
| [presence-sample](presence-sample.yml) | every 15 min | hourly (:41) | [`presence-sample.mjs`](../../scripts/presence-sample.mjs) | Records my Discord presence from Lanyard into `presence_samples` and `presence_sessions` for the Presence page |
| [github-contributions-sync](github-contributions-sync.yml) | every 3 hours | every 3 hours (:11) | [`github-contributions-sync.mjs`](../../scripts/github-contributions-sync.mjs) | Tops up the current year's GitHub contribution count, since the portfolio's own Vercel cron only syncs once a day |
| [control-status-sync](control-status-sync.yml) | every 15 min | hourly (:37) | [`control-status-sync.mjs`](../../scripts/control-status-sync.mjs) | Snapshots every dispatchable job's GitHub Actions runs and every Healthchecks check's status into the portfolio's history tables, so `/dashboard/ops` can chart real trends |
| [geocode-locations](geocode-locations.yml) | hourly | hourly (:17) | [`geocode-locations.mjs`](../../scripts/geocode-locations.mjs) | Geocodes new application locations into the portfolio's `location_geocodes` cache for the Applications map |
| [vitafolio-jobs](vitafolio-jobs.yml) | after each Job Scraper run | after each Job Scraper run | [`push-vitafolio-jobs.py`](../../scripts/push-vitafolio-jobs.py) | Sends the fresh UK roles from employers' own hiring systems (Greenhouse, Lever, Ashby, Recruitee and Personio) to Vitafolio's Jobs page, with each advert for its CV check |
| [job-scraper](job-scraper.yml) | 03:00 | none, dispatch only | [`jobs/scraper/`](../../jobs/scraper/) (`python -m scraper`) | A daily data sync |

[sync-forks](sync-forks.yml) runs on GitHub's own cron only, once a month at 03:47 UTC on the 1st, since nothing depends on its exact time. Every sync counts as a push and lifts the forks to the top of the repository list. **Run workflow** syncs them at any other time. It fast-forwards the main branch of every fork on my account to its upstream and leaves any fork whose main has commits of its own alone.

[backfill-control-history](backfill-control-history.yml) is not scheduled - `workflow_dispatch` only, run by hand to deepen `control_job_runs`/`control_check_snapshots` past what the regular 15-minute sync ever sees on its own.

## Repo automation

| Workflow | Trigger | Purpose |
| --- | --- | --- |
| [ci](ci.yml) | push, PR | Compiles the Python in `scripts` and `jobs`, runs the tests in [`tests`](../../tests) and syntax-checks the Node scripts so a broken change cannot land |
| [gitleaks](gitleaks.yml) | push, PR | Scans for hard-coded secrets |
| [markdownlint](markdownlint.yml) | push, PR | Lints every markdown file against [`.markdownlint.json`](../../.markdownlint.json) |

Dependabot PR auto-merge and merged-branch cleanup are handled centrally by repo-ops, so this repo carries no auto-merge or branch-maintenance workflow of its own.

## UK time and the windowed schedule

Every time-of-day job holds a fixed UK wall-clock time year-round. GitHub Actions is UTC only, does not
observe British Summer Time and (worse) delays or drops scheduled runs, especially at the top of the
hour. So instead of one fragile slot, each daily job keeps **a backup pair of cron tries** (two runs
half an hour apart, in a UTC hour that sits inside the job's UK window in both GMT and BST) behind the
exact-time dispatch. A **gate** (either a workflow step running
`TZ=Europe/London date +%H` or the same check in the script) lets it act only once the local hour has
reached the target and it **claims the day** in the shared `cron_runs` table via
[`../../scripts/lib/uk-cron.mjs`](../../scripts/lib/uk-cron.mjs) so whichever run lands first does the work
and later runs in the window skip. A manual `workflow_dispatch` runs straight away (the gates let a
dispatch through) but still claims the day, so a dispatch cannot double-post against the window; tick the
`force` input to bypass the gate and the claim when a test run should always act.

The all-day jobs (medication, reminders, Spotify) do not gate to an hour: they run through the day and
de-duplicate their own work, with their crons as the safety net (the reminder pair keeps a half-hourly
cron so its tight health checks stay honest; Spotify's is hourly, which the API's 50-play history absorbs
easily). `job-scraper` has no cron of its own: it is `workflow_dispatch` only and the scheduler
worker starts it at 03:00 UK. Its old backup crons ran late, landed on top of the dispatched run
and cancelled it, so they were removed.

## Monitoring

Every scheduled job is watched by [Healthchecks.io](https://healthchecks.io). A shared composite action
[`../actions/healthcheck`](../actions/healthcheck/action.yml) pings `hc-ping.com/<key>/<slug>` on **start**,
**success** and **fail**, with one slug per job (for example `routine`, `daily-analytics`, `job-scraper`).
A job that stops running, fails or hangs then shows as down or late on the status page and alerts the
`#automation-errors` Discord channel, instead of failing silently for days. The ping is guarded on the
`HEALTHCHECK_PING_KEY` secret, so with no key set it is a no-op and the jobs run unchanged. `job-scraper`
reports success only when both its parallel jobs succeed.

The overall status badge is in the [root README](../../README.md) and the down/late/fail alert is wired
in the Healthchecks.io project itself (Integrations, then Discord) rather than in this repo, so the alert
routing stays out of the code. Only the read-only Healthchecks API key is used to read check status.

## Conventions

- One workflow per job, named for what it does; the workflow is a thin wrapper and the logic lives in the script.
- All runtime settings come from GitHub Actions secrets injected as environment variables; nothing configurable is committed.
- Third-party actions are pinned so a mutable tag cannot be silently updated.
