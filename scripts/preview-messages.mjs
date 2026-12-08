// builds every Discord message and email these jobs send from made-up data and prints them as JSON. Nothing is
// sent: there is no Discord call, no email, no database read and no network request.
//   node scripts/preview-messages.mjs > messages.json
// the dashboard repo's scripts/discord/preview-all.mjs runs this and draws the result beside its own messages, as one
// page with the earlier design of each message next to the new one.
//
// each Discord entry carries the message in both forms (the layout components sent first and the embed sent when
// Discord refuses them) and the earlier design from lib/preview-old.json. Each email carries its earlier markup from
// lib/preview-before.mjs. The Python jobs build their own messages, so lib/preview_python.py is asked for them: set
// PYTHON to the interpreter to use.
// the brand pictures are drawn when DISCORD_BRAND_BASE is set and left out otherwise, exactly as they are sent.

import { execFileSync } from "node:child_process"
import { readFileSync } from "node:fs"
import { dirname, join } from "node:path"
import { fileURLToPath } from "node:url"

if (!process.env.DASHBOARD_URL) process.env.DASHBOARD_URL = "https://dashboard.example/dashboard"

// loaded after the environment is set, since the card reads it when it is built
const { cardMessage } = await import("./lib/discord-format.mjs")
const { failureCard } = await import("./lib/report-failure.mjs")
const M = await import("./lib/messages.mjs")
const B = await import("./lib/preview-before.mjs")

const here = dirname(fileURLToPath(import.meta.url))
// how each message looked before this layout, built once from the same made-up data and kept only for the comparison
const OLD = JSON.parse(readFileSync(join(here, "lib", "preview-old.json"), "utf8"))

// ── made-up data ────────────────────────────────────────────────────────────────────────────────────────────────

const WHEN = new Date("2026-12-08T08:00:00Z")
const NOW = WHEN.getTime()
// each card in both forms: the layout components that are sent first and the embed that is the fallback
const drawn = (c, username) => ({ card: cardMessage({ ...c, when: WHEN }, username, "components"), embed: cardMessage({ ...c, when: WHEN }, username, "embed") })

