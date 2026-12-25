// checks passport, warranty, API key and card expiry dates in the vault and inventory_items tables and
// posts a Discord alert if anything is due to expire soon. Runs at 08:00 Europe/London (gated in the
// workflow). Node only, no deps.
//
// it also watches the watcher: the dashboard checks its own jobs at 09:00 and leaves a stamp. A stamp older than 30 hours
// means that check has stopped, which nothing on the dashboard could report itself
import { alreadyRanToday } from "./lib/uk-cron.mjs"
import { guard } from "./lib/report-failure.mjs"
import { sendCard } from "./lib/discord-format.mjs"
import { siteCheckLateCard, vaultCard } from "./lib/messages.mjs"

guard("vault-expiry-check")

const SUPABASE_URL = process.env.SUPABASE_URL
const SUPABASE_KEY = process.env.SUPABASE_SERVICE_ROLE_KEY
const webhookUrl = process.env.DISCORD_WEBHOOK_VAULT

const ALERT_DAYS = {
  passport: 90,
  warranty: 30,
  card: 30,
  api_key: 14,
  default: 30,
}

function alertDays(type) {
  return ALERT_DAYS[type] ?? ALERT_DAYS.default
}

function daysUntil(dateStr) {
  const today = new Date()
  today.setHours(0, 0, 0, 0)
  const target = new Date(dateStr)
  target.setHours(0, 0, 0, 0)
  return Math.floor((target.getTime() - today.getTime()) / 86_400_000)
}

function parseCardExpiry(mmyy) {
  const match = mmyy.match(/^(\d{2})\/(\d{2})$/)
  if (!match) return null
  const month = parseInt(match[1], 10)
  const year = 2000 + parseInt(match[2], 10)
  if (month < 1 || month > 12) return null
  const lastDay = new Date(year, month, 0).getDate()
  return `${year}-${String(month).padStart(2, "0")}-${String(lastDay).padStart(2, "0")}`
}

async function supabaseGet(path) {
  const res = await fetch(`${SUPABASE_URL}/rest/v1/${path}`, {
    headers: {
      apikey: SUPABASE_KEY,
      Authorization: `Bearer ${SUPABASE_KEY}`,
      "Content-Type": "application/json",
    },
  })
  if (!res.ok) throw new Error(`Supabase ${res.status}: ${await res.text()}`)
  return res.json()
}

const LATE_HOURS = 30

async function watchSiteCheck() {
  const webhook = process.env.DISCORD_WEBHOOK_ERRORS
  const at = (await supabaseGet("config?select=value&key=eq.last_site_check"))?.[0]?.value?.at
  const last = Date.parse(at ?? "")
  // no stamp yet means the check has never run there, which is not a fault
  if (!webhook || Number.isNaN(last)) return
  const hours = Math.floor((Date.now() - last) / 3_600_000)
  if (hours <= LATE_HOURS) return
  console.log(`The dashboard's daily check last ran ${hours} hours ago`)
  if (await alreadyRanToday("site-check-late")) return
  const res = await sendCard(webhook, siteCheckLateCard({ last, hours }))
  if (!res.ok) throw new Error(`Discord refused the late check card: ${res.status}`)
}

async function main() {
  if (!SUPABASE_URL || !SUPABASE_KEY) {
    console.error("Missing SUPABASE_URL or SUPABASE_SERVICE_ROLE_KEY")
    process.exit(1)
  }
  // first, since the rest of this job ends early on a day with nothing to say. A fault here must not cost the expiry alert
  let watchFault = null
  await watchSiteCheck().catch((e) => { watchFault = e })
  await expiryAlert()
  if (watchFault) throw watchFault
}

async function expiryAlert() {
  if (!webhookUrl) {
    console.log("DISCORD_WEBHOOK_VAULT not set - skipping (no alert to send)")
    return
  }

  const expiring = []

  const vaultKeys = await supabaseGet("vault?select=name,type,key_expiry&key_expiry=not.is.null")
  for (const row of vaultKeys ?? []) {
    const days = daysUntil(row.key_expiry)
    if (days <= alertDays(row.type ?? "default")) {
      expiring.push({ name: row.name, type: row.type, expiresOn: row.key_expiry, daysLeft: days })
    }
  }

  const vaultCards = await supabaseGet("vault?select=name,type,card_expiry&card_expiry=not.is.null")
  for (const row of vaultCards ?? []) {
    const iso = parseCardExpiry(row.card_expiry)
    if (!iso) continue
    const days = daysUntil(iso)
    if (days <= alertDays("card")) {
      expiring.push({ name: row.name, type: "card", expiresOn: row.card_expiry, daysLeft: days })
    }
  }

  const inventoryItems = await supabaseGet("inventory_items?select=name,category,warranty_expiry&warranty_expiry=not.is.null")
  for (const row of inventoryItems ?? []) {
    const days = daysUntil(row.warranty_expiry)
    if (days <= alertDays("warranty")) {
      expiring.push({ name: row.name, type: row.category ?? "item", expiresOn: row.warranty_expiry, daysLeft: days })
    }
  }

  if (expiring.length === 0) {
    console.log("No expiring items found - nothing to send")
    return
  }

  expiring.sort((a, b) => a.daysLeft - b.daysLeft)
  // run logs are public, so print the count only - item names, types and dates go to Discord.
  console.log(`Found ${expiring.length} expiring item(s)`)

  // belt-and-braces: a run that GitHub delayed into the target hour cannot double-post (FORCE bypasses).
  if (await alreadyRanToday("vault-expiry")) {
    console.log("Vault expiry alert already sent today - skipping.")
    return
  }

  const res = await sendCard(webhookUrl, vaultCard({ expiring }))

  if (!res.ok) {
    console.error(`Discord webhook failed: ${res.status} ${res.statusText}`)
    process.exit(1)
  }

  console.log("Discord alert sent successfully")
}

main()
