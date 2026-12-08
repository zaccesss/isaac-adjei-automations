// the shared Discord card in both of its forms (layout components and the embed fallback): Discord's limits, escaping
// of outside text, the fallback and the brand and dashboard addresses that come from the environment. Run with: node --test tests-node/*.test.mjs
import assert from "node:assert/strict"
import { afterEach, beforeEach, test } from "node:test"
import { readFileSync } from "node:fs"
import {
  COMPONENT, COMPONENT_LIMITS, COMPONENTS_V2, EMBED_LIMITS, FIGURES_MAX, LINK_URL_MAX, LINKS_MAX, SECTION_LINES, SECTION_LINES_MAX, TONE_COLOUR, TONE_WORD, brand, card,
  cardComponents, cardForm, cardMessage, cardText, codeBlock, countComponents, dashboardLink, discordSafe, discordSafeText, embedLength, figuresLine, fitEmbed, fitLines,
  foldLines, row, safeLink, safeUrl, sendCard, withComponents,
} from "../scripts/lib/discord-format.mjs"

const ENV = ["DISCORD_BRAND_BASE", "DISCORD_BRAND_BANNER", "DASHBOARD_URL", "DISCORD_CARD_FORM"]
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

const WHEN = new Date("2026-12-08T08:00:00Z")
const STAMP = "<t:1796716800:f>"
// every text block in a component message, wherever it is nested
const texts = (list) => (list ?? []).flatMap((c) => [...(c.type === COMPONENT.text ? [c.content] : []), ...texts(c.components)])
const full = () => ({
  title: "Title",
  summary: "One line.",
  tone: "warn",
  stats: [{ label: "A", value: 1 }, { label: "B", value: "2" }],
  sections: [{ name: "List", lines: ["one", "", "two"] }, { name: "Empty", lines: [] }],
  links: [{ label: "Page", url: "https://example.com/p" }],
  area: "Area",
  when: WHEN,
})

test("the embed form leads with the summary and one row of figures, then the sections, then the links", () => {
  const e = card(full())
  assert.equal(e.description, "One line.\n\nA **1** · B **2**")
  assert.deepEqual(e.fields, [{ name: "List", value: "one\ntwo", inline: false }, { name: "Open", value: "[Page](https://example.com/p)", inline: false }])
  assert.equal(e.color, TONE_COLOUR.warn)
  // the tone is written in words too, so it never rests on the bar colour
  assert.equal(e.footer.text, "Area · Needs you")
  assert.equal(e.timestamp, "2026-12-08T08:00:00.000Z")
})

test("the component form is one container: header, figures, sections, a separator and a row of link buttons", () => {
  const [box] = cardComponents(full())
  assert.equal(box.type, COMPONENT.container)
  assert.equal(box.accent_color, TONE_COLOUR.warn)
  assert.deepEqual(box.components.map((c) => c.type), [COMPONENT.text, COMPONENT.text, COMPONENT.text, COMPONENT.separator, COMPONENT.text, COMPONENT.separator, COMPONENT.row])
  assert.deepEqual(box.components.filter((c) => c.type === COMPONENT.separator).map((c) => c.spacing), [2, 2])
  // the area, the tone in words and the time sit under the title
  assert.equal(box.components[0].content, `## Title\n-# Area · Needs you · ${STAMP}`)
  assert.equal(box.components[1].content, "One line.")
  assert.equal(box.components[2].content, "A **1** · B **2**")
  assert.equal(box.components[4].content, "**List**\none\ntwo")
  assert.deepEqual(box.components.at(-1).components, [{ type: COMPONENT.button, style: 5, label: "Page", url: "https://example.com/p" }])
  // with no brand folder there is no picture anywhere
  assert.ok(!JSON.stringify(box).includes("media"))
  // a bare card is its header and nothing else: no empty row and no trailing separator
  assert.deepEqual(cardComponents({ title: "T", when: WHEN })[0].components, [{ type: COMPONENT.text, content: `## T\n-# Update · ${STAMP}` }])
})

