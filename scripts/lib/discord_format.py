"""One shape for every message the Python jobs send to Discord.

The same card as scripts/lib/discord-format.mjs, which mirrors the one the dashboard builds: a header with the logo,
one row of figures, the few sections that matter and a row of buttons. Change both files together.

card() gathers the card's parts. card_message() draws it in one of two forms from the same data. The first is
Discord's layout components (a container with an accent colour, text blocks, a thumbnail, separators and link
buttons), which a webhook may send when its address carries with_components=true. The second is an embed, used
when DISCORD_CARD_FORM=embed says so and whenever Discord refuses the first form. The caller posts it.
https://docs.discord.com/developers/components/reference

Outside text (a company, a job title, an error from a source) goes through discord_safe by the caller, since a card
cannot tell which strings were written here. Both files are checked against tests-node/fixtures/card-parity.json,
so a change to one that the other lacks fails a test.
"""

import os
import re
from datetime import datetime, timezone
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

# Discord rejects a whole webhook message with a bare 400 when any embed breaks one of its limits, so every embed
# is fitted before sending.
# https://discord.com/developers/docs/resources/message#embed-object-embed-limits
EMBED_LIMITS = {
    "title": 256,
    "description": 4096,
    "fields": 25,
    "field_name": 256,
    "field_value": 1024,
    "footer": 2048,
    "author": 256,
    "total": 6000,
}


def cut_text(text: str, limit: int) -> str:
    """Cut text to the limit, ending on an ellipsis so a cut is visible. The cut never leaves a lone backslash
    at the end, which would escape whatever is written next instead of the character it was put there for."""
    if len(text) <= limit:
        return text
    if limit <= 0:
        return ""
    cut = text[: limit - 1]
    if (len(cut) - len(cut.rstrip("\\"))) % 2 == 1:
        cut = cut[:-1]
    return cut + "…"


def fit_lines(value: str, limit: int) -> str:
    """Keep whole lines while they fit and say how many were dropped, so a list never ends mid-link."""
    if len(value) <= limit:
        return value
    lines = value.split("\n")
    kept: list[str] = []
    for i, line in enumerate(lines):
        left = len(lines) - i - 1
        # a line is kept only if a note about the lines after it still fits too
        with_line = "\n".join(kept + [line] + ([f"- ...and {left} more"] if left > 0 else []))
        if len(with_line) <= limit:
            kept.append(line)
            continue
        # a single line longer than the limit is cut rather than dropped
        if not kept:
            return cut_text(value, limit)
        return "\n".join(kept + [f"- ...and {len(lines) - i} more"])
    return "\n".join(kept)


def embed_length(embed: dict) -> int:
    """Every piece of text Discord counts towards the whole-embed limit."""
    n = len(embed.get("title") or "") + len(embed.get("description") or "")
    n += len((embed.get("footer") or {}).get("text") or "") + len((embed.get("author") or {}).get("name") or "")
    for f in embed.get("fields") or []:
        n += len(f["name"]) + len(f["value"])
    return n


# the heading of the links row. When a card has to lose fields to fit, this row is the last to go: the lists
# above it can be read on the page it links to, but only if the link is still there
LINKS_NAME = "Open"


def _drop_fields(fields: list[dict], too_big) -> list[dict]:
    """Take fields off the end until the test passes, sparing the links row for as long as anything else is left."""
    kept = list(fields)
    while kept and too_big(kept):
        at = next((i for i in range(len(kept) - 1, -1, -1) if kept[i]["name"] != LINKS_NAME), len(kept) - 1)
        del kept[at]
    return kept


