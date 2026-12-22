"""voting-rules-engine slice 4: the search for missing facts (arp/domains/stewardiq/vote_gaps.py and its log). EDGAR and the
model are replaced by stand-ins. Uses the F-meeting of test_stewardship_voting_api and the CIK fixture of test_vote_facts."""

# ruff: noqa: F811  (the fixtures are imported from the other test files and used by name)
from __future__ import annotations

import asyncio

import httpx
import pytest
from sqlalchemy import text

from arp.config import get_settings
from arp.domains.stewardiq import vote_facts, vote_gaps
from arp.domains.stewardiq.vote_facts import Read
from arp.schemas.common import DocType, SourceDocument
from arp.stewardship import voting_gaps
from tests.test_stewardship_voting_api import (  # noqa: F401
    BASE,
    DSN,
    _as,
    activate_starter,
    db,
    evaluate,
    head_db,
    items,
    seed_facts,
    trace,
)
from tests.test_vote_facts import identifiers_cleared, with_cik  # noqa: F401

pytestmark = pytest.mark.skipif(not DSN, reason="ARP_TEST_POSTGRES_DSN not set -- opt-in Postgres integration test")
STATEMENTS = "Accept Financial Statements and Statutory Reports"
FORMS = {DocType.PROXY_DEF14A: "DEF 14A", DocType.ANNUAL_REPORT_10K: "10-K"}


def dsn(db) -> str:
    return db.url.render_as_string(hide_password=False)


class Filings:
    """Stands in for EdgarDocumentSource: the documents of a form, or an unreachable SEC for the forms in `fail`. `lenient`
    ignores `filed_by`, as a source that did not leave out the later filings would."""

    def __init__(self, docs=(), fail=(), lenient=False):
        self.docs, self.fail, self.lenient = list(docs), tuple(fail), lenient

    async def fetch(self, company, doc_types=None, filed_by=None):
        if FORMS[doc_types[0]] in self.fail:
            raise httpx.ConnectError("no route")
        found = [
            d
            for d in self.docs
            if d.doc_type == doc_types[0] and (self.lenient or not filed_by or d.published_at[:10] <= filed_by)
        ]
        return found[:1]


def filing(form=DocType.PROXY_DEF14A, day="2025-03-01", body="Test Corp report."):
    return SourceDocument(
        company_id="x", doc_type=form, title=f"Test Corp {form.value}", source_url="https://sec.test/x", published_at=f"{day}T10:00:00.000Z", full_text=body
    )  # fmt: skip


def model(monkeypatch, reads=None, fail=()):
    """Stands in for the extraction: `reads` is form -> {field_id: Read}; the forms in `fail` raise like an unreachable model."""
    asked = []

    async def fake(text, title, company_name, settings, form="DEF 14A", only=None):
        asked.append((form, only))
        if form in fail:
            raise RuntimeError("no model")
        return {k: v for k, v in (reads or {}).get(form, {}).items() if only is None or k in only}

    monkeypatch.setattr(vote_facts, "read_document", fake)
    return asked


def search(db, filings, user="analyst1", role="analyst") -> dict:
    voting_gaps.queue(dsn(db), "M1", user)
    asyncio.run(vote_gaps.run_job(dsn(db), get_settings(), filings, "M1", user, role))
    return voting_gaps.get(dsn(db), "M1")


def results(log) -> dict:
    return {(r["fact_key"], r["director"]): r["status"] for r in log["results"].values()}


def statements_item(db):
    with db.begin() as conn:
        conn.execute(text("INSERT INTO vote_items (item_id, source, meeting_id, item_number, description, categories, proponent) VALUES ('M1-8', 't', 'M1', '8', :d, '{}', 'issuer')"), {"d": STATEMENTS})  # fmt: skip