test("the logo sits beside the title and the banner on top, each with words for a screen reader", () => {
  process.env.DISCORD_BRAND_BASE = "https://cdn.example/brand"
  process.env.DISCORD_BRAND_BANNER = "png/banner.png"
  const [box] = cardComponents({ ...full(), banner: true })
  assert.deepEqual(box.components[0], { type: COMPONENT.gallery, items: [{ media: { url: "https://cdn.example/brand/png/banner.png" }, description: "Isaac Adjei script mark on a dark navy band" }] })
  const head = box.components[1]
  assert.equal(head.type, COMPONENT.section)
  assert.deepEqual(head.accessory, { type: COMPONENT.thumbnail, media: { url: "https://cdn.example/brand/png/app-icon-512.png" }, description: "Isaac Adjei logo" })
  assert.deepEqual(head.components.map((c) => c.content), [`## Title\n-# Area · Needs you · ${STAMP}`, "One line."])
  // the banner only when asked for and the logo can be left off a run of cards
  assert.equal(cardComponents(full())[0].components[0].type, COMPONENT.section)
  assert.equal(cardComponents({ ...full(), thumbnail: false })[0].components[0].type, COMPONENT.text)
})

test("the figures are one compact row, two lines past three and never more than six", () => {
  assert.equal(figuresLine([]), null)
  assert.equal(figuresLine([{ label: "A", value: 1 }, { label: "B", value: 2 }, { label: "C", value: 3 }]), "A **1** · B **2** · C **3**")
  assert.equal(figuresLine(Array.from({ length: 5 }, (_, i) => ({ label: `L${i}`, value: i }))), "L0 **0** · L1 **1** · L2 **2**\nL3 **3** · L4 **4**")
  assert.equal(figuresLine(Array.from({ length: 9 }, (_, i) => ({ label: `L${i}`, value: i }))).match(/\*\*/g).length, FIGURES_MAX * 2)
  // a figure with nothing to show is left out
  assert.equal(figuresLine([{ label: "A", value: "" }, { label: "B", value: 0 }, { label: "C", value: null }]), "B **0**")
})

test("a section shows three lines and folds the rest into one closing line", () => {
  assert.equal(SECTION_LINES, 3)
  assert.deepEqual(foldLines(["a", "", "b"]), { rows: ["a", "b"], hidden: 0 })
  assert.deepEqual(foldLines(Array.from({ length: 9 }, (_, i) => `- ${i}`)), { rows: ["- 0", "- 1", "- 2"], hidden: 6 })
  // a caller's own closing note stands for the rows it counts and is never drawn as a row
  assert.deepEqual(foldLines(["- a", "plus 3 more"]), { rows: ["- a"], hidden: 3 })
  assert.deepEqual(foldLines(["- a", "- b", "- c", "- d", "- e", "- ...and 2 more"]), { rows: ["- a", "- b", "- c"], hidden: 4 })
  // a section may ask for more, up to ten
  assert.equal(foldLines(Array.from({ length: 30 }, (_, i) => `- ${i}`), 50).rows.length, SECTION_LINES_MAX)
  const c = { title: "T", sections: [{ name: "S", lines: Array.from({ length: 9 }, (_, i) => `- ${i}`) }], when: WHEN }
  assert.equal(card(c).fields[0].value, "- 0\n- 1\n- 2\n-# and 6 more")
  assert.equal(cardComponents(c)[0].components.at(-1).content, "**S**\n- 0\n- 1\n- 2\n-# and 6 more")
  assert.equal(row("Deadlines", "2 within two weeks"), "**Deadlines** 2 within two weeks")
  assert.equal(row("Done"), "**Done**")
})