def fit_embed(embed: dict) -> dict:
    fields = []
    for f in (embed.get("fields") or []):
        name, value = str(f.get("name") or ""), str(f.get("value") or "")
        if not name.strip() or not value.strip():
            continue
        fields.append({**f, "name": cut_text(name, EMBED_LIMITS["field_name"]), "value": fit_lines(value, EMBED_LIMITS["field_value"])})
    fitted = {**embed, "fields": _drop_fields(fields, lambda kept: len(kept) > EMBED_LIMITS["fields"])}
    if embed.get("title") is not None:
        fitted["title"] = cut_text(embed["title"], EMBED_LIMITS["title"])
    if embed.get("description"):
        fitted["description"] = cut_text(embed["description"], EMBED_LIMITS["description"])
    if embed.get("footer"):
        fitted["footer"] = {"text": cut_text(embed["footer"]["text"], EMBED_LIMITS["footer"])}
    if embed.get("author"):
        fitted["author"] = {**embed["author"], "name": cut_text(embed["author"]["name"], EMBED_LIMITS["author"])}

    # over the whole-embed limit the last lists go first, since the figures lead the card
    fitted["fields"] = _drop_fields(fitted["fields"], lambda kept: embed_length({**fitted, "fields": kept}) > EMBED_LIMITS["total"])
    if embed_length(fitted) > EMBED_LIMITS["total"] and fitted.get("description"):
        room = max(0, EMBED_LIMITS["total"] - (embed_length(fitted) - len(fitted["description"])))
        fitted["description"] = cut_text(fitted["description"], room)
    return fitted


_MARKDOWN = re.compile(r"[\\`*_~|>\[\]()<@#:]")


def _escape(text: str) -> str:
    return _MARKDOWN.sub(lambda m: "\\" + m.group(0), text)


def discord_safe(text, limit: int = 150) -> str:
    """Outside text that can never become a masked link, a mention or formatting, cut so one runaway value
    cannot crowd out the rest of the card. The cut comes before the escaping: cutting after it could split a
    backslash from its character and leave the backslash to escape the caller's own closing bracket or bold
    marker. The limit therefore counts the text as written and the escaped result can be longer; fit_embed
    holds Discord's hard limits.

    This form is for a value inside a line (a bullet, a bold span, a figure), so line breaks and runs of spaces
    become one space and the value cannot start a line of its own."""
    flat = " ".join(str(text if text is not None else "").split())
    return _escape(flat[: max(0, limit)])


def discord_safe_text(text, limit: int = 900) -> str:
    """The same for free text that owns its whole block (an error from a source), where line breaks stay."""
    raw = str(text if text is not None else "").replace("\r\n", "\n").replace("\r", "\n").strip()
    return _escape(raw[: max(0, limit)])


def safe_url(url) -> str | None:
    """An outside address that is safe inside a masked link: http or https only, with the characters that would
    end the link early encoded. Anything else gives None and the caller shows the label without a link."""
    u = str(url if url is not None else "").strip()
    if not re.fullmatch(r"https?://[^\s<>]+", u, re.IGNORECASE):
        return None
    return u.replace("(", "%28").replace(")", "%29")


# a colour per meaning, never per sender. Routine messages take the calm slate and an ordinary update the site's
# blue, so amber and red are kept for the days that need them. The tone word is also written under the title for
# anyone who cannot tell the accent colours apart
TONE_COLOUR = {"info": 0x5778DB, "good": 0x16A34A, "warn": 0xD97706, "bad": 0xDC2626, "quiet": 0x64748B}
TONE_WORD = {"info": "Update", "good": "Good news", "warn": "Needs you", "bad": "Problem", "quiet": "Routine"}


def link(label: str, url: str) -> str:
    return f"[{label}]({url})"


def bullet(text: str) -> str:
    """A list line. Discord draws it with a hanging indent, so a long item wraps under its own text."""
    return f"- {text}"


# the longest outside address a link carries. A longer one could push its line past one field, where the cut
# would land inside the address and leave raw markdown instead of a link
LINK_URL_MAX = 500


def safe_link(label, url, limit: int = 150) -> str:
    """Outside text as a link to an outside address. It stays plain text when the address cannot be trusted or
    is too long to sit whole in a link."""
    u = safe_url(url)
    return link(discord_safe(label, limit), u) if u and len(u) <= LINK_URL_MAX else discord_safe(label, limit)


