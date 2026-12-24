"""voting-rules-engine slice 4: what the database adds to a meeting's facts (engagement, published ESG facts, nominees, peer
pay) and what a backtest leaves out of it. Uses the F-meeting of test_stewardship_voting_api."""

# ruff: noqa: F811  (the fixtures are imported from test_stewardship_voting_api and used by name)
from __future__ import annotations

from types import SimpleNamespace

import pytest
from sqlalchemy import text

from arp.db.session import transaction
from arp.domains.stewardiq import vote_backtest, vote_context, vote_store
from arp.stewardship import voting, voting_rules
from tests.test_stewardship_voting_api import CU1, DSN, db, head_db, seed_facts  # noqa: F401

pytestmark = pytest.mark.skipif(not DSN, reason="ARP_TEST_POSTGRES_DSN not set -- opt-in Postgres integration test")
CAROL = "Elect Director Carl Dahl"  # the board chair of F-facts


def dsn(db) -> str:
    return db.url.render_as_string(hide_password=False)


@pytest.fixture(autouse=True)
def clean(db):
    yield
    sql(
        db,
        "DELETE FROM stw_transitions; DELETE FROM stw_commitments; DELETE FROM stw_engagements; DELETE FROM vote_governance_facts; DELETE FROM vote_decisions WHERE item_id LIKE 'P%'; DELETE FROM vote_items WHERE meeting_id LIKE 'P%'; DELETE FROM vote_meetings WHERE meeting_id LIKE 'P%'; DELETE FROM stw_companies WHERE company_id LIKE 'PEER%'; DELETE FROM companies WHERE id::text LIKE 'd2d2d2d2%'",
    )


def sql(db, statement, **values):
    with db.begin() as conn:
        conn.execute(text(statement), values)


def second_meeting(db, day="2026-05-14"):
    """M2: the same company a year later, with the director items of M1."""
    sql(
        db,
        "INSERT INTO vote_meetings (meeting_id, source, company_id, company_uuid, issuer_name, meeting_date) VALUES ('M2', 't', 'TC1', :c, 'Test Corp', :d)",
        c=CU1,
        d=f"{day}T00:00:00+00",
    )
    for n, who in ((1, "Anna Berg"), (2, "Carl Dahl")):
        sql(
            db,
            "INSERT INTO vote_items (item_id, source, meeting_id, item_number, description, categories, proponent) VALUES (:i, 't', 'M2', :n, :d, '{\"DIRECTOR ELECTIONS\"}', 'issuer')",
            i=f"M2-{n}",
            n=str(n),
            d=f"Elect Director {who}",
        )
    sql(
        db,
        "INSERT INTO vote_governance_facts (fact_id, meeting_id, director_name, fact_key, value_text, grounded, source, created_by) VALUES ('f_r', 'M2', 'Carl Dahl', 'roles', 'board_chair', true, 'extraction', 't')",
    )


def context_of(db, meeting_id):
    with transaction(dsn(db)) as s:
        return vote_store.meeting_context(s, vote_store._meeting(s, meeting_id))


def entry(db, meeting_id, context, rule_id):
    """The trace entry of a starter rule for the election of Carl Dahl, the board chair of F-facts."""
    with transaction(dsn(db)) as s:
        facts = vote_store._facts(s, meeting_id)
    item = voting_rules.Item(CAROL, ["DIRECTOR ELECTIONS"], "issuer")
    result = voting_rules.evaluate_item(voting_rules.starter(), item, facts, context)
    return {t.get("rule_id"): t for t in result.evaluation.trace}[rule_id]


def published(monkeypatch, valid_from):
    """One ESG fact `test.net_zero` = false, valid from a day; the registry answers as `facts_as_of` does."""
    monkeypatch.setitem(voting.CATALOGUE["net_zero_target"], "published_field_ids", ["test.net_zero"])

    def stand_in(store, as_of, *, issuer_key=None, field_id=None):
        ok = issuer_key == CU1 and field_id == "test.net_zero" and as_of >= valid_from
        return [SimpleNamespace(value=False, period_end="2025-12-31", valid_from=valid_from)] if ok else []

    monkeypatch.setattr(vote_context, "facts_as_of", stand_in)


