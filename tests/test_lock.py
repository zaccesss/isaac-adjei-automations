# the lock: a row that has been verified against the employer's own advert (verified_at set) may only be
# stamped as seen and archived once closed. Every write path in the scraper and in the two clean-up
# scripts is driven here against a client that records each statement, so the test reads exactly what
# would have reached the database.
import importlib.util
import sys
from pathlib import Path

import pytest

from scraper import config, db
from scraper.context import RunContext

from .fakes import FakeClient, StatefulClient, days_from_now, seen_days_ago, stored

SCRIPTS = Path(__file__).parent.parent / "scripts"
VERIFIED = "2026-12-08T06:00:00+00:00"
BOARD = "https://www.gradcracker.com/hub/1/acme/work-placement-internship/9/software-intern"
DIRECT = "https://acme.example/jobs/1"


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    # a new link is checked for a 404 before it is stored and a new advert goes to the model
    monkeypatch.setattr(db, "is_url_alive", lambda url: True)
    monkeypatch.setattr(db, "_ai_fill", lambda ctx, job: None)
    monkeypatch.setattr(config, "DRY_RUN", False)


def loaded(rows):
    ctx = RunContext.bare()
    ctx.supabase = FakeClient(rows)
    db.load_existing_keys(ctx)
    ctx.supabase.statements.clear()
    return ctx


def job(url=DIRECT, **extra):
    base = {"company": "Acme", "role": "Software Intern", "type": "Internship", "location": "London",
            "source": "Greenhouse", "url": url, "deadline": None}
    base.update(extra)
    return base


def locked_filter(statement):
    return statement.has("is", "verified_at", "null")


def test_the_preload_reads_which_rows_are_verified():
    ctx = loaded([
        stored(id="v1", verified_at=VERIFIED, employer_url="https://careers.acme.example/roles/77"),
        stored(id="u1", company="Other", role="Data Intern", url="https://other.example/jobs/2"),
    ])
    assert set(ctx.verified_links) == {DIRECT, "https://careers.acme.example/roles/77"}
    assert db.dedupe_key("Acme", "Software Intern", "") in ctx.verified_keys
    assert ctx.rows_by_url[DIRECT]["verified"] is True
    assert ctx.rows_by_url["https://other.example/jobs/2"]["verified"] is False
    assert ctx.has_lock_columns is True


def test_a_refresh_of_a_verified_row_only_stamps_it_as_seen():
    ctx = loaded([stored(verified_at=VERIFIED)])
    assert db.insert_job(ctx, job(location="Manchester", deadline="2027-06-01", category="Hardware")) is False
    assert ctx.supabase.writes == []
    assert ctx.seen_urls == {DIRECT}
    assert ctx.locked_skips == 1
    assert ctx.new_jobs == []


def test_a_better_link_never_replaces_a_verified_rows_link():
    # the verified row holds a board link; the same role arrives from the employer's own system
    ctx = loaded([stored(url=BOARD, verified_at=VERIFIED, source="Gradcracker")])
    assert db.url_rank(DIRECT) > db.url_rank(BOARD)
    assert db.insert_job(ctx, job()) is False
    assert ctx.supabase.writes == []
    # the row is still stamped, by its own link, so it does not look stale
    assert ctx.seen_urls == {BOARD}


def test_a_worse_link_adds_no_second_listing_beside_a_verified_row():
    ctx = loaded([stored(verified_at=VERIFIED)])
    assert db.insert_job(ctx, job(url=BOARD, source="Gradcracker")) is False
    assert ctx.supabase.writes == []
    assert ctx.seen_urls == {DIRECT}


def test_a_verified_row_without_a_link_is_never_given_one():
    ctx = loaded([stored(id="v9", url=None, verified_at=VERIFIED)])
    assert db.insert_job(ctx, job()) is False
    assert ctx.supabase.writes == []
    # with no link to stamp by, the row is stamped by id
    assert ctx.seen_ids == {"v9"} and ctx.seen_urls == set()


def test_the_employers_own_link_verification_recorded_matches_the_verified_row():
    own = "https://careers.acme.example/roles/77"
    ctx = loaded([stored(url=BOARD, verified_at=VERIFIED, employer_url=own, role="Software Engineering Placement")])
    # a different title on the employer's site, but the link is the one verification read
    assert db.insert_job(ctx, job(url=own, role="Software Engineering Industrial Placement 2027")) is False
    assert ctx.supabase.writes == []
    assert ctx.seen_urls == {BOARD}


def test_an_unverified_row_sharing_a_verified_rows_title_still_refreshes_as_itself():
    other = "https://acme.example/jobs/2"
    ctx = loaded([stored(id="v1", verified_at=VERIFIED), stored(id="u2", url=other)])
    assert db.insert_job(ctx, job(url=other, location="Leeds")) is False
    updates = ctx.supabase.of("update")
    assert len(updates) == 1 and updates[0].has("eq", "url", other)
    assert locked_filter(updates[0])


