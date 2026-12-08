"""The end-of-run Discord messages: the alert for newly found student roles and the note for skipped sources.

Both are built on the shared card in scripts/lib/discord_format.py, so they read like every other message. Each
builder returns the card's parts; the card is drawn when it is posted.
"""

import os
import re
import sys
import time

from . import config
from .locations import priority_rank

# the shared card lives in scripts/lib and running as python -m scraper with jobs/ on the path does not put
# that folder there, so add it before the import.
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "scripts", "lib"))

import discord_format as fmt  # noqa: E402

# a text label as well as the order, so the priority never rests on colour alone.
PRIORITY_LABELS = {0: "Top priority: ", 1: "Priority location: ", 2: "Priority location: "}

# the types the alert lists first, in this order; any other type follows in the order it was found.
TYPE_ORDER = ["Industrial Placement", "Internship"]

AREA = "Jobs"

# the longest a rate-limited post waits before its one retry, so a run never hangs on a bad value.
RETRY_CAP_SECONDS = 15.0


def _rank(job: dict) -> int:
    return priority_rank(job.get("location", ""), job.get("company", ""), job.get("role", ""))


def order_for_alert(new_jobs: list[dict]) -> list[dict]:
    """The new jobs with the priority places first; the run's own order is kept within a rank."""
    return sorted(new_jobs, key=_rank)


def alert_line(job: dict) -> str:
    """One plain alert line: the priority label (if any), the type in bold and the linked role."""
    company = job.get("company", "")
    role = job.get("role", "")
    url = job.get("url", "")
    jtype = job.get("type", "")
    label = f"[{company} - {role}]({url})" if url else f"{company} - {role}"
    prefix = PRIORITY_LABELS.get(_rank(job), "")
    return f"- {prefix}**{jtype}** {label}"


# how many roles each type shows before the rest become a count. The button opens the full list
ROLES_PER_TYPE = 4


def card_line(job: dict) -> str:
    """One row of the card: the role in bold, linked straight to its advert, then the place and the priority in
    words (if any). The company, role and place come from outside, so each is escaped and the address is checked."""
    name = " - ".join(x for x in (str(job.get("company") or "").strip(), str(job.get("role") or "").strip()) if x) or "Role"
    priority = PRIORITY_LABELS.get(_rank(job), "").rstrip(": ").lower()
    place = fmt.discord_safe(str(job.get("location") or "").strip(), 60)
    value = ", ".join(x for x in (place, priority) if x)
    line = fmt.row(fmt.safe_link(name, job.get("url"), 120), value)
    # a line must sit whole in one field. safe_link already refuses a very long address; this covers the rest,
    # so a cut can never land inside a link and leave raw markdown
    if len(line) > fmt.EMBED_LIMITS["field_value"]:
        line = fmt.row(fmt.discord_safe(name, 120), value)
    return line


def group_by_type(new_jobs: list[dict]) -> list[tuple[str, list[dict]]]:
    """The jobs grouped by type, placements and internships first, with the priority places first in each."""
    groups: dict[str, list[dict]] = {}
    for job in order_for_alert(new_jobs):
        groups.setdefault(str(job.get("type") or "").strip() or "Other", []).append(job)
    known = [t for t in TYPE_ORDER if t in groups]
    return [(t, groups[t]) for t in known + [t for t in groups if t not in known]]


def build_alert_card(new_jobs: list[dict]) -> dict:
    """The alert as one short card: a row of figures, then each type with its top four roles and a count of the
    rest. Every role is on the Applications page, which the button opens."""
    groups = group_by_type(new_jobs)
    ranks = [_rank(j) for j in new_jobs]
    top = sum(1 for r in ranks if r == 0)
    near = sum(1 for r in ranks if r in (1, 2))
    total = len(new_jobs)
    return fmt.card(
        f"{fmt.plural(total, 'new role')} found",
        url=fmt.dashboard_link("/applications"),
        summary="From the scraper's latest run. Priority places come first in each group.",
        tone="good" if top else "info",
        stats=[("New roles", total), ("Top priority", top), ("Priority location", near)],
        sections=[(f"{fmt.discord_safe(jtype, 80)} ({len(jobs)})", [card_line(j) for j in jobs], ROLES_PER_TYPE) for jtype, jobs in groups],
        links=[("Applications", fmt.dashboard_link("/applications")), ("Open dashboard", fmt.dashboard_link())],
        area=AREA,
    )


_SKIPPED = re.compile(r"^Job scraper: (\d+) source\(s\) failed and were skipped: (.*)$", re.DOTALL)


