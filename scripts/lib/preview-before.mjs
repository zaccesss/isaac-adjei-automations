// the messages as they were before the shared card, rebuilt from the same made-up data so the preview can show a
// before beside each after. These copy the old layouts on purpose (their own colours, plain lines, no escaping)
// and are never sent: only scripts/preview-messages.mjs reads this file. It uses only the two email functions.

const fmtDur = (s) => {
  const m = Math.round(s / 60)
  return m >= 60 ? `${Math.floor(m / 60)}h ${String(m % 60).padStart(2, "0")}m` : `${m}m`
}
const fmtDay = (d) => new Date(`${d}T12:00:00`).toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short", timeZone: "Europe/London" })
const spaceCamel = (s) => s.replace(/([a-z])([A-Z])/g, "$1 $2")
const analytics = (title, lines, when) => ({ embeds: [{ title, description: lines.filter(Boolean).join("\n"), color: 0x6366f1, footer: { text: "Dashboard" }, timestamp: when }] })

export function applicationsBefore({ apps, yesterday, today, weekOut, label }, when) {
  const skip = new Set(["Not Applied", "Not Interested", "scraped"])
  const interview = new Set(["Interview", "Assessment Centre", "Video Interview", "Face-to-face Interview", "Telephone Interview"])
  const live = apps.filter((a) => !skip.has(a.status))
  const applied = apps.filter((a) => a.applied_date === yesterday)
  const roleLine = (a) => [[a.company, a.role].filter(Boolean).join(" - "), a.category, a.work_mode, a.location].filter(Boolean).join(" · ")
  const dueLines = apps
    .filter((a) => a.status !== "Not Interested" && a.deadline && a.deadline >= today && a.deadline <= weekOut)
    .sort((a, b) => a.deadline.localeCompare(b.deadline))
    .slice(0, 5)
    .map((a) => `⏳ ${[a.company, a.role].filter(Boolean).join(" - ")} closes ${fmtDay(a.deadline)}${a.status === "Not Applied" ? " (not applied yet)" : ""}`)
  const byCat = {}
  for (const a of live) byCat[a.category || "Uncategorised"] = (byCat[a.category || "Uncategorised"] || 0) + 1
  const catLine = Object.entries(byCat).sort((a, b) => b[1] - a[1]).slice(0, 4).map(([c, n]) => `${c} ${n}`).join(" · ")
  return analytics(`📊 Applications - ${label}`, [
    `Applied yesterday: **${applied.length}**`,
    ...applied.slice(0, 5).map((a) => `• ${roleLine(a)}`),
    `Live pipeline: **${live.length}** · Interviewing: **${live.filter((a) => interview.has(a.status)).length}** · Offers: **${live.filter((a) => a.status === "Offer Received").length}**`,
    catLine ? `By category: ${catLine}` : "",
    ...dueLines,
  ], when)
}

export function postsBefore({ events, label }, when) {
  const opens = events.filter((e) => e.depth === 25)
  const finished = events.filter((e) => e.depth === 100)
  const count = (rows, key) => {
    const c = {}
    for (const r of rows) c[key(r)] = (c[key(r)] || 0) + 1
    return c
  }
  const typeBits = Object.entries(count(opens, (o) => o.post_type || "blog")).sort((a, b) => b[1] - a[1]).map(([t, n]) => `${t} ${n}`).join(" · ")
  const done = count(finished, (f) => f.slug)
  const top = Object.entries(count(opens, (o) => o.slug)).sort((a, b) => b[1] - a[1]).slice(0, 3).map(([s, n]) => `${s} (${n}${done[s] ? ` · ${done[s]} finished` : ""})`).join(", ")
  return analytics(`📊 Posts - ${label}`, [`Opens yesterday: **${opens.length}**${typeBits ? ` (${typeBits})` : ""} · Finished reads: **${finished.length}**`, top ? `Top: ${top}` : ""], when)
}