def test_the_duplicate_error_path_cannot_write_to_a_verified_row():
    # the pre-load missed the row (nothing loaded), so the insert collides on the link
    ctx = loaded([])
    ctx.supabase.insert_error = Exception("duplicate key value violates unique constraint (23505)")
    assert db.insert_job(ctx, job(category="Hardware", salary_range="£30,000")) is False
    update = ctx.supabase.of("update")[0]
    # the database itself keeps a verified or progressed row out of the refresh
    assert locked_filter(update) and update.has("eq", "status", "scraped")
    # and with the stored row unknown, nothing a model or keyword rule decided is sent
    assert not set(update.payload) & set(db.JUDGEMENT_FIELDS)
    assert DIRECT in ctx.seen_urls


@pytest.mark.parametrize("rows, arriving", [
    # refresh of a known link
    ([stored()], job(location="Leeds")),
    # a link filled onto a row stored without one
    ([stored(url=None)], job()),
    # a better link, where the kept row's id is known (the row's link is moved)
    ([stored(url=BOARD, source="Gradcracker")], job()),
    # a worse link (a second listing is inserted, nothing is updated)
    ([stored()], job(url=BOARD, source="Gradcracker")),
])
def test_every_update_insert_job_issues_is_filtered_on_verified_at(rows, arriving):
    ctx = loaded(rows)
    db.insert_job(ctx, arriving)
    for statement in ctx.supabase.of("update"):
        assert locked_filter(statement), statement.payload
        assert statement.has("eq", "status", "scraped"), statement.payload
    assert ctx.supabase.of("delete") == []


def test_the_legacy_link_upgrade_is_filtered_too():
    # a kept row whose id is not known falls back to upgrading the link in place
    ctx = RunContext.bare()
    ctx.supabase = FakeClient()
    ctx.existing_urls.add(BOARD)
    ctx.url_by_bare_key[db.dedupe_key("Acme", "Software Intern", "")] = BOARD
    db.insert_job(ctx, job())
    updates = ctx.supabase.of("update")
    assert len(updates) == 1 and updates[0].payload == {"url": DIRECT}
    assert locked_filter(updates[0]) and updates[0].has("eq", "status", "scraped")


def test_the_seen_stamp_is_the_one_write_a_verified_row_takes():
    ctx = loaded([stored(verified_at=VERIFIED), stored(id="v2", company="Beta", role="Data Intern", url=None, verified_at=VERIFIED)])
    db.insert_job(ctx, job())
    db.insert_job(ctx, job(company="Beta", role="Data Intern", url="https://beta.example/jobs/5"))
    db.refresh_seen_timestamps(ctx)
    writes = ctx.supabase.writes
    assert [w.op for w in writes] == ["update", "update"]
    assert all(list(w.payload) == ["last_scraped_at"] for w in writes)
    assert writes[0].has("in", "url", [DIRECT]) and writes[1].has("in", "id", ["v2"])


def test_archiving_spares_a_verified_row_until_it_has_closed():
    old = seen_days_ago(30)
    client = StatefulClient([
        stored(id="unverified", url="https://a.example/1", last_scraped_at=old),
        stored(id="verified", url="https://a.example/2", role="Data Intern", verified_at=VERIFIED, last_scraped_at=old),
        stored(id="verified-past", url="https://a.example/3", role="Chip Intern", verified_at=VERIFIED,
               last_scraped_at=seen_days_ago(0), deadline=days_from_now(-1)),
        stored(id="verified-shut", url="https://a.example/4", role="Test Intern", verified_at=VERIFIED,
               last_scraped_at=old, advert_open=False),
        stored(id="progressed", url="https://a.example/5", role="Web Intern", status="Applied",
               last_scraped_at=old, deadline=days_from_now(-1)),
    ])
    ctx = RunContext.bare()
    ctx.supabase = client
    db.archive_stale(ctx)
    archived = {r["id"] for r in client.rows if r["archived"]}
    # unseen for 14 days archives the unverified row only; a verified row goes on its deadline or
    # when the advert is found closed, however recently or long ago it was seen
    assert archived == {"unverified", "verified-past", "verified-shut"}
    # the unseen sweep carries the lock in every statement it sends
    unseen = [s for s in client.statements if s.has("lt", "last_scraped_at")]
    assert unseen and all(locked_filter(s) for s in unseen)
    assert all(s.has("eq", "status", "scraped") for s in client.statements)
    assert client.of("delete") == []


def test_unarchiving_never_touches_a_verified_row():
    client = StatefulClient([
        stored(archived=True, last_scraped_at=seen_days_ago(30)),
        stored(id="v", url=BOARD, role="Data Intern", archived=True, verified_at=VERIFIED,
               last_scraped_at=seen_days_ago(30)),
    ])
    ctx = RunContext.bare()
    ctx.supabase = client
    db.load_existing_keys(ctx)
    db.insert_job(ctx, job())
    db.insert_job(ctx, job(url=BOARD, role="Data Intern", source="Gradcracker"))
    db.refresh_seen_timestamps(ctx)
    unarchive = [s for s in client.of("update") if s.payload == {"archived": False}]
    assert len(unarchive) == 1 and locked_filter(unarchive[0])
    assert client.row("row-1")["archived"] is False
    assert client.row("v")["archived"] is True


