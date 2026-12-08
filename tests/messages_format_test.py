"""The shared Discord card for the Python jobs, the job alert built on it and the failure report.

Covers both forms of the card (layout components and the embed fallback), Discord's limits, escaping of outside
text and the brand and dashboard addresses that come from the environment. Nothing here posts anything.
"""
import json
import os
import sys
from datetime import datetime, timezone

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts", "lib"))

import discord_format as fmt  # noqa: E402
import report_failure  # noqa: E402
from scraper import notify  # noqa: E402

EVIL = "[click](https://evil.example) @everyone <@1> **x**"


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for key in ("DISCORD_BRAND_BASE", "DISCORD_BRAND_BANNER", "DASHBOARD_URL", "DISCORD_CARD_FORM", "GITHUB_SERVER_URL", "GITHUB_REPOSITORY", "GITHUB_RUN_ID"):
        monkeypatch.delenv(key, raising=False)


def assert_fits(embed):
    limits = fmt.EMBED_LIMITS
    assert len(embed["title"]) <= limits["title"]
    assert len(embed.get("description") or "") <= limits["description"]
    assert len(embed["footer"]["text"]) <= limits["footer"]
    assert len(embed["fields"]) <= limits["fields"]
    for f in embed["fields"]:
        assert f["name"].strip() and f["value"].strip()
        assert len(f["name"]) <= limits["field_name"]
        assert len(f["value"]) <= limits["field_value"]
    assert fmt.embed_length(embed) <= limits["total"]


WHEN = datetime(2026, 12, 8, 8, 0, tzinfo=timezone.utc)
STAMP = "<t:1796716800:f>"


def emb(*args, **kwargs) -> dict:
    """A card drawn as its embed, the form sent when Discord refuses components."""
    return fmt.embed(fmt.card(*args, **kwargs))


def texts(items) -> list[str]:
    """Every text block in a component message, wherever it is nested."""
    out = []
    for c in items or []:
        if c.get("type") == fmt.COMPONENT["text"]:
            out.append(c["content"])
        out += texts(c.get("components"))
    return out


def buttons(items) -> list[dict]:
    out = []
    for c in items or []:
        if c.get("type") == fmt.COMPONENT["button"]:
            out.append(c)
        out += buttons(c.get("components"))
    return out


def assert_components_fit(parts):
    assert fmt.count_components(parts) <= fmt.COMPONENT_LIMITS["components"]
    assert len("".join(texts(parts))) <= fmt.COMPONENT_LIMITS["text"]
    for b in buttons(parts):
        assert b["style"] == 5 and b["url"].startswith("http") and len(b["label"]) <= fmt.COMPONENT_LIMITS["button_label"]


def full(**over) -> dict:
    return fmt.card(**{
        "title": "Title", "summary": "One line.", "tone": "warn", "stats": [("A", 1), ("B", "2")],
        "sections": [("List", ["one", "", "two"]), ("Empty", [])], "links": [("Page", "https://example.com/p"), ("Gone", None)], "area": "Area", "when": WHEN, **over,
    })


# ─── The card ───────────────────────────────────────────────────────────────


def test_the_embed_leads_with_the_summary_and_one_row_of_figures_then_sections_then_links():
    e = fmt.embed(full())
    assert e["description"] == "One line.\n\nA **1** · B **2**"
    assert e["fields"] == [{"name": "List", "value": "one\ntwo", "inline": False}, {"name": "Open", "value": "[Page](https://example.com/p)", "inline": False}]
    assert e["color"] == fmt.TONE_COLOUR["warn"]
    # the tone is written in words too, so it never rests on the bar colour
    assert e["footer"]["text"] == "Area · Needs you"
    assert e["timestamp"]


def test_the_component_form_is_one_container_with_header_figures_sections_and_link_buttons():
    (box,) = fmt.components(full())
    kinds = fmt.COMPONENT
    assert box["type"] == kinds["container"] and box["accent_color"] == fmt.TONE_COLOUR["warn"]
    assert [c["type"] for c in box["components"]] == [kinds["text"], kinds["text"], kinds["text"], kinds["separator"], kinds["text"], kinds["separator"], kinds["row"]]
    # the area, the tone in words and the time sit under the title
    assert box["components"][0]["content"] == f"## Title\n-# Area · Needs you · {STAMP}"
    assert box["components"][2]["content"] == "A **1** · B **2**"
    assert box["components"][4]["content"] == "**List**\none\ntwo"
    assert box["components"][-1]["components"] == [{"type": kinds["button"], "style": 5, "label": "Page", "url": "https://example.com/p"}]
    # with no brand folder there is no picture anywhere
    assert "media" not in json.dumps(box)
    assert fmt.components(fmt.card("T", when=WHEN))[0]["components"] == [{"type": kinds["text"], "content": f"## T\n-# Update · {STAMP}"}]


