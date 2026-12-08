// one shape for every message these jobs send to Discord, so an alert, a digest and a reminder read the same way: a
// header with the logo, one row of figures, the few sections that matter and a row of buttons. It mirrors the card
// the dashboard builds, so a message looks the same whichever repo sent it.
//
// a card is drawn in one of two forms from the same data. The first is Discord's layout components (a container with
// an accent colour, text blocks, a thumbnail, separators and link buttons), which a webhook may send when its
// address carries with_components=true. The second is an embed, used when DISCORD_CARD_FORM=embed says so and
// whenever Discord refuses the first form. sendCard() posts a card and handles that by itself.
// https://docs.discord.com/developers/components/reference
//
// outside text (a job title, a reminder's notes, a track name) goes through discordSafe by the caller, since a card
// cannot tell which strings were written here.
// scripts/lib/discord_format.py is the same card for the Python jobs: change both together. Both are checked
// against tests-node/fixtures/card-parity.json, so a change to one that the other lacks fails a test.

// Discord rejects a whole webhook message with a bare 400 when any embed breaks one of its limits, so every embed
// is fitted before sending: empty fields are dropped and long values are cut at a line break with a note of how
// many lines were left out, so the message always lands.
// https://discord.com/developers/docs/resources/message#embed-object-embed-limits
export const EMBED_LIMITS = Object.freeze({
  title: 256,
  description: 4096,
  fields: 25,
  fieldName: 256,
  fieldValue: 1024,
  footer: 2048,
  author: 256,
  total: 6000,
})

// cuts text to the limit, ending on an ellipsis so a cut is visible. The cut never lands inside an emoji (half a
// surrogate pair is not valid text) and never leaves a lone backslash at the end, which would escape whatever
// is written next instead of the character it was put there for
export function cutText(text, limit) {
  if (text.length <= limit) return text
  if (limit <= 0) return ""
  let cut = text.slice(0, limit - 1)
  if (/[\uD800-\uDBFF]$/.test(cut)) cut = cut.slice(0, -1)
  const slashes = /\\+$/.exec(cut)
  if (slashes && slashes[0].length % 2 === 1) cut = cut.slice(0, -1)
  return `${cut}…`
}

// keeps whole lines while they fit and says how many were dropped, so a list never ends mid-link
export function fitLines(value, limit) {
  if (value.length <= limit) return value
  const lines = value.split("\n")
  const kept = []
  for (let i = 0; i < lines.length; i++) {
    const left = lines.length - i - 1
    // a line is kept only if a note about the lines after it still fits too
    const withLine = [...kept, lines[i], ...(left > 0 ? [`- ...and ${left} more`] : [])].join("\n")
    if (withLine.length <= limit) {
      kept.push(lines[i])
      continue
    }
    // a single line longer than the limit is cut rather than dropped
    if (kept.length === 0) return cutText(value, limit)
    return [...kept, `- ...and ${lines.length - i} more`].join("\n")
  }
  return kept.join("\n")
}

// every piece of text Discord counts towards the whole-embed limit
export function embedLength(embed) {
  let n = (embed.title ?? "").length + (embed.description ?? "").length + (embed.footer?.text ?? "").length + (embed.author?.name ?? "").length
  for (const f of embed.fields ?? []) n += f.name.length + f.value.length
  return n
}

