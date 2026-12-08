// posts a daily analytics summary to each dashboard analytics channel (Applications, Posts, Fitness,
// music) for the day that just ended. Runs just after midnight UK, once the coding recap is out, so the
// numbers are waiting first thing. Resilient to GitHub Actions cron being delayed or
// dropped: the workflow fires from a frequent morning schedule, this proceeds only once the London hour has
// reached the target and alreadyRanToday claims (job, UK-day) so it sends exactly once whenever a run
// finally lands. Node only, no deps. Each channel is optional - a page is skipped if its webhook is unset.
import { londonDate, londonHour, alreadyRanToday, releaseClaim } from "./lib/uk-cron.mjs"
import { guard } from "./lib/report-failure.mjs"
import { sendCard } from "./lib/discord-format.mjs"
import { applicationsCard, fitnessCard, musicCard, postsCard } from "./lib/messages.mjs"

guard("daily-analytics")

const SUPABASE_URL = process.env.SUPABASE_URL
const SUPABASE_KEY = process.env.SUPABASE_SERVICE_ROLE_KEY
const TARGET_HOUR = 1

if (!SUPABASE_URL || !SUPABASE_KEY) {
  console.log("Missing Supabase env - skipping.")
  process.exit(0)
}

async function get(path) {
  const res = await fetch(`${SUPABASE_URL}/rest/v1/${path}`, {
    headers: { apikey: SUPABASE_KEY, Authorization: `Bearer ${SUPABASE_KEY}` },
  })
  if (!res.ok) throw new Error(`Supabase ${res.status}: ${await res.text()}`)
  return res.json()
}

// page past PostgREST's 1000-row cap. The caller passes a path already carrying its filters and a
// stable order; offset/limit is appended and pages are read until a short one. Needed for applications, where the
// scraped rows (thousands of them) otherwise fill the first 1000 and evict the real ones.
async function getAll(pathBase) {
  const rows = []
  for (let offset = 0; ; offset += 1000) {
    const page = await get(`${pathBase}&offset=${offset}&limit=1000`)
    rows.push(...page)
    if (page.length < 1000) break
  }
  return rows
}

// each section builds its card in lib/messages.mjs; a page with no webhook set is skipped
async function send(webhook, c) {
  if (!webhook) return false
  const res = await sendCard(webhook, c)
  if (!res.ok) console.error(`Discord "${c.area}": ${res.status} ${await res.text()}`)
  return res.ok
}

// gate + claim (skipped by FORCE=1 for manual test runs).
if (process.env.FORCE !== "1") {
  if (londonHour() < TARGET_HOUR) {
    console.log(`Too early (${londonHour()} < ${TARGET_HOUR} UK) - skipping.`)
    process.exit(0)
  }
  if (await alreadyRanToday("daily-analytics")) {
    console.log("Already ran today - skipping.")
    process.exit(0)
  }
}

const yesterday = londonDate(new Date(Date.now() - 24 * 60 * 60 * 1000))
const dayStart = `${yesterday}T00:00:00`
const dayEnd = `${yesterday}T23:59:59`
const label = new Date(`${yesterday}T12:00:00`).toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long", timeZone: "Europe/London" })

let sent = 0

// ── Applications ──
try {
  // exclude the scraped rows server-side (they are not real applications and there are thousands) and
  // page the rest, so the counts reflect every genuine application rather than a truncated first 1000.
  const apps = await getAll(`applications?select=status,applied_date,company,role,category,location,work_mode,deadline,url&status=neq.scraped&order=id`)
  const today = londonDate(new Date())
  const weekOut = londonDate(new Date(Date.now() + 7 * 86400000))
  if (await send(process.env.DISCORD_WEBHOOK_APPLICATIONS, applicationsCard({ apps, yesterday, today, weekOut, label }))) sent++
} catch (e) {
  console.error("applications:", e.message)
}

// ── Posts (scroll-depth opens + finished reads) ──
try {
  const events = await get(`blog_read_events?select=slug,post_type,depth&depth=in.(25,100)&created_at=gte.${dayStart}&created_at=lte.${dayEnd}&limit=5000`)
  if (await send(process.env.DISCORD_WEBHOOK_POSTS, postsCard({ events, label }))) sent++
} catch (e) {
  console.error("posts:", e.message)
}

// ── Fitness (yesterday's Strava activities) ──
try {
  const acts = await get(
    `strava_activities?select=sport_type,distance_m,moving_time_s,average_heartrate,max_heartrate,calories,total_elevation_gain_m&start_date=gte.${dayStart}&start_date=lte.${dayEnd}&order=start_date&limit=100`,
  )
  if (await send(process.env.DISCORD_WEBHOOK_FITNESS, fitnessCard({ acts, label }))) sent++
} catch (e) {
  console.error("fitness:", e.message)
}

// ── Music (yesterday's scrobbles from the collector) ──
try {
  const plays = await get(`listening_history?select=track_name,artist_name,album_name,duration_ms&played_at=gte.${dayStart}&played_at=lte.${dayEnd}&limit=2000`)
  if (await send(process.env.DISCORD_WEBHOOK_MUSIC, musicCard({ plays, label }))) sent++
} catch (e) {
  console.error("music:", e.message)
}

// if every section failed, the day produced nothing. alreadyRanToday already claimed it up front to
// stop a double-post, so release that claim for a later run to retry and exit non-zero so Healthchecks
// /fail fires instead of this reading as a clean, complete run.
if (sent === 0) {
  await releaseClaim("daily-analytics")
  console.error(`Daily analytics for ${yesterday}: every section failed, nothing posted. Released the claim to retry.`)
  process.exit(1)
}

console.log(`Daily analytics done for ${yesterday}. ${sent} channel(s) posted.`)