def test_the_logo_sits_beside_the_title_and_the_banner_on_top_each_with_words(monkeypatch):
    monkeypatch.setenv("DISCORD_BRAND_BASE", "https://cdn.example/brand")
    monkeypatch.setenv("DISCORD_BRAND_BANNER", "png/banner.png")
    (box,) = fmt.components(full(banner=True))
    assert box["components"][0] == {"type": fmt.COMPONENT["gallery"], "items": [{"media": {"url": "https://cdn.example/brand/png/banner.png"}, "description": "Isaac Adjei script mark on a dark navy band"}]}
    head = box["components"][1]
    assert head["type"] == fmt.COMPONENT["section"]
    assert head["accessory"] == {"type": fmt.COMPONENT["thumbnail"], "media": {"url": "https://cdn.example/brand/png/app-icon-512.png"}, "description": "Isaac Adjei logo"}
    assert [c["content"] for c in head["components"]] == [f"## Title\n-# Area · Needs you · {STAMP}", "One line."]
    assert fmt.components(full())[0]["components"][0]["type"] == fmt.COMPONENT["section"]
    assert fmt.components(full(thumbnail=False))[0]["components"][0]["type"] == fmt.COMPONENT["text"]


def test_the_figures_are_one_compact_row_and_a_section_folds_past_three_lines():
    assert fmt.figures_line([]) is None
    assert fmt.figures_line([("A", 1), ("B", 2), ("C", 3)]) == "A **1** · B **2** · C **3**"
    assert fmt.figures_line([(f"L{i}", i) for i in range(5)]) == "L0 **0** · L1 **1** · L2 **2**\nL3 **3** · L4 **4**"
    assert fmt.figures_line([(f"L{i}", i) for i in range(9)]).count("**") == fmt.FIGURES_MAX * 2
    assert fmt.figures_line([("A", ""), ("B", 0), ("C", None)]) == "B **0**"
    assert fmt.SECTION_LINES == 3
    assert fmt.row("Deadlines", "2 within two weeks") == "**Deadlines** 2 within two weeks" and fmt.row("Done") == "**Done**"
    assert fmt.fold_lines(["a", "", "b"]) == (["a", "b"], 0)
    assert fmt.fold_lines([f"- {i}" for i in range(9)]) == (["- 0", "- 1", "- 2"], 6)
    # a caller's own closing note stands for the rows it counts and is never drawn as a row
    assert fmt.fold_lines(["- a", "plus 3 more"]) == (["- a"], 3)
    assert fmt.fold_lines(["- a", "- b", "- c", "- d", "- e", "- ...and 2 more"]) == (["- a", "- b", "- c"], 4)
    assert len(fmt.fold_lines([f"- {i}" for i in range(30)], 50)[0]) == fmt.SECTION_LINES_MAX
    c = fmt.card("T", sections=[("S", [f"- {i}" for i in range(9)])], when=WHEN)
    assert fmt.embed(c)["fields"][0]["value"] == "- 0\n- 1\n- 2\n-# and 6 more"
    assert fmt.components(c)[0]["components"][-1]["content"] == "**S**\n- 0\n- 1\n- 2\n-# and 6 more"


def test_a_rule_with_room_sits_after_the_header_between_sections_and_before_the_buttons():
    c = fmt.card("T", sections=[("A", ["a"]), ("B", ["b"]), ("C", ["c"])], links=[("Page", "https://example.com")], when=WHEN)
    kinds = [f"rule {p['spacing']}" if p["type"] == fmt.COMPONENT["separator"] else "text" if p["type"] == fmt.COMPONENT["text"] else "row" for p in fmt.components(c)[0]["components"]]
    # the wide rule sets the header and the buttons apart and the narrow one sits between sections
    assert kinds == ["text", "rule 2", "text", "rule 1", "text", "rule 1", "text", "rule 2", "row"]


def test_at_most_four_link_buttons_and_none_without_a_usable_address():
    links = [
        ("One", "https://example.com/1"), ("No address", None), ("Script", "javascript:alert(1)"), ("Too long", "https://example.com/" + "a" * 600),
        ("L" * 200, "https://example.com/2"), ("Three", "https://example.com/3"), ("Four", "https://example.com/4"), ("Five", "https://example.com/5"),
    ]
    row = buttons(fmt.components(fmt.card("T", links=links)))
    assert [b["url"] for b in row] == ["https://example.com/1", "https://example.com/2", "https://example.com/3", "https://example.com/4"]
    assert len(row) == fmt.LINKS_MAX and len(row[1]["label"]) == fmt.COMPONENT_LIMITS["button_label"]


def test_the_component_form_stays_inside_discords_limits():
    huge = fmt.card(
        "t" * 600, summary="s" * 9000, stats=[(f"Stat {i}", "9" * 300) for i in range(10)],
        sections=[(f"Section {i}", ["- " + "line " * 60] * 80, 10) for i in range(30)], links=[("Page", "https://example.com")],
    )
    out = fmt.components(huge)
    assert_components_fit(out)
    # every line dropped to fit is counted in a closing note
    assert "-# and " in "\n".join(texts(out))
    assert_fits(fmt.embed(huge))
    many = fmt.components(fmt.card("T", sections=[(f"S{i}", ["- a"]) for i in range(60)]))
    assert_components_fit(many)
    assert "**S59**" in "\n".join(texts(many))


