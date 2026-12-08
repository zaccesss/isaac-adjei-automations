# the same role on two boards: one row is kept and shown, the more direct link becomes its link and the
# other listing is stored with duplicate_of pointing at the kept row, never as a second new job.
import pytest

from scraper import config, db
from scraper.context import RunContext

from .fakes import FakeClient, stored

BOARD = "https://www.gradcracker.com/hub/1/acme/work-placement-internship/9/software-intern"
OTHER_BOARD = "https://www.brightnetwork.co.uk/graduate-jobs/acme/software-intern"
DIRECT = "https://acme.example/jobs/1"


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    monkeypatch.setattr(db, "is_url_alive", lambda url: True)
    monkeypatch.setattr(db, "_ai_fill", lambda ctx, job: None)
    monkeypatch.setattr(config, "DRY_RUN", False)


def loaded(rows):
    ctx = RunContext.bare()
    ctx.supabase = FakeClient(rows)
    db.load_existing_keys(ctx)
    ctx.supabase.statements.clear()
    return ctx


def job(url, source="Greenhouse", **extra):
    base = {"company": "Acme", "role": "Software Intern", "type": "Internship", "location": "London",
            "source": source, "url": url, "deadline": None}
    base.update(extra)
    return base


def test_board_links_rank_below_an_employers_own_link():
    assert db.url_rank(DIRECT) == 2
    assert db.url_rank(BOARD) == db.url_rank(OTHER_BOARD) == 1
    # RateMyPlacement's listings moved to higherin.com: still a board
    assert db.url_rank("https://higherin.com/jobs/45221/g-research/spring-insight") == 1


def test_a_less_direct_second_listing_is_stored_against_the_kept_row():
    ctx = loaded([stored(id="kept", url=DIRECT)])
    assert db.insert_job(ctx, job(BOARD, source="Gradcracker")) is False
    assert ctx.supabase.of("update") == []
    second = ctx.supabase.of("insert")[0].payload
    assert second["url"] == BOARD and second["duplicate_of"] == "kept"
    assert second["archived"] is False and second["source"] == "Gradcracker"
    # never alerted or counted as a new job
    assert ctx.new_jobs == []
    # the kept row keeps its link and both listings count as seen today
    assert ctx.url_by_bare_key[db.dedupe_key("Acme", "Software Intern", "")] == DIRECT
    assert ctx.seen_urls == {DIRECT, BOARD}


def test_a_more_direct_link_moves_onto_the_kept_row_and_the_old_one_becomes_the_second_listing():
    ctx = loaded([stored(id="kept", url=BOARD, source="Gradcracker")])
    assert db.insert_job(ctx, job(DIRECT)) is False
    moved = ctx.supabase.of("update")[0]
    assert moved.payload == {"url": DIRECT, "source": "Greenhouse"}
    assert moved.has("eq", "id", "kept")
    second = ctx.supabase.of("insert")[0]
    assert second.payload["url"] == BOARD and second.payload["duplicate_of"] == "kept"
    assert second.payload["source"] == "Gradcracker" and second.payload["archived"] is False
    # the kept row changes first: two rows cannot hold the same link
    assert ctx.supabase.statements.index(moved) < ctx.supabase.statements.index(second)
    assert ctx.url_by_bare_key[db.dedupe_key("Acme", "Software Intern", "")] == DIRECT
    assert ctx.new_jobs == []


def test_an_equal_link_is_a_second_listing_too():
    ctx = loaded([stored(id="kept", url=BOARD, source="Gradcracker")])
    db.insert_job(ctx, job(OTHER_BOARD, source="Bright Network"))
    assert ctx.supabase.of("update") == []
    assert ctx.supabase.of("insert")[0].payload["duplicate_of"] == "kept"


def test_nothing_is_stored_when_the_kept_row_was_not_updated():
    # verified or progressed since the pre-load: the database matched no row
    ctx = loaded([stored(id="kept", url=BOARD, source="Gradcracker")])
    ctx.supabase.update_data = []
    assert db.insert_job(ctx, job(DIRECT)) is False
    assert ctx.supabase.of("insert") == []
    assert ctx.seen_urls == {BOARD}


def test_a_second_listing_is_stored_once_and_keeps_the_kept_row_fresh():
    ctx = loaded([stored(id="kept", url=DIRECT)])
    db.insert_job(ctx, job(BOARD, source="Gradcracker"))
    db.insert_job(ctx, job(BOARD, source="Gradcracker"))
    assert len(ctx.supabase.of("insert")) == 1

    # the next day the board still lists it but the employer's own feed was not read: the second
    # listing's sighting keeps the kept row from going stale
    tomorrow = loaded([stored(id="kept", url=DIRECT), stored(id="second", url=BOARD, duplicate_of="kept", source="Gradcracker")])
    assert db.insert_job(tomorrow, job(BOARD, source="Gradcracker")) is False
    assert tomorrow.supabase.of("insert") == []
    assert tomorrow.seen_ids == {"kept"} and BOARD in tomorrow.seen_urls


def test_a_stored_second_listing_never_stands_in_for_the_kept_row():
    ctx = loaded([stored(id="second", url=DIRECT, duplicate_of="kept"), stored(id="kept", url=BOARD, source="Gradcracker")])
    assert ctx.url_by_bare_key[db.dedupe_key("Acme", "Software Intern", "")] == BOARD


def test_a_dry_run_reports_the_second_listing_and_writes_nothing(monkeypatch):
    monkeypatch.setattr(config, "DRY_RUN", True)
    ctx = loaded([stored(id="kept", url=BOARD, source="Gradcracker")])
    assert db.insert_job(ctx, job(DIRECT)) is False
    assert ctx.supabase.writes == []
    assert ctx.dry_run_actions == [("upgrade-url", "Acme", "Software Intern"), ("duplicate", "Acme", "Software Intern")]


def test_a_failed_insert_of_the_second_listing_does_not_stop_the_run():
    ctx = loaded([stored(id="kept", url=DIRECT)])
    ctx.supabase.insert_error = Exception("timeout")
    assert db.insert_job(ctx, job(BOARD, source="Gradcracker")) is False
    assert DIRECT in ctx.seen_urls


def test_a_second_listing_does_not_carry_a_second_copy_of_the_advert():
    ctx = loaded([stored(id="kept", url=DIRECT)])
    db.insert_job(ctx, job(BOARD, source="Gradcracker", description="the advert text " * 50))
    assert ctx.supabase.of("insert")[0].payload["description"] is None
