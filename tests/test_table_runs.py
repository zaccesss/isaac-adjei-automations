# whole runs against a stand-in that keeps the table: load, store what the sources send, stamp, archive,
# then read what the table holds. These are the paths a statement-by-statement check cannot judge,
# because each one depends on what an earlier write in the same run (or an earlier run) left behind.
from urllib.parse import quote

import pytest

from scraper import config, db
from scraper.context import RunContext
from scraper.sources import adzuna, trackr

from .fakes import StatefulClient, days_from_now, seen_days_ago, stored

VERIFIED = "2026-12-08T06:00:00+00:00"
DIRECT = "https://acme.example/jobs/1"
NEW_LINK = "https://acme.example/jobs/2027-new"
BOARD = "https://www.gradcracker.com/hub/1/acme/work-placement-internship/9/software-intern"
OTHER_BOARD = "https://www.brightnetwork.co.uk/graduate-jobs/acme/software-intern"
PAGE = "https://careers.acme.example/students"


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    monkeypatch.setattr(db, "is_url_alive", lambda url: True)
    monkeypatch.setattr(db, "_ai_fill", lambda ctx, job: None)
    monkeypatch.setattr(config, "DRY_RUN", False)


def job(url=DIRECT, **extra):
    base = {"company": "Acme", "role": "Software Intern", "type": "Internship", "location": "London",
            "source": "Greenhouse", "url": url, "deadline": None}
    base.update(extra)
    return base


def begin(client):
    ctx = RunContext.bare()
    ctx.supabase = client
    db.load_existing_keys(ctx)
    return ctx


def finish(ctx, archive=True):
    db.refresh_seen_timestamps(ctx)
    if archive:
        db.archive_stale(ctx)


def run(client, listings, archive=True):
    """One whole scrape: load, store every listing, stamp what was seen and sweep."""
    ctx = begin(client)
    results = [db.insert_job(ctx, dict(listing)) for listing in listings]
    finish(ctx, archive)
    return ctx, results


# ─── archived rows that are listed again ────────────────────────────────────

def test_a_stale_row_listed_again_comes_back_and_stays_back():
    client = StatefulClient([stored(archived=True, last_scraped_at=seen_days_ago(30))])
    run(client, [job()])
    assert client.row("row-1")["archived"] is False
    # the next run has nothing left to restore and the sweep does not hide it again
    run(client, [job()])
    assert client.row("row-1")["archived"] is False


def test_two_jobs_running_side_by_side_restore_a_row_once_and_agree():
    client = StatefulClient([stored(archived=True, last_scraped_at=seen_days_ago(30))])
    # both loaded before either wrote, as the api and browser jobs do
    api, browser = begin(client), begin(client)
    db.insert_job(api, job())
    db.insert_job(browser, job())
    finish(browser, archive=False)
    finish(api)
    row = client.row("row-1")
    assert row["archived"] is False and row["last_scraped_at"] > seen_days_ago(1)
    assert len(client.rows) == 1


def test_a_row_restored_through_its_second_listing():
    client = StatefulClient([
        stored(id="kept", url=DIRECT, archived=True, last_scraped_at=seen_days_ago(30)),
        stored(id="second", url=BOARD, source="Gradcracker", duplicate_of="kept", last_scraped_at=seen_days_ago(30)),
    ])
    # only the board still lists it
    run(client, [job(BOARD, source="Gradcracker")])
    assert client.row("kept")["archived"] is False
    assert [r["id"] for r in client.shown] == ["kept"]


# ─── a verified row that has closed ─────────────────────────────────────────