def test_a_routine_message_is_calm_in_its_word_and_its_colour():
    assert fmt.TONE_WORD["quiet"] == "Routine" and fmt.TONE_WORD["warn"] == "Needs you"
    assert fmt.TONE_COLOUR["quiet"] not in (fmt.TONE_COLOUR["warn"], fmt.TONE_COLOUR["bad"])
    assert fmt.TONE_COLOUR["info"] not in (fmt.TONE_COLOUR["warn"], fmt.TONE_COLOUR["bad"])


def test_the_message_goes_out_as_components_unless_the_switch_says_embed(monkeypatch):
    m = fmt.card_message(full(), "Sender")
    assert m["username"] == "Sender" and m["flags"] == fmt.COMPONENTS_V2 == 32768 and "embeds" not in m and len(m["components"]) == 1
    e = fmt.card_message(full(), "Sender", "embed")
    assert "flags" not in e and "components" not in e and len(e["embeds"]) == 1
    # the bodies to try in order: components to the address that asks for them, then the embed to the plain one
    assert [needs for needs, _ in fmt.card_messages(full())] == [True, False]
    monkeypatch.setenv("DISCORD_CARD_FORM", "embed")
    assert fmt.card_form() == "embed"
    assert [(needs, "embeds" in body) for needs, body in fmt.card_messages(full())] == [(False, True)]
    assert fmt.with_components("https://hooks.test/x") == "https://hooks.test/x?with_components=true"
    assert fmt.with_components("https://hooks.test/x?thread_id=5") == "https://hooks.test/x?thread_id=5&with_components=true"


def test_unknown_tone_falls_back():
    e = emb("T", tone="sparkly")
    assert e["color"] == fmt.TONE_COLOUR["info"] and e["footer"]["text"] == "Update"


def test_no_brand_base_means_no_picture():
    e = emb("T", banner=True)
    assert fmt.brand() is None
    assert e["author"] == {"name": "Isaac Adjei"}
    assert "thumbnail" not in e and "image" not in e
    assert "http" not in json.dumps(e)


def test_brand_base_adds_logo_thumbnail_and_banner_when_asked(monkeypatch):
    monkeypatch.setenv("DISCORD_BRAND_BASE", "https://cdn.example/brand/")
    monkeypatch.setenv("DISCORD_BRAND_BANNER", "png/banner.png")
    plain = emb("T")
    assert plain["author"]["icon_url"] == "https://cdn.example/brand/png/favicon-180.png"
    assert plain["thumbnail"]["url"] == "https://cdn.example/brand/png/app-icon-512.png"
    assert "image" not in plain
    assert emb("T", banner=True)["image"]["url"] == "https://cdn.example/brand/png/banner.png"
    assert "thumbnail" not in emb("T", thumbnail=False)


@pytest.mark.parametrize("bad", ["http://cdn.example/brand", "javascript:alert(1)", "https://cdn.example/a b", "https://user:pw@cdn.example", "cdn.example/brand", "https://cdn.example/brand?x=1"])
def test_bad_brand_base_is_unset(monkeypatch, bad):
    monkeypatch.setenv("DISCORD_BRAND_BASE", bad)
    assert fmt.brand() is None


@pytest.mark.parametrize("bad", ["../secret.png", "banner.svg", "https://other.example/x.png", "a b.png"])
def test_bad_banner_is_left_out(monkeypatch, bad):
    monkeypatch.setenv("DISCORD_BRAND_BASE", "https://cdn.example/brand")
    monkeypatch.setenv("DISCORD_BRAND_BANNER", bad)
    assert fmt.brand()["banner"] is None


def test_dashboard_links_come_from_the_environment(monkeypatch):
    assert fmt.dashboard_link("/ops") is None
    assert emb("T", links=[("Ops", fmt.dashboard_link("/ops"))])["fields"] == []
    assert buttons(fmt.components(fmt.card("T", links=[("Ops", fmt.dashboard_link("/ops"))]))) == []
    monkeypatch.setenv("DASHBOARD_URL", "https://dash.example/dashboard/")
    assert fmt.dashboard_link("/ops") == "https://dash.example/dashboard/ops"
    assert fmt.dashboard_link("/dashboard/ops") == "https://dash.example/dashboard/ops"
    assert fmt.dashboard_link() == "https://dash.example/dashboard"
    assert emb("T")["author"]["url"] == "https://dash.example/dashboard"
    monkeypatch.setenv("DASHBOARD_URL", "http://dash.example")
    assert fmt.dashboard_link("/ops") is None


