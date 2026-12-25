// records Spotify plays into the listening_history table so the dashboard and lab pages can show
// real listening analytics - play counts, active hours, streaks - that the Spotify API alone cannot
// give (it only returns top-N and the last 50 plays). It fetches the recently-played endpoint and upserts
// each play, deduped by played_at. Node only, no deps.

import { guard } from "./lib/report-failure.mjs"

guard("spotify-history")

const CID = process.env.SPOTIFY_CLIENT_ID
const SEC = process.env.SPOTIFY_CLIENT_SECRET
const RT = process.env.SPOTIFY_REFRESH_TOKEN
const SUPABASE_URL = process.env.SUPABASE_URL
const SERVICE_KEY = process.env.SUPABASE_SERVICE_ROLE_KEY

if (!SUPABASE_URL || !SERVICE_KEY) {
  console.error("Set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY.")
  process.exit(1)
}
if (!CID || !SEC) {
  console.log("Spotify credentials not set (SPOTIFY_CLIENT_ID, SPOTIFY_CLIENT_SECRET) - skipping.")
  process.exit(0)
}

// Spotify occasionally throws a one-off network error or a transient 403/5xx that clears on the very
// next call - retrying beats letting a blip page #errors for a job that runs hourly anyway.
async function retry(fn, attempts = 3) {
  let lastErr
  for (let i = 0; i < attempts; i++) {
    try {
      return await fn()
    } catch (e) {
      lastErr = e
      if (i < attempts - 1) await new Promise((r) => setTimeout(r, 1000 * (i + 1)))
    }
  }
  throw lastErr
}

const dbHeaders = { apikey: SERVICE_KEY, Authorization: `Bearer ${SERVICE_KEY}`, "Content-Type": "application/json" }

// the sign-in started from the dashboard's Settings page. Spotify ends every sign-in six months after it was approved and
// the dashboard renews this one, which is why it is tried before the job's own secret. Null when there is none or it cannot be read
async function storedSignIn() {
  try {
    const res = await fetch(`${SUPABASE_URL}/rest/v1/config?select=value&key=eq.spotify_tokens`, { headers: dbHeaders })
    if (!res.ok) throw new Error(`answered ${res.status}`)
    const value = (await res.json())[0]?.value
    return value?.refresh_token ? value : null
  } catch (e) {
    console.log(`The stored sign-in could not be read: ${e.message}`)
    return null
  }
}

// Spotify may hand back a new refresh token and stop taking the old one. The new one is kept unless a newer sign-in was made
// on the dashboard meanwhile, which the day it was approved tells apart
async function keepNewToken(stored, refreshToken) {
  const same = `value->>authorised_at=eq.${encodeURIComponent(stored.authorised_at ?? "")}`
  const res = await fetch(`${SUPABASE_URL}/rest/v1/config?key=eq.spotify_tokens&${same}`, {
    method: "PATCH",
    headers: dbHeaders,
    body: JSON.stringify({ value: { ...stored, refresh_token: refreshToken } }),
  })
  if (!res.ok) throw new Error(`answered ${res.status}`)
}

async function accessToken() {
  const stored = await storedSignIn()
  const tries = [["stored", stored?.refresh_token], ["secret", RT]].filter(([, token]) => token)
  if (!tries.length) throw new Error("no Spotify sign-in: start one from Settings on the dashboard")
  let lastErr
  for (const [name, refresh] of tries) {
    try {
      const reply = await askForToken(refresh)
      if (name === "stored" && reply.refresh_token && reply.refresh_token !== refresh) {
        // this run has what it needs either way
        await retry(() => keepNewToken(stored, reply.refresh_token)).catch((e) => console.error(`The renewed sign-in could not be saved: ${e.message}`))
      }
      return reply.access_token
    } catch (e) {
      // the run log is public: it names which sign-in was refused and why and never the token
      console.log(`The ${name} sign-in was refused: ${e.message}`)
      lastErr = e
    }
  }
  throw lastErr
}

async function askForToken(refresh) {
  return retry(async () => {
    const res = await fetch("https://accounts.spotify.com/api/token", {
      method: "POST",
      headers: {
        "Content-Type": "application/x-www-form-urlencoded",
        Authorization: `Basic ${Buffer.from(`${CID}:${SEC}`).toString("base64")}`,
      },
      body: new URLSearchParams({ grant_type: "refresh_token", refresh_token: refresh }),
    })
    if (!res.ok) throw new Error(`token ${res.status} ${await res.text()}`)
    const reply = await res.json()
    if (!reply.access_token) throw new Error("token 200 without a token in it")
    return reply
  })
}

async function main() {
  const token = await accessToken()
  const res = await retry(async () => {
    const r = await fetch("https://api.spotify.com/v1/me/player/recently-played?limit=50", {
      headers: { Authorization: `Bearer ${token}` },
    })
    if (!r.ok) throw new Error(`recently-played ${r.status} ${await r.text()}`)
    return r
  })
  const items = (await res.json()).items || []
  if (!items.length) {
    console.log("No recent plays to record.")
    return
  }

  const rows = items.map((it) => {
    const t = it.track || {}
    return {
      played_at: it.played_at,
      track_id: t.id || null,
      track_name: t.name || "Unknown",
      artist_name: (t.artists || []).map((a) => a.name).join(", ") || "Unknown",
      album_name: t.album?.name || null,
      album_art: t.album?.images?.[1]?.url || t.album?.images?.[0]?.url || null,
      duration_ms: t.duration_ms || null,
      url: t.external_urls?.spotify || null,
    }
  })

  // upsert deduped by played_at - plays already stored are ignored, so re-runs are safe.
  const up = await fetch(`${SUPABASE_URL}/rest/v1/listening_history?on_conflict=played_at`, {
    method: "POST",
    headers: {
      apikey: SERVICE_KEY,
      Authorization: `Bearer ${SERVICE_KEY}`,
      "Content-Type": "application/json",
      Prefer: "resolution=ignore-duplicates,return=representation",
    },
    body: JSON.stringify(rows),
  })
  if (!up.ok) throw new Error(`upsert ${up.status} ${await up.text()}`)
  const inserted = await up.json()
  console.log(`Fetched ${rows.length} recent plays, stored ${inserted.length} new.`)
}

// no local .catch: a throw here becomes an unhandled rejection, which the guard above reports in full
// to #errors and then exits non-zero. A local catch would swallow it and the failure would only ever
// reach the run log.
await main()