const escapeMarkdown = (s) => s.replace(/[\\`*_~|>[\]()<@#:]/g, (c) => `\\${c}`)
// the first max characters, counted the way a reader does, so an emoji is kept whole or dropped whole
const firstChars = (s, max) => Array.from(s).slice(0, Math.max(0, max)).join("")

// Discord renders markdown in webhook messages, so outside text can never become a masked link, a mention or
// formatting. Long text is cut so one runaway value cannot crowd out the rest of the card. The cut comes before
// the escaping: cutting after it could split a backslash from its character and leave the backslash to escape
// the caller's own closing bracket or bold marker. max therefore counts the text as written. The escaped
// result can be longer; fitEmbed holds Discord's hard limits.
// this form is for a value inside a line (a bullet, a bold span, a figure), so line breaks and runs of spaces
// become one space and the value cannot start a line of its own
export const discordSafe = (s, max = 150) => escapeMarkdown(firstChars(String(s ?? "").replace(/\s+/g, " ").trim(), max))

// the same for free text that owns its whole block (a reminder's notes), where the writer's line breaks stay
export const discordSafeText = (s, max = 900) => escapeMarkdown(firstChars(String(s ?? "").replace(/\r\n?/g, "\n").trim(), max))

// an outside address that is safe inside a masked link: http or https only, with the characters that would end the
// link early encoded. Anything else gives null and the caller shows the label without a link
export function safeUrl(url) {
  const u = String(url ?? "").trim()
  if (!/^https?:\/\/[^\s<>]+$/i.test(u)) return null
  return u.replace(/\(/g, "%28").replace(/\)/g, "%29")
}

// a colour per meaning, never per sender. Routine messages take the calm slate and an ordinary update the site's
// blue, so amber and red are kept for the days that need them. The tone word is also written under the title for
// anyone who cannot tell the accent colours apart
export const TONE_COLOUR = Object.freeze({
  info: 0x5778db,
  good: 0x16a34a,
  warn: 0xd97706,
  bad: 0xdc2626,
  quiet: 0x64748b,
})
export const TONE_WORD = Object.freeze({ info: "Update", good: "Good news", warn: "Needs you", bad: "Problem", quiet: "Routine" })

export const link = (label, url) => `[${label}](${url})`
// a list line. Discord draws it with a hanging indent, so a long item wraps under its own text
export const bullet = (text) => `- ${text}`
// one row of a section: a bold label, then its value. One item to a row, so a section reads down like a short table
export const row = (label, value = "") => `**${label}**${String(value) === "" ? "" : ` ${value}`}`

// the longest outside address a link carries. A longer one could push its line past one field, where the cut
// would land inside the address and leave raw markdown instead of a link
export const LINK_URL_MAX = 500

// outside text as a link to an outside address. An address that cannot be trusted in a link
// stays plain text. So does one too long to sit whole in a link
export function safeLink(label, url, max = 150) {
  const u = safeUrl(url)
  return u && u.length <= LINK_URL_MAX ? link(discordSafe(label, max), u) : discordSafe(label, max)
}

// a count with its noun, so "1 item" and "2 items" are written the same way everywhere
export const plural = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`

// en-GB dates for card text. A bare day is read at noon so no timezone can move it to the day before
export const shortDate = (d) =>
  new Date(typeof d === "string" && /^\d{4}-\d{2}-\d{2}$/.test(d) ? `${d}T12:00:00Z` : d).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "Europe/London" })

