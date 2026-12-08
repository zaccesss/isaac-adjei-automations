"""RunContext carries the per-run state that used to live in module globals."""
import time
from dataclasses import dataclass, field

from . import config


@dataclass
class RunContext:
    """Everything one scrape run mutates, threaded through the call tree.

    seen_urls collects every URL seen this run for the end-of-run freshness stamp;
    existing_urls holds the URLs already in the database at load time so insert_job
    knows whether to insert a new row or refresh the scraper-owned fields of an
    existing one; new_jobs collects the newly inserted student roles for the
    end-of-run Discord alert; ai_calls counts enrichment calls against AI_BUDGET.
    verified_links and verified_keys hold the rows that have been verified, which the
    scraper may only stamp as seen.
    """

    supabase: object
    existing_keys: set = field(default_factory=set)
    existing_urls: set = field(default_factory=set)
    # the best URL already stored per company+role, so a second source carrying
    # the same job under a different link refreshes or upgrades the existing row
    # instead of inserting a lookalike.
    url_by_bare_key: dict = field(default_factory=dict)
    seen_urls: set = field(default_factory=set)
    # rows seen this run that can only be stamped by id: a verified row with no link of its own and
    # the kept row behind a second listing.
    seen_ids: set = field(default_factory=set)
    # what the table holds per stored link: id, status, source, whether it is archived or verified,
    # the row it duplicates and which judgement fields are still empty. insert_job reads this to
    # leave progressed and verified rows alone and to fill a field only when nothing is stored.
    rows_by_url: dict = field(default_factory=dict)
    # the lock: every link (the row's own and the employer's own) and every company+role key of a
    # row that has been verified, each mapped to how that row is stamped as seen. A match here
    # means the listing is only ever stamped, never written.
    verified_links: dict = field(default_factory=dict)
    verified_keys: dict = field(default_factory=dict)
    # the same stored rows by id, for the row a second listing points at and for the unarchive pass.
    rows_by_id: dict = field(default_factory=dict)
    # the sources that already hold a second listing against each kept row (by the kept row's id):
    # a source gets one, so a board whose link for a posting changes per visit cannot add a row a run.
    second_sources: dict = field(default_factory=dict)
    # company+role keys of scraped rows whose advert has closed. The same title under a new link
    # is a new advert, unless the new listing says it has closed as well.
    closed_bare_keys: set = field(default_factory=set)
    # listings that matched a verified row this run and were left alone.
    locked_skips: int = 0
    # whether the table carries the verification columns. Assumed present, so a failed pre-load
    # still filters every write on verified_at; the pre-load clears it only when the database
    # itself says the column does not exist.
    has_lock_columns: bool = True
    new_jobs: list = field(default_factory=list)
    source_stats: list = field(default_factory=list)
    ai_calls: int = 0
    # consecutive availability failures per AI provider; three benches it for the run.
    ai_provider_failures: dict = field(default_factory=dict)
    # the (action, company, role) tuples a SCRAPER_DRY_RUN=1 run would have written.
    dry_run_actions: list = field(default_factory=list)
    gate_rejects: dict = field(default_factory=dict)
    # new rows inserted this run per capped source (config.MAX_NEW_PER_SOURCE).
    new_by_cap: dict = field(default_factory=dict)
    uk_places: set = field(default_factory=set)
    abroad_places: set = field(default_factory=set)
    run_start: float = field(default_factory=time.time)
    budget_seconds: int = field(default_factory=lambda: config.BUDGET_SECONDS)

    @classmethod
    def create(cls) -> "RunContext":
        # a real run needs the database. Fail as early and loudly as the old
        # module-level client creation did when the pair was missing.
        if not config.SUPABASE_URL or not config.SUPABASE_KEY:
            raise KeyError("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY must be set")
        from supabase import create_client

        # the client is shared across all scraper functions rather than
        # re-initialising a new connection for every company.
        return cls(supabase=create_client(config.SUPABASE_URL, config.SUPABASE_KEY))

    @classmethod
    def bare(cls) -> "RunContext":
        # for the SCRAPER_AI_TEST self-test path only: no database is touched.
        return cls(supabase=None)