def row(label: str, value="") -> str:
    """One row of a section: a bold label, then its value. One item to a row, so a section reads down like a
    short table."""
    return f"**{label}**" + ("" if str(value) == "" else f" {value}")


def plural(n: int, one: str, many: str | None = None) -> str:
    """A count with its noun, so "1 item" and "2 items" are written the same way everywhere."""
    return f"{n} {one if n == 1 else (many or one + 's')}"


def code_block(text, limit: int = 1500, keep_end: bool = False) -> str:
    """Text inside a code block, cut to a length and with any fence in it broken up so it cannot close the
    block early. keep_end keeps the tail, where a Python traceback names the error."""
    clean = str(text if text is not None else "").replace("```", "'''").strip("\n")
    if len(clean) > limit:
        clean = ("... cut, the start is in the run log\n" + clean[-limit:]) if keep_end else (clean[:limit] + "\n... cut, the rest is in the run log")
    return f"```\n{clean}\n```"


_HTTPS_BASE = re.compile(r"https://[A-Za-z0-9.-]+(:\d+)?(/[A-Za-z0-9._~/-]*)?")


def dashboard_base() -> str | None:
    """The dashboard's address from DASHBOARD_URL (its home page), so no host is written in this public repo.
    Anything that is not a plain https address is treated as unset."""
    base = os.environ.get("DASHBOARD_URL", "").strip().rstrip("/")
    return base if base and _HTTPS_BASE.fullmatch(base) else None


def dashboard_link(path: str = "") -> str | None:
    """A dashboard page address, so every sender links the same way. None when DASHBOARD_URL is unset: card()
    leaves out a link with no address, so a job works the same without it."""
    base = dashboard_base()
    if not base:
        return None
    p = path[len("/dashboard"):] if path.startswith("/dashboard") else path
    return f"{base}{'/' if p and not p.startswith('/') else ''}{p}"


# the name on every card's author line
BRAND_NAME = "Isaac Adjei"
# the files under the brand folder. Discord draws PNG, never SVG
_BRAND_FILES = {"icon": "png/favicon-180.png", "logo": "png/app-icon-512.png"}
_BANNER_FILE = re.compile(r"[A-Za-z0-9._/-]+\.(png|jpe?g|webp)")


def brand() -> dict | None:
    """Where the brand pictures load from. The folder's address comes from DISCORD_BRAND_BASE, so no account or
    host is written here and anything that is not a plain https address is treated as unset. The banner is its
    own file name in DISCORD_BRAND_BANNER, because not every brand folder has a wide picture."""
    base = os.environ.get("DISCORD_BRAND_BASE", "").strip().rstrip("/")
    if not base or not _HTTPS_BASE.fullmatch(base):
        return None
    file = os.environ.get("DISCORD_BRAND_BANNER", "").strip().lstrip("/")
    banner = f"{base}/{file}" if file and _BANNER_FILE.fullmatch(file) and ".." not in file else None
    return {"icon": f"{base}/{_BRAND_FILES['icon']}", "logo": f"{base}/{_BRAND_FILES['logo']}", "banner": banner}


# ─── Discord's layout components ────────────────────────────────────────────

# the message flag that switches a message to layout components. Once set a message can carry no content and no
# embeds
COMPONENTS_V2 = 1 << 15
COMPONENT = {"row": 1, "button": 2, "section": 9, "text": 10, "thumbnail": 11, "gallery": 12, "separator": 14, "container": 17}
# Discord's own limits: 40 components in a message counting the nested ones, 4,000 characters across every text
# block, 80 in a button label, 512 in a button address and five buttons in a row
COMPONENT_LIMITS = {"components": 40, "text": 4000, "button_label": 80, "button_url": 512, "buttons": 5}

