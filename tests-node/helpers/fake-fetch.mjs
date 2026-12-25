// stands in for the network when a job script is run by tests-node/jobs-rehearsal.test.mjs. Loaded with
// node --import before the script, it replaces fetch so the script reads made-up rows and its posts are written to
// a file instead of being sent. Any address it does not know throws, which proves the job calls nothing else.
//
// FAKE_LOG            the file each recorded post is added to, one JSON object per line
// FAKE_CONFIG         optional JSON object of config rows by key, such as a stored sign-in or a job's last run
// FAKE_CONFIG_LOCKED  optional, makes every change to the config table fail
// FAKE_REFUSED        optional comma-separated refresh tokens Spotify answers with invalid_grant
// FAKE_DISCORD_STATUS optional comma-separated statuses the webhook answers with in turn (the last one repeats),
//                     for rehearsing a rate limit or a refusal
import { appendFileSync } from "node:fs"

const DB = "https://db.test/rest/v1/"
const HOOKS = "https://hooks.test/"
const DAY = 86_400_000
const london = (ms) => new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/London" }).format(new Date(ms))
const now = Date.now()
const today = london(now)
const yesterday = london(now - DAY)

// made-up rows for every table the jobs read. Some text is hostile on purpose, so the rehearsal also shows it
// arrives as plain text
const ROWS = {
  applications: [
    { status: "Applied", applied_date: yesterday, company: "Example Systems", role: "Software Intern", category: "Software", location: "London", work_mode: "Hybrid", deadline: null, url: "https://example.com/jobs/1" },
    { status: "Not Applied", applied_date: null, company: "Demo [Robotics](https://evil.example)", role: "Intern @everyone", category: "Hardware", location: "Bristol", work_mode: null, deadline: london(now + 2 * DAY), url: "https://example.com/jobs/2" },
  ],
  blog_read_events: [{ slug: "a-made-up-post", post_type: "blog", depth: 25 }, { slug: "a-made-up-post", post_type: "blog", depth: 100 }],
  strava_activities: [{ sport_type: "Run", distance_m: 5000, moving_time_s: 1800, average_heartrate: 150, max_heartrate: 170, calories: 300, total_elevation_gain_m: 20 }],
  listening_history: [{ track_name: "Sample Song", artist_name: "Example Artist", album_name: "Made-Up Album", duration_ms: 200000 }],
  uni_deadlines: [{ title: "EXAMPLE1 lab report", type: "coursework", due_date: london(now + DAY), weight_pct: 20, status: "in_progress" }],
  uni_library_books: [{ title: "A Made-Up Guide to Circuits", due_date: today }],
  wakatime_daily: [{ date: yesterday, total_seconds: 7200 }, { date: london(now - 2 * DAY), total_seconds: 3600 }],
  habits: [{ id: 1, name: "Read" }, { id: 2, name: "Walk" }],
  habit_logs: [{ habit_id: 1 }],
  streaks: [{ id: 1, name: "Code", icon: "🔥" }, { id: 2, name: "Gym", icon: "💪" }],
  streak_logs: [{ streak_id: 1 }],
  vault: [{ name: "Example service key", type: "api_key", key_expiry: london(now + 5 * DAY), card_expiry: "01/27" }],
  inventory_items: [{ name: "Sample laptop", category: "tech", warranty_expiry: london(now + 10 * DAY) }],
  reminders: [{ id: 7, kind: "appointment", title: "Dentist check-up", event_at: new Date(now + 3_600_000).toISOString(), location: "St Mary's Hospital", notes: "Bring the form.\nAsk about the next visit.", lead_minutes: [1440], sent_leads: [], channels: ["discord", "email"], email: "someone@example.com" }],
  medication_reminders: [{ id: 9, name: "Example eye drops", label: "Me", dose: "1 drop", notes: "After food", times: ["00:00"], channels: ["discord", "email"], email: "someone@example.com" }],
  medication_doses: [],
}

const record = (entry) => appendFileSync(process.env.FAKE_LOG, `${JSON.stringify(entry)}\n`)
const reply = (status, body, headers = {}) => new Response(status === 204 ? null : typeof body === "string" ? body : JSON.stringify(body), { status, headers })

const CONFIG = JSON.parse(process.env.FAKE_CONFIG || "{}")
const refused = (process.env.FAKE_REFUSED || "").split(",").filter(Boolean)

const statuses = (process.env.FAKE_DISCORD_STATUS || "204").split(",").map(Number)
let discordCalls = 0

globalThis.fetch = async (input, init = {}) => {
  const url = String(input)
  const method = (init.method || "GET").toUpperCase()
  if (url.startsWith(HOOKS)) {
    const status = statuses[Math.min(discordCalls++, statuses.length - 1)]
    // the hook's name and its query are recorded apart, so a test can see whether components were asked for
    const [hook, query = ""] = url.slice(HOOKS.length).split("?")
    record({ to: "discord", hook, query, status, body: JSON.parse(init.body) })
    if (status === 429) return reply(429, { message: "You are being rate limited.", retry_after: 0.01 }, { "retry-after": "0.01" })
    return status === 204 ? reply(204) : reply(status, { message: "refused" })
  }
  if (url === "https://api.resend.com/emails") {
    record({ to: "email", body: JSON.parse(init.body) })
    return reply(200, { id: "made-up" })
  }
  if (url.startsWith(DB)) {
    const table = url.slice(DB.length).split("?")[0]
    if (method === "GET" && table === "config") {
      const key = new URL(url).searchParams.get("key")?.replace("eq.", "")
      return reply(200, key in CONFIG ? [{ value: CONFIG[key] }] : [])
    }
    if (method === "GET") return reply(200, ROWS[table] ?? [])
    record({ to: "database", method, table, query: new URL(url).search, body: init.body ? JSON.parse(init.body) : null })
    if (table === "config" && process.env.FAKE_CONFIG_LOCKED) return reply(500, "")
    // the day's claim answers with the row it made, which means "first run today"
    if (table === "cron_runs" && method === "POST") return reply(200, [{ job: "claimed" }])
    if (table === "listening_history") return reply(201, JSON.parse(init.body))
    return method === "POST" ? reply(201, "") : reply(204)
  }
  if (url === "https://accounts.spotify.com/api/token") {
    const token = new URLSearchParams(init.body).get("refresh_token")
    record({ to: "spotify", token })
    return refused.includes(token) ? reply(400, { error: "invalid_grant" }) : reply(200, { access_token: `access-${token}`, ...(process.env.FAKE_NEW_TOKEN ? { refresh_token: process.env.FAKE_NEW_TOKEN } : {}) })
  }
  if (url.startsWith("https://api.spotify.com/v1/me/player/recently-played")) {
    return reply(200, { items: [{ played_at: new Date(now).toISOString(), track: { id: "t1", name: "Sample Song", artists: [{ name: "Example Artist" }], album: { name: "Made-Up Album", images: [] }, duration_ms: 200000 } }] })
  }
  throw new Error(`the rehearsal reached for an address it does not know: ${new URL(url).host}`)
}
