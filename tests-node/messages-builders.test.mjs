// the cards and emails each job sends, built from made-up rows: hostile text stays text, nothing breaks a Discord
// limit and no address appears unless the environment gave one. Run with: node --test tests-node/*.test.mjs
import assert from "node:assert/strict"
import { afterEach, beforeEach, test } from "node:test"
import { COMPONENT_LIMITS, COMPONENTS_V2, EMBED_LIMITS, SECTION_LINES, card, cardComponents, cardMessage, cardText, countComponents, embedLength } from "../scripts/lib/discord-format.mjs"
import { C, DARK, emailHtml, emailLogo, emailText, safeHref } from "../scripts/lib/email-shell.mjs"
import { failureCard, postFailure } from "../scripts/lib/report-failure.mjs"
import * as M from "../scripts/lib/messages.mjs"

const ENV = ["DISCORD_BRAND_BASE", "DISCORD_BRAND_BANNER", "DASHBOARD_URL", "EMAIL_BRAND_BASE", "DISCORD_WEBHOOK_ERRORS", "GITHUB_SERVER_URL", "GITHUB_REPOSITORY", "GITHUB_RUN_ID"]
let saved
beforeEach(() => {
  saved = Object.fromEntries(ENV.map((k) => [k, process.env[k]]))
  for (const k of ENV) delete process.env[k]
})
afterEach(() => {
  for (const k of ENV) {
    if (saved[k] === undefined) delete process.env[k]
    else process.env[k] = saved[k]
  }
})

const EVIL = "[click](https://evil.example) @everyone <@1> **x**"
const day = { label: "Monday 7 December", yesterday: "2026-12-07", today: "2026-12-08", weekOut: "2026-12-15" }

function everyCard() {
  const app = (over) => ({ status: "Applied", applied_date: "2026-12-07", company: EVIL, role: EVIL, category: EVIL, location: EVIL, work_mode: EVIL, deadline: "2026-12-10", url: "https://example.com/j", ...over })
  const streak = { name: EVIL, icon: "🔥" }
  return {
    applications: M.applicationsCard({ apps: [app(), app({ url: "javascript:alert(1)", status: "Not Applied" }), ...Array.from({ length: 40 }, () => app())], ...day }),
    posts: M.postsCard({ events: [{ slug: EVIL, post_type: EVIL, depth: 25 }, { slug: EVIL, post_type: EVIL, depth: 100 }], ...day }),
    postsQuiet: M.postsCard({ events: [], ...day }),
    fitness: M.fitnessCard({ acts: [{ sport_type: EVIL, distance_m: 5000, moving_time_s: 1800, average_heartrate: 150, max_heartrate: 170, calories: 300, total_elevation_gain_m: 20 }], ...day }),
    rest: M.fitnessCard({ acts: [], ...day }),
    music: M.musicCard({ plays: [{ track_name: EVIL, artist_name: EVIL, album_name: EVIL, duration_ms: 1000 }], ...day }),
    deadlines: M.deadlinesCard({ due: Array.from({ length: 80 }, (_, i) => ({ title: `${EVIL} ${i}`, type: EVIL, weight_pct: 10, days: i - 5 })) }),
    library: M.libraryCard({ due: [{ title: EVIL, days: -1 }, { title: EVIL, days: 2 }] }),
    coding: M.codingCard({ day: "2026-12-07", seconds: 9000, avgSeconds: 6000 }),
    codingNoAverage: M.codingCard({ day: "2026-12-07", seconds: 9000, avgSeconds: 0 }),
    routineAm: M.routineCard({ slot: "am", habits: [{ name: EVIL, done: true }], streaks: [] }),
    routinePm: M.routineCard({ slot: "pm", habits: [{ name: EVIL, done: false }], streaks: [{ name: EVIL, done: false }] }),
    streaks: M.streakCard({ slot: "pm", dateLabel: "Tuesday 8 December", pending: [streak], done: [streak] }),
    streaksDone: M.streakCard({ slot: "am", dateLabel: "Tuesday 8 December", pending: [], done: [streak] }),
    siteCheckLate: M.siteCheckLateCard({ last: Date.parse("2026-12-20T09:00:00Z"), hours: 95 }),
    vault: M.vaultCard({ expiring: [{ name: EVIL, type: EVIL, expiresOn: "2026-12-01", daysLeft: -7 }, { name: EVIL, type: "card", expiresOn: "12/26", daysLeft: 20 }] }),
    reminder: M.reminderCard({ kind: "meeting", title: EVIL, event_at: "2026-12-09T10:30:00Z", location: EVIL, notes: EVIL.repeat(100) }, Date.parse("2026-12-08T08:00:00Z")),
    medication: M.medicationCard({ name: EVIL, label: EVIL, dose: EVIL, notes: EVIL }, "08:00"),
    medicationFailure: M.medicationFailureCard({ name: EVIL, label: EVIL }, "08:00", ["discord", EVIL]),
    failure: failureCard(EVIL, new Error("```\n@everyone ".repeat(600)), "https://example.com/runs/1"),
  }
}

