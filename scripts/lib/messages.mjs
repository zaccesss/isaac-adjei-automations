// every Discord card and email the Node jobs send, built from plain data with no database or network call. Each
// job reads its rows, hands them to a builder here and posts the result, so the wording and layout live in one
// place and scripts/preview-messages.mjs can draw every message from made-up data.
//
// a builder returns the card described in discord-format.mjs (not a finished message), ready for sendCard(). Each
// card is short by design: one sentence, one row of figures, a few rows per section and buttons for the pages. A row
// is one item: a bold label, then its value. The card itself folds a long list into "and N more", so a builder
// hands over every row it has.
// text that comes from a table row is outside text: it goes through discordSafe or safeLink here. Free text
// that keeps its own line breaks (notes) goes through discordSafeText instead.
// a figure and the list under it never share a heading, so nobody meets the same words twice in one card.
import { dashboardLink, discordSafe, discordSafeText, plural, row, safeLink } from "./discord-format.mjs"
import { emailHtml, emailText } from "./email-shell.mjs"

const TZ = "Europe/London"

// the dashboard page for each area, as paths under DASHBOARD_URL
export const PAGES = Object.freeze({
  applications: "/applications",
  applicationsAnalytics: "/analytics/applications",
  posts: "/post-analytics",
  fitness: "/health/analytics",
  music: "/analytics/music",
  deadlines: "/university/deadlines",
  library: "/university/library",
  coding: "/coding",
  habits: "/habits",
  streaks: "/streaks",
  vault: "/vault",
  inventory: "/inventory",
  reminders: "/reminders",
  medication: "/health/medication-reminder",
  ops: "/ops",
})

const page = (label, key) => ({ label, url: dashboardLink(PAGES[key]) })
// the dashboard's front page, the second button on a card that has only one page of its own
const home = () => ({ label: "Open dashboard", url: dashboardLink() })
// a run of names on one line with the rest counted, so a checklist never grows into a long list
const some = (names, max = 6) => (names.length > max ? `${names.slice(0, max).join(", ")} and ${names.length - max} more` : names.join(", "))

export const fmtDur = (s) => {
  const m = Math.round(s / 60)
  return m >= 60 ? `${Math.floor(m / 60)}h ${String(m % 60).padStart(2, "0")}m` : `${m}m`
}
const fmtDay = (d) => new Date(`${d}T12:00:00`).toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short", timeZone: TZ })
const spaceCamel = (s) => s.replace(/([a-z])([A-Z])/g, "$1 $2")
const days = (n) => plural(Math.abs(n), "day")

// ── daily analytics ─────────────────────────────────────────────────────────────────────────────────────────────

// apps: every real application row (status, applied_date, company, role, category, location, work_mode,
// deadline, url). yesterday and today are YYYY-MM-DD London days and label is the day in words
export function applicationsCard({ apps, yesterday, today, weekOut, label }) {
  const skip = new Set(["Not Applied", "Not Interested", "scraped"])
  const interview = new Set(["Interview", "Assessment Centre", "Video Interview", "Face-to-face Interview", "Telephone Interview"])
  const live = apps.filter((a) => !skip.has(a.status))
  const applied = apps.filter((a) => a.applied_date === yesterday)
  const interviews = live.filter((a) => interview.has(a.status)).length
  const offers = live.filter((a) => a.status === "Offer Received").length
  const name = (a) => [a.company, a.role].filter(Boolean).join(" - ") || "Role"
  const detail = (a) => [a.category, a.work_mode, a.location].filter(Boolean).map((x) => discordSafe(x, 60)).join(", ")
  const appliedLines = applied.map((a) => row(safeLink(name(a), a.url, 100), detail(a)))
  // deadlines due in the coming week, including openings still marked Not Applied: those are the ones a warning
  // can still save
  const due = apps
    .filter((a) => a.status !== "Not Interested" && a.deadline && a.deadline >= today && a.deadline <= weekOut)
    .sort((a, b) => a.deadline.localeCompare(b.deadline))
  const dueLines = due.map((a) => row(safeLink(name(a), a.url, 100), `closes ${fmtDay(a.deadline)}${a.status === "Not Applied" ? ", not applied yet" : ""}`))
  const byCat = {}
  for (const a of live) byCat[a.category || "Uncategorised"] = (byCat[a.category || "Uncategorised"] || 0) + 1
  const catLines = Object.entries(byCat).sort((a, b) => b[1] - a[1]).map(([c, n]) => row(discordSafe(c, 40), `${n} live`))
  const unapplied = due.some((a) => a.status === "Not Applied")
  return {
    title: `Applications: ${label}`,
    url: dashboardLink(PAGES.applications),
    summary: [
      applied.length ? `Applied to ${plural(applied.length, "role")} yesterday.` : "No applications went out yesterday.",
      due.length ? `${plural(due.length, "deadline")} in the next 7 days.` : "",
    ].filter(Boolean).join(" "),
    tone: offers ? "good" : unapplied ? "warn" : "info",
    stats: [
      { label: "Applied yesterday", value: applied.length },
      { label: "Live pipeline", value: live.length },
      { label: "Interviewing", value: interviews },
      { label: "Offers", value: offers },
    ],
    sections: [
      { name: "Sent yesterday", lines: appliedLines },
      { name: "Closing this week", lines: dueLines },
      { name: "By category", lines: catLines },
    ],
    links: [page("Applications", "applications"), page("Analytics", "applicationsAnalytics")],
    area: "Applications",
  }
}