def test_a_table_from_before_the_columns_still_runs_without_the_filters():
    ctx = RunContext.bare()
    ctx.supabase = FakeClient([{"id": "a", "company": "Acme", "role": "Software Intern", "url": DIRECT, "status": "scraped"}])
    ctx.supabase.missing_columns = ("verified_at",)
    db.load_existing_keys(ctx)
    assert ctx.has_lock_columns is False
    assert DIRECT in ctx.existing_urls and ctx.verified_links == {}
    ctx.supabase.statements.clear()
    db.insert_job(ctx, job(location="Leeds", event_date="2027-03-01"))
    update = ctx.supabase.of("update")[0]
    # no filter and no field the old table does not have
    assert not locked_filter(update) and "event_date" not in update.payload


def test_a_failed_preload_keeps_the_filters_on():
    class Broken(FakeClient):
        def answer(self, q):
            if q.op == "select":
                raise Exception("connection reset")
            return super().answer(q)

    ctx = RunContext.bare()
    ctx.supabase = Broken()
    db.load_existing_keys(ctx)
    assert ctx.has_lock_columns is True


# ─── the two clean-up scripts ───────────────────────────────────────────────

def _script(name, monkeypatch, **env):
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    monkeypatch.syspath_prepend(str(SCRIPTS))
    spec = importlib.util.spec_from_file_location(f"script_{name}", SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_recategorise_reads_and_writes_unverified_rows_only(monkeypatch):
    recat = _script("recategorise", monkeypatch, SUPABASE_URL="https://db.example", SUPABASE_SERVICE_ROLE_KEY="k")
    calls = []

    class Reply:
        def __init__(self, data):
            self._data = data

        def raise_for_status(self):
            pass

        def json(self):
            return self._data

    def fake_get(url, params=None, **kwargs):
        calls.append(("get", params))
        return Reply([{"id": "1", "company": "Google", "role": "Software Intern", "category": "Software Engineering"}])

    def fake_patch(url, params=None, json=None, **kwargs):
        calls.append(("patch", params, json))
        return Reply([])

    monkeypatch.setattr(recat.requests, "get", fake_get)
    monkeypatch.setattr(recat.requests, "patch", fake_patch)
    rows = recat.fetch_scraped()
    recat.update_category(rows[0]["id"], "FAANG+")
    read, write = calls
    assert read[1]["verified_at"] == "is.null" and read[1]["status"] == "eq.scraped"
    # the write carries the filter as well, so a row verified after the read is still left alone
    assert write[1] == {"id": "eq.1", "status": "eq.scraped", "verified_at": "is.null"}
    assert write[2] == {"category": "FAANG+"}


def test_recategorise_shares_the_scrapers_categories_and_models(monkeypatch):
    recat = _script("recategorise", monkeypatch)
    from scraper import ai

    assert recat.CATEGORIES == ai.AI_CATEGORIES
    assert recat._GROQ_MODELS is ai._GROQ_MODELS and recat._OPENROUTER_MODELS is ai._OPENROUTER_MODELS


def test_fix_scraped_types_never_reads_retypes_or_deletes_a_verified_row(monkeypatch):
    fix = _script("fix_scraped_types", monkeypatch)
    old = "2026-01-01T00:00:00+00:00"
    client = FakeClient([
        # retyped: a signal-free title from an employer's own system
        {"id": "1", "company": "Acme", "role": "Networking Architect", "type": "Internship", "source": "Greenhouse",
         "location": "London", "last_scraped_at": old, "url": "https://acme.example/1"},
        # a ghost row and a url-less duplicate with a linked twin
        {"id": "2", "company": "Ghost", "role": "Ghost", "type": "Internship", "source": "", "location": "", "last_scraped_at": old, "url": None},
        {"id": "3", "company": "Beta", "role": "Data Intern", "type": "Internship", "source": "", "location": "London", "last_scraped_at": old, "url": None},
        {"id": "4", "company": "Beta", "role": "Data Intern", "type": "Internship", "source": "", "location": "London", "last_scraped_at": old, "url": "https://beta.example/4"},
    ])
    monkeypatch.setattr(fix, "supabase", client)
    for switch in ("DRY_RUN", "FIX_GHOSTS", "FIX_DUPES", "PURGE_STALE"):
        monkeypatch.setattr(fix, switch, switch != "DRY_RUN")
    fix.main()
    assert client.of("select") and client.of("update") and len(client.of("delete")) >= 3
    for statement in client.statements:
        assert statement.has("is", "verified_at", "null"), statement.op
        assert statement.has("eq", "status", "scraped"), statement.op


def test_fix_scraped_types_keeps_a_uk_boards_event_an_event(monkeypatch):
    fix = _script("fix_scraped_types", monkeypatch)
    # no student word in the title: the Trackr's own tab is the only thing that says what it is
    assert fix.expected_type("2026 Decoded: Data at Bloomberg", "Event", "The Trackr") == "Event"
    assert fix.expected_type("Networking Architect", "Internship", "Greenhouse") == "Full-time Job"
    assert fix.expected_type("Software Engineering Intern", "Event", "The Trackr") == "Internship"