test("every card fits Discord's limits and has a title, a tone word and an area", () => {
  for (const [name, c] of Object.entries(everyCard())) {
    const e = card(c)
    assert.ok(e.title && e.title.length <= EMBED_LIMITS.title, name)
    assert.ok(embedLength(e) <= EMBED_LIMITS.total, name)
    assert.ok(e.fields.length <= EMBED_LIMITS.fields, name)
    for (const f of e.fields) assert.ok(f.name && f.value && f.value.length <= EMBED_LIMITS.fieldValue, `${name}: ${f.name}`)
    assert.match(e.footer.text, /^[A-Za-z]+ · (Update|Good news|Needs you|Problem|Routine)$/, name)
  }
})

// every text block in a component message, wherever it is nested
const texts = (list) => (list ?? []).flatMap((c) => [...(c.type === 10 ? [c.content] : []), ...texts(c.components)])

test("every card is drawn as layout components inside Discord's limits", () => {
  process.env.DASHBOARD_URL = "https://dash.example/dashboard"
  process.env.DISCORD_BRAND_BASE = "https://cdn.example/brand"
  for (const [name, c] of Object.entries(everyCard())) {
    const m = cardMessage(c)
    assert.equal(m.flags, COMPONENTS_V2, name)
    assert.deepEqual(m.allowed_mentions, { parse: [] }, name)
    assert.ok(countComponents(m.components) <= COMPONENT_LIMITS.components, name)
    assert.ok(texts(m.components).join("").length <= COMPONENT_LIMITS.text, name)
    // at most six figures and at most four link buttons
    assert.ok((c.stats ?? []).length <= 6, name)
    const row = m.components[0].components.at(-1)
    assert.ok(row.type === 1 && row.components.length >= 1 && row.components.length <= 4, name)
    for (const b of row.components) assert.ok(b.style === 5 && b.label.length <= COMPONENT_LIMITS.buttonLabel && b.url.startsWith("https://"), name)
  }
})