// events: yesterday's scroll-depth rows (slug, post_type, depth), 25 for an open and 100 for a finished read
export function postsCard({ events, label }) {
  const opens = events.filter((e) => e.depth === 25)
  const finished = events.filter((e) => e.depth === 100)
  const byType = {}
  for (const o of opens) byType[o.post_type || "blog"] = (byType[o.post_type || "blog"] || 0) + 1
  const typeLines = Object.entries(byType).sort((a, b) => b[1] - a[1]).map(([t, n]) => row(discordSafe(t, 20), plural(n, "open")))
  const bySlug = {}
  for (const o of opens) bySlug[o.slug] = (bySlug[o.slug] || 0) + 1
  const finishedBySlug = {}
  for (const f of finished) finishedBySlug[f.slug] = (finishedBySlug[f.slug] || 0) + 1
  const top = Object.entries(bySlug)
    .sort((a, b) => b[1] - a[1])
    .slice(0, 3)
    .map(([s, n]) => row(discordSafe(s, 80), `${plural(n, "open")}${finishedBySlug[s] ? `, ${finishedBySlug[s]} finished` : ""}`))
  return {
    title: `Posts: ${label}`,
    url: dashboardLink(PAGES.posts),
    summary: opens.length ? `${plural(opens.length, "open")} yesterday and ${plural(finished.length, "finished read")}.` : "Nobody opened a post yesterday.",
    tone: opens.length ? "info" : "quiet",
    stats: [
      { label: "Opens", value: opens.length },
      { label: "Finished reads", value: finished.length },
    ],
    sections: [
      { name: "Most opened", lines: top },
      { name: "By type", lines: typeLines },
    ],
    links: [page("Post analytics", "posts"), home()],
    area: "Posts",
  }
}

// acts: yesterday's activity rows (sport_type, distance_m, moving_time_s, average_heartrate, max_heartrate,
// calories, total_elevation_gain_m)
export function fitnessCard({ acts, label }) {
  // one workout to a row: the sport, then how far, how long and what it burned. The rest is on the page
  const lines = acts.map((a) => {
    const bits = []
    if (a.distance_m) bits.push(`${(a.distance_m / 1000).toFixed(1)} km`)
    if (a.moving_time_s) bits.push(fmtDur(a.moving_time_s))
    if (a.calories) bits.push(`${Math.round(a.calories)} kcal`)
    return row(discordSafe(spaceCamel(a.sport_type || "Workout"), 40), bits.join(", "))
  })
  const km = acts.reduce((t, a) => t + (a.distance_m || 0), 0) / 1000
  const moving = acts.reduce((t, a) => t + (a.moving_time_s || 0), 0)
  const kcal = acts.reduce((t, a) => t + (a.calories || 0), 0)
  const climb = acts.reduce((t, a) => t + (a.total_elevation_gain_m || 0), 0)
  return {
    title: `Fitness: ${label}`,
    url: dashboardLink(PAGES.fitness),
    summary: acts.length ? `${plural(acts.length, "workout")} logged yesterday.` : "Rest day. Nothing was logged yesterday.",
    tone: acts.length ? "good" : "quiet",
    stats: acts.length
      ? [
          { label: "Workouts", value: acts.length },
          ...(km ? [{ label: "Distance", value: `${km.toFixed(1)} km` }] : []),
          { label: "Moving", value: fmtDur(moving) },
          ...(kcal ? [{ label: "Burned", value: `${Math.round(kcal)} kcal` }] : []),
          ...(climb ? [{ label: "Climb", value: `${Math.round(climb)} m` }] : []),
        ]
      : [],
    sections: [{ name: "Activities", lines }],
    links: [page("Fitness", "fitness"), home()],
    area: "Fitness",
  }
}

