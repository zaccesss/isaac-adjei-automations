# cases derived from the inline comments in jobs/scraper/filters.py: the whole-word intern
# match, the Internal exclusions, the senior-title guard on the department fallback and
# the per-category ordering of infer_type.
from scraper.filters import detect_category, infer_type, is_relevant, is_relevant_job, is_student_role, resolve_type


def test_internal_titles_are_rejected():
    assert not is_student_role("Internal Engineering Lead", None)
    assert not is_student_role("Lead Engineer, Internal Engineering", None)
    assert not is_student_role("Staff PM - Internal AI", None)


def test_international_never_counts_as_intern():
    assert not is_student_role("International Business Manager", None)
    # a real intern word still counts; sales roles stay off the dashboard through the non-tech filter
    assert is_student_role("International Trade Intern", None)
    assert not is_relevant("International Sales Intern", "Acme", "London")


def test_whole_word_intern_matches():
    assert is_student_role("Software Intern", None)
    assert is_student_role("Internship 2026 - Data", None)
    assert not is_student_role("Internally Facing Tools Engineer", None)


def test_placement_and_event_terms_match():
    assert is_student_role("Software Engineer Year in Industry", None)
    assert is_student_role("Engineering Careers Fair", None)


def test_senior_titles_skip_the_department_fallback():
    assert not is_student_role("Staff Engineer", ["University Recruiting"])
    assert not is_student_role("Associate Recruiter", ["Early Talent"])
    assert is_student_role("Software Engineer", ["University Recruiting"])


def test_infer_type_prefers_the_specific_terms():
    assert infer_type("Software Industrial Placement Intern") == "Industrial Placement"
    assert infer_type("Technology Spring Week") == "Spring Week"
    assert infer_type("Technology Graduate Scheme") == "Graduate"
    assert infer_type("Engineering Open Day") == "Event"
    assert infer_type("Data Intern") == "Internship"
    assert infer_type("Senior Software Engineer") == "Full-time Job"
    assert infer_type("Software Role") == "Internship"  # the default


def test_is_relevant_requires_student_tech_and_location():
    assert is_relevant("Software Intern", "Acme", "London")
    assert not is_relevant("Marketing Intern", "Acme", "London")
    # location no longer decides relevance; the gate files a student role abroad instead
    assert is_relevant("Software Intern", "Acme", "New York")
    # the wider engineering disciplines are kept for student roles, filed under Other Engineering
    assert is_relevant("Graduate Civil Engineer", "Acme", "London")
    assert detect_category("Acme", "Graduate Bridge Structures Engineer") == "Other Engineering"
    assert not is_relevant_job("Senior Civil Engineer", "Acme", "London")


def test_whole_word_terms_stop_the_lookalikes():
    # substring matching once let all of these through; each is a real case
    # caught in the July 2026 verification runs.
    assert not is_student_role("Outplacement Consultant", None)
    assert not is_student_role("Replacement Parts Engineer", None)
    assert not is_student_role("Workshop Engineer", None)
    assert not is_student_role("Senior Software Engineer - Networking for AI", None)
    assert not is_relevant("Repair Technician", "Acme", "London")
    assert is_student_role("Technology Coding Workshop", None)


def test_commercial_roles_are_rejected_outright():
    assert not is_relevant("Named Account Executive, Thailand", "Cloudflare", "")
    assert not is_relevant("Business Development Representative - Danish Speaking", "Cloudflare", "")
    assert not is_relevant("Sales Engineer Intern", "Acme", "London")


def test_senior_titles_beat_placement_words_in_typing():
    assert infer_type("Senior Engineer, Placement Supervision") == "Full-time Job"
    assert infer_type("Software Engineer Industrial Placement") == "Industrial Placement"


def test_detect_category_company_first_then_title():
    assert detect_category("Google", "Marketing Intern") == "FAANG+"
    assert detect_category("Optiver", "Software Intern") == "Quant Developer"
    assert detect_category("Acme", "Machine Learning Intern") == "AI and Machine Learning"
    assert detect_category("Acme", "Firmware Engineer Intern") == "Embedded"
    assert detect_category("Acme", "Software Intern") == "Software Engineering"


