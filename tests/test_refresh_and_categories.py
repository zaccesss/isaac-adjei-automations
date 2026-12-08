# what a refresh may and may not rewrite, the category a new row is filed under, rows that reappear
# after being archived and the browser job's seen stamp.
import pytest

from scraper import ai, config, db, filters, runner
from scraper.context import RunContext
from scraper.sources import company_sites

from .fakes import FakeClient, StatefulClient, days_from_now, seen_days_ago, stored

DIRECT = "https://acme.example/jobs/1"
# the dashboard's category tabs (CATEGORIES on its applications page), copied here on purpose: this test
# is what fails when the two lists drift
DASHBOARD_TABS = [
    "FAANG+", "Accessibility", "Software Engineering", "Data Science", "AI and Machine Learning",
    "DevOps and Infrastructure", "Embedded", "Hardware", "Quant Developer", "Tech Consulting",
    "Cyber Security", "Other Engineering", "Startups", "IT", "Miscellaneous",
]


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    monkeypatch.setattr(db, "is_url_alive", lambda url: True)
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


# ─── categories ─────────────────────────────────────────────────────────────

def test_the_category_lists_match_each_other_and_the_dashboard():
    # everything but the dashboard's own bucket for an unknown value
    assert list(filters.CATEGORIES) == [tab for tab in DASHBOARD_TABS if tab != "Miscellaneous"]
    assert ai.AI_CATEGORIES == set(filters.CATEGORIES)
    assert {"Startups", "Other Engineering"} <= ai.AI_CATEGORIES
    for name in filters.CATEGORIES:
        assert f'"{name}"' in ai.CATEGORY_PROMPT_LIST
        assert f'"{name}"' in ai._build_ai_prompt("advert", "role", "company")


def test_detect_category_answers_from_the_same_list_and_reaches_every_name():
    samples = {
        "FAANG+": ("Google", "Software Engineering Intern"),
        "Accessibility": ("AbilityNet", "Digital Accessibility Placement"),
        "Software Engineering": ("Acme", "Software Engineering Intern"),
        "Data Science": ("Acme", "Data Analyst Placement"),
        "AI and Machine Learning": ("Acme", "Machine Learning Intern"),
        "DevOps and Infrastructure": ("Acme", "Cloud Engineer Intern"),
        "Embedded": ("Acme", "Embedded Firmware Intern"),
        "Hardware": ("Acme", "Electronics Design Placement"),
        "Quant Developer": ("Optiver", "Trading Intern"),
        "Tech Consulting": ("Acme", "Technology Consultant Graduate"),
        "Cyber Security": ("Acme", "Cyber Security Intern"),
        "Other Engineering": ("Acme", "Mechanical Engineering Placement"),
        "Startups": ("Acme", "Founders Intern at a Startup"),
        "IT": ("Acme", "IT Support Placement"),
    }
    assert set(samples) == set(filters.CATEGORIES)
    for expected, (company, role) in samples.items():
        assert filters.detect_category(company, role) == expected, role


def test_the_validator_accepts_other_engineering_and_startups():
    assert ai._validate_ai({"category": "Other Engineering"}) == {"category": "Other Engineering"}
    assert ai._validate_ai({"category": "Startups"}) == {"category": "Startups"}
    assert ai._validate_ai({"category": "Miscellaneous"}) == {}


def test_the_category_read_from_the_advert_is_kept_at_insert(monkeypatch):
    # the model read the advert and chose Hardware; the title rule alone would say Software Engineering
    monkeypatch.setattr(db, "_ai_fill", lambda ctx, j: j.__setitem__("category", "Hardware"))
    ctx = loaded([])
    assert db.insert_job(ctx, job(description="x" * 200)) is True
    assert ctx.supabase.of("insert")[0].payload["category"] == "Hardware"


def test_a_category_that_is_not_a_tab_falls_back_to_the_title_rule(monkeypatch):
    monkeypatch.setattr(db, "_ai_fill", lambda ctx, j: j.__setitem__("category", "Wizardry"))
    ctx = loaded([])
    db.insert_job(ctx, job(role="Embedded Firmware Intern", description="x" * 200))
    assert ctx.supabase.of("insert")[0].payload["category"] == "Embedded"


def test_the_model_is_only_asked_about_a_genuinely_new_role(monkeypatch):
    asked = []
    monkeypatch.setattr(db, "_ai_fill", lambda ctx, j: asked.append(j["url"]))
    ctx = loaded([stored()])
    db.insert_job(ctx, job(description="x" * 200))  # known link: a refresh
    db.insert_job(ctx, job(url="https://www.gradcracker.com/hub/1/a/x/2/y", source="Gradcracker", description="x" * 200))  # second listing
    assert asked == []
    db.insert_job(ctx, job(company="Beta", url="https://beta.example/9", description="x" * 200))
    assert asked == ["https://beta.example/9"]