// plays: yesterday's listening rows (track_name, artist_name, album_name, duration_ms)
export function musicCard({ plays, label }) {
  const listenedMs = plays.reduce((t, p) => t + (p.duration_ms || 0), 0)
  const top = (key, n) => {
    const counts = {}
    for (const p of plays) {
      const k = key(p)
      if (k) counts[k] = (counts[k] || 0) + 1
    }
    return Object.entries(counts).sort((a, b) => b[1] - a[1]).slice(0, n).map(([k, c]) => [discordSafe(k, 100), plural(c, "play")])
  }
  return {
    title: `Music: ${label}`,
    url: dashboardLink(PAGES.music),
    summary: plays.length ? `${plural(plays.length, "play")} yesterday.` : "Nothing was played yesterday.",
    tone: plays.length ? "info" : "quiet",
    stats: plays.length
      ? [
          { label: "Plays", value: plays.length },
          ...(listenedMs ? [{ label: "Listening time", value: fmtDur(Math.round(listenedMs / 1000)) }] : []),
        ]
      : [],
    sections: [
      { name: "Top tracks", lines: top((p) => (p.track_name ? `${p.track_name} - ${p.artist_name}` : ""), 3).map(([k, c]) => row(k, c)) },
      { name: "Most played", lines: [["Artist", top((p) => p.artist_name, 1)[0]], ["Album", top((p) => p.album_name, 1)[0]]].filter(([, v]) => v).map(([k, v]) => row(k, v.join(", "))) },
    ],
    links: [page("Music analytics", "music"), home()],
    area: "Music",
  }
}

// ── daily alerts ────────────────────────────────────────────────────────────────────────────────────────────────

export function dueLabel(n) {
  if (n < 0) return `Overdue by ${days(n)}`
  return n === 0 ? "Due today" : n === 1 ? "Due tomorrow" : `Due in ${n} days`
}

// due: deadline rows at a reminder point, each with days (whole days until it is due, negative once overdue)
export function deadlinesCard({ due }) {
  const line = (r) => row(discordSafe(r.title, 100), `${dueLabel(r.days).toLowerCase()} (${discordSafe(r.type, 30)}${r.weight_pct ? `, ${r.weight_pct}%` : ""})`)
  const overdue = due.filter((r) => r.days < 0)
  const coming = due.filter((r) => r.days >= 0)
  return {
    title: "Deadlines",
    url: dashboardLink(PAGES.deadlines),
    summary: overdue.length ? "Something is past its date and still open." : coming.some((r) => r.days <= 1) ? "Something is due today or tomorrow." : "Nothing is late. These are the next ones due.",
    // the tone word carries the urgency too, so it never rests on the bar colour
    tone: overdue.length || coming.some((r) => r.days <= 1) ? "bad" : "warn",
    stats: [
      { label: "Overdue", value: overdue.length },
      { label: "Coming up", value: coming.length },
    ],
    sections: [
      { name: "Past the date and still open", lines: overdue.map(line) },
      { name: "Due next", lines: coming.map(line) },
    ],
    links: [page("Deadlines", "deadlines"), home()],
    area: "University",
  }
}

export function libraryLabel(n) {
  if (n < 0) return `Overdue by ${days(n)}`
  return n === 0 ? "Due back today" : `Due back in ${days(n)}`
}

// due: library rows due back within three days, each with days
export function libraryCard({ due }) {
  const late = due.filter((r) => r.days <= 0).length
  return {
    title: `Library: ${plural(due.length, "book")} to return`,
    url: dashboardLink(PAGES.library),
    summary: late ? `${plural(late, "book")} due back today or already late.` : "Due back within three days.",
    tone: late ? "bad" : "warn",
    stats: [
      { label: "To return", value: due.length },
      { label: "Due or late", value: late },
    ],
    sections: [{ name: "Books", lines: due.map((r) => row(discordSafe(r.title, 120), libraryLabel(r.days).toLowerCase())) }],
    links: [page("Library", "library"), home()],
    area: "University",
  }
}