def test_next_cycles_advert_is_stored_once_the_verified_row_has_closed():
    client = StatefulClient([stored(id="old", verified_at=VERIFIED, archived=True, deadline=days_from_now(-40),
                                    last_scraped_at=seen_days_ago(40))])
    before = dict(client.row("old"))
    ctx, results = run(client, [job(NEW_LINK)])
    assert results == [True]
    fresh = client.by_url(NEW_LINK)
    assert fresh["archived"] is False and fresh["duplicate_of"] is None and fresh["verified_at"] is None
    assert [j["url"] for j in ctx.new_jobs] == [NEW_LINK]
    # the verified row is exactly as it was
    assert client.row("old") == before
    # and the new row is known from then on: a second run stores nothing more
    run(client, [job(NEW_LINK)])
    assert len(client.rows) == 2


@pytest.mark.parametrize("state", [
    {"deadline": days_from_now(-1)},
    {"advert_open": False},
    {"archived": True, "deadline": days_from_now(-1)},
    {"archived": True, "advert_open": False},
])
def test_a_verified_row_stops_standing_for_its_title_once_its_advert_has_closed(state):
    client = StatefulClient([stored(id="old", verified_at=VERIFIED, last_scraped_at=seen_days_ago(1), **state)])
    _, results = run(client, [job(NEW_LINK)])
    assert results == [True] and client.by_url(NEW_LINK) is not None


def test_a_verified_row_hidden_by_hand_while_open_gains_no_twin():
    client = StatefulClient([stored(id="hidden", verified_at=VERIFIED, archived=True, last_scraped_at=seen_days_ago(1))])
    _, results = run(client, [job(NEW_LINK)])
    assert results == [False] and len(client.rows) == 1 and client.row("hidden")["archived"] is True


def test_a_live_verified_row_still_takes_every_listing_of_its_title():
    client = StatefulClient([stored(id="live", verified_at=VERIFIED, last_scraped_at=seen_days_ago(20))])
    before = {k: v for k, v in client.row("live").items() if k != "last_scraped_at"}
    ctx, results = run(client, [job(NEW_LINK), job(BOARD, source="Gradcracker")])
    assert results == [False, False] and len(client.rows) == 1 and ctx.locked_skips == 2
    after = client.row("live")
    # stamped as seen, so it is not stale. Nothing else moved
    assert after["last_scraped_at"] > seen_days_ago(1) and after["archived"] is False
    assert {k: v for k, v in after.items() if k != "last_scraped_at"} == before


def test_a_closed_verified_rows_own_links_are_still_only_stamped():
    client = StatefulClient([stored(id="old", verified_at=VERIFIED, archived=True, deadline=days_from_now(-40),
                                    employer_url=NEW_LINK, last_scraped_at=seen_days_ago(40))])
    _, results = run(client, [job(DIRECT), job(NEW_LINK)])
    assert results == [False, False] and len(client.rows) == 1


def test_a_board_still_showing_a_closed_advert_adds_no_row():
    client = StatefulClient([stored(id="old", archived=True, deadline=days_from_now(-3), last_scraped_at=seen_days_ago(1))])
    ctx, results = run(client, [job(BOARD, source="Gradcracker", deadline=days_from_now(-3))])
    assert results == [False] and len(client.rows) == 1
    assert ctx.gate_rejects == {"already closed": 1}


# ─── the row behind a second listing ────────────────────────────────────────

def test_a_new_listing_beside_a_closed_row_is_a_row_of_its_own():
    client = StatefulClient([stored(id="old", url=BOARD, source="Gradcracker", archived=True,
                                    deadline=days_from_now(-30), last_scraped_at=seen_days_ago(30))])
    ctx, results = run(client, [job(DIRECT, deadline=days_from_now(60))])
    assert results == [True]
    fresh = client.by_url(DIRECT)
    # shown, not pointed at a hidden row
    assert fresh["duplicate_of"] is None and fresh in client.shown
    assert client.row("old")["archived"] is True and client.row("old")["url"] == BOARD
    assert [j["url"] for j in ctx.new_jobs] == [DIRECT]