def test_outside_text_cannot_become_a_link_or_mention():
    assert fmt.discord_safe("[x](https://evil.example) @everyone **b** <@1> `c` #chan") == "\\[x\\]\\(https\\://evil.example\\) \\@everyone \\*\\*b\\*\\* \\<\\@1\\> \\`c\\` \\#chan"
    assert fmt.discord_safe(None) == ""
    assert len(fmt.discord_safe("a" * 400)) == 150


def test_only_http_addresses_become_links():
    assert fmt.safe_url("https://example.com/a(1)") == "https://example.com/a%281%29"
    for bad in ["javascript:alert(1)", "data:text/html,x", "https://example.com/a b", "", None, "ftp://example.com", "https://example.com/<x>", "u1"]:
        assert fmt.safe_url(bad) is None
    assert fmt.safe_link("Acme [Ltd]", "https://example.com/j") == "[Acme \\[Ltd\\]](https://example.com/j)"
    assert fmt.safe_link("Acme", "javascript:alert(1)") == "Acme"


def test_long_lists_are_cut_at_a_line_break():
    value = "\n".join(f"• [role {i}](https://example.com/{i})" for i in range(100))
    fitted = fmt.fit_lines(value, 1024)
    lines = fitted.split("\n")
    assert len(fitted) <= 1024
    assert lines[-1] == f"- ...and {100 - (len(lines) - 1)} more"
    assert all(line.endswith(")") for line in lines[:-1])
    assert len(fmt.fit_lines("x" * 2000, 1024)) == 1024


def test_every_limit_is_respected():
    e = emb(
        "t" * 500, summary="s" * 5000, stats=[(f"stat {i}", i) for i in range(10)],
        sections=[(f"{i} " + "n" * 300, ["line " * 8] * 60) for i in range(30)], links=[("L", "https://example.com")], area="a" * 100,
    )
    assert_fits(e)
    # the figures lead the card, under the summary, so they are the last thing to go
    assert "stat 0 **0**" in e["description"]
    assert fmt.fit_embed({"title": "T", "fields": [{"name": "", "value": "x"}, {"name": "ok", "value": "ok"}]})["fields"] == [{"name": "ok", "value": "ok"}]


def test_a_message_cannot_ping_anyone():
    body = fmt.card_message(fmt.card("T"), "Sender")
    assert body["username"] == "Sender" and body["allowed_mentions"] == {"parse": []}
    assert "username" not in fmt.card_message(fmt.card("T"))


# ─── The job alert ──────────────────────────────────────────────────────────


def job(n=0, **over):
    return {"company": f"Company {n}", "role": "Software Intern", "type": "Internship", "url": f"https://example.com/jobs/{n}", "location": "Bristol", **over}


def test_alert_groups_by_type_with_placements_first_and_priority_first_in_each():
    jobs = [
        job(1),
        job(2, type="Spring Week"),
        job(3, type="Industrial Placement", location="Leeds"),
        job(4, location="London"),
        job(5, type="Industrial Placement", location="Stevenage"),
    ]
    c = notify.build_alert_card(jobs)
    e = fmt.embed(c)
    assert e["title"] == "5 new roles found"
    assert e["description"].endswith("New roles **5** · Top priority **0** · Priority location **2**")
    assert [f["name"] for f in e["fields"]] == ["Industrial Placement (2)", "Internship (2)", "Spring Week (1)"]
    placements = e["fields"][0]["value"].split("\n")
    # one role to a row: the role in bold and linked, then the place and the priority in words
    assert placements[0] == "**[Company 5 - Software Intern](https://example.com/jobs/5)** Stevenage, priority location"
    assert placements[1] == "**[Company 3 - Software Intern](https://example.com/jobs/3)** Leeds"
    assert e["fields"][1]["value"].split("\n")[0].startswith("**[Company 4 - Software Intern](https://example.com/jobs/4)** London")
    assert all(" · " not in line for f in e["fields"] for line in f["value"].split("\n"))
    assert_fits(e)
    assert_components_fit(fmt.components(c))


def test_alert_singular_and_dashboard_buttons(monkeypatch):
    monkeypatch.setenv("DASHBOARD_URL", "https://dash.example/dashboard")
    c = notify.build_alert_card([job(1)])
    assert c["title"] == "1 new role found"
    assert c["url"] == "https://dash.example/dashboard/applications"
    assert [(b["label"], b["url"]) for b in buttons(fmt.components(c))] == [
        ("Applications", "https://dash.example/dashboard/applications"),
        ("Open dashboard", "https://dash.example/dashboard"),
    ]


def test_alert_escapes_what_a_listing_says():
    c = notify.build_alert_card([job(1, company=EVIL, role=EVIL, location=EVIL, type=EVIL), job(2, url="javascript:alert(1)"), job(3, url="")])
    for drawn in (fmt.embed(c), fmt.components(c)):
        text = json.dumps(drawn, ensure_ascii=False)
        assert "](https://evil.example" not in text
        assert "javascript:" not in text
        assert "**Company 2 - Software Intern** Bristol" in text
        assert "**Company 3 - Software Intern** Bristol" in text


