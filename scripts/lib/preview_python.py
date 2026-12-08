"""Prints the Python jobs' Discord messages as JSON for scripts/preview-messages.mjs: each one as the layout
components that are sent first and as the embed that is the fallback. The data is made up and nothing is sent: this
only builds the messages."""

import json
import os
import sys
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "jobs"))

from scraper import notify  # noqa: E402

import discord_format as fmt  # noqa: E402
import report_failure  # noqa: E402

JOBS = [
    {"company": "Example Systems", "role": "Software Engineering Intern", "type": "Internship", "url": "https://example.com/jobs/1", "location": "London"},
    {"company": "Sample Aerospace", "role": "Electronics Placement Year", "type": "Industrial Placement", "url": "https://example.com/jobs/2", "location": "Stevenage"},
    {"company": "Made-Up Motors", "role": "Embedded Software Placement", "type": "Industrial Placement", "url": "https://example.com/jobs/3", "location": "Coventry"},
    {"company": "Placeholder Bank", "role": "Technology Summer Analyst", "type": "Internship", "url": "https://example.com/jobs/4", "location": "Birmingham"},
    {"company": "Demo Robotics", "role": "Robotics Intern [2027]", "type": "Internship", "url": "https://example.com/jobs/5", "location": "Bristol"},
    {"company": "Test Labs", "role": "Spring Insight Week", "type": "Spring Week", "url": "https://example.com/jobs/6", "location": "Manchester"},
]
NOTE = "Job scraper: 2 source(s) failed and were skipped: example-board (HTTP 503), sample-feed (timed out after 30s)"
RUN_URL = "https://example.com/runs/123"


WHEN = datetime(2026, 12, 8, 8, 0, tzinfo=timezone.utc)


def _drawn(card: dict) -> dict:
    card = {**card, "when": WHEN}
    return {"card": fmt.card_message(card, form="components"), "embed": fmt.card_message(card, form="embed")}


def _failure():
    # the sample error is raised from code compiled under a made-up file name and this helper's own frame is
    # dropped, so the drawn traceback carries no path from the machine that made the preview
    scope: dict = {}
    source = "def run():\n    raise RuntimeError('made-up failure: the sample source returned no rows')\n"
    exec(compile(source, "scripts/sample-job.py", "exec"), scope)  # noqa: S102  fixed text written above
    try:
        scope["run"]()
    except RuntimeError as exc:
        exc.__traceback__ = exc.__traceback__.tb_next
        return report_failure.failure_card("job-scraper", exc, RUN_URL)


json.dump(
    {"alert": _drawn(notify.build_alert_card(JOBS)), "note": _drawn(notify.build_note_card(NOTE)), "failure": _drawn(_failure())},
    sys.stdout,
)