@pytest.fixture(autouse=True)
def log_cleared(db):
    """The `db` fixture does not clear the logs of the searches."""
    with db.begin() as conn:
        conn.execute(text("DELETE FROM app_documents WHERE namespace = 'vote_gaps'"))
    yield
    with db.begin() as conn:
        conn.execute(text("DELETE FROM app_documents WHERE namespace = 'vote_gaps'"))


@pytest.fixture
def ready(db, with_cik):
    seed_facts()
    activate_starter(db)


def test_a_qualified_opinion_in_the_10k_changes_the_direction(ready, db, monkeypatch):  # AC-49
    statements_item(db)
    evaluate()
    assert items()["M1-8"]["recommendation"]["policy_direction"] == "refer"
    model(monkeypatch, {"10-K": {"qualified_opinion": Read(True, "The opinion is qualified")}})
    log = search(db, Filings([filing(DocType.ANNUAL_REPORT_10K, body="The opinion is qualified.")]))
    assert log["status"] == "done" and results(log)[("qualified_opinion", None)] == "found"
    assert log["results"]["qualified_opinion|"]["documents"] == ["Test Corp 10-K"]
    entry = trace("M1-8")["audit.financial_statements"]
    assert (entry["outcome"], entry["basis"]) == ("fired", "other document")
    assert items()["M1-8"]["recommendation"]["policy_direction"] == "against"


def test_a_10k_filed_after_the_meeting_is_not_stored_or_used(ready, db, monkeypatch):  # AC-50
    statements_item(db)
    asked = model(monkeypatch, {"10-K": {"qualified_opinion": Read(True, "the opinion is qualified")}})
    log = search(db, Filings([filing(DocType.ANNUAL_REPORT_10K, "2025-05-15")], lenient=True))
    assert log["status"] == "failed" and asked == []  # no filing at all: nothing was read
    with db.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM vote_documents WHERE form = '10-K'")).scalar() == 0
        assert conn.execute(text("SELECT count(*) FROM vote_governance_facts WHERE fact_key = 'qualified_opinion'")).scalar() == 0


def test_facts_found_nowhere_are_not_disclosed_and_stay_so(ready, db, monkeypatch):  # AC-51, AC-51a
    model(monkeypatch, {})
    evaluate()
    assert trace("M1-3")["pay.disclosure"]["outcome"] == "missing"
    for _ in range(2):
        log = search(db, Filings([filing(), filing(DocType.ANNUAL_REPORT_10K)]))
        assert results(log)[("targets_disclosed", None)] == results(log)[("undisclosed_discretion", None)] == "not_found"
        entry = trace("M1-3")["pay.disclosure"]
        assert (entry["outcome"], entry["result"], entry["basis"]) == ("undisclosed", "against", "not disclosed")
        assert items()["M1-3"]["recommendation"]["policy_direction"] == "against"


def test_a_failed_reading_is_an_error_and_the_fact_stays_missing(ready, db, monkeypatch):  # AC-52
    statements_item(db)
    model(monkeypatch, {}, fail=("DEF 14A",))
    log = search(db, Filings([filing(), filing(DocType.ANNUAL_REPORT_10K)]))
    assert log["status"] == "done" and results(log)[("targets_disclosed", None)] == "error"
    assert trace("M1-3")["pay.disclosure"]["outcome"] == "missing"


def test_a_search_where_nothing_could_be_fetched_or_read_fails_with_the_reason(
    ready, db, monkeypatch
):  # AC-57 (the backend part)
    model(monkeypatch, {})
    log = search(db, Filings(fail=("DEF 14A", "10-K")))
    assert (log["status"], log["error"]) == ("failed", vote_gaps.NO_EDGAR)
    model(monkeypatch, {}, fail=("DEF 14A", "10-K"))
    log = search(db, Filings([filing(), filing(DocType.ANNUAL_REPORT_10K)]))
    assert (log["status"], log["error"]) == ("failed", vote_gaps.NO_MODEL)


