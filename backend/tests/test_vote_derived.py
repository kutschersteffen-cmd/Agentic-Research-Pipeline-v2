"""six-severe-ux-findings slice 6: what ARP has read is not "Not found". Chair and CEO from the quote of a grounded roles fact (AC-52 to AC-56)
and the CEO's pay as Argus read it (AC-57, AC-58, AC-71, AC-72). Uses the meeting of test_stewardship_voting_api."""

# ruff: noqa: F811  (the fixtures are imported from the other test files and used by name)
from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import text

import arp.db.models as m
from arp.db.session import transaction
from arp.domains.stewardiq import vote_derived
from tests.test_stewardship_voting_api import BASE, CU1, DSN, _as, activate_starter, db, head_db, seed_facts  # noqa: F401
from tests.test_vote_gaps import dsn

pytestmark = pytest.mark.skipif(not DSN, reason="ARP_TEST_POSTGRES_DSN not set -- opt-in Postgres integration test")
COMBINED = "Mr. Topalian currently serves in the combined positions of Chair of the Board and CEO"


@pytest.mark.parametrize("quote, said", [  # AC-52, AC-53, AC-54
    (COMBINED, True),
    ("Mr. Kinder has served as Executive Chairman of the Board since June 2015", False),
    ("The roles of Chair and CEO are separate", False),
    ("She was Chair and CEO until 2024", False),
    ("The roles of Chair and CEO are held by different people", False),
    ("Vice Chairman and CEO", False),
    ("Lead Chair and CEO", False),
    ("Chairman, President and Chief Executive Officer", True),
    ("CHAIRMAN & CEO", True),
    ("Mr. Smith is not the Chairman and CEO", False),
    (None, False),
])
def test_a_quote_says_chair_and_ceo_are_one_person(quote, said):
    assert vote_derived.says_combined(quote) is said


def chair(quote, fact_id="F-chair", value_text="board_chair,audit_committee_member"):
    return {"fact_id": fact_id, "fact_key": "roles", "grounded": True, "director_name": "Carl Dahl", "value_text": value_text, "value_bool": None, "quote": quote}


def test_a_stored_fact_wins_and_a_derived_one_names_its_fact():  # AC-55
    stored = {"fact_id": "F-s", "fact_key": "chair_ceo_combined", "grounded": True, "director_name": None, "value_bool": False, "quote": "x"}
    assert vote_derived.chair_ceo([chair(COMBINED), stored]) == (False, None)
    assert vote_derived.chair_ceo([chair(COMBINED)]) == (True, "F-chair")
    assert vote_derived.chair_ceo([chair(COMBINED, value_text="audit_committee_member")]) == (None, None)
    assert vote_derived.chair_ceo([chair(COMBINED, "old"), chair("Chair and CEO are separate", "new")]) == (True, "old")


def test_months_before_keeps_the_day_inside_the_month():
    assert vote_derived._months_before(date(2026, 5, 14), 15) == date(2025, 2, 14)
    assert vote_derived._months_before(date(2026, 5, 31), 15) == date(2025, 2, 28)


# --- the CEO's pay as Argus read it ------------------------------------------------------------------------------


def pay(d, period, *, status=m.FactStatus.PENDING_REVIEW, value=14_945_471.0, role="ceo", basis="object:executive:jane-doe", run="run_x", review=True, bare=False):
    """A pay fact and a role fact of one person for one period, with the review item the pay is decided in."""
    with transaction(dsn(d)) as s:
        if s.get(m.Run, run) is None:
            s.add(m.Run(run_id=run, run_type="extraction", status=m.RunStatus.COMPLETED))
        for field_id, kind in (("fp_exec_total_pay", "currency_amount"), ("fp_exec_role", "enum")):
            if s.get(m.Field, field_id) is None:
                s.add(m.Field(field_id=field_id, kind=m.FieldKind.EXTRACTED))
                s.flush()
                s.add(m.FieldDefinition(field_id=field_id, version=1, name=field_id, data_type=kind, definition="t"))
                s.flush()
        for field_id, v, unit in (("fp_exec_total_pay", value, "USD"), ("fp_exec_role", role, None)):
            same = dict(company_id=CU1, field_id=field_id, period_end=period, basis=basis, value=v, canonical_value=None if bare else v if unit else None,
                        canonical_unit=None if bare else unit)
            obs = m.FieldObservation(**same, field_version=1, source_kind=m.SourceKind.EXTRACTION, value_state=m.ValueState.FOUND, unit="$" if bare and unit else unit)
            s.add(obs)
            s.flush()
            s.add(m.CompanyFact(**same, status=status, observation_id=obs.id))
            if review and field_id == "fp_exec_total_pay":
                item = m.ReviewItem(run_id=run, company_id=CU1, item_key=f"TC1:{field_id}:{period}|{basis}", observation_id=obs.id, payload={})
                s.add(item)


@pytest.fixture
def meeting(db):
    with db.begin() as conn:
        conn.execute(text("UPDATE vote_meetings SET meeting_date = '2026-05-14T00:00:00+00' WHERE meeting_id = 'M1'"))
        conn.execute(text("DELETE FROM review_item_observations; DELETE FROM review_items; DELETE FROM company_facts; DELETE FROM field_observations; DELETE FROM runs"))
    seed_facts()
    yield
    with db.begin() as conn:
        conn.execute(text("DELETE FROM review_item_observations; DELETE FROM review_items; DELETE FROM company_facts; DELETE FROM field_observations; DELETE FROM runs"))