test("a rule with room sits after the header, between every two sections and before the buttons", () => {
  const c = { title: "T", sections: [{ name: "A", lines: ["a"] }, { name: "B", lines: ["b"] }, { name: "C", lines: ["c"] }], links: [{ label: "Page", url: "https://example.com" }], when: WHEN }
  const kinds = cardComponents(c)[0].components.map((p) => (p.type === COMPONENT.separator ? `rule ${p.spacing}` : p.type === COMPONENT.text ? "text" : "row"))
  // the wide rule sets the header and the buttons apart and the narrow one sits between sections
  assert.deepEqual(kinds, ["text", "rule 2", "text", "rule 1", "text", "rule 1", "text", "rule 2", "row"])
  assert.ok(cardComponents(c)[0].components.filter((p) => p.type === COMPONENT.separator).every((p) => p.divider === true))
})

test("at most four link buttons are drawn and a link with no usable address is left out", () => {
  const links = [
    { label: "One", url: "https://example.com/1" }, { label: "No address", url: null }, { label: "Script", url: "javascript:alert(1)" },
    { label: "Too long", url: `https://example.com/${"a".repeat(600)}` }, { label: "L".repeat(200), url: "https://example.com/2" },
    { label: "Three", url: "https://example.com/3" }, { label: "Four", url: "https://example.com/4" }, { label: "Five", url: "https://example.com/5" },
  ]
  const row = cardComponents({ title: "T", links })[0].components.at(-1).components
  assert.deepEqual(row.map((b) => b.url), ["https://example.com/1", "https://example.com/2", "https://example.com/3", "https://example.com/4"])
  assert.equal(row.length, LINKS_MAX)
  assert.equal(row[1].label.length, COMPONENT_LIMITS.buttonLabel)
})