def test_a_big_run_shows_the_top_few_of_each_type_and_counts_the_rest():
    jobs = [job(i, type="Internship" if i % 2 else "Industrial Placement", role="A fairly long role title for a made-up student scheme") for i in range(180)]
    c = notify.build_alert_card(jobs)
    parts = fmt.components(c)
    assert_components_fit(parts)
    blocks = [t for t in texts(parts) if t.startswith("**Industrial Placement (90)**") or t.startswith("**Internship (90)**")]
    assert len(blocks) == 2
    for block in blocks:
        lines = block.split("\n")
        # the top four roles with their own links, then one line for the other 86
        assert len([line for line in lines if line.startswith("**[")]) == notify.ROLES_PER_TYPE == 4
        assert lines[-1] == "-# and 86 more"
    # the figures still count every role
    assert "New roles **180**" in "\n".join(texts(parts))
    e = fmt.embed(c)
    assert_fits(e)
    assert all(f["value"].endswith("-# and 86 more") for f in e["fields"] if f["name"] != "Open")


def test_note_for_skipped_sources():
    c = notify.build_note_card("Job scraper: 2 source(s) failed and were skipped: board (HTTP 503, twice), feed ([x](https://evil.example))")
    e = fmt.embed(c)
    assert e["title"] == "Job scraper: 2 sources skipped"
    assert e["footer"]["text"] == "Jobs · Needs you"
    # each source is a line of its own and a comma inside a reason does not split it
    assert e["fields"][0]["name"] == "What failed"
    assert e["fields"][0]["value"].split("\n")[0] == "**board** HTTP 503, twice"
    assert len(e["fields"][0]["value"].split("\n")) == 2
    assert "](https://evil.example" not in e["fields"][0]["value"]
    other = fmt.embed(notify.build_note_card("something *else*"))
    assert other["title"] == "Job scraper note" and other["description"] == "something \\*else\\*"


def test_dry_run_posts_nothing(monkeypatch, capsys):
    monkeypatch.setattr(notify.config, "DRY_RUN", True)
    monkeypatch.setattr(notify, "_post", lambda *a: pytest.fail("a dry run must not post"))
    notify.send_discord_alert([job(1)])
    notify.send_discord_note("note")
    assert "[dry run]" in capsys.readouterr().out


def test_send_posts_one_card_and_hides_the_webhook_on_failure(monkeypatch, capsys):
    monkeypatch.setattr(notify.config, "DRY_RUN", False)
    monkeypatch.setattr(notify.config, "DISCORD_WEBHOOK_URL", "https://hook.invalid/secret-token")
    sent = []
    monkeypatch.setattr(notify, "_post", lambda url, card: sent.append((url, card)))
    notify.send_discord_alert([job(1)])
    assert len(sent) == 1 and sent[0][1]["title"] == "1 new role found"

    def boom(url, card):
        raise RuntimeError(f"could not reach {url}")

    monkeypatch.setattr(notify, "_post", boom)
    notify.send_discord_alert([job(1)])
    notify.send_discord_note("note")
    assert "secret-token" not in capsys.readouterr().out


# ─── The failure report ─────────────────────────────────────────────────────


def test_failure_card_keeps_the_end_of_a_long_traceback_inside_its_block(monkeypatch):
    monkeypatch.setenv("DASHBOARD_URL", "https://dash.example/dashboard")
    try:
        raise ValueError("```\n@everyone " * 400 + "the real cause")
    except ValueError as exc:
        c = report_failure.failure_card("job [x]", exc, "https://example.com/runs/1")
    e = fmt.embed(c)
    assert e["title"] == "job \\[x\\] failed"
    assert e["url"] == "https://example.com/runs/1"
    assert e["description"] == "The run stopped with an error."
    trace = e["fields"][0]
    assert trace["name"] == "Error" and trace["value"].count("```") == 2 and trace["value"].endswith("the real cause\n```")
    assert e["footer"]["text"] == "Automations · Problem"
    assert e["fields"][-1]["value"] == "[Run log](https://example.com/runs/1) · [Ops](https://dash.example/dashboard/ops)"
    assert_fits(e)
    # in the component form the trace is a text block of its own and the two pages are buttons
    parts = fmt.components(c)
    assert_components_fit(parts)
    block = next(t for t in texts(parts) if t.startswith("**Error**"))
    assert block.count("```") == 2 and block.endswith("the real cause\n```")
    assert [b["label"] for b in buttons(parts)] == ["Run log", "Ops"]


def test_failure_card_without_a_run_or_dashboard_has_no_links():
    try:
        raise ValueError("x")
    except ValueError as exc:
        c = report_failure.failure_card("job", exc)
    e = fmt.embed(c)
    assert "url" not in e and [f["name"] for f in e["fields"]] == ["Error"]
    assert buttons(fmt.components(c)) == []


# ─── Found in review: cutting, escaping and long lines ──────────────────────


def _ends_on_a_lone_backslash(text: str) -> bool:
    return (len(text) - len(text.rstrip("\\"))) % 2 == 1