const analytics = { label: "Monday 7 December", yesterday: "2026-12-07", today: "2026-12-08", weekOut: "2026-12-15" }
const apps = [
  { status: "Applied", applied_date: "2026-12-07", company: "Example Systems", role: "Software Engineering Intern", category: "Software", location: "London", work_mode: "Hybrid", deadline: null, url: "https://example.com/jobs/1" },
  { status: "Applied", applied_date: "2026-12-07", company: "Sample Aerospace", role: "Electronics Placement Year", category: "Hardware", location: "Stevenage", work_mode: "On-site", deadline: null, url: "https://example.com/jobs/2" },
  { status: "Interview", applied_date: "2026-11-20", company: "Made-Up Motors", role: "Embedded Placement", category: "Embedded", location: "Coventry", work_mode: null, deadline: null, url: "https://example.com/jobs/3" },
  { status: "Online Test", applied_date: "2026-11-25", company: "Placeholder Bank", role: "Technology Analyst", category: "Software", location: "Birmingham", work_mode: "Hybrid", deadline: "2026-12-10", url: "https://example.com/jobs/4" },
  { status: "Not Applied", applied_date: null, company: "Demo Robotics", role: "Robotics Intern", category: "Hardware", location: "Bristol", work_mode: null, deadline: "2026-12-12", url: "https://example.com/jobs/5" },
]
const events = [
  ...Array.from({ length: 9 }, () => ({ slug: "a-made-up-post-about-timers", post_type: "blog", depth: 25 })),
  ...Array.from({ length: 4 }, () => ({ slug: "a-made-up-post-about-timers", post_type: "blog", depth: 100 })),
  ...Array.from({ length: 5 }, () => ({ slug: "a-made-up-note-about-shells", post_type: "til", depth: 25 })),
  { slug: "a-made-up-note-about-shells", post_type: "til", depth: 100 },
]
const acts = [
  { sport_type: "Run", distance_m: 5200, moving_time_s: 1740, average_heartrate: 152, max_heartrate: 176, calories: 410, total_elevation_gain_m: 38 },
  { sport_type: "WeightTraining", distance_m: 0, moving_time_s: 3300, average_heartrate: 118, max_heartrate: 149, calories: 320, total_elevation_gain_m: 0 },
]
const plays = [
  ...Array.from({ length: 6 }, () => ({ track_name: "Sample Song", artist_name: "Example Artist", album_name: "Made-Up Album", duration_ms: 210000 })),
  ...Array.from({ length: 4 }, () => ({ track_name: "Another Tune", artist_name: "Example Artist", album_name: "Made-Up Album", duration_ms: 185000 })),
  ...Array.from({ length: 3 }, () => ({ track_name: "Third Track", artist_name: "Placeholder Band", album_name: "Demo Record", duration_ms: 240000 })),
]
const deadlines = {
  due: [
    { title: "EXAMPLE1 lab report", type: "coursework", weight_pct: 20, days: -2 },
    { title: "EXAMPLE2 quiz", type: "quiz", weight_pct: 5, days: 1 },
    { title: "EXAMPLE3 design review", type: "presentation", weight_pct: null, days: 7 },
  ],
}
const library = { due: [{ title: "A Made-Up Guide to Circuits", days: 0 }, { title: "Sample Signals and Systems", days: 3 }] }
const coding = { day: "2026-12-07", seconds: 12600, avgSeconds: 9000 }
const habits = [{ name: "Read for 20 minutes", done: true }, { name: "Walk", done: false }, { name: "Plan tomorrow", done: false }]
const streakRows = [{ name: "Code", icon: "🔥", done: true }, { name: "Gym", icon: "💪", done: false }, { name: "Language practice", icon: "📚", done: false }]
const streaks = (slot) => ({ slot, dateLabel: "Tuesday 8 December", pending: streakRows.filter((s) => !s.done), done: streakRows.filter((s) => s.done) })
const streaksDone = { slot: "am", dateLabel: "Tuesday 8 December", pending: [], done: streakRows }
const vault = {
  expiring: [
    { name: "Sample laptop warranty", type: "tech", expiresOn: "2026-12-05", daysLeft: -3 },
    { name: "Example service key", type: "api_key", expiresOn: "2026-12-13", daysLeft: 5 },
    { name: "Made-up card", type: "card", expiresOn: "12/26", daysLeft: 23 },
  ],
}
const reminder = { kind: "appointment", title: "Dentist check-up", event_at: "2026-12-09T10:30:00Z", location: "1 Example Street, Sampletown", notes: "Bring the form from the last visit." }
const medication = { name: "Example eye drops 0.1%", label: "Me", dose: "1 drop, left eye", notes: "Wait five minutes before any other drops." }
const doseTime = "08:00"
const channels = ["discord", "email"]
const error = Object.assign(new Error("made-up failure: the sample table returned no rows"), {
  stack: "Error: made-up failure: the sample table returned no rows\n    at read (scripts/sample-job.mjs:42:11)\n    at main (scripts/sample-job.mjs:88:3)",
})
const runUrl = "https://example.com/runs/123"

// the Python jobs build their own messages, so they are asked for them. This runs a local script that only
// builds and prints: it sends nothing
function pythonMessages() {
  const script = join(here, "lib", "preview_python.py")
  for (const bin of [process.env.PYTHON, "python3", "python"].filter(Boolean)) {
    try {
      return JSON.parse(execFileSync(bin, [script], { env: { ...process.env, PYTHONDONTWRITEBYTECODE: "1" }, encoding: "utf8", stdio: ["ignore", "pipe", "ignore"] }))
    } catch {
      // try the next name
    }
  }
  return null
}
const py = pythonMessages()
const fromPython = (key) => (py ? py[key] : { card: null, embed: null, missing: true })

