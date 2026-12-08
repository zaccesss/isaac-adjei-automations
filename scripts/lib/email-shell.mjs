// one layout for every email these jobs send, so a reminder reads like the rest of the owner's mail. It follows the
// newsletter on the site: the same page, card, colours, font stack and heading, paragraph and list styles, a
// sign-off line and a real button link. Some mail clients strip style blocks, so every style a light client needs
// is written inline. Each email also has a plain-text twin for clients that show text only.
//
// dark mail clients: the head says the email supports both schemes and carries one small style block with a dark
// palette for clients that honour prefers-color-scheme (Apple Mail, Outlook on a Mac and on phones). A client
// that ignores the block and recolours the email itself still gets the inline light design to work from. The
// header logo is a dark mark on a clear background, so it sits on its own white tile and keeps its contrast
// whatever colour the card ends up.
//
// emailHtml() and emailText() take the same parts:
//   eyebrow    the small label in the header, for example "Reminders · Appointment"
//   title      the heading
//   summary    one line under the heading
//   preheader  shown in the inbox list after the subject; the summary is used when it is left out
//   rows       [{ label, value }] the facts, as a short list
//   paragraphs lines of body text under the facts
//   list       plain list items
//   note       a boxed note, for free text such as a reminder's notes
//   button     { label, href } one clear thing to open
//   signOff    the line above the name, "Take care," if left out
//   footer     the small print saying why this arrived
// every value is escaped here, so callers pass plain text.

// the newsletter's light palette. The muted grey is a step darker than the newsletter's, because these emails put
// facts someone has to read (a time, a place, a dose) in it and that text must hold a strong contrast on white
export const C = Object.freeze({
  text: "#020817",
  muted: "#475569",
  primary: "#2445a8",
  border: "#e2e8f0",
  surface: "#f8fafc",
  page: "#f1f5f9",
})
// the dark palette, for clients that honour prefers-color-scheme. Body text is about 17 to 1 on the card, the
// muted text about 12 to 1 and the link blue about 9 to 1
export const DARK = Object.freeze({
  text: "#f8fafc",
  muted: "#cbd5e1",
  primary: "#93c5fd",
  border: "#334155",
  surface: "#1e293b",
  card: "#0f172a",
  page: "#020817",
})
const HEAD_STYLE = `:root{color-scheme:light dark;supported-color-schemes:light dark}
@media (prefers-color-scheme:dark){
.em-page{background:${DARK.page}!important}
.em-card{background:${DARK.card}!important;border-color:${DARK.border}!important}
.em-text{color:${DARK.text}!important}
.em-muted{color:${DARK.muted}!important}
.em-accent{color:${DARK.primary}!important}
.em-rule{border-top-color:${DARK.border}!important}
.em-note{background:${DARK.surface}!important;border-color:${DARK.border}!important}
.em-btn{border-color:${DARK.primary}!important}
}`
export const FONT = "-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif"
const MONO = "Menlo,Consolas,monospace"

export const P = `margin:0 0 16px;font-size:16px;line-height:1.65;color:${C.text};`
export const A = `color:${C.primary};text-decoration:underline;`
export const H2 = `margin:28px 0 12px;font-size:20px;line-height:1.3;color:${C.text};`
export const LIST = `margin:0 0 16px;padding-left:22px;font-size:16px;line-height:1.65;color:${C.text};`
export const LI = "margin:0 0 6px;"

export const SENDER_NAME = "Isaac Adjei"
// the name under the sign-off, the same one the newsletter closes with
export const SIGN_OFF_NAME = "Zac"
// the public site, the same address the newsletter's footer carries. It is the one address written in this file;
// the dashboard and the picture folder come only from the environment
const SITE = "https://isaacadjei.me"

export function esc(s) {
  return String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;")
}