def test_a_second_listing_keeps_the_kept_rows_closing_date_up_to_date():
    client = StatefulClient([
        stored(id="kept", url=DIRECT, deadline=days_from_now(10), last_scraped_at=seen_days_ago(1)),
        stored(id="second", url=BOARD, source="The Trackr", duplicate_of="kept", last_scraped_at=seen_days_ago(1)),
    ])
    # the employer moved the closing date and only the second listing's source is still read
    later = days_from_now(50)
    run(client, [job(BOARD, source="The Trackr", deadline=later)])
    assert client.row("kept")["deadline"] == later
    # so the kept row outlives its old closing date: eleven days on it would have been archived
    assert client.row("kept")["archived"] is False


def test_a_second_listing_never_moves_a_closing_date_earlier_or_from_advert_text():
    stored_date = days_from_now(30)
    client = StatefulClient([
        stored(id="kept", url=DIRECT, deadline=stored_date, opening_date=None, last_scraped_at=seen_days_ago(1)),
        stored(id="second", url=BOARD, source="Gradcracker", duplicate_of="kept", last_scraped_at=seen_days_ago(1)),
    ])
    # two boards that disagree cannot flip the date run after run
    run(client, [job(BOARD, source="Gradcracker", deadline=days_from_now(20), opening_date="2026-11-01")])
    assert client.row("kept")["deadline"] == stored_date
    # an empty field is filled
    assert client.row("kept")["opening_date"] == "2026-11-01"
    # a date a model may have read out of advert text is not the source's own
    run(client, [job(BOARD, source="Gradcracker", deadline=days_from_now(90), description="advert text " * 30)])
    assert client.row("kept")["deadline"] == stored_date


def test_the_first_sighting_of_a_second_listing_passes_its_dates_on_too():
    client = StatefulClient([stored(id="kept", url=DIRECT, deadline=days_from_now(10), last_scraped_at=seen_days_ago(1))])
    later = days_from_now(45)
    run(client, [job(BOARD, source="The Trackr", deadline=later)])
    assert client.row("kept")["deadline"] == later
    assert client.by_url(BOARD)["duplicate_of"] == "kept"


def test_a_second_listing_never_writes_to_a_verified_or_progressed_kept_row():
    for state in ({"verified_at": VERIFIED}, {"status": "Applied"}):
        client = StatefulClient([
            stored(id="kept", url=DIRECT, deadline=days_from_now(10), last_scraped_at=seen_days_ago(1), **state),
            stored(id="second", url=BOARD, source="The Trackr", duplicate_of="kept", last_scraped_at=seen_days_ago(1)),
        ])
        before = days_from_now(10)
        run(client, [job(BOARD, source="The Trackr", deadline=days_from_now(50))], archive=False)
        assert client.row("kept")["deadline"] == before


# ─── a listing whose link changes ───────────────────────────────────────────

def test_a_trackr_row_stored_before_the_fragment_change_moves_to_its_new_link():
    role = "Software Engineering Industrial Placement"
    client = StatefulClient([stored(id="old", company="Acme", role=role, url=PAGE, source="The Trackr",
                                    deadline=days_from_now(30), last_scraped_at=seen_days_ago(1))])
    own = trackr.own_link(PAGE, role, shared=True)
    other = trackr.own_link(PAGE, "Data Science Internship", shared=True)
    later = days_from_now(70)
    ctx, results = run(client, [
        job(own, role=role, source="The Trackr", type="Industrial Placement", deadline=later, tech_feed=True),
        job(other, role="Data Science Internship", source="The Trackr", deadline=later, tech_feed=True),
    ])
    row = client.row("old")
    # one row for the programme, under its own link and with the date the Trackr now states
    assert row["url"] == own == f"{PAGE}#{quote(role, safe='')}"
    assert row["deadline"] == later and row["duplicate_of"] is None
    assert [r for r in client.rows if r["role"] == role] == [row]
    # the other programme on the page is a new row, not a second listing of this one
    assert results == [False, True] and client.by_url(other)["duplicate_of"] is None
    assert [j["url"] for j in ctx.new_jobs] == [other]
    # and the next run is a plain refresh
    run(client, [job(own, role=role, source="The Trackr", deadline=later, tech_feed=True)])
    assert len(client.rows) == 2