test("every card is short by design: no section runs past three rows and one closing note, four for the job alert", () => {
  for (const [name, c] of Object.entries(everyCard())) {
    for (const block of texts(cardComponents(c)).filter((t) => /^\*\*[^\n]+\*\*\n/.test(t))) {
      const [, ...lines] = block.split("\n")
      const rows = lines.filter((l) => !/^-# and \d+ more$/.test(l))
      // a block of free text (notes, an error trace) is one row that keeps its own lines
      if (!lines.some((l) => l.startsWith("```")) && !["reminder", "medication"].includes(name)) assert.ok(rows.length <= SECTION_LINES, `${name}: ${lines[0]}`)
      assert.ok(lines.filter((l) => /^-# and \d+ more$/.test(l)).length <= 1, name)
    }
  }
})

test("hostile text in a row never reaches Discord as a link or a mention", () => {
  for (const [name, c] of Object.entries(everyCard())) {
    const text = JSON.stringify(card(c))
    assert.ok(!text.includes("](https://evil.example"), `${name}: a masked link got through`)
    // an error trace sits in a code block, where Discord shows a mention as plain text
    if (name !== "failure") assert.ok(!/(^|[^\\])@everyone/.test(text.replace(/\\\\/g, "\\")), `${name}: a mention got through`)
    assert.ok(!text.includes("javascript:"), `${name}: an unsafe address got through`)
  }
})

test("with nothing set in the environment no card carries any address of ours", () => {
  for (const [name, c] of Object.entries(everyCard())) {
    const e = card(c)
    assert.equal(e.thumbnail, undefined, name)
    assert.equal(e.image, undefined, name)
    assert.equal(e.author.icon_url, undefined, name)
    assert.ok(!e.fields.some((f) => f.name === "Open") || name === "failure", name)
  }
})

test("with DASHBOARD_URL set every card links to its page", () => {
  process.env.DASHBOARD_URL = "https://dash.example/dashboard"
  for (const [name, c] of Object.entries(everyCard())) {
    const open = card(c).fields.find((f) => f.name === "Open")
    // every link is parsed and its origin and path compared, so a look-alike address cannot pass
    const links = [...(open?.value ?? "").matchAll(/\((https?:[^)\s]+)\)/g)].map((m) => new URL(m[1]))
    assert.ok(links.some((u) => u.origin === "https://dash.example" && u.pathname.startsWith("/dashboard/")), name)
  }
})

test("an error trace cannot break out of its code block", () => {
  const e = card(everyCard().failure)
  const trace = e.fields.find((f) => f.name === "Error").value
  assert.equal(trace.match(/```/g).length, 2)
  assert.ok(trace.startsWith("```\n") && trace.endsWith("\n```"))
  assert.ok(e.title.startsWith("\\[click\\]"))
  // the same holds in the component form, where the trace is a text block of its own
  const block = texts(cardComponents(everyCard().failure)).find((t) => t.startsWith("**Error**"))
  assert.equal(block.match(/```/g).length, 2)
})

test("the job itself is linked where the row has a safe address", () => {
  const c = M.applicationsCard({ apps: [{ status: "Applied", applied_date: "2026-12-07", company: "Acme", role: "Intern", url: "https://example.com/j(1)" }], ...day })
  assert.equal(c.sections[0].lines[0], "**[Acme - Intern](https://example.com/j%281%29)**")
})

test("tones follow the meaning", () => {
  const c = everyCard()
  assert.equal(c.rest.tone, "quiet")
  assert.equal(c.coding.tone, "good")
  assert.equal(c.deadlines.tone, "bad")
  assert.equal(c.streaksDone.tone, "good")
  assert.equal(c.failure.tone, "bad")
  // an everyday checklist is routine and calm. Only the evening streak check, with a chain about to break, asks
  assert.equal(c.routineAm.tone, "quiet")
  assert.equal(c.routinePm.tone, "info")
  assert.equal(c.streaks.tone, "warn")
  assert.equal(M.streakCard({ slot: "am", dateLabel: "Tuesday 8 December", pending: [{ name: "Gym" }], done: [] }).tone, "quiet")
  // nothing these jobs send carries the banner, which is kept for a summary of a whole day or week
  for (const [name, card] of Object.entries(c)) assert.ok(!card.banner, name)
  assert.equal(M.libraryCard({ due: [{ title: "B", days: 3 }] }).tone, "warn")
})

test("the wording of a due date", () => {
  assert.equal(M.dueLabel(-1), "Overdue by 1 day")
  assert.equal(M.dueLabel(-3), "Overdue by 3 days")
  assert.equal(M.dueLabel(0), "Due today")
  assert.equal(M.dueLabel(1), "Due tomorrow")
  assert.equal(M.libraryLabel(1), "Due back in 1 day")
  assert.equal(M.humanUntil(60_000), "now")
  assert.equal(M.humanUntil(45 * 60_000), "in 45 minutes")
  assert.equal(M.humanUntil(26 * 3_600_000), "in 26 hours")
  assert.equal(M.humanUntil(3 * 86_400_000), "in 3 days")
})

const parts = { eyebrow: "Reminders", title: "<script>alert(1)</script>", summary: "A & B", rows: [{ label: "When", value: "Wed 9 Dec" }, { label: "Where", value: "" }], note: "\"quoted\" <b>", button: { label: "Open", href: "https://example.com/x?a=1&b=2" } }

test("the email escapes every value and draws a real button link", () => {
  const html = emailHtml(parts)
  assert.ok(!html.includes("<script>"))
  assert.ok(html.includes("&lt;script&gt;alert(1)&lt;/script&gt;"))
  assert.ok(html.includes("A &amp; B"))
  assert.ok(html.includes("&quot;quoted&quot; &lt;b&gt;"))
  assert.ok(html.includes('<a href="https://example.com/x?a=1&amp;b=2"'))
  assert.ok(html.includes('lang="en-GB"'))
  // a row with no value is left out
  assert.ok(!html.includes("Where"))
})

test("an email button only ever points at an http or https address", () => {
  assert.equal(safeHref("javascript:alert(1)"), null)
  assert.equal(safeHref('https://example.com/"onclick="x'), null)
  const html = emailHtml({ ...parts, button: { label: "Open", href: "javascript:alert(1)" } })
  assert.ok(!html.includes("javascript:"))
  assert.ok(!emailText({ ...parts, button: { label: "Open", href: "javascript:alert(1)" } }).includes("javascript:"))
})

test("the email logo comes from the environment and is left out when unset", () => {
  assert.equal(emailLogo(), null)
  assert.ok(!emailHtml(parts).includes("<img"))
  process.env.DISCORD_BRAND_BASE = "https://cdn.example/brand"
  assert.equal(emailLogo(), "https://cdn.example/brand/png/script-mark-email.png")
  process.env.EMAIL_BRAND_BASE = "https://mail.example/brand/"
  assert.ok(emailHtml(parts).includes('<img src="https://mail.example/brand/png/script-mark-email.png"'))
  process.env.EMAIL_BRAND_BASE = "http://mail.example/brand"
  assert.equal(emailLogo(), null)
})

test("the plain-text twin carries the same facts", () => {
  const text = emailText(parts)
  for (const piece of ["REMINDERS", "<script>alert(1)</script>", "A & B", "When: Wed 9 Dec", "Open: https://example.com/x?a=1&b=2", "Take care,\nZac"]) assert.ok(text.includes(piece), piece)
  assert.ok(!text.includes("Where"))
})

test("the reminder and medication emails keep their subjects and never point at the dashboard", () => {
  process.env.DASHBOARD_URL = "https://dash.example/dashboard"
  const r = M.reminderEmail({ kind: "appointment", title: "Dentist", event_at: "2026-12-09T10:30:00Z", location: "1 Example Street", notes: "<b>Bring the form</b>" }, Date.parse("2026-12-08T08:00:00Z"))
  assert.equal(r.subject, "Appointment reminder: Dentist - Wed 9 Dec, 10:30")
  assert.ok(r.html.includes("&lt;b&gt;Bring the form&lt;/b&gt;"))
  assert.ok(r.html.includes("https://www.google.com/maps/search/?api=1&amp;query=1%20Example%20Street"))
  assert.ok(r.text.includes("When: Wed 9 Dec, 10:30"))
  assert.equal(M.reminderEmail({ kind: "other", title: "Call", event_at: "2026-12-09T10:30:00Z" }).subject, "Reminder: Call - Wed 9 Dec, 10:30")
  const m = M.medicationEmail({ name: "Example drops", dose: "1 drop", notes: "After food" }, "08:00")
  assert.equal(m.subject, "Medication reminder: Example drops at 08:00")
  assert.ok(m.text.includes("Dose: 1 drop") && m.text.includes("Time: 08:00"))
  // the person receiving it may not be the owner
  for (const e of [r, m]) assert.ok(!e.html.includes("dash.example") && !e.text.includes("dash.example"))
})

// ── found in review ─────────────────────────────────────────────────────────────────────────────────────────────

test("every row is one item: a bold label then its value, never several facts strung together with separators", () => {
  for (const [name, c] of Object.entries(everyCard())) {
    for (const sec of c.sections ?? []) {
      for (const line of sec.lines.filter(Boolean)) {
        // free text (notes, an error trace) is the writer's own and keeps its form
        if (["Notes", "Error"].includes(sec.name)) continue
        assert.ok(line.startsWith("**"), `${name}: ${sec.name}: ${line.slice(0, 40)}`)
        assert.ok(!line.includes(" · "), `${name}: ${sec.name}: ${line.slice(0, 40)}`)
        assert.ok(!line.includes("\n"), `${name}: ${sec.name}`)
      }
    }
  }
})

test("no card uses the same heading for a figure and for the list under it", () => {
  for (const [name, c] of Object.entries(everyCard())) {
    const labels = (c.stats ?? []).map((x) => x.label)
    for (const sec of c.sections ?? []) assert.ok(!labels.includes(sec.name), `${name}: "${sec.name}" is a figure and a list`)
  }
})

test("a long deadline or expiry alert shows the first few and counts every one it left out", () => {
  const due = Array.from({ length: 30 }, (_, i) => ({ title: `Made-up coursework ${i}`, type: "coursework", weight_pct: 10, days: i }))
  const expiring = Array.from({ length: 30 }, (_, i) => ({ name: `Made-up item ${i}`, type: "warranty", expiresOn: "2026-12-20", daysLeft: i }))
  for (const [c, label] of [[M.deadlinesCard({ due }), "Made-up coursework"], [M.vaultCard({ expiring }), "Made-up item"]]) {
    for (const text of [texts(cardComponents(c)).join("\n"), card(c).fields.map((f) => f.value).join("\n"), cardText(c)]) {
      // the soonest come first, so those are the ones on the card
      for (let i = 0; i < SECTION_LINES; i++) assert.ok(text.includes(`**${label} ${i}**`), `${label} ${i}`)
      assert.ok(!text.includes(`**${label} ${SECTION_LINES}**`), label)
      assert.ok(text.includes(`-# and ${30 - SECTION_LINES} more`), label)
    }
    // the figures still count all thirty
    assert.equal((c.stats ?? []).reduce((n, x) => n + Number(x.value), 0), 30, label)
  }
})

test("a checklist is two rows of words, to do and done, however long it is", () => {
  const habits = Array.from({ length: 12 }, (_, i) => ({ name: `Habit ${i}`, done: i % 2 === 0 }))
  const c = M.routineCard({ slot: "am", habits, streaks: [] })
  assert.deepEqual(c.sections[0].lines, [
    "**To do** Habit 1, Habit 3, Habit 5, Habit 7, Habit 9, Habit 11",
    "**Done** Habit 0, Habit 2, Habit 4, Habit 6, Habit 8, Habit 10",
  ])
  // a list with nothing in it has no section at all
  assert.deepEqual(c.sections[1].lines, [])
  // past six names the rest are counted, so the line stays one line
  const many = M.routineCard({ slot: "pm", habits: Array.from({ length: 9 }, (_, i) => ({ name: `Habit ${i}`, done: false })), streaks: [] })
  assert.deepEqual(many.sections[0].lines, ["**Habits** Habit 0, Habit 1, Habit 2, Habit 3, Habit 4, Habit 5 and 3 more", ""])
  // done and not done are told apart in words, never by a symbol alone
  assert.ok(!JSON.stringify(c).includes("✅") && !JSON.stringify(c).includes("⬜"))
})

test("a line break in a row's name cannot split its bullet or end its bold early", () => {
  const c = M.deadlinesCard({ due: [{ title: "Lab report\n- fake item\n1. another", type: "course\nwork", days: 2 }] })
  assert.deepEqual(c.sections[1].lines, ["**Lab report - fake item 1. another** due in 2 days (course work)"])
  const music = M.musicCard({ plays: [{ track_name: "Song\nTwo", artist_name: "Artist", album_name: "Album", duration_ms: 1 }], ...day })
  assert.equal(music.sections[0].lines[0], "**Song Two - Artist** 1 play")
  // free-text notes keep the writer's own lines
  const r = M.reminderCard({ kind: "other", title: "Call", event_at: "2026-12-09T10:30:00Z", notes: "one\ntwo" }, Date.parse("2026-12-08T08:00:00Z"))
  assert.deepEqual(r.sections[0].lines, ["one\ntwo"])
})

test("a place with an apostrophe or brackets keeps its Maps button", () => {
  for (const place of ["St Mary's Hospital", "King's Cross (platform 9)", "Queen's Building!", "Café *Central*"]) {
    const r = M.reminderEmail({ kind: "appointment", title: "Visit", event_at: "2026-12-09T10:30:00Z", location: place }, Date.parse("2026-12-08T08:00:00Z"))
    assert.ok(r.html.includes("Open the place in Maps"), place)
    assert.ok(r.text.includes("Open the place in Maps: https://www.google.com/maps/search/?api=1&query="), place)
    assert.equal(safeHref(M.mapLink(place)), M.mapLink(place), place)
    // the address still reads back as the place
    assert.equal(new URL(M.mapLink(place)).searchParams.get("query"), place)
  }
  assert.equal(M.mapLink("St Mary's Hospital"), "https://www.google.com/maps/search/?api=1&query=St%20Mary%27s%20Hospital")
  // a place that is only spaces gets no button
  assert.ok(!M.reminderEmail({ kind: "other", title: "Call", event_at: "2026-12-09T10:30:00Z", location: "   " }).html.includes("Maps"))
})

test("a reminder with a missing or unreadable time is still built", () => {
  for (const bad of ["bad", null, undefined, ""]) {
    const row = { kind: "meeting", title: "Sync", event_at: bad }
    const c = M.reminderCard(row)
    assert.equal(c.stats[0].value, "Time not set")
    assert.equal(c.summary, "This reminder has no time set.")
    assert.ok(card(c).title)
    const e = M.reminderEmail(row)
    assert.equal(e.subject, "Meeting reminder: Sync - Time not set")
    assert.ok(e.html.includes("Time not set") && e.text.includes("When: Time not set"))
    assert.ok(!e.html.includes("NaN") && !e.text.includes("NaN") && !JSON.stringify(c).includes("NaN"))
  }
  assert.equal(M.fmtWhen("bad"), M.NO_TIME)
  assert.equal(M.humanUntil(NaN), null)
})

// relative luminance contrast between two #rrggbb colours, as WCAG defines it
function contrast(a, b) {
  const lum = (hex) => {
    const [r, g, bl] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * bl
  }
  const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x)
  return (hi + 0.05) / (lo + 0.05)
}

test("the email says it supports light and dark clients and holds a strong contrast in both", () => {
  process.env.EMAIL_BRAND_BASE = "https://mail.example/brand"
  const html = emailHtml(parts)
  assert.ok(html.includes('<meta name="color-scheme" content="light dark">'))
  assert.ok(html.includes('<meta name="supported-color-schemes" content="light dark">'))
  assert.ok(html.includes("@media (prefers-color-scheme:dark){"))
  // every coloured piece carries the class its dark rule needs
  for (const cls of ["em-page", "em-card", "em-text", "em-muted", "em-accent", "em-rule", "em-note", "em-btn"]) {
    assert.ok(html.includes(`.${cls}{`), `no dark rule for ${cls}`)
    assert.ok(new RegExp(`class="[^"]*\\b${cls}\\b`).test(html), `nothing uses ${cls}`)
  }
  // the dark mark sits on its own white tile, so it keeps its contrast when the card turns dark
  assert.match(html, /<td bgcolor="#ffffff" style="background:#ffffff;[^"]*"><img src="https:\/\/mail\.example\/brand\/png\/script-mark-email\.png"/)
  // light: text, muted text and the button label
  assert.ok(contrast(C.text, "#ffffff") >= 7)
  assert.ok(contrast(C.muted, "#ffffff") >= 7)
  assert.ok(contrast("#ffffff", C.primary) >= 7)
  assert.ok(contrast(C.primary, "#ffffff") >= 7)
  // dark: the same pieces on the dark card and the note's surface
  for (const bg of [DARK.card, DARK.surface, DARK.page]) {
    assert.ok(contrast(DARK.text, bg) >= 7, `text on ${bg}`)
    assert.ok(contrast(DARK.muted, bg) >= 7, `muted on ${bg}`)
    assert.ok(contrast(DARK.primary, bg) >= 7, `accent on ${bg}`)
  }
  // the button's pale edge marks it out against the dark card
  assert.ok(contrast(DARK.primary, DARK.card) >= 3)
})

test("the email button is a table cell with a real link and a target tall enough to press", () => {
  const html = emailHtml(parts)
  const m = /<td class="em-btn" bgcolor="#2445a8" style="[^"]*border:2px solid #2445a8;[^"]*"><a href="https:\/\/example\.com\/x\?a=1&amp;b=2" style="([^"]*)">Open<\/a><\/td>/.exec(html)
  assert.ok(m, "the button is not a table cell around a link")
  // 12 + 20 + 12 of padding and line, plus the 2px border top and bottom
  assert.ok(m[1].includes("padding:12px 22px") && m[1].includes("line-height:20px") && m[1].includes("font-size:16px"))
  // nothing in the email is set smaller than 13px
  for (const size of html.matchAll(/font-size:(\d+)px/g)) assert.ok(Number(size[1]) >= 13, `font-size ${size[1]}px`)
})

