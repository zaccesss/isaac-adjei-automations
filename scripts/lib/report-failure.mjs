// shared failure reporter for the Node jobs. When a job crashes, it posts a card with the error and a link to the
// exact Actions run to the #errors channel, then exits non-zero so the workflow still fails and the Healthchecks
// /fail ping fires. Best-effort: a webhook problem never hides the original error, which always goes to the run
// log too. Wire it in with two lines at the top of a script: import guard, then guard("<slug>").
import { cardMessage, codeBlock, dashboardLink, discordSafe, sendCard } from "./discord-format.mjs"

function runUrl() {
  const s = process.env.GITHUB_SERVER_URL
  const r = process.env.GITHUB_REPOSITORY
  const id = process.env.GITHUB_RUN_ID
  return s && r && id ? `${s}/${r}/actions/runs/${id}` : ""
}

// the card for a crashed job. Kept apart from the posting so it can be drawn and tested without a webhook
export function failureCard(job, err, url = runUrl()) {
  const detail = String(err && (err.stack || err.message) ? err.stack || err.message : err)
  return {
    title: `${discordSafe(job)} failed`,
    ...(url ? { url } : {}),
    summary: "The run stopped with an error.",
    tone: "bad",
    // the trace sits in its own block under the header, cut to what one block holds. The run log has the rest
    sections: [{ name: "Error", lines: [codeBlock(detail, 900)] }],
    links: [
      { label: "Run log", url },
      { label: "Ops", url: dashboardLink("/ops") },
    ],
    area: "Automations",
  }
}

export async function postFailure(job, err) {
  const webhook = process.env.DISCORD_WEBHOOK_ERRORS || ""
  if (!webhook) return
  let c
  try {
    c = failureCard(job, err)
    // drawn once here so a card that cannot be built is found before anything is posted
    cardMessage(c)
  } catch {
    c = null
  }
  try {
    // the reporter must never fail on its own formatting, so a plain line goes out when the card cannot be built
    const plain = { content: `${job} failed. ${runUrl()}`.slice(0, 1900), allowed_mentions: { parse: [] } }
    const res = c ? await sendCard(webhook, c) : await fetch(webhook, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(plain) })
    if (!res.ok) console.error("could not post to #errors: Discord answered", res.status)
  } catch (e) {
    // only the kind of error is printed: its message can repeat the webhook address, which is the credential,
    // and run logs are public
    console.error("could not post to #errors:", e?.name || "error")
  }
}

// install crash handlers so any thrown or rejected error anywhere in the job is reported in full then
// re-exits non-zero. Covers both top-level-await scripts and scripts wrapped in a main().
export function guard(job) {
  const handle = async (err) => {
    console.error(err)
    await postFailure(job, err)
    process.exit(1)
  }
  process.on("unhandledRejection", handle)
  process.on("uncaughtException", handle)
}