# ─── refresh ────────────────────────────────────────────────────────────────

def test_a_refresh_leaves_every_judgement_field_that_is_already_stored():
    ctx = loaded([stored(category="Hardware", cv_required="No", cover_letter_required="Optional")])
    db.insert_job(ctx, job(
        role="Software Intern", location="Leeds", category="Software Engineering", cv_required="Yes",
        cover_letter_required=True, sponsors_visa=True, salary_range="£99,000", work_mode="Remote",
        deadline="2027-09-09", opening_date="2026-11-11", description="the advert text " * 20,
    ))
    patch = ctx.supabase.of("update")[0].payload
    for field in ("category", "cv_required", "cover_letter_required", "sponsors_visa", "salary_range",
                  "work_mode", "deadline", "opening_date"):
        assert field in db.JUDGEMENT_FIELDS and field not in patch, field
    # what the source itself states is still refreshed
    assert patch["location"] == "Leeds, UK" and patch["source"] == "Greenhouse" and "last_scraped_at" in patch
    assert patch["description"].startswith("the advert text")


def test_a_refresh_fills_a_judgement_field_only_while_it_is_empty():
    ctx = loaded([stored(category=None, salary_range="", cv_required="No")])
    db.insert_job(ctx, job(salary_range="£30,000", description="the advert text " * 20))
    patch = ctx.supabase.of("update")[0].payload
    assert patch["category"] == "Software Engineering" and patch["salary_range"] == "£30,000"
    assert "cv_required" not in patch


def test_a_source_with_no_advert_text_still_moves_its_own_dates():
    # no description means no model ever read this row: its dates are the board's own
    ctx = loaded([stored(source="The Trackr")])
    db.insert_job(ctx, job(source="The Trackr", deadline="2027-04-30", opening_date="2026-12-01", salary_range="£1"))
    patch = ctx.supabase.of("update")[0].payload
    assert patch["deadline"] == "2027-04-30" and patch["opening_date"] == "2026-12-01"
    assert "salary_range" not in patch and "category" not in patch


def test_a_refresh_applies_to_scraped_rows_only():
    ctx = loaded([stored(status="applied")])
    assert db.insert_job(ctx, job(location="Leeds")) is False
    assert ctx.supabase.writes == []
    assert DIRECT in ctx.seen_urls
    # and for a row the pre-load did not describe, the database filter does the same job
    ctx = loaded([stored()])
    db.insert_job(ctx, job(location="Leeds"))
    assert ctx.supabase.of("update")[0].has("eq", "status", "scraped")


def test_a_second_link_never_changes_a_progressed_row():
    board = "https://www.gradcracker.com/hub/1/acme/work-placement-internship/9/x"
    ctx = loaded([stored(url=board, status="interview", source="Gradcracker")])
    assert db.insert_job(ctx, job()) is False
    assert ctx.supabase.writes == []
    assert board in ctx.seen_urls


def test_cv_required_is_stored_as_a_label_never_a_bool():
    ctx = loaded([])
    db.insert_job(ctx, job(cv_required=True))
    assert ctx.supabase.of("insert")[0].payload["cv_required"] == "Yes"


# ─── department roles ───────────────────────────────────────────────────────

def test_a_role_accepted_through_its_department_is_not_a_full_time_job():
    depts = ["University Recruiting"]
    assert filters.is_relevant("Software Engineer", "Acme", "London", depts)
    assert filters.resolve_type("Software Engineer", dept_names=depts) == "Graduate"
    assert filters.resolve_type("Software Engineer", dept_names=["Internships"]) == "Internship"
    assert filters.resolve_type("Software Engineer", dept_names=["Industrial Placement"]) == "Industrial Placement"
    # without the department it is what it always was
    assert filters.resolve_type("Software Engineer") == "Full-time Job"
    # a senior title is never a student role, whatever the department
    assert filters.resolve_type("Senior Software Engineer", dept_names=depts) == "Full-time Job"

    ctx = loaded([])
    arriving = job(role="Software Engineer", type=filters.resolve_type("Software Engineer", dept_names=depts), dept_names=depts)
    assert db.insert_job(ctx, arriving) is True
    assert ctx.supabase.of("insert")[0].payload["type"] == "Graduate"
    # a student role, so it is in the alert like any other
    assert ctx.new_jobs == [arriving]