def test_resolve_type_sends_signal_free_titles_to_jobs():
    # professional titles with no student signal must never keep a student tab,
    # whatever they were stamped with before.
    assert resolve_type("Networking Architect", fallback="Event") == "Full-time Job"
    assert resolve_type("Sr Software Engineer-Networking", fallback="Event") == "Full-time Job"
    assert resolve_type("Python Developer II", fallback="Internship") == "Full-time Job"
    assert resolve_type("Solutions Architect, Networking - Hyperscale", fallback="Event") == "Full-time Job"
    # real student roles and real events keep their meaning.
    assert resolve_type("Software Engineer Industrial Placement") == "Industrial Placement"
    assert resolve_type("Engineering Open Day", fallback="Internship") == "Event"
    assert resolve_type("Aarhus Networking Event for Students", fallback="Internship") == "Event"


def test_non_technical_roles_are_kept_off_whatever_the_title_adds():
    # real titles from the dashboard that slipped through the old broad keywords
    for title in [
        "2027 Human Resources Analyst Summer Internship Programme",
        "Banking, Investment Banking, Summer Analyst 2027",
        "Production Editing Internship 2026",
        "Product - Food Internship",
        "2027 Compliance Analyst Summer Internship Programme",
        "Private Equity Investment Intern, Technology",
        "Product - Supply Chain Internship",
        "Investment Analyst Internship - Information Technology Sector",
        "2027 Risk Analyst Summer Internship Programme",
    ]:
        assert not is_relevant(title, "Acme", "London"), title


def test_categories_follow_the_role():
    assert detect_category("The Opportunity Hub", "Software Development Intern - Banking Technology") == "Software Engineering"
    assert detect_category("Babcock", "Mechanical Engineering Undergraduate Summer Internship") == "Other Engineering"
    assert detect_category("Airbus", "Landing Gear Technical Engineering Intern") == "Other Engineering"
    assert detect_category("BAE Systems", "Undergraduate Software Engineer") == "Software Engineering"
    assert detect_category("Riverlane", "Quantum Error Correction Researcher") != "Quant Developer"
    assert detect_category("Cirrus Logic", "Electronic Engineering Internship") == "Hardware"
    assert detect_category("Amazon", "Security Specialist Intern, Data Centre Security") == "FAANG+"
    assert detect_category("Acme", "Security Specialist Intern, Data Centre Security") == "Cyber Security"
    assert detect_category("Muller", "IT Intern (Infrastructure)") == "IT"


def test_accessibility_student_roles_are_kept():
    assert is_relevant("Accessibility Intern", "GDS")
    assert is_relevant("Inclusive Design Placement", "Nomensa")
    assert is_relevant("Assistive Technology Graduate", "AbilityNet")
    assert not is_relevant("Accessibility Specialist", "GDS")


def test_accessibility_roles_get_their_own_category():
    assert detect_category("Apple", "Web Accessibility Engineer Intern") == "Accessibility"
    assert detect_category("GDS", "Inclusive Design Placement") == "Accessibility"
    assert detect_category("Apple", "Software Engineering Intern") == "FAANG+"


def test_full_time_accessibility_jobs_are_left_out():
    assert not is_relevant_job("Accessibility Specialist", "GDS", "London")
    assert not is_relevant_job("Senior Accessibility Engineer", "Apple", "London")


def test_gender_limited_listings_are_left_out():
    from scraper.filters import is_gender_limited

    assert is_gender_limited("Women in Technology - Women who code - Insight Programme", "HSBC")
    assert is_gender_limited("EVOLVE [27]", "Women in Technology")
    assert is_gender_limited("Girls in Tech Insight Day 2027")
    assert not is_gender_limited("Software Engineering Internship 2027", "HSBC")
    assert not is_relevant("Women in Trading & Technology Insight Programme - 2027 Software Intern", "GSA Capital", "London")
    from scraper.filters import event_is_relevant

    assert not event_is_relevant("Women in Technology Spring Week 2027", "HSBC", True)
    assert event_is_relevant("Technology Spring Week 2027", "HSBC", True)