def key_figures(db):
    r = _as("viewer1").get(f"{BASE}/meetings/M1/profile")
    assert r.status_code == 200, r.text
    return r.json()["key_figures"]


def test_a_pay_that_waits_for_review_has_its_run_and_key_but_no_amount(db, meeting):  # AC-57
    assert key_figures(db)["ceo_pay_argus"] is None
    pay(db, date(2025, 12, 31))
    assert key_figures(db)["ceo_pay_argus"] == {"run_id": "run_x", "item_key": "TC1:fp_exec_total_pay:2025-12-31|object:executive:jane-doe", "value": None}


def test_an_approved_pay_shows_its_amount(db, meeting):  # AC-72
    pay(db, date(2025, 12, 31), status=m.FactStatus.APPROVED)
    got = key_figures(db)
    assert got["ceo_pay"] is None and got["ceo_pay_argus"]["value"] == 14_945_471


def test_no_pay_of_argus_when_the_pay_is_old_not_the_ceos_or_of_two_ceos(db, meeting):  # AC-58
    pay(db, date(2024, 12, 31))  # more than 15 months before the meeting
    pay(db, date(2025, 12, 31), role="cfo", basis="object:executive:cfo-person")
    assert key_figures(db)["ceo_pay_argus"] is None
    pay(db, date(2025, 12, 31), basis="object:executive:one")
    assert key_figures(db)["ceo_pay_argus"]["run_id"] == "run_x"
    pay(db, date(2025, 12, 31), basis="object:executive:two")
    assert key_figures(db)["ceo_pay_argus"] is None
    with db.begin() as conn:  # a rejected pay is no longer current
        conn.execute(text("DELETE FROM review_item_observations; DELETE FROM review_items; DELETE FROM company_facts; DELETE FROM field_observations"))
    pay(db, date(2025, 12, 31))
    with db.begin() as conn:
        conn.execute(text("UPDATE company_facts SET valid_to = now() WHERE field_id = 'fp_exec_total_pay'"))
    assert key_figures(db)["ceo_pay_argus"] is None


def test_a_bare_dollar_counts_as_us_dollars_only_for_an_american_company(db, meeting):
    pay(db, date(2025, 12, 31), bare=True, status=m.FactStatus.APPROVED)
    assert key_figures(db)["ceo_pay_argus"]["value"] == 14_945_471  # the company has a proxy statement
    with db.begin() as conn:
        conn.execute(text("UPDATE vote_documents SET form = '10-K'"))
    assert key_figures(db)["ceo_pay_argus"] is None  # no sign that it is American
    with db.begin() as conn:
        conn.execute(text("UPDATE companies SET country = 'US'"))
    assert key_figures(db)["ceo_pay_argus"]["value"] == 14_945_471
    with db.begin() as conn:
        conn.execute(text("UPDATE companies SET country = 'AU'"))
        conn.execute(text("UPDATE vote_documents SET form = 'DEF 14A'"))
    assert key_figures(db)["ceo_pay_argus"] is None  # an Australian dollar is no US dollar, whatever its filing
    with db.begin() as conn:
        conn.execute(text("UPDATE companies SET country = 'US'; UPDATE field_observations SET unit = 'EUR' WHERE field_id = 'fp_exec_total_pay'"))
    assert key_figures(db)["ceo_pay_argus"] is None


def test_a_stored_ceo_pay_leaves_no_argus_pay(db, meeting):
    pay(db, date(2025, 12, 31))
    with db.begin() as conn:
        conn.execute(text("INSERT INTO vote_governance_facts (fact_id, meeting_id, fact_key, value_num, document_id, page, quote, grounded, source, created_by) "
                          "VALUES ('F-pay', 'M1', 'ceo_total_pay', 12000000, 'D1', 3, 'The CEO received $12.0m', true, 'test', 'analyst1')"))
    got = key_figures(db)
    assert got["ceo_pay"] == 12_000_000 and got["ceo_pay_argus"] is None


def test_the_summary_and_the_memo_say_combined_and_in_review_without_an_amount(db):  # AC-71
    seed_facts()
    activate_starter(db)
    with db.begin() as conn:
        conn.execute(text("INSERT INTO vote_governance_facts (fact_id, meeting_id, director_name, fact_key, value_text, document_id, page, quote, grounded, source, created_by) "
                          "VALUES ('F-chair', 'M1', 'Carl Dahl', 'roles', 'board_chair', 'D1', 17, :q, true, 'test', 'analyst1')"), {"q": COMBINED})
    pay(db, date(2024, 12, 31))  # the meeting is on 2025-05-14
    page = _as("viewer1").get(f"{BASE}/meetings/M1/profile").json()
    assert page["key_figures"]["chair_ceo_combined"] is True and page["key_figures"]["chair_ceo_fact_id"] == "F-chair"
    assert "roles are combined" in page["summary"]
    memo = _as("viewer1").get(f"{BASE}/meetings/M1/memo").json()["text"]
    assert "Chair and CEO roles: combined" in memo and "• CEO pay: in review (" in memo and "14,945,471" not in memo and "$14.9m" not in memo
    with db.begin() as conn:
        conn.execute(text("DELETE FROM review_item_observations; DELETE FROM review_items; DELETE FROM company_facts; DELETE FROM field_observations; DELETE FROM runs"))