def test_published_esg_facts_are_read_as_of_the_meeting_date(db, monkeypatch):  # AC-43a
    seed_facts()
    second_meeting(db)
    published(monkeypatch, "2026-01-01")
    assert context_of(db, "M1").esg == {}
    assert context_of(db, "M2").esg == {"net_zero_target": False}
    assert entry(db, "M1", context_of(db, "M1"), "climate.targets")["outcome"] == "missing"
    assert entry(db, "M2", context_of(db, "M2"), "climate.targets")["outcome"] == "fired"


def test_without_a_mapping_the_esg_facts_are_missing(db):
    assert context_of(db, "M1").esg == {}


def test_a_company_without_an_open_engagement_has_no_missed_commitments(db):  # AC-51b
    seed_facts()
    context = context_of(db, "M1")
    assert (context.missed_commitments, context.months_without_progress) == (0, 0)
    assert entry(db, "M1", context, "climate.laggard_accountability")["outcome"] == "passed"
    assert entry(db, "M1", context, "climate.targets")["outcome"] == "missing"  # the ESG facts are still not there


def test_missed_commitments_and_months_without_progress(db):
    sql(
        db,
        "INSERT INTO stw_engagements (engagement_id, source, company_id, started_at, status) VALUES ('E1', 't', 'TC1', '2024-01-15T00:00:00+00', 'open')",
    )
    sql(
        db,
        "INSERT INTO stw_engagements (engagement_id, source, company_id, started_at, status) VALUES ('E2', 't', 'TC1', '2025-01-01T00:00:00+00', 'open')",
    )
    for cid, status, target in (
        ("C1", "open", "2025-03-01"),
        ("C2", "open", "2025-06-01"),
        ("C3", "verified", "2025-02-01"),
        ("C4", "open", None),
        ("C5", "open", "2025-05-14"),  # due on the meeting day: not missed yet
    ):
        sql(
            db,
            "INSERT INTO stw_commitments (commitment_id, source, engagement_id, text, status, target_date) VALUES (:i, 't', 'E1', 'x', :s, :t)",
            i=cid,
            s=status,
            t=target,
        )
    assert context_of(db, "M1").months_without_progress == 15  # 15 Jan 2024 to 14 May 2025: 15 full months
    sql(
        db,
        "INSERT INTO stw_transitions (transition_id, source, engagement_id, kind, stage, changed_at) VALUES ('T1', 't', 'E1', 'milestone', 'm', '2025-02-20T00:00:00+00')",
    )
    sql(
        db,
        "INSERT INTO stw_transitions (transition_id, source, engagement_id, kind, stage, changed_at) VALUES ('T2', 't', 'E1', 'escalation', 'e', '2025-05-01T00:00:00+00')",
    )
    context = context_of(db, "M1")
    assert (context.missed_commitments, context.months_without_progress) == (
        1,
        2,
    )  # C1 is due before 14 May 2025, C2 is not; 20 Feb to 14 May