// a button or link only ever points at a plain http or https address
export function safeHref(href) {
  const h = String(href ?? "").trim()
  return /^https?:\/\/[^\s<>"']+$/i.test(h) ? h : null
}

// the header logo loads from the brand folder named in EMAIL_BRAND_BASE (DISCORD_BRAND_BASE when only that is
// set), so no image address is written in this repo. With neither set the header shows the name in words
export function emailLogo() {
  const base = (process.env.EMAIL_BRAND_BASE || process.env.DISCORD_BRAND_BASE || "").trim().replace(/\/+$/, "")
  return /^https:\/\/[A-Za-z0-9.-]+(:\d+)?(\/[A-Za-z0-9._~/-]*)?$/.test(base) ? `${base}/png/script-mark-email.png` : null
}

export function emailHtml(p) {
  const logo = emailLogo()
  const href = p.button ? safeHref(p.button.href) : null
  // the white tile keeps the dark mark readable when a client turns the card dark
  const mark = logo
    ? `<table role="presentation" cellpadding="0" cellspacing="0"><tr><td bgcolor="#ffffff" style="background:#ffffff;border-radius:8px;padding:6px 8px;"><img src="${esc(logo)}" width="68" height="60" alt="${SENDER_NAME}" style="display:block;border:0;width:68px;height:60px;"></td></tr></table>`
    : `<span class="em-text" style="font-size:18px;font-weight:700;color:${C.text};">${SENDER_NAME}</span>`
  const rows = (p.rows ?? []).filter((r) => r && r.value)
  const paragraphs = (p.paragraphs ?? []).filter(Boolean)
  const list = (p.list ?? []).filter(Boolean)
  const preheader = p.preheader ?? p.summary ?? ""
  // the button is a table cell so Outlook draws its colour and shape. The border is the card's own blue in a light
  // client and turns pale in a dark one, so the button's edge stays visible against a dark card
  const button = href
    ? `<table role="presentation" cellpadding="0" cellspacing="0" style="margin:24px 0 8px;"><tr><td class="em-btn" bgcolor="${C.primary}" style="background:${C.primary};border:2px solid ${C.primary};border-radius:8px;"><a href="${esc(href)}" style="display:inline-block;padding:12px 22px;font-weight:600;font-size:16px;line-height:20px;color:#ffffff;text-decoration:none;">${esc(p.button.label)}</a></td></tr></table>`
    : ""
  return `<!doctype html>
<html lang="en-GB">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="color-scheme" content="light dark"><meta name="supported-color-schemes" content="light dark"><title>${esc(p.title)}</title>
<style>${HEAD_STYLE}</style></head>
<body class="em-page" style="margin:0;padding:0;background:${C.page};font-family:${FONT};">
${preheader ? `<div style="display:none;max-height:0;overflow:hidden;opacity:0;">${esc(preheader)}</div>` : ""}
<table role="presentation" class="em-page" width="100%" cellpadding="0" cellspacing="0" style="background:${C.page};">
<tr><td align="center" style="padding:24px 12px;">
<table role="presentation" class="em-card" width="600" cellpadding="0" cellspacing="0" style="width:100%;max-width:600px;background:#ffffff;border:1px solid ${C.border};border-radius:12px;">
<tr><td style="padding:24px 32px 0;">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>
    <td style="vertical-align:middle;">${mark}</td>
    <td class="em-accent" style="vertical-align:middle;text-align:right;font-size:13px;letter-spacing:0.12em;text-transform:uppercase;color:${C.primary};font-family:${MONO};">${esc(p.eyebrow ?? "")}</td>
  </tr></table>
</td></tr>
<tr><td style="padding:20px 32px 0;">
  <h1 class="em-text" style="margin:0 0 8px;font-size:26px;line-height:1.25;color:${C.text};">${esc(p.title)}</h1>
  ${p.summary ? `<p class="em-muted" style="margin:0 0 20px;font-size:17px;line-height:1.55;color:${C.muted};">${esc(p.summary)}</p>` : ""}
  <hr class="em-rule" style="border:none;border-top:1px solid ${C.border};margin:0 0 20px;">
  ${rows.length ? `<ul class="em-text" style="${LIST}list-style:none;padding-left:0;">${rows.map((r) => `<li style="${LI}"><span class="em-muted" style="color:${C.muted};">${esc(r.label)}:</span> <strong class="em-text" style="color:${C.text};">${esc(r.value)}</strong></li>`).join("")}</ul>` : ""}
  ${paragraphs.map((t) => `<p class="em-text" style="${P}">${esc(t)}</p>`).join("\n  ")}
  ${list.length ? `<ul class="em-text" style="${LIST}">${list.map((i) => `<li style="${LI}">${esc(i)}</li>`).join("")}</ul>` : ""}
  ${p.note ? `<p class="em-text em-note" style="${P}padding:12px 14px;background:${C.surface};border:1px solid ${C.border};border-radius:8px;white-space:pre-line;">${esc(p.note)}</p>` : ""}
  ${button}
  <p class="em-text" style="${P}margin-top:24px;">${esc(p.signOff ?? "Take care,")}<br>${SIGN_OFF_NAME}</p>
</td></tr>
<tr><td style="padding:8px 32px 28px;">
  <hr class="em-rule" style="border:none;border-top:1px solid ${C.border};margin:0 0 16px;">
  <p class="em-muted" style="margin:0;font-size:14px;line-height:1.6;color:${C.muted};">${esc(p.footer ?? "This is an automated message.")} <a class="em-muted" href="${SITE}" style="color:${C.muted};text-decoration:underline;">isaacadjei.me</a></p>
</td></tr>
</table>
</td></tr>
</table>
</body>
</html>`
}

// the same message for mail clients that show plain text
export function emailText(p) {
  const href = p.button ? safeHref(p.button.href) : null
  const rows = (p.rows ?? []).filter((r) => r && r.value)
  return [
    p.eyebrow ? p.eyebrow.toUpperCase() : "",
    p.title,
    p.summary ?? "",
    rows.map((r) => `${r.label}: ${r.value}`).join("\n"),
    (p.paragraphs ?? []).filter(Boolean).join("\n\n"),
    (p.list ?? []).filter(Boolean).map((i) => `- ${i}`).join("\n"),
    p.note ?? "",
    href ? `${p.button.label}: ${href}` : "",
    `${p.signOff ?? "Take care,"}\n${SIGN_OFF_NAME}`,
    `${p.footer ?? "This is an automated message."} ${SITE}`,
  ]
    .filter(Boolean)
    .join("\n\n")
}