def _split_sources(detail: str) -> list[str]:
    """The skipped sources as separate items. They arrive as "name (why), name (why)", so the split is on a
    comma that follows a closing bracket; a comma inside a reason stays where it is."""
    return [part.strip() for part in re.split(r"(?<=\)),\s+", detail or "") if part.strip()]


def _source_row(part: str) -> str:
    """One skipped source as a row: its name in bold, then why it was skipped."""
    m = re.fullmatch(r"(\S+) \((.*)\)", part, re.DOTALL)
    return fmt.row(fmt.discord_safe(m.group(1), 60), fmt.discord_safe(m.group(2), 160)) if m else fmt.row(fmt.discord_safe(part, 200))


def _run_url() -> str:
    server = os.environ.get("GITHUB_SERVER_URL")
    repo = os.environ.get("GITHUB_REPOSITORY")
    run_id = os.environ.get("GITHUB_RUN_ID")
    return f"{server}/{repo}/actions/runs/{run_id}" if server and repo and run_id else ""


def build_note_card(text: str) -> dict:
    """The card for a run that skipped a source. The runner hands over one line; when it is the usual
    "sources failed" line the count goes in the title and each source becomes a line of its own."""
    links = [("Run log", _run_url() or None), ("Ops", fmt.dashboard_link("/ops"))]
    m = _SKIPPED.match(text or "")
    if not m:
        return fmt.card("Job scraper note", summary=fmt.discord_safe_text(text, 1500), tone="warn", links=links, area=AREA)
    count = int(m.group(1))
    return fmt.card(
        f"Job scraper: {fmt.plural(count, 'source')} skipped",
        summary="The run carried on without them. Their roles are picked up on the next run that reaches them.",
        tone="warn",
        # the error text comes from the source's own reply, so it is escaped. One source per line, so the list
        # folds like any other
        sections=[("What failed", [_source_row(part) for part in _split_sources(m.group(2))])],
        links=links,
        area=AREA,
    )


def _retry_after(reply) -> float:
    """How long Discord asks a rate-limited post to wait, in seconds, from the reply body or its header."""
    seconds = None
    try:
        seconds = float(reply.json().get("retry_after"))
    except Exception:
        try:
            seconds = float(reply.headers.get("Retry-After"))
        except Exception:
            seconds = None
    if seconds is None or not 0 < seconds < float("inf"):
        seconds = 1.0
    return min(RETRY_CAP_SECONDS, max(0.25, seconds))


def _post(webhook_url: str, card: dict) -> None:
    """Post one card and raise when Discord refuses it, so a dropped card is never silent. The card goes out as
    layout components first. If Discord answers 400, which is how it refuses a body it does not accept, the same
    card is posted once more as an embed. A rate-limited post (429) waits as long as Discord asks and is tried
    once more."""
    # imported here so the card builders can be loaded, drawn and tested without the HTTP library installed
    import requests

    def send(address: str, body: dict):
        return requests.post(address, json=body, headers={"Content-Type": "application/json"}, timeout=10)

    bodies = fmt.card_messages(card)
    for n, (needs_components, body) in enumerate(bodies):
        address = fmt.with_components(webhook_url) if needs_components else webhook_url
        reply = send(address, body)
        if reply.status_code == 429:
            time.sleep(_retry_after(reply))
            reply = send(address, body)
        if reply.status_code == 400 and n < len(bodies) - 1:
            continue
        # the error this raises names the address it was sent to, which is the credential, so callers print only
        # its type
        reply.raise_for_status()
        return

# ─── DISCORD ALERT ──────────────────────────────────────────────────────────

def send_discord_note(text: str) -> None:
    """Post one card to the Discord webhook for a run that skipped a source."""
    if config.DRY_RUN:
        print(f"[dry run] would post a Discord note: {text}")
        return
    webhook_url = config.DISCORD_WEBHOOK_URL
    if not webhook_url:
        return
    try:
        _post(webhook_url, build_note_card(text))
    except Exception as e:
        # the exception text can echo the webhook URL, which is itself the credential.
        print(f"Discord note failed: {type(e).__name__}")


def send_discord_alert(new_jobs: list[dict]) -> None:
    if config.DRY_RUN:
        print(f"[dry run] would post a Discord alert for {len(new_jobs)} new student roles.")
        return
    # post new job findings to Discord so alerts appear on phone immediately
    # after the daily scraper run rather than waiting for the Sunday digest.
    webhook_url = config.DISCORD_WEBHOOK_URL
    if not webhook_url or not new_jobs:
        return

    try:
        _post(webhook_url, build_alert_card(new_jobs))
    except Exception as e:
        # the exception text can echo the webhook URL, which is itself the credential.
        print(f"  Discord alert failed: {type(e).__name__}")