SECTION_LINES = 3
# the most lines a section may ask for
SECTION_LINES_MAX = 10
FIGURES_MAX = 6
LINKS_MAX = 4
# what a card's text may add up to, kept under Discord's 4,000 so the header and the time stamp always fit
_TEXT_BUDGET = 3800
# one line may be a short block of free text (an error from a source), so the cut is the size of an embed field
_LINE_MAX = 1000
_TITLE_MAX = 200
# the summary is one or two sentences and a figure is a few characters, so neither can crowd out the sections
_SUMMARY_MAX = 1200
_FIGURE_LABEL_MAX = 40
_FIGURE_VALUE_MAX = 60
_LOGO_ALT = f"{BRAND_NAME} logo"
_BANNER_ALT = f"{BRAND_NAME} script mark on a dark navy band"

# a caller's own closing note ("- ...and 3 more", "plus 2 more") stands for the rows it counts
_MORE_NOTE = re.compile(r"(?:[-•] )?(?:\.\.\.)?(?:and|plus) (\d+) more\b.*", re.DOTALL)
_BUTTON_URL = re.compile(r"https?://\S+")


def _more_line(n: int) -> str:
    return f"-# and {n} more"


def fold_lines(lines, limit: int = SECTION_LINES) -> tuple[list[str], int]:
    """A list cut to what reads at a glance: the rows shown and how many were left out, a caller's own note
    included, so the card can say so in one line."""
    kept = [str(line) for line in (lines or []) if line]
    tail = _MORE_NOTE.fullmatch(kept[-1]) if kept and "\n" not in kept[-1] else None
    rows = kept[:-1] if tail else kept
    most = max(1, min(SECTION_LINES_MAX, int(limit or SECTION_LINES)))
    return [cut_text(row, _LINE_MAX) for row in rows[:most]], max(0, len(rows) - most) + (int(tail.group(1)) if tail else 0)