def test_a_meeting_with_only_the_registry_company_finds_engagement_sector_and_peers(db):
    """The demo meetings have `company_uuid` and no `company_id`: engagement, sector and sector peers are found through the registry."""
    sql(db, "UPDATE vote_meetings SET company_id = NULL WHERE meeting_id = 'M1'")
    sql(db, "UPDATE companies SET sector = 'Utilities' WHERE id = :c", c=CU1)
    sql(db, "INSERT INTO stw_engagements (engagement_id, source, company_id, company_uuid, started_at, status) VALUES ('E9', 't', 'TC1', :c, '2024-01-15T00:00:00+00', 'stalled')", c=CU1)
    sql(db, "INSERT INTO stw_commitments (commitment_id, source, engagement_id, text, status, target_date) VALUES ('C9', 't', 'E9', 'x', 'open', '2025-03-01')")
    sql(db, "INSERT INTO vote_governance_facts (fact_id, meeting_id, fact_key, value_num, grounded, source, created_by, fiscal_period) VALUES ('fown', 'M1', 'ceo_total_pay', 15, true, 'extraction', 't', 'FY2025')")
    peers = [("2025-05-01", 10, True), ("2025-05-01", 20, True), ("2025-05-14", 30, True), ("2025-11-01", 40, True), ("2025-05-01", 50, False)]
    for n, (day, pay, grounded) in enumerate(peers):
        uuid = f"d2d2d2d2-0000-4000-8000-00000000000{n}"
        sql(db, "INSERT INTO companies (id, name, sector) VALUES (:u, :n, 'Utilities')", u=uuid, n=f"Peer {n}")
        sql(db, "INSERT INTO vote_meetings (meeting_id, source, company_uuid, issuer_name, meeting_date) VALUES (:m, 't', :u, :n, :d)", m=f"P{n}", u=uuid, n=f"Peer {n}", d=f"{day}T00:00:00+00")
        sql(db, "INSERT INTO vote_governance_facts (fact_id, meeting_id, fact_key, value_num, grounded, source, created_by, fiscal_period) VALUES (:f, :m, 'ceo_total_pay', :v, :g, 'extraction', 't', 'FY2025')", f=f"fp{n}", m=f"P{n}", v=pay, g=grounded)
    sql(db, "INSERT INTO companies (id, name, sector) VALUES ('d2d2d2d2-0000-4000-8000-0000000000ff', 'Bank', 'Financials')")
    sql(db, "INSERT INTO vote_meetings (meeting_id, source, company_uuid, issuer_name, meeting_date) VALUES ('P9', 't', 'd2d2d2d2-0000-4000-8000-0000000000ff', 'Bank', '2025-05-01T00:00:00+00')")
    sql(db, "INSERT INTO vote_governance_facts (fact_id, meeting_id, fact_key, value_num, grounded, source, created_by, fiscal_period) VALUES ('fp9', 'P9', 'ceo_total_pay', 5, true, 'extraction', 't', 'FY2025')")
    context = context_of(db, "M1")
    assert context.sector == "Utilities"
    assert (context.missed_commitments, context.months_without_progress) == (1, 15)  # a stalled engagement is open; 15 Jan 2024 to 14 May 2025
    # the peers met on or before 14 May 2025, are grounded and in the sector; the later meeting and the bank are left out
    assert {p: sorted(v) for p, v in context.peer_pay.items()} == {"FY2025": [10, 20, 30]}


def test_the_engagement_of_another_company_is_not_this_companys(db):
    """Engagement, escalation and missed commitments are found through `company_id` or `company_uuid`, and only for this company."""
    other = "d2d2d2d2-0000-4000-8000-0000000000aa"
    sql(db, "INSERT INTO companies (id, name, sector) VALUES (:u, 'Other', 'Utilities')", u=other)
    sql(db, "INSERT INTO stw_companies (company_id, source, name, company_uuid) VALUES ('PEERE', 't', 'Other', :u)", u=other)
    sql(db, "INSERT INTO stw_engagements (engagement_id, source, company_id, company_uuid, started_at, status, escalation_stage) VALUES ('E8', 't', 'PEERE', :u, '2024-01-15T00:00:00+00', 'open', 'public_statement')", u=other)
    sql(db, "INSERT INTO stw_commitments (commitment_id, source, engagement_id, text, status, target_date) VALUES ('C8', 't', 'E8', 'x', 'open', '2025-03-01')")
    context = context_of(db, "M1")
    assert (context.escalating, context.missed_commitments, context.months_without_progress) == (False, 0, 0)
    sql(db, "UPDATE vote_meetings SET company_id = NULL WHERE meeting_id = 'M1'")  # as the demo meetings: only the registry company
    sql(db, "INSERT INTO stw_engagements (engagement_id, source, company_id, company_uuid, started_at, status, escalation_stage) VALUES ('E7', 't', 'TC1', :c, '2025-01-15T00:00:00+00', 'open', 'public_statement')", c=CU1)
    context = context_of(db, "M1")
    assert (context.escalating, context.missed_commitments, context.months_without_progress) == (True, 0, 3)  # E7 only: 15 Jan to 14 May 2025


def test_a_backtest_reads_no_engagement_facts(db):
    seed_facts()
    content = voting_rules.starter()
    for rule_id, key in (("missed.rule", "missed_commitments"), ("months.rule", "months_without_progress")):
        content["rules"].append({"rule_id": rule_id, "issue_id": "board.responsiveness", "level": "constraint", "kinds": ["director_election"],
                                 "fires_if": {"fact": key, "op": ">", "value": 0}, "result": "against", "rationale": "x"})  # fmt: skip
    sql(
        db,
        "INSERT INTO stw_engagements (engagement_id, source, company_id, started_at, status) VALUES ('E1', 't', 'TC1', '2024-01-15T00:00:00+00', 'open')",
    )
    sql(db, "INSERT INTO stw_commitments (commitment_id, source, engagement_id, text, status, target_date) VALUES ('C1', 't', 'E1', 'x', 'open', '2025-03-01')")
    assert (context_of(db, "M1").months_without_progress, context_of(db, "M1").missed_commitments) == (15, 1)
    with transaction(dsn(db)) as s:
        rows = vote_backtest.evaluate_rows(s, [2025], content, None, "npx", None)
    laggard = next(r for r in rows if r["item_id"] == "M1-2")
    assert "climate.laggard_accountability" not in laggard["rule_ids"]
    assert all("missed.rule" not in r["rule_ids"] and "months.rule" not in r["rule_ids"] for r in rows) and next(r for r in rows if r["item_id"] == "M1-1")["new"] != "against"  # no look-ahead