def test_a_link_move_leaves_a_verified_row_where_it_is():
    role = "Software Engineering Industrial Placement"
    client = StatefulClient([stored(id="old", role=role, url=PAGE, verified_at=VERIFIED, archived=True,
                                    last_scraped_at=seen_days_ago(20))])
    run(client, [job(trackr.own_link(PAGE, role, shared=True), role=role, source="The Trackr", tech_feed=True)])
    assert client.row("old")["url"] == PAGE


def test_one_adzuna_advert_is_one_row_whatever_its_tracking_part():
    first = "https://www.adzuna.co.uk/jobs/land/ad/5012345678?se=abc&utm_medium=api&utm_source=x&v=1"
    again = "https://www.adzuna.co.uk/jobs/land/ad/5012345678?se=zzz&utm_medium=api&utm_source=x&v=2"
    assert adzuna.stable_link(first) == adzuna.stable_link(again) == "https://www.adzuna.co.uk/jobs/land/ad/5012345678"
    client = StatefulClient([])
    for _ in range(3):
        run(client, [job(adzuna.stable_link(first), source="Adzuna"), job(adzuna.stable_link(again), source="Adzuna")])
    assert len(client.rows) == 1


def test_an_adzuna_row_stored_with_its_tracking_part_moves_to_the_plain_link():
    old = "https://www.adzuna.co.uk/jobs/land/ad/5012345678?se=abc&utm_medium=api"
    client = StatefulClient([stored(id="old", url=old, source="Adzuna", last_scraped_at=seen_days_ago(1))])
    run(client, [job(adzuna.stable_link(old), source="Adzuna")])
    assert len(client.rows) == 1 and client.row("old")["url"] == "https://www.adzuna.co.uk/jobs/land/ad/5012345678"
    # a different advert for the same title is still a second listing, not a moved link
    assert db._same_listing("https://www.adzuna.co.uk/jobs/land/ad/1", "https://www.adzuna.co.uk/jobs/land/ad/2") is False


def test_a_source_whose_link_changes_every_run_stores_one_second_listing(monkeypatch):
    client = StatefulClient([stored(id="kept", url=DIRECT, last_scraped_at=seen_days_ago(1))])
    checked = []
    monkeypatch.setattr(db, "is_url_alive", lambda url: checked.append(url) or True)
    for visit in range(1, 6):
        run(client, [job(f"https://uk.linkedin.com/jobs/view/software-intern-at-acme-{visit}", source="LinkedIn")])
    seconds = [r for r in client.rows if r["duplicate_of"] == "kept"]
    assert len(client.rows) == 2 and len(seconds) == 1
    # and no liveness check is spent on the later reposts
    assert len(checked) == 1
    # another source still gets its own second listing
    run(client, [job(BOARD, source="Gradcracker")])
    assert len([r for r in client.rows if r["duplicate_of"] == "kept"]) == 2
    # the kept row stayed fresh throughout
    assert client.row("kept")["last_scraped_at"] > seen_days_ago(1)


def test_a_more_direct_link_still_replaces_a_board_link_for_a_source_that_has_a_second_listing():
    client = StatefulClient([
        stored(id="kept", url=BOARD, source="Gradcracker", last_scraped_at=seen_days_ago(1)),
        stored(id="second", url=OTHER_BOARD, source="Greenhouse", duplicate_of="kept", last_scraped_at=seen_days_ago(1)),
    ])
    run(client, [job(DIRECT)])
    assert client.row("kept")["url"] == DIRECT


def test_the_alert_carries_the_link_the_row_ends_the_run_with():
    client = StatefulClient([])
    ctx, results = run(client, [job(BOARD, source="Gradcracker"), job(DIRECT)])
    assert results == [True, False]
    assert client.shown[0]["url"] == DIRECT
    assert [(j["url"], j["source"]) for j in ctx.new_jobs] == [(DIRECT, "Greenhouse")]