export function fitnessBefore({ acts, label }, when) {
  const lines = acts.map((a) => {
    const bits = [spaceCamel(a.sport_type || "Workout")]
    if (a.distance_m) bits.push(`${(a.distance_m / 1000).toFixed(1)}km`)
    if (a.moving_time_s) bits.push(fmtDur(a.moving_time_s))
    if (a.average_heartrate) bits.push(`❤️ ${Math.round(a.average_heartrate)} avg${a.max_heartrate ? ` / ${Math.round(a.max_heartrate)} max` : ""}`)
    if (a.calories) bits.push(`${Math.round(a.calories)} kcal`)
    if (a.total_elevation_gain_m) bits.push(`↗ ${Math.round(a.total_elevation_gain_m)}m`)
    return `• ${bits.join(" · ")}`
  })
  const sum = (k) => acts.reduce((t, a) => t + (a[k] || 0), 0)
  const summary = acts.length
    ? `Workouts: **${acts.length}** · Distance: **${(sum("distance_m") / 1000).toFixed(1)}km** · Moving: **${fmtDur(sum("moving_time_s"))}**${sum("calories") ? ` · Burned: **${Math.round(sum("calories"))} kcal**` : ""}${sum("total_elevation_gain_m") ? ` · Climb: **${Math.round(sum("total_elevation_gain_m"))}m**` : ""}`
    : "Rest day - nothing logged."
  return analytics(`📊 Fitness - ${label}`, [summary, ...lines], when)
}

export function musicBefore({ plays, label }, when) {
  const listenedMs = plays.reduce((t, p) => t + (p.duration_ms || 0), 0)
  const top = (key, n) => {
    const counts = {}
    for (const p of plays) if (key(p)) counts[key(p)] = (counts[key(p)] || 0) + 1
    return Object.entries(counts).sort((a, b) => b[1] - a[1]).slice(0, n).map(([k, c]) => `${k} (${c})`).join(", ")
  }
  return analytics(`📊 Music - ${label}`, [
    `Plays yesterday: **${plays.length}**${listenedMs ? ` · Listening time: **${fmtDur(Math.round(listenedMs / 1000))}**` : ""}`,
    `Top tracks: ${top((p) => `${p.track_name} - ${p.artist_name}`, 3)}`,
    `Top artists: ${top((p) => p.artist_name, 3)}`,
    `Top album: ${top((p) => p.album_name, 1)}`,
  ], when)
}

export function deadlinesBefore({ due }, when) {
  const label = (d) => (d < 0 ? `Overdue by ${-d} day${d === -1 ? "" : "s"}` : d === 0 ? "Due today" : d === 1 ? "Due tomorrow" : `Due in ${d} days`)
  const overdue = due.filter((r) => r.days < 0).length
  const parts = [overdue && `${overdue} overdue`, due.length - overdue && `${due.length - overdue} coming up`].filter(Boolean)
  return {
    embeds: [{
      title: `Deadlines - ${parts.join(", ")}`,
      color: due.some((r) => r.days <= 1) ? 0xe74c3c : 0xf39c12,
      fields: due.map((r) => ({ name: r.title, value: `${label(r.days)} (${r.type}${r.weight_pct ? `, ${r.weight_pct}%` : ""})` })),
      timestamp: when,
    }],
  }
}

export function libraryBefore({ due }, when) {
  return {
    embeds: [{
      title: `Library - ${due.length} book${due.length === 1 ? "" : "s"} to return`,
      color: due.some((r) => r.days <= 0) ? 0xe74c3c : 0xf39c12,
      fields: due.map((r) => ({ name: r.title, value: r.days < 0 ? `Overdue by ${Math.abs(r.days)} day${r.days === -1 ? "" : "s"}` : r.days === 0 ? "Due back today" : `Due back in ${r.days} day${r.days === 1 ? "" : "s"}` })),
      timestamp: when,
    }],
  }
}