def test_text_is_cut_before_it_is_escaped():
    # the cut lands on a character that needs escaping: it is kept whole with its backslash or dropped whole
    assert fmt.discord_safe("a" * 119 + "_tail", 120) == "a" * 119 + "\\_"
    assert fmt.discord_safe("x" * 99 + "*y", 100) == "x" * 99 + "\\*"
    for text in ["a" * 119 + "_tail", "x" * 118 + "**", "x" * 117 + "\\\\\\"]:
        safe = fmt.discord_safe(text, 120)
        # the last backslash, if any, is the second of a pair or sits before the character it escapes
        assert not _ends_on_a_lone_backslash(safe)
    linked = fmt.safe_link("a" * 119 + "_tail", "https://example.com/x", 120)
    assert linked.endswith("\\_](https://example.com/x)") and "\\]" not in linked
    assert ("**" + fmt.discord_safe("x" * 99 + "*y", 100) + "**").endswith("\\***")


def test_an_emoji_at_the_cut_is_kept_whole():
    assert fmt.discord_safe("x" * 99 + "🎉tail", 100) == "x" * 99 + "🎉"
    assert fmt.discord_safe("x" * 100 + "🎉", 100) == "x" * 100


def test_the_cards_own_cut_drops_a_hanging_backslash():
    assert fmt.fit_embed({"title": "t" * 254 + "\\_more"})["title"] == "t" * 254 + "…"
    assert fmt.fit_embed({"title": "t" * 253 + "\\\\more"})["title"] == "t" * 253 + "\\\\…"


def test_a_value_inside_a_line_stays_on_one_line_and_free_text_keeps_its_own():
    assert fmt.discord_safe("Engineer\n- fake line\r\n1. x\t y  z") == "Engineer - fake line 1. x y z"
    assert fmt.discord_safe_text("  first\r\nsecond *bold*\n") == "first\nsecond \\*bold\\*"
    assert len(fmt.discord_safe_text("a" * 2000)) == 900
    line = notify.card_line(job(1, company="Acme\nLtd", role="Intern\n- fake", location="Leeds\n@everyone"))
    assert "\n" not in line and line == "**[Acme Ltd - Intern - fake](https://example.com/jobs/1)** Leeds \\@everyone"


def test_a_long_company_with_an_escaped_character_at_the_cut_keeps_its_link():
    line = notify.card_line(job(1, company="c" * 110, role="aaaaaa_bc"))
    assert line.endswith("](https://example.com/jobs/1)** Bristol")
    assert "\\](" not in line


def test_an_address_too_long_for_a_link_leaves_the_role_as_plain_text():
    long = "https://example.com/" + "a" * 1100
    line = notify.card_line(job(1, url=long))
    assert line == "**Company 1 - Software Intern** Bristol"
    e = fmt.embed(notify.build_alert_card([job(1, url=long), job(2)]))
    listed = e["fields"][0]["value"].split("\n")
    assert listed == ["**Company 1 - Software Intern** Bristol", "**[Company 2 - Software Intern](https://example.com/jobs/2)** Bristol"]
    assert "…" not in e["fields"][0]["value"]
    # every line a listing can produce sits whole in one field, whatever the listing says
    worst = notify.card_line(job(1, company="*" * 300, role="_" * 300, location="#" * 300, url="https://example.com/" + "a" * (fmt.LINK_URL_MAX - 20)))
    assert len(worst) <= fmt.EMBED_LIMITS["field_value"]


def test_a_long_list_folds_and_the_links_row_is_the_last_to_go():
    lines = [f"- **Item {i}** · a made-up line long enough to fill a field after a while" for i in range(30)]
    e = emb("T", sections=[("List", lines)])
    assert [f["name"] for f in e["fields"]] == ["List"]
    assert e["fields"][0]["value"].split("\n") == lines[:3] + ["-# and 27 more"]
    # an embed asked to hold far too much loses lists from the end, never its links
    big = fmt.fit_embed({"title": "T", "footer": {"text": "Area"}, "fields": [{"name": f"List {i}", "value": "x" * 1000, "inline": False} for i in range(12)] + [{"name": "Open", "value": "[Page](https://example.com/p)", "inline": False}]})
    assert_fits(big)
    assert big["fields"][-1] == {"name": "Open", "value": "[Page](https://example.com/p)", "inline": False}
    # a section too long for one field gives up rows, each one counted, instead of being cut mid-line
    wide = emb("T", sections=[("Wide", [f"- {i} " + "w" * 300 for i in range(8)], 8)])
    rows = wide["fields"][0]["value"].split("\n")
    assert len(wide["fields"][0]["value"]) <= fmt.EMBED_LIMITS["field_value"]
    assert rows[-1] == f"-# and {8 - (len(rows) - 1)} more" and all(row.endswith("w") for row in rows[:-1])


# ─── The same card in both languages ────────────────────────────────────────