test("the component form stays inside Discord's limits: 4,000 characters of text and 40 components", () => {
  const huge = {
    title: "t".repeat(600), summary: "s".repeat(9000),
    stats: Array.from({ length: 10 }, (_, i) => ({ label: `Stat ${i}`, value: "9".repeat(300) })),
    sections: Array.from({ length: 30 }, (_, i) => ({ name: `Section ${i}`, max: 10, lines: Array.from({ length: 80 }, () => `- ${"line ".repeat(60)}`) })),
    links: [{ label: "Page", url: "https://example.com" }],
  }
  const out = cardComponents(huge)
  assert.ok(countComponents(out) <= COMPONENT_LIMITS.components)
  assert.ok(texts(out).join("").length <= COMPONENT_LIMITS.text)
  // every line dropped to fit is counted in a closing note
  assert.match(texts(out).join("\n"), /-# and \d+ more/)
  // many short sections fold into one text block before the form is given up
  const many = cardComponents({ title: "T", sections: Array.from({ length: 60 }, (_, i) => ({ name: `S${i}`, lines: ["- a"] })) })
  assert.ok(countComponents(many) <= COMPONENT_LIMITS.components)
  assert.ok(texts(many).join("\n").includes("**S59**"))
  assert.equal(countComponents([{ type: 17, components: [{ type: 9, components: [{ type: 10 }, { type: 10 }], accessory: { type: 11 } }, { type: 1, components: [{ type: 2 }] }] }]), 7)
})

test("escaped outside text stays escaped in a text block and a title cannot break out of its heading", () => {
  const hostile = discordSafe("[x](https://evil.example) @everyone <@1>")
  const all = texts(cardComponents({ title: hostile, summary: hostile, sections: [{ name: "S", lines: [`- ${hostile}`] }] })).join("\n")
  assert.ok(!/(^|[^\\])\[x\]\(/.test(all))
  assert.ok(!/(^|[^\\])@everyone/.test(all))
  assert.ok(!/(^|[^\\])<@/.test(all))
  assert.equal(cardComponents({ title: "One\n# Two" })[0].components[0].content.split("\n").length, 2)
})

test("a routine message is calm in its word and its colour", () => {
  assert.equal(TONE_WORD.quiet, "Routine")
  assert.equal(TONE_WORD.warn, "Needs you")
  assert.ok(![TONE_COLOUR.warn, TONE_COLOUR.bad].includes(TONE_COLOUR.quiet))
  assert.ok(![TONE_COLOUR.warn, TONE_COLOUR.bad].includes(TONE_COLOUR.info))
})

test("the message goes out as components unless the switch or the card itself says embed", () => {
  const m = cardMessage(full(), "Sender")
  assert.deepEqual([m.username, m.flags, m.embeds, m.components.length], ["Sender", COMPONENTS_V2, undefined, 1])
  assert.equal(COMPONENTS_V2, 32768)
  const e = cardMessage(full(), "Sender", "embed")
  assert.deepEqual([e.username, e.flags, e.components, e.embeds.length], ["Sender", undefined, undefined, 1])
  process.env.DISCORD_CARD_FORM = "embed"
  assert.equal(cardForm(), "embed")
  assert.equal(cardMessage(full()).embeds.length, 1)
  delete process.env.DISCORD_CARD_FORM
  assert.equal(cardForm(), "components")
  assert.equal(withComponents("https://hooks.test/x"), "https://hooks.test/x?with_components=true")
  assert.equal(withComponents("https://hooks.test/x?thread_id=5"), "https://hooks.test/x?thread_id=5&with_components=true")
  assert.equal(withComponents("not an address"), "not an address")
})

test("an unknown tone falls back to the plain one", () => {
  const e = card({ title: "T", tone: "sparkly" })
  assert.equal(e.color, TONE_COLOUR.info)
  assert.equal(e.footer.text, "Update")
})

test("with no brand base the card carries no picture at all", () => {
  const e = card({ title: "T", banner: true })
  assert.equal(brand(), null)
  assert.deepEqual(e.author, { name: "Isaac Adjei" })
  assert.equal(e.thumbnail, undefined)
  assert.equal(e.image, undefined)
  assert.ok(!JSON.stringify(e).includes("http"))
})

test("the brand base adds the author logo and the thumbnail, with the banner only when asked", () => {
  process.env.DISCORD_BRAND_BASE = "https://cdn.example/brand/"
  process.env.DISCORD_BRAND_BANNER = "png/banner.png"
  const plain = card({ title: "T" })
  assert.equal(plain.author.icon_url, "https://cdn.example/brand/png/favicon-180.png")
  assert.equal(plain.thumbnail.url, "https://cdn.example/brand/png/app-icon-512.png")
  assert.equal(plain.image, undefined)
  assert.equal(card({ title: "T", banner: true }).image.url, "https://cdn.example/brand/png/banner.png")
  assert.equal(card({ title: "T", thumbnail: false }).thumbnail, undefined)
})

test("a brand base or banner that is not a plain https address or file is treated as unset", () => {
  for (const bad of ["http://cdn.example/brand", "javascript:alert(1)", "https://cdn.example/a b", "https://user:pw@cdn.example", "cdn.example/brand", "https://cdn.example/brand?x=1"]) {
    process.env.DISCORD_BRAND_BASE = bad
    assert.equal(brand(), null, bad)
  }
  process.env.DISCORD_BRAND_BASE = "https://cdn.example/brand"
  for (const bad of ["../secret.png", "banner.svg", "https://other.example/x.png", "a b.png"]) {
    process.env.DISCORD_BRAND_BANNER = bad
    assert.equal(brand().banner, null, bad)
  }
})

test("dashboard links come from DASHBOARD_URL and are left out when it is unset", () => {
  assert.equal(dashboardLink("/vault"), null)
  const without = card({ title: "T", links: [{ label: "Vault", url: dashboardLink("/vault") }] })
  assert.equal(without.fields.length, 0)
  assert.equal(without.author.url, undefined)

  process.env.DASHBOARD_URL = "https://dash.example/dashboard/"
  assert.equal(dashboardLink("/vault"), "https://dash.example/dashboard/vault")
  assert.equal(dashboardLink("/dashboard/vault"), "https://dash.example/dashboard/vault")
  assert.equal(dashboardLink(), "https://dash.example/dashboard")
  const withIt = card({ title: "T", links: [{ label: "Vault", url: dashboardLink("/vault") }] })
  assert.equal(withIt.fields[0].value, "[Vault](https://dash.example/dashboard/vault)")
  assert.equal(withIt.author.url, "https://dash.example/dashboard")

  process.env.DASHBOARD_URL = "http://dash.example"
  assert.equal(dashboardLink("/vault"), null)
})

test("outside text cannot become a link, a mention or formatting", () => {
  assert.equal(discordSafe("[x](https://evil.example) @everyone **b** <@1> `c` #chan"), "\\[x\\]\\(https\\://evil.example\\) \\@everyone \\*\\*b\\*\\* \\<\\@1\\> \\`c\\` \\#chan")
  assert.equal(discordSafe(null), "")
  assert.equal(discordSafe("a".repeat(400)).length, 150)
  assert.equal(discordSafe("a".repeat(400), 20).length, 20)
})

test("only http and https addresses become links, with brackets encoded", () => {
  assert.equal(safeUrl("https://example.com/a(1)"), "https://example.com/a%281%29")
  for (const bad of ["javascript:alert(1)", "data:text/html,x", "https://example.com/a b", "", null, "ftp://example.com", "https://example.com/<x>"]) assert.equal(safeUrl(bad), null, String(bad))
  assert.equal(safeLink("Acme [Ltd]", "https://example.com/j"), "[Acme \\[Ltd\\]](https://example.com/j)")
  assert.equal(safeLink("Acme", "javascript:alert(1)"), "Acme")
})

test("a code block cannot be closed early by the text inside it", () => {
  const block = codeBlock("before ``` after")
  assert.equal(block.match(/```/g).length, 2)
  assert.ok(codeBlock("x".repeat(3000), 100).length < 200)
})

test("long lists are cut at a line break with a count of what was left out", () => {
  const value = Array.from({ length: 100 }, (_, i) => `• [role ${i}](https://example.com/${i})`).join("\n")
  const fitted = fitLines(value, EMBED_LIMITS.fieldValue)
  assert.ok(fitted.length <= EMBED_LIMITS.fieldValue)
  const lines = fitted.split("\n")
  assert.match(lines.at(-1), /^- \.\.\.and \d+ more$/)
  // every kept line is whole, so no link is cut in half
  for (const l of lines.slice(0, -1)) assert.match(l, /^• \[role \d+\]\(https:\/\/example\.com\/\d+\)$/)
  const kept = lines.length - 1
  assert.equal(Number(/(\d+) more/.exec(lines.at(-1))[1]), 100 - kept)
  assert.equal(fitLines("x".repeat(2000), 1024).length, 1024)
})

test("every Discord embed limit is respected", () => {
  const e = card({
    title: "t".repeat(500),
    summary: "s".repeat(5000),
    stats: Array.from({ length: 10 }, (_, i) => ({ label: `stat ${i}`, value: i })),
    sections: Array.from({ length: 30 }, (_, i) => ({ name: `${i} ${"n".repeat(300)}`, lines: Array.from({ length: 60 }, () => "line ".repeat(8)) })),
    links: [{ label: "L", url: "https://example.com" }],
    area: "a".repeat(100),
  })
  assert.ok(e.title.length <= EMBED_LIMITS.title)
  assert.ok(e.description.length <= EMBED_LIMITS.description)
  assert.ok(e.footer.text.length <= EMBED_LIMITS.footer)
  assert.ok(e.fields.length <= EMBED_LIMITS.fields)
  for (const f of e.fields) {
    assert.ok(f.name.length <= EMBED_LIMITS.fieldName)
    assert.ok(f.value.length <= EMBED_LIMITS.fieldValue)
  }
  assert.ok(embedLength(e) <= EMBED_LIMITS.total)
  // the figures lead the card, under the summary, so they are the last thing to go
  assert.ok(e.description.includes("stat 0 **0**"))
  assert.equal(fitEmbed({ title: "T", footer: { text: "f".repeat(3000) } }).footer.text.length, EMBED_LIMITS.footer)
  assert.equal(fitEmbed({ author: { name: "n".repeat(300) } }).author.name.length, EMBED_LIMITS.author)
})

test("empty fields are dropped, since Discord refuses them", () => {
  const e = fitEmbed({ title: "T", fields: [{ name: "", value: "x", inline: false }, { name: "x", value: "  ", inline: false }, { name: "ok", value: "ok", inline: false }] })
  assert.deepEqual(e.fields.map((f) => f.name), ["ok"])
})

test("a message can name its sender and the text form carries the same parts", () => {
  assert.equal(cardMessage({ title: "T" }, "Reminders").username, "Reminders")
  assert.equal(cardMessage({ title: "T" }).username, undefined)
  // no card can ping anyone, whatever text ends up in it
  assert.deepEqual(cardMessage({ title: "T" }).allowed_mentions, { parse: [] })
  const text = cardText({ title: "T", summary: "S", stats: [{ label: "A", value: 1 }], sections: [{ name: "N", lines: ["l"] }], links: [{ label: "P", url: "https://example.com" }, { label: "Q", url: null }] })
  assert.equal(text, "**T**\nS\nA **1**\n\n**N**\nl\n\n[P](https://example.com)")
})

// ── cutting and escaping ────────────────────────────────────────────────────────────────────────────────────────

test("text is cut before it is escaped, so a cut never leaves a lone backslash", () => {
  // the cut lands on a character that needs escaping: it is kept whole with its backslash or dropped whole
  assert.equal(discordSafe(`${"a".repeat(119)}_tail`, 120), `${"a".repeat(119)}\\_`)
  assert.equal(discordSafe(`${"x".repeat(99)}*y`, 100), `${"x".repeat(99)}\\*`)
  for (const text of [`${"a".repeat(119)}_tail`, `${"x".repeat(118)}**`, `${"x".repeat(117)}\\\\\\`]) {
    const safe = discordSafe(text, 120)
    // every backslash is half of a pair or sits before the character it escapes
    assert.ok(!/(^|[^\\])(\\\\)*\\$/.test(safe), safe.slice(-6))
  }
})

test("a link and a bold span still close when the label was cut at an escaped character", () => {
  const linked = safeLink(`${"a".repeat(119)}_tail`, "https://example.com/x", 120)
  assert.ok(linked.endsWith("\\_](https://example.com/x)"), linked.slice(-30))
  assert.ok(!linked.includes("\\]"))
  const bold = `**${discordSafe(`${"x".repeat(99)}*y`, 100)}**`
  assert.ok(bold.endsWith("\\***"))
})

test("an emoji at the cut is kept whole or dropped whole", () => {
  assert.equal(discordSafe(`${"x".repeat(99)}🎉tail`, 100), `${"x".repeat(99)}🎉`)
  assert.equal(discordSafe(`${"x".repeat(100)}🎉`, 100), "x".repeat(100))
  // no half of a surrogate pair is ever left behind, here or when the card cuts a long title
  assert.ok(!/[\uD800-\uDBFF]$/.test(discordSafe("🎉".repeat(300), 7)))
  const title = card({ title: `${"t".repeat(198)}🎉🎉` }).title
  assert.equal(title, `${"t".repeat(198)}…`)
})

test("the card's own cut drops a backslash it would otherwise leave hanging", () => {
  const e = fitEmbed({ title: `${"t".repeat(254)}\\_more` })
  assert.equal(e.title, `${"t".repeat(254)}…`)
  // a whole escaped pair before the cut stays
  assert.equal(fitEmbed({ title: `${"t".repeat(253)}\\\\more` }).title, `${"t".repeat(253)}\\\\…`)
})

test("a value inside a line cannot start a new line, while free text keeps its own", () => {
  assert.equal(discordSafe("Engineer\n- fake line\r\n1. x\t y  z"), "Engineer - fake line 1. x y z")
  assert.equal(discordSafeText("  first\r\nsecond *bold*\n"), "first\nsecond \\*bold\\*")
  assert.equal(discordSafeText("[x](https://evil.example) @everyone"), "\\[x\\]\\(https\\://evil.example\\) \\@everyone")
  assert.equal(discordSafeText("a".repeat(2000)).length, 900)
})

test("an address too long to sit whole in a link leaves the label as plain text", () => {
  const long = `https://example.com/${"a".repeat(LINK_URL_MAX)}`
  assert.equal(safeLink("Acme", long), "Acme")
  const fits = `https://example.com/${"a".repeat(LINK_URL_MAX - 20)}`
  assert.equal(safeLink("Acme", fits), `[Acme](${fits})`)
})

// ── sending ─────────────────────────────────────────────────────────────────────────────────────────────────────

// a stand-in for fetch that answers with the given statuses in turn and keeps what it was sent
function fakeFetch(statuses, headers = {}) {
  const calls = []
  const fetch = async (url, init) => {
    calls.push({ url, body: JSON.parse(init.body) })
    const status = statuses[Math.min(calls.length - 1, statuses.length - 1)]
    return new Response(status === 204 ? null : JSON.stringify({ retry_after: 2 }), { status, headers: status === 429 ? headers : {} })
  }
  return { fetch, calls }
}

test("sendCard posts the components once, to the address that asks Discord to read them", async () => {
  const { fetch, calls } = fakeFetch([204])
  const res = await sendCard("https://hooks.test/x", { title: "T" }, "Sender", { fetch, sleep: async () => {} })
  assert.ok(res.ok)
  assert.equal(calls.length, 1)
  assert.deepEqual([calls[0].url, calls[0].body.username, calls[0].body.flags], ["https://hooks.test/x?with_components=true", "Sender", COMPONENTS_V2])
  assert.ok(texts(calls[0].body.components)[0].startsWith("## T\n"))
  assert.deepEqual(calls[0].body.allowed_mentions, { parse: [] })
})

test("a card whose components are refused is posted once more as an embed", async () => {
  const { fetch, calls } = fakeFetch([400, 204])
  const res = await sendCard("https://hooks.test/x", { title: "T", links: [{ label: "Page", url: "https://example.com" }] }, "Sender", { fetch, sleep: async () => {} })
  assert.ok(res.ok)
  assert.deepEqual(calls.map((c) => c.url), ["https://hooks.test/x?with_components=true", "https://hooks.test/x"])
  assert.deepEqual([calls[1].body.username, calls[1].body.flags, calls[1].body.components, calls[1].body.embeds[0].title], ["Sender", undefined, undefined, "T"])
  assert.deepEqual(calls[1].body.embeds[0].fields.at(-1), { name: "Open", value: "[Page](https://example.com)", inline: false })

  // refused in both forms: the caller gets the refusal and decides what to do
  const both = fakeFetch([400])
  const refused = await sendCard("https://hooks.test/x", { title: "T" }, undefined, { fetch: both.fetch, sleep: async () => {} })
  assert.deepEqual([refused.ok, refused.status, both.calls.length], [false, 400, 2])

  // any other refusal is not about the form, so nothing is posted twice
  const gone = fakeFetch([404])
  assert.equal((await sendCard("https://hooks.test/x", { title: "T" }, undefined, { fetch: gone.fetch, sleep: async () => {} })).status, 404)
  assert.equal(gone.calls.length, 1)

  // with the switch set the embed is the only form sent, to the plain address
  process.env.DISCORD_CARD_FORM = "embed"
  const only = fakeFetch([204])
  await sendCard("https://hooks.test/x", { title: "T" }, undefined, { fetch: only.fetch, sleep: async () => {} })
  assert.deepEqual([only.calls.length, only.calls[0].url, only.calls[0].body.embeds.length], [1, "https://hooks.test/x", 1])
})

test("a rate-limited post waits as long as Discord asks and is tried once more", async () => {
  const waits = []
  const sleep = async (ms) => waits.push(ms)
  const header = fakeFetch([429, 204], { "retry-after": "3" })
  assert.ok((await sendCard("https://hooks.test/x", { title: "T", when: WHEN }, undefined, { fetch: header.fetch, sleep })).ok)
  assert.equal(header.calls.length, 2)
  assert.deepEqual(header.calls[0].body, header.calls[1].body)
  assert.deepEqual(waits, [3000])

  // with no header the wait comes from the reply body. A silly value is capped
  waits.length = 0
  const body = fakeFetch([429, 204])
  await sendCard("https://hooks.test/x", { title: "T" }, undefined, { fetch: body.fetch, sleep })
  assert.deepEqual(waits, [2000])
  waits.length = 0
  await sendCard("https://hooks.test/x", { title: "T" }, undefined, { fetch: fakeFetch([429, 204], { "retry-after": "9999" }).fetch, sleep })
  assert.deepEqual(waits, [15000])

  // still limited after the retry: the caller gets the refusal and decides what to do
  const stuck = fakeFetch([429])
  const res = await sendCard("https://hooks.test/x", { title: "T" }, undefined, { fetch: stuck.fetch, sleep })
  assert.equal(res.status, 429)
  assert.equal(stuck.calls.length, 2)
})

// ── the same card in both languages ─────────────────────────────────────────────────────────────────────────────

// tests/messages_format_test.py builds the same cases with discord_format.py and checks them against the same
// file, so the two cards cannot drift apart. Each case holds the card in both forms: its embed and its components.
// To add a case, add its input, run this test with UPDATE_PARITY=1 to write what the Node card gives, check the
// result by eye, then run both suites
const PARITY = new URL("./fixtures/card-parity.json", import.meta.url)

test("the Node card gives exactly what the shared cases expect", async () => {
  const fixture = JSON.parse(readFileSync(PARITY, "utf8"))
  for (const t of fixture.text) {
    const got = t.fn === "safe" ? discordSafe(t.in, t.max) : t.fn === "text" ? discordSafeText(t.in, t.max) : safeLink(t.in, t.url, t.max)
    if (process.env.UPDATE_PARITY === "1") t.out = got
    assert.equal(got, t.out, `${t.fn}: ${t.in.slice(0, 30)}`)
  }
  for (const k of fixture.cards) {
    for (const key of ["DISCORD_BRAND_BASE", "DISCORD_BRAND_BANNER", "DASHBOARD_URL"]) {
      if (k.env?.[key]) process.env[key] = k.env[key]
      else delete process.env[key]
    }
    const c = {
      ...k.card,
      // one fixed moment for every case, so the time stamp under the title is the same in both languages
      when: WHEN,
      stats: (k.card.stats ?? []).map(([label, value]) => ({ label, value })),
      sections: (k.card.sections ?? []).map(([name, lines, max]) => ({ name, lines, ...(max ? { max } : {}) })),
      links: (k.card.links ?? []).map(([label, url]) => ({ label, url })),
    }
    // the embed's own timestamp is written differently by each language, so it is left out of the comparison
    const { timestamp, ...embed } = card(c)
    assert.ok(timestamp)
    const components = cardComponents(c)
    if (process.env.UPDATE_PARITY === "1") {
      delete k.embeds
      k.embed = embed
      k.components = components
    }
    assert.deepEqual(embed, k.embed, `${k.name}: embed`)
    assert.deepEqual(components, k.components, `${k.name}: components`)
  }
  if (process.env.UPDATE_PARITY === "1") (await import("node:fs")).writeFileSync(PARITY, `${JSON.stringify(fixture, null, 2)}\n`)
})
