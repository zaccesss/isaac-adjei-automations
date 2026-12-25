// runs each Node job from start to finish against a stand-in network (helpers/fake-fetch.mjs): made-up rows in,
// recorded posts out. It proves the script, the builders and the card still fit together and that every post is a
// well-formed card that cannot ping anyone. It also proves the brand pictures and dashboard links appear exactly when
// their settings are present. Nothing leaves the machine: an address the stand-in does not know fails the run.
// Run with: node --test tests-node/*.test.mjs
import assert from "node:assert/strict"
import { execFile } from "node:child_process"
import { mkdtempSync, readFileSync, rmSync, existsSync } from "node:fs"
import { tmpdir } from "node:os"
import { dirname, join } from "node:path"
import { test } from "node:test"
import { fileURLToPath } from "node:url"
import { COMPONENT_LIMITS, COMPONENTS_V2, TONE_COLOUR, countComponents } from "../scripts/lib/discord-format.mjs"

const here = dirname(fileURLToPath(import.meta.url))
const root = join(here, "..")
const helper = join(here, "helpers", "fake-fetch.mjs")
const hook = (name) => `https://hooks.test/${name}`

// every job, the webhooks it should post to and how many emails it should send
const JOBS = [
  { script: "daily-analytics.mjs", hooks: ["applications", "posts", "fitness", "music"], env: { DISCORD_WEBHOOK_APPLICATIONS: hook("applications"), DISCORD_WEBHOOK_POSTS: hook("posts"), DISCORD_WEBHOOK_FITNESS: hook("fitness"), DISCORD_WEBHOOK_MUSIC: hook("music") } },
  { script: "daily-alerts.mjs", hooks: ["deadlines", "library"], env: { DISCORD_WEBHOOK_DEADLINES: hook("deadlines"), DISCORD_WEBHOOK_LIBRARY: hook("library") } },
  { script: "daily-coding-summary.mjs", hooks: ["coding"], env: { DISCORD_WEBHOOK_CODING: hook("coding") } },
  { script: "routine.mjs", hooks: ["routine"], env: { DISCORD_WEBHOOK_ROUTINE: hook("routine"), SLOT: "am" } },
  { script: "send-streak-reminder.mjs", hooks: ["streaks"], env: { DISCORD_WEBHOOK_STREAKS: hook("streaks"), SLOT: "am" } },
  { script: "vault-expiry-check.mjs", hooks: ["vault"], env: { DISCORD_WEBHOOK_VAULT: hook("vault") } },
  { script: "reminders.mjs", hooks: ["reminders"], emails: 1, env: { DISCORD_WEBHOOK_REMINDERS: hook("reminders"), RESEND_API_KEY: "made-up" } },
  { script: "medication-reminders.mjs", hooks: ["reminders"], emails: 1, env: { DISCORD_WEBHOOK_REMINDERS: hook("reminders"), RESEND_API_KEY: "made-up" } },
]

const SETTINGS = { DASHBOARD_URL: "https://dash.example/dashboard", DISCORD_BRAND_BASE: "https://cdn.example/brand", DISCORD_BRAND_BANNER: "png/banner.png" }

function run(job, extra = {}) {
  const dir = mkdtempSync(join(tmpdir(), "rehearsal-"))
  const log = join(dir, "posts.jsonl")
  // a clean environment: nothing from the machine running the tests can reach the job
  const env = { PATH: process.env.PATH, SUPABASE_URL: "https://db.test", SUPABASE_SERVICE_ROLE_KEY: "made-up", FORCE: "1", FAKE_LOG: log, ...job.env, ...extra }
  return new Promise((resolve) => {
    execFile(process.execPath, ["--import", helper, join(root, "scripts", job.script)], { env, cwd: root, timeout: 30_000 }, (error, stdout, stderr) => {
      const posts = existsSync(log) ? readFileSync(log, "utf8").trim().split("\n").filter(Boolean).map((l) => JSON.parse(l)) : []
      rmSync(dir, { recursive: true, force: true })
      resolve({ code: error ? (error.code ?? 1) : 0, stdout, stderr, posts })
    })
  })
}