// ── coding ──────────────────────────────────────────────────────────────────────────────────────────────────────

export function fmtCoding(seconds) {
  const h = Math.floor(seconds / 3600)
  const m = Math.floor((seconds % 3600) / 60)
  if (h === 0) return `${m}m`
  if (m === 0) return `${h}h`
  return `${h}h ${m}m`
}

// day is YYYY-MM-DD, seconds the time coded that day and avgSeconds the 30-day average over active days
export function codingCard({ day, seconds, avgSeconds }) {
  const above = avgSeconds > 0 && seconds > avgSeconds
  const pct = avgSeconds > 0 ? Math.round((Math.abs(seconds - avgSeconds) / avgSeconds) * 100) : 0
  const against = avgSeconds > 0 ? `${pct}% ${above ? "above" : "below"}` : null
  return {
    title: `Coding: ${fmtDay(day)}`,
    url: dashboardLink(PAGES.coding),
    summary: against ? `Coded for ${fmtCoding(seconds)}, ${against} the 30-day average.` : `Coded for ${fmtCoding(seconds)}.`,
    tone: above ? "good" : "info",
    stats: [
      { label: "Coded", value: fmtCoding(seconds) },
      ...(avgSeconds > 0 ? [{ label: "30-day average", value: fmtCoding(avgSeconds) }] : []),
    ],
    links: [page("Coding", "coding"), home()],
    area: "Coding",
  }
}

// ── routine and streaks ─────────────────────────────────────────────────────────────────────────────────────────

const HOW = "Mark them off with `/habit done`, `/streak log` or on the dashboard."
const names = (rows) => some(rows.map((r) => discordSafe(r.name, 60)))
// what is left and what is done, each as one line of words, so done and not done never differ by a symbol alone
const checklist = (rows) => {
  const left = rows.filter((r) => !r.done)
  const done = rows.filter((r) => r.done)
  if (!rows.length) return []
  return [left.length ? row("To do", names(left)) : "", done.length ? row("Done", names(done)) : ""]
}

// habits and streaks: [{ name, done }]. The morning card shows the whole day; the evening one only what is left
export function routineCard({ slot, habits, streaks }) {
  const left = (rows) => rows.filter((r) => !r.done)
  if (slot === "am") {
    return {
      title: "Good morning: today's checklist",
      url: dashboardLink(PAGES.habits),
      summary: HOW,
      // an everyday checklist is routine, so it takes the calm accent
      tone: "quiet",
      stats: [
        { label: "Habits", value: habits.length },
        { label: "Streaks", value: streaks.length },
      ],
      sections: [
        { name: "Habit checklist", lines: checklist(habits) },
        { name: "Streak checklist", lines: checklist(streaks) },
      ],
      links: [page("Habits", "habits"), page("Streaks", "streaks")],
      area: "Checklist",
    }
  }
  const total = left(habits).length + left(streaks).length
  return {
    title: "Evening check: still unlogged today",
    url: dashboardLink(PAGES.habits),
    summary: total ? `${plural(total, "item")} left and there is still time. ${HOW}` : "Everything is logged for today.",
    tone: total ? "info" : "good",
    stats: [
      { label: "Habits left", value: left(habits).length },
      { label: "Streaks left", value: left(streaks).length },
    ],
    sections: [{ name: "Still to log", lines: [left(habits).length ? row("Habits", names(left(habits))) : "", left(streaks).length ? row("Streaks", names(left(streaks))) : ""] }],
    links: [page("Habits", "habits"), page("Streaks", "streaks")],
    area: "Checklist",
  }
}