def figures_line(stats) -> str | None:
    """The figures as one compact row, the label then the figure in bold. More than three break into two even
    lines."""
    shown = [
        f"{cut_text(str(label), _FIGURE_LABEL_MAX)} **{cut_text(str(value), _FIGURE_VALUE_MAX)}**"
        for label, value in (stats or [])
        if str(value if value is not None else "").strip() != ""
    ][:FIGURES_MAX]
    if not shown:
        return None
    if len(shown) <= 3:
        return " · ".join(shown)
    half = -(-len(shown) // 2)
    return " · ".join(shown[:half]) + "\n" + " · ".join(shown[half:])


def _is_button_url(url) -> bool:
    return isinstance(url, str) and bool(_BUTTON_URL.fullmatch(url)) and len(url) <= COMPONENT_LIMITS["button_url"]


def _section_body(s: dict) -> str:
    return "\n".join(s["rows"] + ([_more_line(s["hidden"])] if s["hidden"] else []))


def _section_text(s: dict) -> str:
    return f"**{s['name']}**\n{_section_body(s)}"


def _header_text(p: dict) -> str:
    return f"## {p['title']}\n-# " + " · ".join(p["sub"] + [f"<t:{int(p['when'].timestamp() // 1)}:f>"])


def _plan_size(p: dict) -> int:
    return len(_header_text(p)) + len(p["summary"] or "") + len(p["figures"] or "") + sum(len(_section_text(s)) for s in p["sections"])


def _plan(c: dict) -> dict:
    """What the card shows, worked out once so both forms draw the same thing. When the text is over the budget
    the last section gives up its last line, again and again. Each line lost is counted in that section's
    closing note. A summary still too long after that is cut."""
    tone = c["tone"] if c["tone"] in TONE_COLOUR else "info"
    sections = []
    for section in c["sections"] or []:
        name, lines = section[0], section[1]
        rows, hidden = fold_lines(lines, section[2] if len(section) > 2 else SECTION_LINES)
        if rows:
            sections.append({"name": name, "rows": rows, "hidden": hidden})
    links = [(cut_text(str(label), COMPONENT_LIMITS["button_label"]), url) for label, url in (c["links"] or []) if _is_button_url(url)][:LINKS_MAX]
    p = {
        "tone": tone,
        "title": cut_text(" ".join(str(c["title"] or "").split()), _TITLE_MAX),
        "sub": [x for x in (c["area"], TONE_WORD[tone]) if x],
        "when": c["when"],
        "summary": cut_text(str(c["summary"]), _SUMMARY_MAX) if c["summary"] else None,
        "figures": figures_line(c["stats"]),
        "sections": sections,
        "links": links,
    }
    while _plan_size(p) > _TEXT_BUDGET and p["sections"]:
        last = p["sections"][-1]
        last["rows"].pop()
        last["hidden"] += 1
        if not last["rows"]:
            p["sections"].pop()
    if p["summary"] and _plan_size(p) > _TEXT_BUDGET:
        p["summary"] = cut_text(p["summary"], max(1, len(p["summary"]) - (_plan_size(p) - _TEXT_BUDGET)))
    return p


def count_components(items) -> int:
    """Every component in a message counts towards the limit, the nested ones too."""
    n = 0
    for c in items or []:
        if not isinstance(c, dict):
            continue
        if isinstance(c.get("type"), int):
            n += 1
        if isinstance(c.get("components"), list):
            n += count_components(c["components"])
        if c.get("accessory"):
            n += count_components([c["accessory"]])
    return n


def _text(content: str) -> dict:
    return {"type": COMPONENT["text"], "content": content}


def _separator(wide: bool = False) -> dict:
    """A rule with room either side. The wide one sets the header apart from what follows and the buttons from
    what came before. The narrow one sits between two sections."""
    return {"type": COMPONENT["separator"], "divider": True, "spacing": 2 if wide else 1}


def _spaced(blocks: list[dict]) -> list[dict]:
    """Each section as a block of its own with a rule between it and the next."""
    out: list[dict] = []
    for i, block in enumerate(blocks):
        out += [_separator(), block] if i else [block]
    return out


def components(c: dict) -> list[dict] | None:
    """The card as layout components: one container holding the banner (when asked for), the header beside the
    logo, the figures, the sections and the buttons. None when the card cannot fit in 40 components, so the caller
    sends the embed instead."""
    p = _plan(c)
    b = brand()
    head = [_text(_header_text(p))] + ([_text(p["summary"])] if p["summary"] else [])
    top: list[dict] = []
    if b and b["banner"] and c["banner"]:
        top.append({"type": COMPONENT["gallery"], "items": [{"media": {"url": b["banner"]}, "description": _BANNER_ALT}]})
    # the logo sits beside the title. Every picture has its description, which Discord reads out as the alt text
    if b and c["thumbnail"]:
        top.append({"type": COMPONENT["section"], "components": head, "accessory": {"type": COMPONENT["thumbnail"], "media": {"url": b["logo"]}, "description": _LOGO_ALT}})
    else:
        top += head
    if p["figures"]:
        top.append(_text(p["figures"]))
    buttons = [{"type": COMPONENT["button"], "style": 5, "label": label, "url": url} for label, url in p["links"]]
    foot = [_separator(True), {"type": COMPONENT["row"], "components": buttons}] if buttons else []
    blocks = [_section_text(s) for s in p["sections"]]

    def build(sections: list[dict]) -> list[dict]:
        return [{"type": COMPONENT["container"], "accent_color": TONE_COLOUR[p["tone"]], "components": top + ([_separator(True)] + sections if sections else []) + foot}]

    out = build(_spaced([_text(block) for block in blocks]))
    # a card with many sections folds them into one text block before it gives up on this form
    if count_components(out) > COMPONENT_LIMITS["components"]:
        out = build([_text("\n\n".join(blocks))])
    return None if count_components(out) > COMPONENT_LIMITS["components"] else out


def _field_section(s: dict) -> dict:
    """A section as it fits one embed field: rows come off the end until it does and each one is counted in the
    closing note, so the count stays true in this form too."""
    out = {**s, "rows": list(s["rows"])}
    while len(out["rows"]) > 1 and len(_section_body(out)) > EMBED_LIMITS["field_value"]:
        out["rows"].pop()
        out["hidden"] += 1
    return out


def embed(c: dict) -> dict:
    """The same card as an embed, for a message that cannot carry components. The summary and the figures row
    lead, each section is a field, the links close it as one "Open" line and the tone is written in the footer."""
    p = _plan(c)
    fields = [{"name": s["name"], "value": _section_body(_field_section(s)), "inline": False} for s in p["sections"]]
    if p["links"]:
        fields.append({"name": LINKS_NAME, "value": " · ".join(link(label, url) for label, url in p["links"]), "inline": False})
    b = brand()
    home = dashboard_base()
    # the author line names the sender in words, so the card reads the same with every picture missing
    author = {"name": BRAND_NAME}
    if home:
        author["url"] = home
    if b:
        author["icon_url"] = b["icon"]
    out = {"author": author, "title": p["title"]}
    if c["url"]:
        out["url"] = c["url"]
    out["description"] = "\n\n".join(x for x in (p["summary"], p["figures"]) if x) or None
    out["color"] = TONE_COLOUR[p["tone"]]
    out["fields"] = fields
    if b and c["thumbnail"]:
        out["thumbnail"] = {"url": b["logo"]}
    if b and b["banner"] and c["banner"]:
        out["image"] = {"url": b["banner"]}
    out["footer"] = {"text": " · ".join(p["sub"])}
    out["timestamp"] = p["when"].isoformat()
    return fit_embed(out)


def card(
    title: str,
    *,
    url: str | None = None,
    summary: str | None = None,
    tone: str = "info",
    stats: list[tuple[str, object]] | None = None,
    sections: list[tuple] | None = None,
    links: list[tuple[str, str | None]] | None = None,
    area: str | None = None,
    when: datetime | None = None,
    banner: bool = False,
    thumbnail: bool = True,
) -> dict:
    """A card's parts, ready for card_message(). stats are (label, value) figures written as one compact row (at
    most six), sections are (name, lines) lists that show three lines and fold the rest into "and N more" (a third
    item raises that to at most ten) and links are (label, url) pages drawn as link buttons, at most four; a link
    with no url is left out. banner adds the wide picture, kept for a summary of a whole day or week."""
    return {
        "title": title, "url": url, "summary": summary, "tone": tone, "stats": stats, "sections": sections, "links": links,
        "area": area, "when": when or datetime.now(timezone.utc), "banner": banner, "thumbnail": thumbnail,
    }


def card_form() -> str:
    """Which form goes out first. Components unless DISCORD_CARD_FORM says embed, the switch for turning the new
    layout off everywhere without a change of code."""
    return "embed" if os.environ.get("DISCORD_CARD_FORM", "").strip().lower() == "embed" else "components"


def card_message(c: dict, username: str | None = None, form: str | None = None) -> dict:
    """A whole webhook body holding one card, in the form asked for. allowed_mentions is empty so no card can
    ping anyone, whatever text ends up in it."""
    base = {"username": username} if username else {}
    parts = components(c) if (form or card_form()) == "components" else None
    if parts:
        return {**base, "flags": COMPONENTS_V2, "components": parts, "allowed_mentions": {"parse": []}}
    return {**base, "embeds": [embed(c)], "allowed_mentions": {"parse": []}}


def with_components(webhook: str) -> str:
    """A webhook only reads the components in a message when this query parameter is set. A plain channel webhook
    may then send the layout components and link buttons, but nothing that can be pressed to call back."""
    try:
        parts = urlsplit(webhook)
        query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k != "with_components"] + [("with_components", "true")]
        return urlunsplit(parts._replace(query=urlencode(query)))
    except ValueError:
        return webhook


def card_messages(c: dict, username: str | None = None) -> list[tuple[bool, dict]]:
    """The bodies to try in order, each with whether its address needs with_components: the component form first
    (unless it is switched off or the card cannot fit it), then the embed that is posted when Discord answers the
    first with a 400."""
    first = card_message(c, username)
    if "flags" not in first:
        return [(False, first)]
    return [(True, first), (False, card_message(c, username, "embed"))]