const NIGHT = "each night between 01:00 and 04:00 UK time"
const discord = [
  { slug: "job-alert", name: "New roles alert", group: "Jobs", where: "#jobs, after a scraper run that finds new roles", ...fromPython("alert") },
  { slug: "job-source-note", name: "Job scraper: sources skipped", group: "Jobs", where: "#jobs, when a scraper run has to skip a source", ...fromPython("note") },
  { slug: "analytics-applications", name: "Daily analytics: applications", group: "Daily analytics", where: `#applications, ${NIGHT}`, ...drawn(M.applicationsCard({ apps, ...analytics })) },
  { slug: "analytics-posts", name: "Daily analytics: posts", group: "Daily analytics", where: `#posts, ${NIGHT}`, ...drawn(M.postsCard({ events, ...analytics })) },
  { slug: "analytics-fitness", name: "Daily analytics: fitness", group: "Daily analytics", where: `#fitness, ${NIGHT}`, ...drawn(M.fitnessCard({ acts, ...analytics })) },
  { slug: "analytics-music", name: "Daily analytics: music", group: "Daily analytics", where: `#music, ${NIGHT}`, ...drawn(M.musicCard({ plays, ...analytics })) },
  { slug: "coding", name: "Daily coding summary", group: "Daily analytics", where: "#coding, each night between 00:30 and 03:00 UK time", ...drawn(M.codingCard(coding)) },
  { slug: "deadlines", name: "Deadline alert", group: "University", where: "#deadlines, each morning a deadline reaches one of its reminder points", ...drawn(M.deadlinesCard(deadlines)) },
  { slug: "library", name: "Library alert", group: "University", where: "#library, each morning a book is due back within three days", ...drawn(M.libraryCard(library)) },
  { slug: "routine-morning", name: "Routine: morning checklist", group: "Routine and streaks", where: "#routine, each morning between 07:00 and 09:00 UK time", ...drawn(M.routineCard({ slot: "am", habits, streaks: streakRows })) },
  { slug: "routine-evening", name: "Routine: evening check", group: "Routine and streaks", where: "#routine, each evening between 20:00 and 22:00 UK time", ...drawn(M.routineCard({ slot: "pm", habits, streaks: streakRows })) },
  { slug: "streaks-morning", name: "Streak reminder: morning", group: "Routine and streaks", where: "#streaks, each morning between 08:00 and 10:00 UK time", ...drawn(M.streakCard(streaks("am"))) },
  { slug: "streaks-evening", name: "Streak reminder: evening", group: "Routine and streaks", where: "#streaks, each evening between 20:00 and 22:00 UK time", ...drawn(M.streakCard(streaks("pm"))) },
  { slug: "streaks-all-done", name: "Streak reminder: everything done", group: "Routine and streaks", where: "#streaks, at either check when nothing is left", ...drawn(M.streakCard(streaksDone)) },
  { slug: "vault", name: "Expiry alert", group: "Reminders and expiry", where: "#vault, each morning something is close to its expiry", ...drawn(M.vaultCard(vault)) },
  { slug: "reminder", name: "Reminder", group: "Reminders and expiry", where: "#reminders, at each of a reminder's lead times (checked every 30 minutes)", ...drawn(M.reminderCard(reminder, NOW), "Reminders") },
  { slug: "medication", name: "Medication reminder", group: "Reminders and expiry", where: "#reminders, at each dose time (checked every 30 minutes)", ...drawn(M.medicationCard(medication, doseTime), "Medication Reminder") },
  { slug: "medication-failure", name: "Medication dose not delivered", group: "Failures", where: "#errors, when no channel could deliver a due dose", ...drawn(M.medicationFailureCard(medication, doseTime, channels)) },
  { slug: "failure-node", name: "Failure report (Node jobs)", group: "Failures", where: "#errors, when a Node job crashes", ...drawn(failureCard("daily-analytics", error, runUrl)) },
  { slug: "failure-python", name: "Failure report (Python jobs)", group: "Failures", where: "#errors, when a Python job crashes", ...fromPython("failure") },
].map((m) => ({ ...m, old: OLD[m.slug] ?? [] }))

const until = M.humanUntil(new Date(reminder.event_at).getTime() - NOW)
const emails = [
  { slug: "email-reminder", name: "Reminder email", group: "Reminders and expiry", where: "by email, at each lead time of a reminder that has email switched on", old: B.reminderEmailBefore(reminder, M.fmtWhen(reminder.event_at), until), new: M.reminderEmail(reminder, NOW) },
  { slug: "email-medication", name: "Medication reminder email", group: "Reminders and expiry", where: "by email, at each dose time of a medication that has email switched on", old: B.medicationEmailBefore(medication, doseTime), new: M.medicationEmail(medication, doseTime) },
]

process.stdout.write(`${JSON.stringify({ python: Boolean(py), discord, emails })}\n`)