def _parity():
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tests-node", "fixtures", "card-parity.json")
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def test_the_python_card_matches_the_node_card_on_the_shared_cases(monkeypatch):
    """tests-node/messages-discord-format.test.mjs checks the Node card against the same file, so the two
    cannot drift apart."""
    fixture = _parity()
    assert fixture["text"] and fixture["cards"]
    for t in fixture["text"]:
        if t["fn"] == "safe":
            got = fmt.discord_safe(t["in"], t["max"])
        elif t["fn"] == "text":
            got = fmt.discord_safe_text(t["in"], t["max"])
        else:
            got = fmt.safe_link(t["in"], t["url"], t["max"])
        assert got == t["out"], t["in"][:30]
    for k in fixture["cards"]:
        for key in ("DISCORD_BRAND_BASE", "DISCORD_BRAND_BANNER", "DASHBOARD_URL"):
            if (k.get("env") or {}).get(key):
                monkeypatch.setenv(key, k["env"][key])
            else:
                monkeypatch.delenv(key, raising=False)
        c = dict(k["card"])
        title = c.pop("title")
        for key in ("stats", "sections", "links"):
            c[key] = [tuple(x) for x in c.get(key) or []]
        # one fixed moment for every case, so the time stamp under the title is the same in both languages
        card = fmt.card(title, when=WHEN, **c)
        got = fmt.embed(card)
        # the embed's own timestamp is written differently by each language, so it is left out of the comparison
        assert got.pop("timestamp")
        assert got == k["embed"], f"{k['name']}: embed"
        assert fmt.components(card) == k["components"], f"{k['name']}: components"


# ─── Posting: Discord's answer is checked ───────────────────────────────────


class _Reply:
    def __init__(self, status, body=None, headers=None):
        self.status_code = status
        self._body = body
        self.headers = headers or {}

    def json(self):
        if self._body is None:
            raise ValueError("no body")
        return self._body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"{self.status_code} for url: https://hook.invalid/secret-token")


def _fake_requests(monkeypatch, replies):
    """Stand in for the HTTP library: answer with the given replies in turn and keep what was sent."""
    import types

    calls = []

    def post(url, **kwargs):
        calls.append({"url": url, **kwargs})
        return replies[min(len(calls) - 1, len(replies) - 1)]

    monkeypatch.setitem(sys.modules, "requests", types.SimpleNamespace(post=post))
    waits = []
    monkeypatch.setattr(notify.time, "sleep", waits.append)
    return calls, waits


def test_post_sends_the_components_as_a_message_that_cannot_ping(monkeypatch):
    calls, waits = _fake_requests(monkeypatch, [_Reply(204)])
    card = notify.build_alert_card([job(1)])
    notify._post("https://hook.invalid/secret-token", card)
    assert len(calls) == 1 and waits == []
    # the address asks Discord to read the components
    assert calls[0]["url"] == "https://hook.invalid/secret-token?with_components=true"
    assert calls[0]["json"] == {"flags": fmt.COMPONENTS_V2, "components": fmt.components(card), "allowed_mentions": {"parse": []}}
    assert calls[0]["timeout"] == 10


def test_a_card_whose_components_are_refused_is_posted_once_more_as_an_embed(monkeypatch):
    calls, waits = _fake_requests(monkeypatch, [_Reply(400), _Reply(204)])
    card = notify.build_alert_card([job(1)])
    notify._post("https://hook.invalid/x", card)
    assert [c["url"] for c in calls] == ["https://hook.invalid/x?with_components=true", "https://hook.invalid/x"]
    assert calls[1]["json"] == {"embeds": [fmt.embed(card)], "allowed_mentions": {"parse": []}}

    # refused in both forms: the post fails loudly instead of passing in silence
    calls, waits = _fake_requests(monkeypatch, [_Reply(400)])
    with pytest.raises(RuntimeError):
        notify._post("https://hook.invalid/x", card)
    assert len(calls) == 2

    # any other refusal is not about the form, so nothing is posted twice
    calls, waits = _fake_requests(monkeypatch, [_Reply(404)])
    with pytest.raises(RuntimeError):
        notify._post("https://hook.invalid/x", card)
    assert len(calls) == 1

    # with the switch set the embed is the only form sent
    monkeypatch.setenv("DISCORD_CARD_FORM", "embed")
    calls, waits = _fake_requests(monkeypatch, [_Reply(204)])
    notify._post("https://hook.invalid/x", card)
    assert len(calls) == 1 and calls[0]["url"] == "https://hook.invalid/x" and "embeds" in calls[0]["json"]