// pending and done: streak rows (name, icon). dateLabel is the day in words
export function streakCard({ slot, dateLabel, pending, done }) {
  const item = (s) => `${s.icon ? `${discordSafe(s.icon, 8)} ` : ""}${discordSafe(s.name, 60)}`
  const allDone = pending.length === 0
  return {
    title: `${slot === "am" ? "Morning" : "Evening"} streak check: ${dateLabel}`,
    url: dashboardLink(PAGES.streaks),
    summary: allDone
      ? "Every streak is done for today."
      : slot === "am"
        ? `${plural(pending.length, "streak")} left to complete today.`
        : `${plural(pending.length, "streak")} still unlogged today. There is still time to keep the chain going.`,
    // the morning check is routine. Only the evening one, with a chain about to break, asks for attention
    tone: allDone ? "good" : slot === "am" ? "quiet" : "warn",
    stats: [
      { label: "Still to do", value: pending.length },
      { label: "Done", value: done.length },
    ],
    sections: [{ name: "Today", lines: [pending.length ? row("To do", some(pending.map(item))) : "", done.length ? row("Done", some(done.map(item))) : ""] }],
    links: [page("Streaks", "streaks"), home()],
    area: "Streaks",
  }
}

// ── vault ───────────────────────────────────────────────────────────────────────────────────────────────────────

// expiring: [{ name, type, expiresOn, daysLeft }], soonest first
export function vaultCard({ expiring }) {
  const when = (i) => (i.daysLeft < 0 ? `expired ${days(i.daysLeft)} ago` : i.daysLeft === 0 ? "expires today" : `expires in ${days(i.daysLeft)}`)
  const line = (i) => row(discordSafe(i.name, 80), `${discordSafe(i.type, 30)}, ${when(i)} (${discordSafe(i.expiresOn, 12)})`)
  const expired = expiring.filter((i) => i.daysLeft < 0)
  const soon = expiring.filter((i) => i.daysLeft >= 0)
  const urgent = expiring.some((i) => i.daysLeft <= 7)
  return {
    title: `Expiry alert: ${plural(expiring.length, "item")}`,
    url: dashboardLink(PAGES.vault),
    summary: expired.length ? `${plural(expired.length, "item")} already expired.` : urgent ? "Something expires within a week." : "Nothing is urgent yet. These are coming up.",
    tone: urgent ? "bad" : "warn",
    stats: [
      { label: "Expired", value: expired.length },
      { label: "Expiring soon", value: soon.length },
    ],
    sections: [
      { name: "Already expired", lines: expired.map(line) },
      { name: "Coming up", lines: soon.map(line) },
    ],
    links: [page("Vault", "vault"), page("Inventory", "inventory")],
    area: "Vault",
  }
}

// the dashboard's own daily check has not reported in
export function siteCheckLateCard({ last, hours }) {
  return {
    title: "The dashboard's daily check has stopped",
    url: dashboardLink(PAGES.ops),
    summary: `It last ran ${days(Math.floor(hours / 24))} ago. Until it runs again nothing says when one of the site's own jobs stops.`,
    tone: "bad",
    sections: [{ name: "What to look at", lines: [row("Last run", `<t:${Math.floor(last / 1000)}:f>`), row("Look at", "The 09:00 vault-expiry-check cron on Vercel and its log")] }],
    links: [page("Ops", "ops"), home()],
    area: "Automations",
  }
}

// ── reminders ───────────────────────────────────────────────────────────────────────────────────────────────────

export const KIND_LABEL = Object.freeze({ appointment: "Appointment", meeting: "Meeting", deadline: "Deadline", other: "Reminder" })