// text inside a code block, cut to a length and with any fence in it broken up so it cannot close the block early
export function codeBlock(text, max = 1500) {
  const clean = String(text ?? "").replace(/```/g, "'''").replace(/^\n+|\n+$/g, "")
  const body = clean.length > max ? `${clean.slice(0, max)}\n... cut, the rest is in the run log` : clean
  return `\`\`\`\n${body}\n\`\`\``
}

const HTTPS_BASE = /^https:\/\/[A-Za-z0-9.-]+(:\d+)?(\/[A-Za-z0-9._~/-]*)?$/

// the dashboard's address comes from DASHBOARD_URL (its home page, for example the address ending in /dashboard), so
// no host is written in this public repo. Anything that is not a plain https address is treated as unset
export function dashboardBase() {
  const base = process.env.DASHBOARD_URL?.trim().replace(/\/+$/, "")
  return base && HTTPS_BASE.test(base) ? base : null
}

// a dashboard page address, so every sender links the same way. null when DASHBOARD_URL is unset: card() leaves out
// a link with no address, so a job works the same without it
export function dashboardLink(path = "") {
  const base = dashboardBase()
  if (!base) return null
  const p = path.startsWith("/dashboard") ? path.slice("/dashboard".length) : path
  return `${base}${p && !p.startsWith("/") ? "/" : ""}${p}`
}

// the name on every card's author line
export const BRAND_NAME = "Isaac Adjei"
// the files under the brand folder. Discord draws PNG, never SVG
const BRAND_FILES = Object.freeze({ icon: "png/favicon-180.png", logo: "png/app-icon-512.png" })

// where the brand pictures load from. The folder's address comes from DISCORD_BRAND_BASE, so no account or host is
// written here and anything that is not a plain https address is treated as unset. The banner is its own file name
// in DISCORD_BRAND_BANNER, because not every brand folder has a wide picture
export function brand() {
  const base = process.env.DISCORD_BRAND_BASE?.trim().replace(/\/+$/, "")
  if (!base || !HTTPS_BASE.test(base)) return null
  const file = process.env.DISCORD_BRAND_BANNER?.trim().replace(/^\/+/, "")
  const banner = file && /^[A-Za-z0-9._/-]+\.(png|jpe?g|webp)$/.test(file) && !file.includes("..") ? `${base}/${file}` : null
  return { icon: `${base}/${BRAND_FILES.icon}`, logo: `${base}/${BRAND_FILES.logo}`, banner }
}

// ── Discord's layout components ─────────────────────────────────────────────────────────────────────────────────

// the message flag that switches a message to layout components. Once set a message can carry no content and no
// embeds
export const COMPONENTS_V2 = 1 << 15
export const COMPONENT = Object.freeze({ row: 1, button: 2, section: 9, text: 10, thumbnail: 11, gallery: 12, separator: 14, container: 17 })
// Discord's own limits: 40 components in a message counting the nested ones, 4,000 characters across every text
// block, 80 in a button label, 512 in a button address and five buttons in a row
export const COMPONENT_LIMITS = Object.freeze({ components: 40, text: 4000, buttonLabel: 80, buttonUrl: 512, buttons: 5 })

export const SECTION_LINES = 3
// the most lines a section may ask for with max
export const SECTION_LINES_MAX = 10
export const FIGURES_MAX = 6
export const LINKS_MAX = 4
// what a card's text may add up to, kept under Discord's 4,000 so the header and the time stamp always fit
const TEXT_BUDGET = 3800
// one line may be a short block of free text (a reminder's notes), so the cut is the size of an embed field
const LINE_MAX = 1000
const TITLE_MAX = 200
// the summary is one or two sentences and a figure is a few characters, so neither can crowd out the sections
const SUMMARY_MAX = 1200
const FIGURE_LABEL_MAX = 40
const FIGURE_VALUE_MAX = 60
const LOGO_ALT = `${BRAND_NAME} logo`
const BANNER_ALT = `${BRAND_NAME} script mark on a dark navy band`

const moreLine = (n) => `-# and ${n} more`
// a caller's own closing note ("- ...and 3 more", "plus 2 more") stands for the rows it counts
const MORE_NOTE = /^(?:[-•] )?(?:\.\.\.)?(?:and|plus) (\d+) more\b.*$/

// a list cut to what reads at a glance. hidden is how many rows were left out, a caller's own note included, so the
// card can say so in one line
export function foldLines(lines, max = SECTION_LINES) {
  const kept = (lines ?? []).filter(Boolean).map(String)
  const tail = MORE_NOTE.exec(kept.at(-1) ?? "")
  const rows = tail ? kept.slice(0, -1) : kept
  const limit = Math.max(1, Math.min(SECTION_LINES_MAX, Math.floor(max) || SECTION_LINES))
  return { rows: rows.slice(0, limit).map((l) => cutText(l, LINE_MAX)), hidden: Math.max(0, rows.length - limit) + (tail ? Number(tail[1]) : 0) }
}

// the figures as one compact row, the label then the figure in bold. More than three break into two even lines
export function figuresLine(stats) {
  const shown = (stats ?? []).filter((s) => s && String(s.value ?? "").trim() !== "").slice(0, FIGURES_MAX).map((s) => `${cutText(String(s.label), FIGURE_LABEL_MAX)} **${cutText(String(s.value), FIGURE_VALUE_MAX)}**`)
  if (!shown.length) return null
  if (shown.length <= 3) return shown.join(" · ")
  const half = Math.ceil(shown.length / 2)
  return `${shown.slice(0, half).join(" · ")}\n${shown.slice(half).join(" · ")}`
}

const isButtonUrl = (url) => typeof url === "string" && /^https?:\/\/\S+$/.test(url) && url.length <= COMPONENT_LIMITS.buttonUrl

const sectionBody = (s) => [...s.rows, ...(s.hidden ? [moreLine(s.hidden)] : [])].join("\n")
const sectionText = (s) => `**${s.name}**\n${sectionBody(s)}`
const headerText = (p) => `## ${p.title}\n-# ${[...p.sub, `<t:${Math.floor(p.when.getTime() / 1000)}:f>`].join(" · ")}`
const planSize = (p) => headerText(p).length + (p.summary?.length ?? 0) + (p.figures?.length ?? 0) + p.sections.reduce((n, s) => n + sectionText(s).length, 0)

// a card:
//   title      short, what this is
//   url        where the title goes when pressed, in the embed form
//   summary    one line: what happened
//   tone       info | good | warn | bad | quiet
//   stats      [{ label, value }] short figures, written as one compact row. At most six are drawn
//   sections   [{ name, lines, max }] lists, each under its own short heading. A list shows three lines (or max, up
//              to ten) and folds the rest into one "and N more" line
//   links      [{ label, url }] pages to open, drawn as link buttons; one with no url is left out. At most four
//   area       the part of the dashboard this came from, for the line under the title
//   when       a Date for the time stamp, now if left out
//   banner     true adds the wide picture, kept for a summary of a whole day or week
//   thumbnail  false leaves the small logo out, for a card that sits in a run of several
//
// what the card shows is worked out once, so both forms draw the same thing. When the text is over the budget the
// last section gives up its last line, again and again. Each line lost is counted in that section's closing
// note. A summary still too long after that is cut
function plan(c) {
  const tone = TONE_COLOUR[c.tone] === undefined ? "info" : c.tone
  const p = {
    tone,
    title: cutText(String(c.title ?? "").replace(/\s+/g, " ").trim(), TITLE_MAX),
    sub: [c.area, TONE_WORD[tone]].filter(Boolean),
    when: c.when ?? new Date(),
    summary: c.summary ? cutText(String(c.summary), SUMMARY_MAX) : null,
    figures: figuresLine(c.stats),
    sections: (c.sections ?? []).map((s) => ({ name: s.name, ...foldLines(s.lines, s.max) })).filter((s) => s.rows.length > 0),
    links: (c.links ?? []).filter((l) => l && isButtonUrl(l.url)).slice(0, LINKS_MAX).map((l) => ({ label: cutText(String(l.label), COMPONENT_LIMITS.buttonLabel), url: l.url })),
  }
  while (planSize(p) > TEXT_BUDGET && p.sections.length) {
    const last = p.sections.at(-1)
    last.rows.pop()
    last.hidden++
    if (!last.rows.length) p.sections.pop()
  }
  if (p.summary && planSize(p) > TEXT_BUDGET) p.summary = cutText(p.summary, Math.max(1, p.summary.length - (planSize(p) - TEXT_BUDGET)))
  return p
}

// every component in a message counts towards the limit, the nested ones too
export function countComponents(list) {
  let n = 0
  for (const c of list ?? []) {
    if (!c || typeof c !== "object") continue
    if (typeof c.type === "number") n++
    if (Array.isArray(c.components)) n += countComponents(c.components)
    if (c.accessory) n += countComponents([c.accessory])
  }
  return n
}

const text = (content) => ({ type: COMPONENT.text, content })
// a rule with room either side. The wide one sets the header apart from what follows and the buttons from what
// came before. The narrow one sits between two sections
const separator = (wide = false) => ({ type: COMPONENT.separator, divider: true, spacing: wide ? 2 : 1 })
// each section as a block of its own with a rule between it and the next
const spaced = (blocks) => blocks.flatMap((b, i) => (i ? [separator(), b] : [b]))

// the card as layout components: one container holding the banner (when asked for), the header beside the logo, the
// figures, the sections and the buttons. null when the card cannot fit in 40 components, so the caller sends the
// embed instead
export function cardComponents(c) {
  const p = plan(c)
  const b = brand()
  const head = [text(headerText(p)), ...(p.summary ? [text(p.summary)] : [])]
  const top = []
  if (b?.banner && c.banner) top.push({ type: COMPONENT.gallery, items: [{ media: { url: b.banner }, description: BANNER_ALT }] })
  // the logo sits beside the title. Every picture has its description, which Discord reads out as the alt text
  if (b && c.thumbnail !== false) top.push({ type: COMPONENT.section, components: head, accessory: { type: COMPONENT.thumbnail, media: { url: b.logo }, description: LOGO_ALT } })
  else top.push(...head)
  if (p.figures) top.push(text(p.figures))
  const buttons = p.links.map((l) => ({ type: COMPONENT.button, style: 5, label: l.label, url: l.url }))
  const foot = buttons.length ? [separator(true), { type: COMPONENT.row, components: buttons }] : []
  const blocks = p.sections.map(sectionText)
  const build = (sections) => [{ type: COMPONENT.container, accent_color: TONE_COLOUR[p.tone], components: [...top, ...(sections.length ? [separator(true), ...sections] : []), ...foot] }]
  let out = build(spaced(blocks.map(text)))
  // a card with many sections folds them into one text block before it gives up on this form
  if (countComponents(out) > COMPONENT_LIMITS.components) out = build([text(blocks.join("\n\n"))])
  return countComponents(out) > COMPONENT_LIMITS.components ? null : out
}

// the heading of the links line in the embed form. When a card has to lose fields to fit, this one is the last to go
const LINKS_NAME = "Open"

// takes fields off the end until the test passes, sparing the links line for as long as anything else is left
function dropFields(fields, tooBig) {
  let kept = fields
  while (kept.length > 0 && tooBig(kept)) {
    const at = kept.findLastIndex((f) => f.name !== LINKS_NAME)
    kept = kept.filter((_, i) => i !== (at === -1 ? kept.length - 1 : at))
  }
  return kept
}

export function fitEmbed(embed) {
  const filled = (embed.fields ?? [])
    .filter((f) => String(f.name ?? "").trim() !== "" && String(f.value ?? "").trim() !== "")
    .map((f) => ({ ...f, name: cutText(String(f.name), EMBED_LIMITS.fieldName), value: fitLines(String(f.value), EMBED_LIMITS.fieldValue) }))

  const fitted = { ...embed, fields: dropFields(filled, (list) => list.length > EMBED_LIMITS.fields) }
  if (embed.title !== undefined) fitted.title = cutText(embed.title, EMBED_LIMITS.title)
  if (embed.description) fitted.description = cutText(embed.description, EMBED_LIMITS.description)
  if (embed.footer) fitted.footer = { text: cutText(embed.footer.text, EMBED_LIMITS.footer) }
  if (embed.author) fitted.author = { ...embed.author, name: cutText(embed.author.name, EMBED_LIMITS.author) }

  // over the whole-embed limit the last lists go first, since the figures lead the card
  fitted.fields = dropFields(fitted.fields, (list) => embedLength({ ...fitted, fields: list }) > EMBED_LIMITS.total)
  if (embedLength(fitted) > EMBED_LIMITS.total && fitted.description) {
    const room = Math.max(0, EMBED_LIMITS.total - (embedLength(fitted) - fitted.description.length))
    fitted.description = cutText(fitted.description, room)
  }
  return fitted
}

// a section as it fits one embed field: rows come off the end until it does and each one is counted in the closing
// note, so the count stays true in this form too
function fieldSection(s) {
  const out = { ...s, rows: [...s.rows] }
  while (out.rows.length > 1 && sectionBody(out).length > EMBED_LIMITS.fieldValue) {
    out.rows.pop()
    out.hidden++
  }
  return out
}

// the same card as an embed, for a message that cannot carry components. The summary and the figures row lead, each
// section is a field, the links close it as one "Open" line and the tone is written in the footer
export function card(c) {
  const p = plan(c)
  const fields = p.sections.map((s) => ({ name: s.name, value: sectionBody(fieldSection(s)), inline: false }))
  if (p.links.length) fields.push({ name: LINKS_NAME, value: p.links.map((l) => link(l.label, l.url)).join(" · "), inline: false })
  const b = brand()
  const home = dashboardBase()
  return fitEmbed({
    // the author line names the sender in words, so the card reads the same with every picture missing
    author: { name: BRAND_NAME, ...(home ? { url: home } : {}), ...(b ? { icon_url: b.icon } : {}) },
    title: p.title,
    ...(c.url ? { url: c.url } : {}),
    description: [p.summary, p.figures].filter(Boolean).join("\n\n") || null,
    color: TONE_COLOUR[p.tone],
    fields,
    ...(b && c.thumbnail !== false ? { thumbnail: { url: b.logo } } : {}),
    ...(b?.banner && c.banner ? { image: { url: b.banner } } : {}),
    footer: { text: p.sub.join(" · ") },
    timestamp: p.when.toISOString(),
  })
}

// which form goes out first. Components unless DISCORD_CARD_FORM says embed, the switch for turning the new layout
// off everywhere without a change of code
export const cardForm = () => (process.env.DISCORD_CARD_FORM?.trim().toLowerCase() === "embed" ? "embed" : "components")

// a whole webhook body holding one card, in the form asked for. A webhook shared by two jobs passes a username so
// each post names its sender. allowed_mentions is empty so no card can ping anyone, whatever text ends up in it
export function cardMessage(c, username, form = cardForm()) {
  const base = username ? { username } : {}
  const components = form === "components" ? cardComponents(c) : null
  if (components) return { ...base, flags: COMPONENTS_V2, components, allowed_mentions: { parse: [] } }
  return { ...base, embeds: [card(c)], allowed_mentions: { parse: [] } }
}

// a webhook only reads the components in a message when this query parameter is set. A plain channel webhook may
// then send the layout components and link buttons, but nothing that can be pressed to call back
export function withComponents(webhook) {
  try {
    const u = new URL(webhook)
    u.searchParams.set("with_components", "true")
    return u.toString()
  } catch {
    return webhook
  }
}

// the same card as plain text, for places that can take neither form
export function cardText(c) {
  const p = plan(c)
  const out = [`**${p.title}**`]
  if (p.summary) out.push(p.summary)
  if (p.figures) out.push(p.figures)
  for (const s of p.sections) out.push("", sectionText(s))
  if (p.links.length) out.push("", p.links.map((l) => link(l.label, l.url)).join(" · "))
  return out.join("\n").slice(0, 1900)
}

// how long a rate-limited post waits before its one retry, in milliseconds. Discord says how long in the
// Retry-After header (seconds) and in the reply body; the wait is capped so a job never hangs on a bad value
const RETRY_CAP_MS = 15_000
async function retryAfterMs(res) {
  let seconds = Number(res.headers?.get?.("retry-after"))
  if (!Number.isFinite(seconds) || seconds <= 0) {
    try {
      seconds = Number((await res.json())?.retry_after)
    } catch {
      seconds = NaN
    }
  }
  return Math.min(RETRY_CAP_MS, Math.max(250, Number.isFinite(seconds) && seconds > 0 ? seconds * 1000 : 1000))
}

const wait = (ms) => new Promise((r) => setTimeout(r, ms))

// posts one card to a webhook and hands back the response, so each job keeps its own handling of a failed post.
// The card goes out as layout components first. If Discord answers 400, which is how it refuses a body it does not
// accept, the same card is posted once more as an embed, so a layout problem never costs the message. A
// rate-limited post (429) waits as long as Discord asks and is tried once more.
// io swaps the network call and the wait for the tests
export async function sendCard(webhook, c, username, io = {}) {
  const post = io.fetch ?? fetch
  const pause = io.sleep ?? wait
  const deliver = async (address, body) => {
    const init = { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }
    let res = await post(address, init)
    if (res.status === 429) {
      await pause(await retryAfterMs(res))
      res = await post(address, init)
    }
    return res
  }
  const first = cardMessage(c, username)
  if (!first.flags) return deliver(webhook, first)
  const res = await deliver(withComponents(webhook), first)
  if (res.status !== 400) return res
  return deliver(webhook, cardMessage(c, username, "embed"))
}