# ─── a row archived by hand ─────────────────────────────────────────────────

def test_a_row_archived_by_hand_gains_no_visible_twin_from_another_board():
    client = StatefulClient([stored(id="hidden", url=DIRECT, archived=True, last_scraped_at=seen_days_ago(1))])
    ctx, results = run(client, [job(BOARD, source="Gradcracker")])
    assert results == [False] and len(client.rows) == 1 and client.shown == []
    assert ctx.new_jobs == []


# ─── links ──────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("link", ["javascript:alert(1)", "/jobs/12", "//acme.example/jobs/1", "data:text/html,x", "mailto:a@b.example"])
def test_a_link_that_is_not_a_web_address_is_never_stored(link):
    client = StatefulClient([])
    ctx, results = run(client, [job(link)])
    assert results == [False] and client.rows == []
    assert ctx.gate_rejects == {"not a web link": 1}


def test_a_listing_with_no_link_is_still_stored():
    client = StatefulClient([])
    _, results = run(client, [job("")])
    assert results == [True] and client.rows[0]["url"] is None


def test_an_unverified_rows_own_link_is_its_own_listing_even_when_a_verified_row_recorded_it():
    employer = "https://boards.greenhouse.io/acme/jobs/77"
    client = StatefulClient([
        stored(id="a", url=BOARD, source="Gradcracker", verified_at=VERIFIED, employer_url=employer,
               last_scraped_at=seen_days_ago(20)),
        stored(id="b", url=employer, role="Software Engineering Intern", location="Leeds",
               last_scraped_at=seen_days_ago(20)),
    ])
    run(client, [job(employer, role="Software Engineering Intern", location="London")])
    a, b = client.row("a"), client.row("b")
    # the stored row is refreshed and stamped as itself, so it is not swept as stale while listed
    assert b["archived"] is False and b["location"] == "London, UK" and b["last_scraped_at"] > seen_days_ago(1)
    # and the verified row counts as seen through the same listing, with nothing else changed
    assert a["last_scraped_at"] > seen_days_ago(1) and a["url"] == BOARD and a["source"] == "Gradcracker"


# ─── rows the scraper did not find ──────────────────────────────────────────

@pytest.fixture(autouse=True)
def _outside_boards(monkeypatch):
    monkeypatch.setenv("OUTSIDE_SOURCES", "Careers Board, Campus Jobs")


OUTSIDE = ["Careers Board", "Campus Jobs", "campus jobs", "agent:placements", "import:csv", "Agent:verifier", "IMPORT:board"]


@pytest.mark.parametrize("source", OUTSIDE)
def test_a_row_from_outside_the_scraper_is_never_archived_as_stale(source):
    client = StatefulClient([stored(id="outside", source=source, last_scraped_at=seen_days_ago(90),
                                    deadline=days_from_now(20))])
    run(client, [])
    assert client.row("outside")["archived"] is False


@pytest.mark.parametrize("source", OUTSIDE)
def test_a_row_from_outside_the_scraper_is_archived_once_its_deadline_has_passed(source):
    client = StatefulClient([stored(id="outside", source=source, last_scraped_at=None, deadline=days_from_now(-1))])
    run(client, [])
    assert client.row("outside")["archived"] is True


def test_a_row_from_outside_the_scraper_with_no_deadline_is_never_swept():
    client = StatefulClient([
        stored(id="never-seen", source="import:csv", last_scraped_at=None, deadline=None),
        stored(id="found-closed", url=BOARD, role="Data Intern", source="agent:verifier", advert_open=False,
               last_scraped_at=seen_days_ago(40), deadline=None),
    ])
    run(client, [])
    assert [r["archived"] for r in client.rows] == [False, False]