// a row with a missing or unreadable time gets plain words instead of stopping the whole job
export const NO_TIME = "Time not set"
export function fmtWhen(iso) {
  const at = new Date(iso ?? NaN)
  if (Number.isNaN(at.getTime())) return NO_TIME
  return new Intl.DateTimeFormat("en-GB", { timeZone: TZ, weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", hour12: false }).format(at)
}

// the actual time from now until the event, so the message is right even when the send runs later than the
// configured lead (a reminder added at the last minute or a delayed cron). Rounded to a friendly unit.
export function humanUntil(ms) {
  if (!Number.isFinite(ms)) return null
  const min = Math.round(ms / 60000)
  if (min <= 1) return "now"
  if (min < 90) return `in ${min} minutes`
  const hours = Math.round(min / 60)
  if (hours < 36) return `in ${plural(hours, "hour")}`
  const d = Math.round(hours / 24)
  if (d < 14) return `in ${plural(d, "day")}`
  return `in ${plural(Math.round(d / 7), "week")}`
}

// r: a reminders row (kind, title, event_at, location, notes). now is the send time in milliseconds
export function reminderCard(r, now = Date.now()) {
  const kind = KIND_LABEL[r.kind] || "Reminder"
  const until = humanUntil(new Date(r.event_at ?? NaN).getTime() - now)
  return {
    title: `${kind}: ${discordSafe(r.title, 150)}`,
    url: dashboardLink(PAGES.reminders),
    summary: until === null ? "This reminder has no time set." : until === "now" ? "This is happening now." : `This is ${until}.`,
    tone: "info",
    stats: [
      { label: "When", value: fmtWhen(r.event_at) },
      ...(r.location ? [{ label: "Where", value: discordSafe(r.location, 120) }] : []),
    ],
    sections: [{ name: "Notes", lines: [r.notes ? discordSafeText(r.notes, 900) : ""] }],
    links: [page("Reminders", "reminders"), home()],
    area: "Reminders",
  }
}

// a map search for the place, so the email's button opens something useful for whoever receives it.
// encodeURIComponent leaves ' ( ) ! * as they are. The email only links an address free of quote marks, so
// those are encoded too. Without it a place such as "St Mary's Hospital" lost its button
export const mapLink = (place) =>
  `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(String(place).trim()).replace(/['()!*]/g, (c) => `%${c.charCodeAt(0).toString(16).toUpperCase()}`)}`

// the reminder as an email: { subject, html, text }. The recipient may not be the owner, so nothing in it
// points at the dashboard
export function reminderEmail(r, now = Date.now()) {
  const kind = KIND_LABEL[r.kind] || "Reminder"
  const when = fmtWhen(r.event_at)
  const until = humanUntil(new Date(r.event_at ?? NaN).getTime() - now)
  const parts = {
    eyebrow: kind === "Reminder" ? "Reminder" : `Reminders · ${kind}`,
    title: String(r.title),
    summary: until === null ? `${kind}.` : until === "now" ? `${kind} now.` : `${kind} ${until}.`,
    rows: [
      { label: "When", value: when },
      { label: "Where", value: r.location },
    ],
    note: r.notes || "",
    button: String(r.location ?? "").trim() ? { label: "Open the place in Maps", href: mapLink(r.location) } : null,
    footer: "This is an automated reminder.",
  }
  return {
    // a general reminder's label is already "Reminder", so it is not said twice
    subject: `${kind === "Reminder" ? "Reminder" : `${kind} reminder`}: ${r.title} - ${when}`,
    html: emailHtml(parts),
    text: emailText(parts),
  }
}

// r: a medication_reminders row (name, label, dose, notes). t is the dose time as HH:MM
export function medicationCard(r, t) {
  return {
    title: `Medication: ${discordSafe(r.name, 150)}`,
    url: dashboardLink(PAGES.medication),
    summary: r.label ? `For ${discordSafe(r.label, 60)}. This dose is due.` : "This dose is due.",
    tone: "info",
    stats: [
      { label: "Time", value: discordSafe(t, 10) },
      ...(r.dose ? [{ label: "Dose", value: discordSafe(r.dose, 120) }] : []),
    ],
    sections: [{ name: "Notes", lines: [r.notes ? discordSafeText(r.notes, 900) : ""] }],
    links: [page("Medication", "medication"), home()],
    area: "Health",
  }
}

export function medicationEmail(r, t) {
  const parts = {
    eyebrow: "Medication reminder",
    title: "Time for your medication",
    summary: String(r.name),
    preheader: `${r.name} at ${t}`,
    rows: [
      { label: "Dose", value: r.dose },
      { label: "Time", value: t },
    ],
    note: r.notes || "",
    footer: "This is an automated reminder.",
  }
  return { subject: `Medication reminder: ${r.name} at ${t}`, html: emailHtml(parts), text: emailText(parts) }
}

// a due dose that no channel could deliver. It goes to the private #errors channel, so the name is safe to include
export function medicationFailureCard(r, t, channels) {
  return {
    title: "Medication dose failed to deliver",
    url: dashboardLink(PAGES.medication),
    summary: "Every channel failed. The dose was not logged, so the next run tries again.",
    tone: "bad",
    stats: [
      { label: "Medication", value: `${discordSafe(r.name, 100)}${r.label ? ` (${discordSafe(r.label, 40)})` : ""}` },
      { label: "Time", value: discordSafe(t, 10) },
      { label: "Tried", value: channels.length ? channels.map((c) => discordSafe(c, 20)).join(", ") : "No channels set" },
    ],
    links: [page("Medication", "medication"), page("Ops", "ops")],
    area: "Health",
  }
}