def test_the_nominees_are_the_directors_of_the_election_items(db):
    with transaction(dsn(db)) as s:
        assert vote_context.nominees(s, "M1") == ("Anna Berg", "Carl Dahl")


def test_peer_pay_counts_the_other_companies_of_the_sector_for_the_same_period(db):
    peers = [("Utilities", "FY2025", 10), ("Utilities", "FY2025", 20), ("Utilities", "FY2024", 99), ("Financials", "FY2025", 30)]
    for n, (sector, period, pay) in enumerate(peers):
        sql(
            db,
            "INSERT INTO stw_companies (company_id, source, name, sector) VALUES (:c, 't', :n, :s)",
            c=f"PEER{n}",
            n=f"Peer {n}",
            s=sector,
        )
        sql(
            db,
            "INSERT INTO vote_meetings (meeting_id, source, company_id, issuer_name, meeting_date) VALUES (:m, 't', :c, :n, '2025-05-01T00:00:00+00')",
            m=f"P{n}",
            c=f"PEER{n}",
            n=f"Peer {n}",
        )
        sql(
            db,
            "INSERT INTO vote_governance_facts (fact_id, meeting_id, fact_key, value_num, grounded, source, created_by, fiscal_period) VALUES (:f, :m, 'ceo_total_pay', :v, true, 'extraction', 't', :p)",
            f=f"fp{n}",
            m=f"P{n}",
            v=pay,
            p=period,
        )
    sql(
        db,
        "INSERT INTO vote_governance_facts (fact_id, meeting_id, fact_key, value_num, grounded, source, created_by, fiscal_period) VALUES ('fown', 'M1', 'ceo_total_pay', 15, true, 'extraction', 't', 'FY2025')",
    )
    with transaction(dsn(db)) as s:
        meeting = vote_store._meeting(s, "M1")
        assert {p: sorted(v) for p, v in vote_context.peer_pay(s, meeting, "Utilities").items()} == {"FY2025": [10, 20]}
        assert vote_context.peer_pay(s, meeting, None) == {}


def own_votes(db, year, against_areas=("Elect Director Anna Berg",), source="vds"):
    """An own meeting of the company in `year` with one item per text, each voted against management."""
    meeting = f"P{year}"
    sql(db, "INSERT INTO vote_meetings (meeting_id, source, company_id, company_uuid, issuer_name, meeting_date) VALUES (:m, :s, 'TC1', :c, 'Test Corp', :d)", m=meeting, s=source, c=CU1, d=f"{year}-05-14T00:00:00+00")
    for n, text_ in enumerate(against_areas):
        sql(db, "INSERT INTO vote_items (item_id, source, meeting_id, item_number, description, categories, proponent) VALUES (:i, :s, :m, :n, :d, '{}', 'issuer')", i=f"{meeting}-{n}", s=source, m=meeting, n=str(n), d=text_)
        sql(db, "INSERT INTO vote_decisions (decision_id, source, item_id, vote, against_management) VALUES (:x, :s, :i, 'Against', true)", x=f"{meeting}-{n}-d", s=source, i=f"{meeting}-{n}")


def test_repeat_years_against_counts_the_years_in_a_row_under_one_guideline(db):  # AC-18
    sql(db, "UPDATE vote_meetings SET meeting_date = '2026-05-14T00:00:00+00' WHERE meeting_id = 'M1'")
    with transaction(dsn(db)) as s:
        assert vote_context.repeat_years_against(s, vote_store._meeting(s, "M1")) is None  # no earlier own meeting
    own_votes(db, 2025)
    own_votes(db, 2024)
    own_votes(db, 2023, against_areas=("Approve Executive Compensation",))  # another area: it does not continue the run
    own_votes(db, 2022, against_areas=("Elect Director Anna Berg",), source="t")  # not an own vote
    assert context_of(db, "M1").years_against == 2