test("the failure reporter falls back to a plain line when its own card cannot be built", async () => {
  process.env.DISCORD_WEBHOOK_ERRORS = "https://hooks.test/errors"
  process.env.GITHUB_SERVER_URL = "https://example.com"
  process.env.GITHUB_REPOSITORY = "owner/repo"
  process.env.GITHUB_RUN_ID = "42"
  const realFetch = globalThis.fetch
  const realError = console.error
  const calls = []
  const logged = []
  console.error = (...a) => logged.push(a.join(" "))
  try {
    globalThis.fetch = async (url, init) => {
      calls.push({ url, body: JSON.parse(init.body) })
      return new Response(null, { status: 204 })
    }
    // an error whose own fields throw when read, so the card cannot be built
    const broken = { get stack() { throw new Error("unreadable") } }
    await postFailure("sample-job", broken)
    assert.deepEqual(calls[0], { url: "https://hooks.test/errors", body: { content: "sample-job failed. https://example.com/owner/repo/actions/runs/42", allowed_mentions: { parse: [] } } })

    // the usual path posts the card, as components to the address that asks Discord to read them
    await postFailure("sample-job", new Error("made-up"))
    assert.equal(calls[1].url, "https://hooks.test/errors?with_components=true")
    assert.equal(calls[1].body.flags, COMPONENTS_V2)
    assert.ok(texts(calls[1].body.components)[0].startsWith("## sample-job failed\n-# Automations · Problem · "))
    assert.deepEqual(calls[1].body.allowed_mentions, { parse: [] })

    // a failed post never throws and never prints the webhook address, which is the credential
    process.env.DISCORD_WEBHOOK_ERRORS = "https://hooks.test/secret-token"
    globalThis.fetch = async (url) => {
      throw new TypeError(`Failed to parse URL from ${url}`)
    }
    await postFailure("sample-job", new Error("made-up"))
    globalThis.fetch = async () => new Response("no", { status: 404 })
    await postFailure("sample-job", new Error("made-up"))
    assert.equal(logged.length, 2)
    assert.ok(!logged.join(" ").includes("secret-token"))
    assert.ok(logged[1].includes("404"))

    // with no webhook set nothing is posted at all
    delete process.env.DISCORD_WEBHOOK_ERRORS
    globalThis.fetch = async () => assert.fail("nothing should be posted without a webhook")
    await postFailure("sample-job", new Error("made-up"))
  } finally {
    globalThis.fetch = realFetch
    console.error = realError
  }
})