@pytest.mark.parametrize("source", ["Greenhouse", "", None, "Company careers site", "Campus Jobs Extra", "importer", "agents"])
def test_a_scraper_row_unseen_for_two_weeks_is_still_archived(source):
    client = StatefulClient([
        stored(id="stale", source=source, last_scraped_at=seen_days_ago(15)),
        stored(id="fresh", url=BOARD, role="Data Intern", source=source, last_scraped_at=seen_days_ago(13)),
    ])
    run(client, [])
    assert client.row("stale")["archived"] is True and client.row("fresh")["archived"] is False


def test_a_verified_row_is_archived_on_its_deadline_not_on_its_last_sighting():
    client = StatefulClient([
        stored(id="unseen", verified_at=VERIFIED, last_scraped_at=seen_days_ago(200), deadline=days_from_now(1)),
        stored(id="unseen-open-ended", url=BOARD, role="Data Intern", verified_at=VERIFIED,
               last_scraped_at=None, deadline=None),
        stored(id="seen-today", url=OTHER_BOARD, role="Chip Intern", verified_at=VERIFIED,
               last_scraped_at=seen_days_ago(0), deadline=days_from_now(-1)),
        stored(id="closes-today", url=NEW_LINK, role="Test Intern", verified_at=VERIFIED,
               last_scraped_at=seen_days_ago(200), deadline=days_from_now(0)),
    ])
    run(client, [])
    assert {r["id"]: r["archived"] for r in client.rows} == {
        "unseen": False, "unseen-open-ended": False, "seen-today": True, "closes-today": False,
    }


def test_an_unverified_row_found_closed_is_archived_while_a_board_still_lists_it():
    client = StatefulClient([stored(id="shut", advert_open=False, last_scraped_at=seen_days_ago(1))])
    run(client, [job()])
    assert client.row("shut")["archived"] is True
    # and it is not brought back by the next sighting
    run(client, [job()])
    assert client.row("shut")["archived"] is True


def test_the_sweep_reads_every_page_of_candidates():
    rows = [stored(id=f"r{i:04d}", url=f"https://acme.example/jobs/{i}", role=f"Software Intern {i}",
                   last_scraped_at=seen_days_ago(30)) for i in range(1205)]
    rows[7]["source"] = "Campus Jobs"
    client = StatefulClient(rows)
    ctx = RunContext.bare()
    ctx.supabase = client
    db.archive_stale(ctx)
    assert sum(1 for r in client.rows if r["archived"]) == 1204
    assert client.row("r0007")["archived"] is False


def test_a_refresh_never_relabels_a_row_from_outside_the_scraper():
    client = StatefulClient([stored(id="outside", source="import:board", location="Leeds",
                                    last_scraped_at=seen_days_ago(40))])
    run(client, [job(location="London")])
    row = client.row("outside")
    # what the board states is still refreshed; the label that keeps it out of the stale sweep is not
    assert row["source"] == "import:board" and row["location"] == "London, UK"
    # so it is still safe a month after the board drops it
    row["last_scraped_at"] = seen_days_ago(40)
    run(client, [])
    assert client.row("outside")["archived"] is False


def test_a_better_link_never_relabels_a_row_from_outside_the_scraper():
    client = StatefulClient([stored(id="outside", url=BOARD, source="Careers Board", last_scraped_at=seen_days_ago(1))])
    run(client, [job(DIRECT)])
    row = client.row("outside")
    assert row["url"] == DIRECT and row["source"] == "Careers Board"


def test_a_row_the_preload_missed_is_not_relabelled():
    client = StatefulClient([stored(id="outside", source="import:csv", location="Leeds")])
    ctx = RunContext.bare()
    ctx.supabase = client
    # no pre-load: the insert hits the unique link and falls back to a refresh of an unknown row
    assert db.insert_job(ctx, job(location="London")) is False
    assert client.row("outside")["source"] == "import:csv" and client.row("outside")["location"] == "London, UK"


def test_is_outside_source():
    assert all(db.is_outside_source(s) for s in OUTSIDE + [" Campus Jobs ", "agent:", "import:"])
    assert not any(db.is_outside_source(s) for s in ["", None, "Reed", "Campus Jobs Extra", "agent", "important", "The Trackr"])
