"""Shared failure reporter for the Python jobs. When a job raises, it posts a card with the traceback and a link
to the exact Actions run to the #errors channel, then re-raises so the workflow still fails and the Healthchecks
/fail ping fires. Best-effort: a webhook problem never hides the original error, which always goes to the run log
too. Wire it in by wrapping the entrypoint: `with guard("<slug>"): main()`."""

import json
import os
import sys
import traceback
import urllib.error
import urllib.request
from contextlib import contextmanager

# this file is loaded as lib.report_failure with scripts/ on the path, so the formatter beside it is found by
# putting this folder on the path instead of relying on how the caller imported it
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import discord_format as fmt  # noqa: E402


def _run_url() -> str:
    server = os.environ.get("GITHUB_SERVER_URL")
    repo = os.environ.get("GITHUB_REPOSITORY")
    run_id = os.environ.get("GITHUB_RUN_ID")
    return f"{server}/{repo}/actions/runs/{run_id}" if server and repo and run_id else ""


def failure_card(job: str, exc: BaseException, url: str | None = None) -> dict:
    """The card for a crashed job. Kept apart from the posting so it can be drawn and tested without a webhook."""
    url = _run_url() if url is None else url
    tb = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    return fmt.card(
        f"{fmt.discord_safe(job)} failed",
        url=url or None,
        summary="The run stopped with an error.",
        tone="bad",
        # the trace sits in its own block under the header, cut to what one block holds. A traceback names the
        # error on its last lines, so a long one keeps its end
        sections=[("Error", [fmt.code_block(tb, 900, keep_end=True)])],
        links=[("Run log", url or None), ("Ops", fmt.dashboard_link("/ops"))],
        area="Automations",
    )


def post_failure(job: str, exc: BaseException) -> None:
    webhook = os.environ.get("DISCORD_WEBHOOK_ERRORS", "")
    if not webhook:
        return
    try:
        bodies = fmt.card_messages(failure_card(job, exc))
    except Exception:  # noqa: BLE001  the reporter must never fail on its own formatting
        bodies = [(False, {"content": f"{job} failed. {_run_url()}"[:1900], "allowed_mentions": {"parse": []}})]
    try:
        for n, (needs_components, body) in enumerate(bodies):
            req = urllib.request.Request(
                fmt.with_components(webhook) if needs_components else webhook,
                data=json.dumps(body).encode(),
                headers={"Content-Type": "application/json"},
            )
            try:
                urllib.request.urlopen(req, timeout=10)  # noqa: S310  trusted webhook URL from a secret
                break
            except urllib.error.HTTPError as refused:
                # a 400 is how Discord refuses the component form, so the embed is tried next
                if refused.code != 400 or n == len(bodies) - 1:
                    raise
    except Exception as post_error:  # noqa: BLE001  alerting is best-effort, never mask the real error
        # only the kind of error is printed: its text can repeat the webhook address, which is the credential,
        # and run logs are public
        print(f"could not post to #errors: {type(post_error).__name__}", file=sys.stderr)


@contextmanager
def guard(job: str):
    """Wrap a job's main() so any exception is reported in full to #errors, then re-raised so the
    process still exits non-zero."""
    try:
        yield
    except BaseException as exc:  # noqa: BLE001  report everything, then re-raise
        traceback.print_exc()
        post_failure(job, exc)
        raise