def test_an_untitled_role_with_no_student_department_is_still_full_time():
    ctx = loaded([])
    db.insert_job(ctx, job(role="Software Engineer", dept_names=["Engineering"]))
    assert ctx.supabase.of("insert")[0].payload["type"] == "Full-time Job"


# ─── company sites ──────────────────────────────────────────────────────────

ARM_XML = """<urlset>
<url><loc>https://careers.arm.com/job/cambridge/graduate-ml-software-engineer/33099/1</loc></url>
<url><loc>https://careers.arm.com/job/cambridge/gpu-compiler-intern/33099/2</loc></url>
</urlset>"""


def test_company_site_rows_carry_a_source_and_stored_ones_are_stamped(monkeypatch):
    class Reply:
        status_code = 200
        content = ARM_XML.encode()

    monkeypatch.setattr(company_sites.SESSION, "get", lambda *a, **k: Reply())
    known = "https://careers.arm.com/job/cambridge/gpu-compiler-intern/33099/2"
    ctx = loaded([stored(company="ARM", role="GPU Compiler Intern", url=known)])
    assert company_sites.scrape_arm_sitemap(ctx) == 1
    inserted = ctx.supabase.of("insert")[0].payload
    assert inserted["source"] == company_sites.SOURCE == "Company careers site"
    # the role already stored is counted as seen today, so it does not go stale while still listed
    assert known in ctx.seen_urls


# ─── archived rows that are listed again ────────────────────────────────────

def test_a_role_archived_as_stale_is_unarchived_when_it_is_listed_again():
    # the table is real enough to apply each write, since the refresh stamps the row as seen before
    # the unarchive pass runs: a pass that asked the database which rows had gone unseen found none
    client = StatefulClient([stored(archived=True, last_scraped_at=seen_days_ago(30))])
    ctx = RunContext.bare()
    ctx.supabase = client
    db.load_existing_keys(ctx)
    db.insert_job(ctx, job())
    db.refresh_seen_timestamps(ctx)
    row = client.row("row-1")
    assert row["archived"] is False
    assert row["last_scraped_at"] > seen_days_ago(1)
    unarchive = [u for u in client.of("update") if u.payload == {"archived": False}][0]
    assert unarchive.has("in", "id", ["row-1"])
    assert unarchive.has("eq", "status", "scraped") and unarchive.has("eq", "archived", True)
    # and only while its deadline has not passed
    expression = [f[2] for f in unarchive.filters if f[0] == "or"][0]
    assert expression.startswith("deadline.is.null,deadline.gte.")


def test_a_role_archived_by_hand_while_still_listed_stays_archived():
    client = StatefulClient([stored(archived=True, last_scraped_at=seen_days_ago(1))])
    ctx = RunContext.bare()
    ctx.supabase = client
    db.load_existing_keys(ctx)
    db.insert_job(ctx, job())
    db.refresh_seen_timestamps(ctx)
    assert client.row("row-1")["archived"] is True
    assert [u for u in client.of("update") if "archived" in u.payload] == []


def test_a_role_past_its_deadline_stays_archived_when_it_is_listed_again():
    client = StatefulClient([stored(archived=True, last_scraped_at=seen_days_ago(30), deadline=days_from_now(-3))])
    ctx = RunContext.bare()
    ctx.supabase = client
    db.load_existing_keys(ctx)
    db.insert_job(ctx, job())
    db.refresh_seen_timestamps(ctx)
    assert client.row("row-1")["archived"] is True


def test_nothing_is_unarchived_when_no_seen_row_was_archived():
    ctx = loaded([stored()])
    db.insert_job(ctx, job())
    db.refresh_seen_timestamps(ctx)
    assert [u for u in ctx.supabase.of("update") if "archived" in u.payload] == []


# ─── the browser job ────────────────────────────────────────────────────────

@pytest.mark.parametrize("mode, archives", [("browser", False), ("api", True), ("all", True)])
def test_both_jobs_stamp_what_they_saw_and_one_archives(monkeypatch, mode, archives):
    calls = []
    monkeypatch.setattr(config, "SCRAPER_MODE", mode)
    monkeypatch.setattr(runner, "SOURCES", [])
    monkeypatch.setattr(runner.RunContext, "create", classmethod(lambda cls: RunContext.bare()))
    monkeypatch.setattr(runner.db, "load_existing_keys", lambda ctx: None)
    monkeypatch.setattr(runner.db, "refresh_seen_timestamps", lambda ctx: calls.append("stamp"))
    monkeypatch.setattr(runner.db, "archive_stale", lambda ctx: calls.append("archive"))
    monkeypatch.setattr(runner.stats, "write_summary", lambda ctx: None)
    runner.main()
    assert calls == (["stamp", "archive"] if archives else ["stamp"])