export function codingBefore({ day, seconds, avgSeconds }) {
  const fmt = (s) => {
    const h = Math.floor(s / 3600)
    const m = Math.floor((s % 3600) / 60)
    return h === 0 ? `${m}m` : m === 0 ? `${h}h` : `${h}h ${m}m`
  }
  const above = avgSeconds > 0 && seconds > avgSeconds
  const pct = avgSeconds > 0 ? Math.round((Math.abs(seconds - avgSeconds) / avgSeconds) * 100) : 0
  let emoji = "\u{1F4BB}"
  let headline = `Coded for **${fmt(seconds)}**`
  if (above) {
    emoji = pct >= 50 ? "\u{1F525}" : "✅"
    headline += ` - ${pct}% above the 30-day average (${fmt(avgSeconds)})`
  } else if (avgSeconds > 0) headline += ` - ${pct}% below the 30-day average (${fmt(avgSeconds)})`
  return { embeds: [{ title: `${emoji} Daily coding summary - ${day}`, description: headline, color: above ? 0x22c55e : 0x6366f1, footer: { text: "WakaTime" } }] }
}

export function routineBefore({ slot, habits, streaks }) {
  const line = (r, done = r.done) => `${done ? "✅" : "⬜"} ${r.name}`
  if (slot === "am") {
    return {
      content: ["☀️ **Good morning - today's checklist**", "", "**Habits**", habits.map((h) => line(h)).join("\n") || "_none set_", "", "**Streaks**", streaks.map((s) => line(s)).join("\n") || "_none set_", "", "Mark them off with `/habit done`, `/streak log` or on the dashboard."].join("\n"),
    }
  }
  const left = (rows) => rows.filter((r) => !r.done)
  const sections = []
  if (left(habits).length) sections.push("**Habits**", left(habits).map((h) => line(h, false)).join("\n"), "")
  if (left(streaks).length) sections.push("**Streaks**", left(streaks).map((s) => line(s, false)).join("\n"), "")
  return { content: ["🌙 **Evening check - still unlogged today**", "", ...sections, "There is still time - mark them off with `/habit done`, `/streak log` or on the dashboard."].join("\n") }
}

export function streakBefore({ slot, dateLabel, pending, done }, when) {
  const fields = []
  let description
  let color
  if (pending.length === 0) {
    description = "All streaks done for today - great work! Keep the momentum going. \u{1F389}"
    color = 0x22c55e
  } else {
    description = slot === "am"
      ? `You have **${pending.length}** streak${pending.length === 1 ? "" : "s"} left to complete today. Don't break the chain!`
      : `**${pending.length}** streak${pending.length === 1 ? " is" : "s are"} still unlogged today - there is still time to keep the chain alive.`
    color = 0xf59e0b
    fields.push({ name: "Still to do", value: pending.map((s) => `${s.icon} ${s.name}`).join("\n"), inline: true })
  }
  if (done.length > 0) fields.push({ name: pending.length === 0 ? "All done ✅" : "Completed", value: done.map((s) => `${s.icon} ${s.name}`).join("\n"), inline: true })
  return { embeds: [{ title: slot === "am" ? `☀️ Morning streak check - ${dateLabel}` : `🌙 Evening streak check - ${dateLabel}`, description, color, fields, footer: { text: "Streaks" }, timestamp: when }] }
}

export function vaultBefore({ expiring }, when) {
  return {
    embeds: [{
      title: `Expiry Alert - ${expiring.length} item${expiring.length === 1 ? "" : "s"} expiring soon`,
      color: expiring.some((i) => i.daysLeft <= 7) ? 0xe74c3c : 0xf39c12,
      fields: expiring.map((i) => ({
        name: `${i.name} (${i.type})`,
        value: i.daysLeft < 0 ? `Expired ${Math.abs(i.daysLeft)}d ago - ${i.expiresOn}` : i.daysLeft === 0 ? `Expires today - ${i.expiresOn}` : `Expires in ${i.daysLeft}d - ${i.expiresOn}`,
        inline: false,
      })),
      footer: { text: "Vault" },
      timestamp: when,
    }],
  }
}

const KIND_LABEL = { appointment: "Appointment", meeting: "Meeting", other: "Reminder" }
const KIND_EMOJI = { appointment: "\u{1F5D3}\u{FE0F}", meeting: "\u{1F465}", other: "\u{1F514}" }