// every text block, button and picture in a component message, wherever it is nested
function walk(list, found = { text: [], buttons: [], pictures: [] }) {
  for (const c of list ?? []) {
    if (c.type === 10) found.text.push(c.content)
    if (c.type === 2) found.buttons.push(c)
    if (c.type === 11) found.pictures.push({ url: c.media.url, alt: c.description })
    if (c.type === 12) for (const i of c.items) found.pictures.push({ url: i.media.url, alt: i.description })
    walk(c.components, found)
    if (c.accessory) walk([c.accessory], found)
  }
  return found
}

function assertCard(post, where) {
  const body = post.body
  // no card can ping anyone, whatever text a row held
  assert.deepEqual(body.allowed_mentions, { parse: [] }, where)
  // the card goes out as layout components, to the address that asks Discord to read them
  assert.equal(body.flags, COMPONENTS_V2, where)
  assert.equal(post.query, "with_components=true", where)
  assert.equal(body.embeds, undefined, where)
  assert.equal(body.content, undefined, where)
  assert.equal(body.components.length, 1, where)
  assert.equal(body.components[0].type, 17, where)
  assert.ok(countComponents(body.components) <= COMPONENT_LIMITS.components, where)
  const parts = walk(body.components)
  assert.ok(parts.text.join("").length <= COMPONENT_LIMITS.text, where)
  // the header: a title, then the area and the tone in words, so the tone never rests on the accent colour
  assert.match(parts.text[0], /^## .+\n-# .+ · (Update|Good news|Needs you|Problem|Routine) · <t:\d+:f>$/, where)
  // a webhook may only send link buttons and every picture has words for a screen reader
  for (const b of parts.buttons) assert.ok(b.style === 5 && b.label && b.url.startsWith("https://") && !b.custom_id, where)
  for (const p of parts.pictures) assert.ok(p.url.startsWith("https://") && p.alt, where)
  assert.ok(parts.buttons.length <= 4, where)
  // short by design: no section runs past three rows and its closing note
  for (const t of parts.text.slice(1)) assert.ok(t.split("\n").length <= 5 || t.includes("```"), `${where}: ${t.slice(0, 40)}`)
  const text = JSON.stringify(body)
  assert.ok(!text.includes("](https://evil.example"), `${where}: a masked link got through`)
  return parts
}

for (const job of JOBS) {
  test(`${job.script} posts well-formed cards with no pictures or dashboard links when nothing is set`, async () => {
    const r = await run(job)
    assert.equal(r.code, 0, r.stderr)
    const cards = r.posts.filter((p) => p.to === "discord")
    assert.deepEqual([...new Set(cards.map((p) => p.hook))].sort(), [...new Set(job.hooks)].sort())
    for (const p of cards) {
      const parts = assertCard(p, `${job.script} to ${p.hook}`)
      assert.deepEqual(parts.pictures, [])
      assert.deepEqual(parts.buttons, [])
    }
    const mails = r.posts.filter((p) => p.to === "email")
    assert.equal(mails.length, job.emails ?? 0)
    for (const m of mails) {
      assert.ok(m.body.subject && m.body.text && m.body.html.startsWith("<!doctype html>"))
      assert.equal(m.body.to, "someone@example.com")
    }
  })

  test(`${job.script} carries the brand marks and dashboard links when they are set`, async () => {
    const r = await run(job, SETTINGS)
    assert.equal(r.code, 0, r.stderr)
    const cards = r.posts.filter((p) => p.to === "discord")
    assert.ok(cards.length >= job.hooks.length)
    for (const p of cards) {
      const parts = assertCard(p, `${job.script} to ${p.hook}`)
      // the logo beside the title and never the banner, which is kept for a summary of a whole day or week
      assert.deepEqual(parts.pictures, [{ url: "https://cdn.example/brand/png/app-icon-512.png", alt: "Isaac Adjei logo" }])
      assert.ok(parts.buttons.length >= 1)
      for (const b of parts.buttons) assert.ok(b.url === "https://dash.example/dashboard" || b.url.startsWith("https://dash.example/dashboard/"), b.url)
    }
    // an email can go to someone other than the owner, so it never points at the dashboard
    for (const m of r.posts.filter((p) => p.to === "email")) {
      assert.ok(!m.body.html.includes("dash.example") && !m.body.text.includes("dash.example"))
      assert.ok(m.body.html.includes('<img src="https://cdn.example/brand/png/script-mark-email.png"'))
    }
  })
}

test("a routine checklist is calm in its word and its colour", async () => {
  const r = await run(JOBS.find((j) => j.script === "routine.mjs"), SETTINGS)
  const post = r.posts.find((p) => p.to === "discord")
  assert.ok(walk(post.body.components).text[0].includes(" · Routine · "))
  assert.equal(post.body.components[0].accent_color, TONE_COLOUR.quiet)
})

test("a reminder for a place with an apostrophe keeps its Maps button and its notes keep their lines", async () => {
  const r = await run(JOBS.find((j) => j.script === "reminders.mjs"))
  const mail = r.posts.find((p) => p.to === "email").body
  assert.ok(mail.html.includes("Open the place in Maps"))
  assert.ok(mail.text.includes("query=St%20Mary%27s%20Hospital"))
  const notes = walk(r.posts.find((p) => p.to === "discord").body.components).text.find((t) => t.startsWith("**Notes**"))
  assert.equal(notes, "**Notes**\nBring the form.\nAsk about the next visit.")
  // the job records that the reminder went out
  assert.ok(r.posts.some((p) => p.to === "database" && p.table === "reminders" && p.method === "PATCH" && p.body.sent_leads.includes(1440)))
})

test("a rate-limited post is tried once more and the job still succeeds", async () => {
  const r = await run(JOBS.find((j) => j.script === "vault-expiry-check.mjs"), { FAKE_DISCORD_STATUS: "429,204" })
  assert.equal(r.code, 0, r.stderr)
  assert.deepEqual(r.posts.filter((p) => p.to === "discord").map((p) => p.status), [429, 204])
})

test("a card whose components are refused goes out again as an embed and the job still succeeds", async () => {
  const r = await run(JOBS.find((j) => j.script === "vault-expiry-check.mjs"), { FAKE_DISCORD_STATUS: "400,204", ...SETTINGS })
  assert.equal(r.code, 0, r.stderr)
  const posts = r.posts.filter((p) => p.to === "discord")
  assert.deepEqual(posts.map((p) => [p.status, p.query]), [[400, "with_components=true"], [204, ""]])
  const e = posts[1].body.embeds[0]
  assert.equal(posts[1].body.flags, undefined)
  assert.deepEqual(posts[1].body.allowed_mentions, { parse: [] })
  assert.equal(e.author.name, "Isaac Adjei")
  assert.match(e.footer.text, /^Vault · (Needs you|Problem)$/)
  assert.ok(e.fields.at(-1).name === "Open" && e.fields.at(-1).value.includes("](https://dash.example/dashboard/"))
})

test("a post Discord refuses in both forms fails the job instead of passing in silence", async () => {
  const r = await run(JOBS.find((j) => j.script === "vault-expiry-check.mjs"), { FAKE_DISCORD_STATUS: "400" })
  assert.equal(r.code, 1)
  assert.equal(r.posts.filter((p) => p.to === "discord").length, 2)
  assert.ok(r.stderr.includes("Discord webhook failed: 400"))
})

test("a crashed job reports to #errors with a card and exits non-zero", async () => {
  // no rows can be read without the database address, so the first read throws
  const r = await run({ script: "daily-alerts.mjs", env: { DISCORD_WEBHOOK_DEADLINES: hook("deadlines"), DISCORD_WEBHOOK_ERRORS: hook("errors"), SUPABASE_URL: "https://elsewhere.test" } })
  assert.equal(r.code, 1)
  const report = r.posts.find((p) => p.to === "discord" && p.hook === "errors")
  const parts = assertCard(report, "failure report")
  assert.match(parts.text[0], /^## daily-alerts failed\n-# Automations · Problem · /)
  // the trace sits in a code block of its own under the header
  assert.ok(parts.text.some((t) => t.startsWith("**Error**\n```\n") && t.endsWith("\n```")))
})

const SPOTIFY = { script: "spotify-history.mjs", env: { SPOTIFY_CLIENT_ID: "id", SPOTIFY_CLIENT_SECRET: "made-up", SPOTIFY_REFRESH_TOKEN: "own" } }
const asked = (r) => r.posts.filter((p) => p.to === "spotify").map((p) => p.token)
const stored = JSON.stringify({ spotify_tokens: { refresh_token: "dashboard", authorised_at: "2026-12-24T10:00:00Z" } })

test("the play history reads with the dashboard's sign-in first", async () => {
  const r = await run(SPOTIFY, { FAKE_CONFIG: stored })
  assert.equal(r.code, 0, r.stderr)
  assert.deepEqual(asked(r), ["dashboard"])
  assert.equal(r.posts.find((p) => p.table === "listening_history").body[0].track_name, "Sample Song")
})

test("the play history falls back to its own sign-in and never prints either", async () => {
  const ended = await run(SPOTIFY, { FAKE_CONFIG: stored, FAKE_REFUSED: "dashboard" })
  assert.equal(ended.code, 0, ended.stderr)
  assert.equal(asked(ended).at(-1), "own")
  assert.ok(ended.posts.some((p) => p.table === "listening_history"))
  assert.match(ended.stdout, /The stored sign-in was refused: token 400/)
  assert.ok(!`${ended.stdout}${ended.stderr}`.includes("dashboard"))
  const none = await run(SPOTIFY)
  assert.equal(none.code, 0, none.stderr)
  assert.deepEqual(asked(none), ["own"])
})

test("a renewed token is kept with the day it was approved", async () => {
  const r = await run(SPOTIFY, { FAKE_CONFIG: stored, FAKE_NEW_TOKEN: "newer" })
  assert.equal(r.code, 0, r.stderr)
  const saved = r.posts.find((p) => p.table === "config")
  assert.deepEqual(saved?.body, { value: { refresh_token: "newer", authorised_at: "2026-12-24T10:00:00Z" } })
  // a sign-in made meanwhile has another day so this one cannot write over it and no token travels in an address
  assert.match(decodeURIComponent(saved.query), /value->>authorised_at=eq\.2026-12-24T10:00:00Z/)
  assert.ok(!saved.query.includes("dashboard"))
})

test("a renewed token that cannot be saved does not cost the run its plays", async () => {
  const r = await run(SPOTIFY, { FAKE_CONFIG: stored, FAKE_NEW_TOKEN: "newer", FAKE_CONFIG_LOCKED: "1" })
  assert.equal(r.code, 0, r.stderr)
  assert.deepEqual(asked(r), ["dashboard"])
  assert.ok(r.posts.some((p) => p.table === "listening_history"))
  assert.match(r.stderr, /could not be saved: answered 500/)
})

test("the play history fails out loud when both sign-ins have ended", async () => {
  const r = await run(SPOTIFY, { FAKE_CONFIG: stored, FAKE_REFUSED: "dashboard,own", DISCORD_WEBHOOK_ERRORS: hook("errors") })
  assert.equal(r.code, 1)
  assert.ok(r.posts.some((p) => p.to === "discord" && p.hook === "errors"))
})

test("a dashboard check that stopped is reported once and one that is late by an hour or has never run is not", async () => {
  const job = JOBS.find((j) => j.script === "vault-expiry-check.mjs")
  const at = (hours) => JSON.stringify({ last_site_check: { at: new Date(Date.now() - hours * 3_600_000).toISOString(), status: "success" } })
  const errors = (r) => r.posts.filter((p) => p.to === "discord" && p.hook === "errors")
  const env = { DISCORD_WEBHOOK_ERRORS: hook("errors") }
  const late = await run(job, { ...env, FAKE_CONFIG: at(50) })
  assert.equal(late.code, 0, late.stderr)
  assert.equal(errors(late).length, 1)
  assertCard(errors(late)[0], "late check")
  // the expiry alert still goes out
  assert.ok(late.posts.some((p) => p.hook === "vault"))
  // it runs where the vault alert is switched off too
  assert.equal(errors(await run(job, { ...env, DISCORD_WEBHOOK_VAULT: "", FAKE_CONFIG: at(50) })).length, 1)
  assert.equal(errors(await run(job, { ...env, FAKE_CONFIG: at(24) })).length, 0)
  assert.equal(errors(await run(job, env)).length, 0)
})