def test_a_rate_limited_post_waits_and_is_tried_once_more(monkeypatch):
    card = fmt.card("T", when=WHEN)
    calls, waits = _fake_requests(monkeypatch, [_Reply(429, {"retry_after": 1.5}), _Reply(204)])
    notify._post("https://hook.invalid/x", card)
    assert len(calls) == 2 and waits == [1.5]
    assert calls[0]["json"] == calls[1]["json"]

    # with no usable body the wait comes from the header. A silly value is capped
    calls, waits = _fake_requests(monkeypatch, [_Reply(429, None, {"Retry-After": "3"}), _Reply(204)])
    notify._post("https://hook.invalid/x", card)
    assert waits == [3.0]
    calls, waits = _fake_requests(monkeypatch, [_Reply(429, {"retry_after": 9999}), _Reply(204)])
    notify._post("https://hook.invalid/x", card)
    assert waits == [notify.RETRY_CAP_SECONDS]
    calls, waits = _fake_requests(monkeypatch, [_Reply(429, {"retry_after": "soon"}), _Reply(204)])
    notify._post("https://hook.invalid/x", card)
    assert waits == [1.0]

    # still limited after the retry: the post fails loudly instead of passing in silence
    calls, waits = _fake_requests(monkeypatch, [_Reply(429, {"retry_after": 0.5})])
    with pytest.raises(RuntimeError):
        notify._post("https://hook.invalid/x", card)
    assert len(calls) == 2


def test_a_refused_alert_is_reported_and_never_prints_the_webhook(monkeypatch, capsys):
    monkeypatch.setattr(notify.config, "DRY_RUN", False)
    monkeypatch.setattr(notify.config, "DISCORD_WEBHOOK_URL", "https://hook.invalid/secret-token")
    jobs = [job(i, role="A fairly long role title for a made-up student scheme") for i in range(300)]
    # one message whatever the size of the run, refused here in both forms
    calls, waits = _fake_requests(monkeypatch, [_Reply(403)])
    notify.send_discord_alert(jobs)
    out = capsys.readouterr().out
    assert len(calls) == 1
    assert out.strip() == "Discord alert failed: RuntimeError"
    assert "secret-token" not in out and "hook.invalid" not in out

    # a clean run prints nothing about failures
    calls, waits = _fake_requests(monkeypatch, [_Reply(204)])
    notify.send_discord_alert([job(1)])
    assert capsys.readouterr().out == "" and len(calls) == 1 and waits == []


def test_a_refused_note_is_reported_without_the_webhook(monkeypatch, capsys):
    monkeypatch.setattr(notify.config, "DRY_RUN", False)
    monkeypatch.setattr(notify.config, "DISCORD_WEBHOOK_URL", "https://hook.invalid/secret-token")
    calls, _ = _fake_requests(monkeypatch, [_Reply(400)])
    notify.send_discord_note("Job scraper: 1 source(s) failed and were skipped: board (HTTP 503)")
    out = capsys.readouterr().out
    assert out.strip() == "Discord note failed: RuntimeError"
    # both forms were tried before the note was given up
    assert len(calls) == 2


# ─── The failure reporter's own fallback ────────────────────────────────────


def test_failure_reporter_falls_back_to_a_plain_line_and_never_prints_the_webhook(monkeypatch, capsys):
    monkeypatch.setenv("DISCORD_WEBHOOK_ERRORS", "https://hook.invalid/secret-token")
    sent = []

    class _Opened:
        pass

    def urlopen(req, timeout=None):
        sent.append({"url": req.full_url, **json.loads(req.data.decode())})
        return _Opened()

    monkeypatch.setattr(report_failure.urllib.request, "urlopen", urlopen)

    def broken(*a, **k):
        raise RuntimeError("the card could not be built")

    try:
        raise ValueError("made-up")
    except ValueError as exc:
        report_failure.post_failure("sample-job", exc)
        assert len(sent) == 1 and sent[0]["url"] == "https://hook.invalid/secret-token?with_components=true"
        assert sent[0]["flags"] == fmt.COMPONENTS_V2 and sent[0]["allowed_mentions"] == {"parse": []}
        assert texts(sent[0]["components"])[0].startswith("## sample-job failed\n-# Automations · Problem · ")

        # a 400 is how Discord refuses the components, so the embed goes out next to the plain address
        def refuse_components(req, timeout=None):
            if "with_components" in req.full_url:
                raise report_failure.urllib.error.HTTPError(req.full_url, 400, "Bad Request", None, None)
            return urlopen(req, timeout)

        monkeypatch.setattr(report_failure.urllib.request, "urlopen", refuse_components)
        report_failure.post_failure("sample-job", exc)
        assert sent[1]["url"] == "https://hook.invalid/secret-token" and sent[1]["embeds"][0]["title"] == "sample-job failed"

        monkeypatch.setattr(report_failure.urllib.request, "urlopen", urlopen)
        monkeypatch.setattr(report_failure, "failure_card", broken)
        report_failure.post_failure("sample-job", exc)
        assert sent[2] == {"url": "https://hook.invalid/secret-token", "content": "sample-job failed. ", "allowed_mentions": {"parse": []}}

        def refuse(req, timeout=None):
            raise ValueError(f"unknown url type: {req.full_url}")

        monkeypatch.setattr(report_failure.urllib.request, "urlopen", refuse)
        report_failure.post_failure("sample-job", exc)
    err = capsys.readouterr().err
    assert err.strip() == "could not post to #errors: ValueError"
    assert "secret-token" not in err