def test_an_approved_recommendation_is_left_alone(ready, db, monkeypatch):  # AC-55
    evaluate()
    rec = items()["M1-3"]["recommendation"]
    assert _as("approver1").post(f"{BASE}/recommendations/{rec['rec_id']}/approve").status_code == 200
    before = items()["M1-3"]["recommendation"]
    model(monkeypatch, {})
    search(db, Filings([filing(), filing(DocType.ANNUAL_REPORT_10K)]))
    assert items()["M1-3"]["recommendation"] == before


def test_a_search_asks_only_for_the_missing_fields_of_each_form(ready, db, monkeypatch):
    statements_item(db)
    asked = model(monkeypatch, {})
    search(db, Filings([filing(), filing(DocType.ANNUAL_REPORT_10K)]))
    forms = dict(asked)
    assert "targets_disclosed" in forms["DEF 14A"] and "qualified_opinion" not in forms["DEF 14A"]
    assert set(forms["10-K"]) <= {"qualified_opinion", "material_weakness", "shares_outstanding", "payout_ratio_pct"}


def test_the_log_keeps_the_keys_a_later_search_does_not_look_for(ready, db, monkeypatch):
    model(monkeypatch, {})
    search(db, Filings([filing()]))
    voting_gaps.record(dsn(db), "M1", {}, [])  # no running search: nothing changes
    voting_gaps.queue(dsn(db), "M1", "analyst1")
    log = voting_gaps.get(dsn(db), "M1")
    assert log["status"] == "queued" and ("targets_disclosed", None) in results(
        log
    )  # the earlier results stay while a search is queued


def test_the_route_refuses_what_a_meeting_cannot_have(db, with_cik):  # AC-53
    r = _as("analyst1").post(f"{BASE}/meetings/M1/gaps")
    assert (r.status_code, r.json()["detail"]) == (409, "The active guidelines have no rules")
    assert _as("viewer1").post(f"{BASE}/meetings/M1/gaps").status_code == 403
    assert _as("analyst1").post(f"{BASE}/meetings/NOPE/gaps").status_code == 404


def test_the_route_refuses_a_missing_cik_a_running_search_and_a_frozen_meeting(db, identifiers_cleared):
    seed_facts()
    activate_starter(db)
    r = _as("analyst1").post(f"{BASE}/meetings/M1/gaps")
    assert (r.status_code, r.json()["detail"]) == (422, "No CIK for Test Corp")
    with db.begin() as conn:
        conn.execute(
            text("INSERT INTO company_identifiers (company_id, scheme, value) VALUES (:c, 'CIK', '123456')"),
            {"c": "c1c1c1c1-0000-4000-8000-000000000001"},
        )
    voting_gaps.queue(dsn(db), "M1", "analyst1")
    r = _as("analyst1").post(f"{BASE}/meetings/M1/gaps")
    assert (r.status_code, r.json()["detail"]) == (409, "A search is already running")
    log = _as("viewer1").get(f"{BASE}/meetings/M1/gaps").json()
    assert (log["status"], log["started_by"], log["results"]) == ("queued", "analyst1", [])


def test_the_route_starts_a_search_whose_log_ends_failed_without_edgar(ready, db, monkeypatch):  # AC-57 (the route)
    from arp.job_runtime.jobs import join_in_process_jobs
    from arp.runtime import job_handlers

    monkeypatch.setattr(job_handlers, "EdgarDocumentSource", lambda *a, **k: Filings(fail=("DEF 14A", "10-K")))
    evaluate()
    before = items()["M1-3"]["recommendation"]
    r = _as("analyst1").post(f"{BASE}/meetings/M1/gaps")
    assert (r.status_code, r.json()) == (202, {"meeting_id": "M1", "status": "queued"})
    join_in_process_jobs()
    log = _as("viewer1").get(f"{BASE}/meetings/M1/gaps").json()
    assert (log["status"], log["error"]) == ("failed", vote_gaps.NO_EDGAR)
    assert items()["M1-3"]["recommendation"] == before
    assert _as("viewer1").get(f"{BASE}/meetings/NOPE/gaps").status_code == 404