export function reminderBefore(r, when, until) {
  const lines = [`When: ${when}`, r.location ? `Where: ${r.location}` : "", r.notes || ""].filter(Boolean).join("\n")
  return { username: "Reminders", content: `${KIND_EMOJI[r.kind] || "\u{1F514}"} **${KIND_LABEL[r.kind] || "Reminder"}: ${r.title}** ${until}\n${lines}` }
}

export function reminderEmailBefore(r, when, until) {
  const kindLabel = KIND_LABEL[r.kind] || "Reminder"
  return {
    subject: `${kindLabel === "Reminder" ? "Reminder" : `${kindLabel} reminder`}: ${r.title} - ${when}`,
    html: [
      `<div style="font-family:-apple-system,Segoe UI,Roboto,sans-serif;max-width:480px;margin:0 auto;color:#111">`,
      `<h2 style="margin:0 0 12px">${KIND_EMOJI[r.kind] || "\u{1F514}"} ${kindLabel} ${until}</h2>`,
      `<p style="font-size:18px;font-weight:600;margin:0 0 6px">${r.title}</p>`,
      `<p style="font-size:16px;color:#555;margin:0 0 6px">When: ${when}</p>`,
      r.location ? `<p style="font-size:16px;color:#555;margin:0 0 6px">Where: ${r.location}</p>` : "",
      r.notes ? `<p style="font-size:14px;color:#777;margin:8px 0 0">${r.notes}</p>` : "",
      `<hr style="border:none;border-top:1px solid #eee;margin:16px 0" />`,
      `<p style="font-size:12px;color:#999">Automated reminder.</p>`,
      `</div>`,
    ].join(""),
    text: [`${kindLabel} ${until}.`, ``, r.title, `When: ${when}`, r.location ? `Where: ${r.location}` : "", r.notes || ""].filter(Boolean).join("\n"),
  }
}

export function medicationBefore(r, t) {
  return { username: "Medication Reminder", content: `\u{1F48A} **${r.name}**${r.label ? ` - ${r.label}` : ""}\n${[r.dose ? `Dose: ${r.dose}` : "", `Time: ${t}`, r.notes || ""].filter(Boolean).join("\n")}` }
}

export function medicationEmailBefore(r, t) {
  return {
    subject: `Medication reminder: ${r.name} at ${t}`,
    html: [
      `<div style="font-family:-apple-system,Segoe UI,Roboto,sans-serif;max-width:480px;margin:0 auto;color:#111">`,
      `<h2 style="margin:0 0 12px">\u{1F48A} Time for your medication</h2>`,
      `<p style="font-size:18px;font-weight:600;margin:0 0 6px">${r.name}</p>`,
      r.dose ? `<p style="font-size:16px;margin:0 0 6px">${r.dose}</p>` : "",
      `<p style="font-size:16px;color:#555;margin:0 0 6px">Time: ${t}</p>`,
      r.notes ? `<p style="font-size:14px;color:#777;margin:8px 0 0">${r.notes}</p>` : "",
      `<hr style="border:none;border-top:1px solid #eee;margin:16px 0" />`,
      `<p style="font-size:12px;color:#999">Automated reminder. Take care.</p>`,
      `</div>`,
    ].join(""),
    text: [`Time for your medication.`, ``, r.name, r.dose || "", `Time: ${t}`, r.notes || ""].filter(Boolean).join("\n"),
  }
}

export function medicationFailureBefore(r, t, channels) {
  const tried = channels.length ? channels.join(", ") : "no channels configured"
  return { content: `\u{1F534} **Medication dose failed to deliver**\n${r.name}${r.label ? ` - ${r.label}` : ""} at ${t}\nTried: ${tried} - all failed. The dose was not logged, so the next run will retry.` }
}

export function failureBefore(job, trace, url) {
  return { content: [`\u{1F534} **${job}** failed`, url ? `↳ ${url}` : "", "```", trace, "```"].filter(Boolean).join("\n") }
}
