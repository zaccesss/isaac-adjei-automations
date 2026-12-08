"""The Job shape that flows into the database layer."""
from dataclasses import asdict, dataclass


@dataclass
class Job:
    """One scraped role as insert_job consumes it.

    The sources still build plain dicts today; this dataclass types that contract in
    one place (and backs the tests) so a field cannot drift silently. description is
    the advert text: it feeds the AI enrichment and is stored, capped, with the row.
    event_date is the day an event or spring week runs. dept_names, tech_feed and
    cap_key are hints for insert_job and are never stored: the departments a source
    accepted the role through, whether the feed lists technology programmes only and
    the name the row counts against in config.MAX_NEW_PER_SOURCE.
    """

    company: str
    role: str
    type: str = "Internship"
    url: str = ""
    location: str = ""
    deadline: "str | None" = None
    opening_date: "str | None" = None
    last_year_opening: "str | None" = None
    housing_location: "str | None" = None
    salary_range: str = ""
    work_mode: str = ""
    source: str = ""
    sponsors_visa: "bool | str | None" = None
    category: "str | None" = None
    cv_required: "str | None" = None
    cover_letter_required: "bool | str | None" = None
    written_answers: "str | None" = None
    notes: str = ""
    description: str = ""
    event_date: "str | None" = None
    dept_names: "list[str] | None" = None
    tech_feed: bool = False
    cap_key: "str | None" = None

    def to_dict(self) -> dict:
        return asdict(self)
