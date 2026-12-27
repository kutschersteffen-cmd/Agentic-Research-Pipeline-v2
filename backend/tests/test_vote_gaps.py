"""voting-rules-engine slice 4: the search for missing facts (arp/domains/stewardiq/vote_gaps.py and its log). EDGAR and the
model are replaced by stand-ins. Uses the F-meeting of test_stewardship_voting_api and the CIK fixture of test_vote_facts."""

# ruff: noqa: F811  (the fixtures are imported from the other test files and used by name)
from __future__ import annotations

import asyncio
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import text

from arp.config import get_settings
from arp.domains.stewardiq import vote_facts, vote_gaps, vote_lab
from arp.domains.stewardiq.vote_facts import Read
from arp.ingestion.edgar import FilingSearch, SecFiling
from arp.platform.sec_client import REFUSED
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
    one,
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

    def __init__(self, docs=(), fail=(), lenient=False, votes=()):
        self.docs, self.fail, self.lenient, self.votes = list(docs), tuple(fail), lenient, dict(votes)

    async def search_filings(self, cik, forms, *, filed_from, filed_to, items):
        """`votes`: (form, day) -> the HTML of the 8-K, or None for one that SEC does not give."""
        assert items == ("5.07",)
        if "8-K" in self.fail:
            raise httpx.ConnectError("no route")
        return FilingSearch(truncated=False, filings=[
            SecFiling(accession=day, form=form, filed_at=day, report_date=None, items="5.07", url=f"https://sec.test/{form}/{day}")
            for form, day in sorted(self.votes, key=lambda v: v[1], reverse=True) if form in forms and filed_from <= day <= filed_to])

    async def fetch_html(self, url):
        *_, form, day = url.removeprefix("https://sec.test/").rsplit("/", 1)
        if (html := self.votes[form, day]) is None:
            raise httpx.ConnectError("no route")
        return html

    async def fetch(self, company, doc_types=None, filed_by=None, strict=False):
        if FORMS[doc_types[0]] in self.fail:
            raise httpx.ConnectError("no route")
        found = [
            d
            for d in self.docs
            if d.doc_type == doc_types[0] and (self.lenient or not filed_by or d.published_at[:10] <= filed_by)
        ]
        return found[:1]


def filing(form=DocType.PROXY_DEF14A, day="2025-03-01", body="Test Corp report.", period=""):
    return SourceDocument(
        company_id="x", doc_type=form, title=f"Test Corp {form.value}{period}", source_url="https://sec.test/x", published_at=f"{day}T10:00:00.000Z", full_text=body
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


def fields_of(asked) -> dict:
    """form -> every field the stand-in model was asked for, over all its batches."""
    out: dict = {}
    for form, only in asked:
        out.setdefault(form, set()).update(only or ())
    return out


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
        conn.execute(text("DELETE FROM app_documents WHERE namespace IN ('vote_gaps', 'vote_criteria', 'vote_policy_releases')"))
    yield
    with db.begin() as conn:
        conn.execute(text("DELETE FROM app_documents WHERE namespace IN ('vote_gaps', 'vote_criteria', 'vote_policy_releases')"))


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
    forms = fields_of(asked)
    assert "targets_disclosed" in forms["DEF 14A"] and "qualified_opinion" not in forms["DEF 14A"]
    assert "pay_fiscal_period" in forms["DEF 14A"]  # the period of a key with one is asked for with it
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


# --- what a search may call "not disclosed" (review of PR 912) -------------------------------------------------------------


def both(body="Test Corp report.", **kw):
    return Filings([filing(body=body, **kw), filing(DocType.ANNUAL_REPORT_10K, body=body)])


def test_a_value_with_no_quote_in_the_filing_is_an_error_not_a_disclosure(ready, db, monkeypatch):
    model(monkeypatch, {"DEF 14A": {"targets_disclosed": Read(True, "a quote the filing does not hold")}})
    evaluate()
    log = search(db, both())
    assert results(log)[("targets_disclosed", None)] == "error"
    assert results(log)[("undisclosed_discretion", None)] == "not_found"  # no value at all: not disclosed
    assert trace("M1-3")["pay.disclosure"]["outcome"] == "missing"  # one key is unknown, so nothing is concluded


def test_a_director_spelled_otherwise_than_on_the_ballot_is_an_error(ready, db, monkeypatch):
    with db.begin() as conn:
        conn.execute(text("DELETE FROM vote_governance_facts WHERE fact_key = 'attendance_pct'"))
    body = "Anna M. Berg attended 96 percent of the meetings."
    reads = {"director_1_name": Read("Anna M. Berg", None), "director_1_attendance_pct": Read(96, "attended 96 percent")}
    model(monkeypatch, {"DEF 14A": reads})
    log = search(db, both(body))
    assert results(log)[("attendance_pct", "Anna Berg")] == "error"
    assert results(log)[("attendance_pct", "Carl Dahl")] == "error"  # the model named someone the ballot does not have


def test_a_value_without_a_fiscal_period_is_an_error(ready, db, monkeypatch):
    model(monkeypatch, {"DEF 14A": {"tsr_company_value": Read(150, "tsr 150")}})  # no pay_fiscal_period with it
    log = search(db, both("Test Corp tsr 150."))
    assert results(log)[("tsr_company_value", None)] == "error"


def test_a_listed_filing_that_does_not_download_is_an_error_not_a_disclosure(ready, db, monkeypatch, tmp_path):
    from arp.ingestion import edgar as edgar_module
    from arp.ingestion.edgar import EdgarDocumentSource

    page = "<html><body><p>Test Corp annual report.</p></body></html>"
    real = httpx.AsyncClient  # monkeypatch replaces it on the httpx module itself

    def source(status):
        filed = {"form": ["DEF 14A", "10-K"], "filingDate": ["2025-03-01", "2025-02-20"], "reportDate": ["2025-05-14", "2024-12-31"],
                 "accessionNumber": ["0000123456-25-000001", "0000123456-25-000002"], "primaryDocument": ["p.htm", "k.htm"],
                 "acceptanceDateTime": ["2025-03-01T10:00:00.000Z", "2025-02-20T10:00:00.000Z"]}  # fmt: skip

        def handler(request):
            if "submissions" in request.url.path:
                return httpx.Response(200, json={"filings": {"recent": filed}})
            return httpx.Response(200, text=page) if request.url.path.endswith("k.htm") else httpx.Response(status)

        monkeypatch.setattr(edgar_module.httpx, "AsyncClient", lambda **k: real(transport=httpx.MockTransport(handler), **k))
        return EdgarDocumentSource("test agent", tmp_path / f"cache{status}")

    statements_item(db)  # its keys are in the 10-K
    for status in (429, 403, 503):  # the DEF 14A is listed, its download is refused
        model(monkeypatch, {})
        evaluate()
        voting_gaps.repo(dsn(db)).delete("M1")
        target = vote_lab._target(dsn(db), "M1")
        assert asyncio.run(vote_gaps._fetch(dsn(db), source(status), target, "DEF 14A")).error == (REFUSED if status == 403 else vote_gaps.NO_EDGAR)  # listed, not loaded
        log = search(db, source(status))
        assert results(log)[("targets_disclosed", None)] == "error", status
        assert results(log)[("material_weakness", None)] == "not_found"  # the 10-K loaded and was read
        assert trace("M1-3")["pay.disclosure"]["outcome"] == "missing"


def test_the_proxy_statement_of_an_earlier_year_is_not_this_meetings(ready, db, monkeypatch):
    statements_item(db)
    asked = model(monkeypatch, {"DEF 14A": {"targets_disclosed": Read(True, "targets are disclosed")}})
    old = filing(day="2024-04-01", body="Targets are disclosed.")  # the meeting is on 2025-05-14
    log = search(db, Filings([old, filing(DocType.ANNUAL_REPORT_10K)]))
    assert log["status"] == "done" and results(log)[("targets_disclosed", None)] == "error"
    assert [form for form, _ in asked] == ["10-K"]  # the old statement is not read, so nothing of it is stored
    assert one(db, "SELECT count(*) FROM vote_governance_facts WHERE fact_key = 'targets_disclosed' AND document_id IN "
                   "(SELECT document_id FROM vote_documents WHERE form = 'DEF 14A' AND document_id <> 'D1')") == 0  # fmt: skip
    log = search(db, Filings([filing(DocType.ANNUAL_REPORT_10K)]))  # no proxy statement at all
    assert results(log)[("targets_disclosed", None)] == "error"
    assert trace("M1-3")["pay.disclosure"]["outcome"] != "undisclosed"
    assert not voting_gaps.not_found_in(log) & {("targets_disclosed", None)}


def test_only_the_vote_on_pay_is_read_from_the_8k():  # replaces: a key that lists the 8-K never ends not_found
    read = {form: vote_gaps._Filing(f"D-{form}", form, None) for form in ("DEF 14A", "10-K", "8-K")}
    own = {"own_8k": {"sources": ["8-K"]}}
    assert vote_gaps._leaf("prior_say_on_pay_support_pct", None, read, set(), set()) == "not_found"
    assert vote_gaps._leaf("own_8k", None, read, set(), set(), own) == "error"
    read["8-K"].error = "no route"
    assert vote_gaps._leaf("prior_say_on_pay_support_pct", None, read, set(), set()) == "error"
    assert vote_gaps._leaf("material_weakness", None, read, set(), set()) == "not_found"


SUPPORT = ("prior_say_on_pay_support_pct", None)


def vote_on_pay(yes, no):
    return (f"<html><body><p>Item 5.07 Submission of Matters</p><p>Advisory vote on executive compensation</p><table><tr><td>For</td><td>Against</td></tr>"
            f"<tr><td>{yes}</td><td>{no}</td></tr></table></body></html>")  # fmt: skip


def support_facts(db):
    with db.begin() as conn:
        return [tuple(r) for r in conn.execute(text(
            "SELECT f.value_num, f.grounded, d.form, d.source_url FROM vote_governance_facts f LEFT JOIN vote_documents d USING (document_id)"
            " WHERE f.meeting_id = 'M1' AND f.fact_key = 'prior_say_on_pay_support_pct'"))]


@pytest.fixture
def no_support(ready, db):
    with db.begin() as conn:
        conn.execute(text("DELETE FROM vote_governance_facts WHERE fact_key = 'prior_say_on_pay_support_pct'"))
        return conn.execute(text("SELECT meeting_date FROM vote_meetings WHERE meeting_id = 'M1'")).scalar()


def before(day, days):
    return (day - timedelta(days=days)).date().isoformat()


def ask_again(db, filings):
    voting_gaps.queue(dsn(db), "M1", "analyst1")
    asyncio.run(vote_gaps.run_job(dsn(db), get_settings(), filings, "M1", "analyst1", "analyst", again=SUPPORT))
    return voting_gaps.get(dsn(db), "M1")


@pytest.mark.parametrize(("votes", "status", "support"), [
    ({("8-K", 362): (900, 100)}, "found", 90.0),  # AC-46
    ({("8-K", 362): (900, 100), ("8-K/A", 343): (800, 200)}, "found", 80.0),  # AC-50
    ({("8-K", 362): (900, 100), ("8-K", 343): None}, "found", 90.0),
    ({("8-K", 726): (900, 100), ("8-K", 5): (900, 100)}, "not_found", None),  # AC-48
    ({("8-K", 362): None}, "error", None),  # AC-49
])  # fmt: skip
def test_last_years_vote_on_pay_comes_from_the_8k(no_support, db, monkeypatch, votes, status, support):
    asked = model(monkeypatch, {})
    source = both()
    source.votes = {(form, before(no_support, days)): v and vote_on_pay(*v) for (form, days), v in votes.items()}
    log = ask_again(db, source)
    assert log["status"] == "done" and results(log)[SUPPORT] == status
    facts = support_facts(db)
    assert [(f[0], f[1], f[2]) for f in facts] == ([(support, True, "8-K")] if support else [])
    assert (SUPPORT[0] in fields_of(asked)["DEF 14A"]) == (support is None)


def test_an_unreachable_filing_list_is_an_error_and_a_stored_figure_stays(no_support, db, monkeypatch):  # AC-47
    model(monkeypatch, {"DEF 14A": {SUPPORT[0]: Read(88.0, "88.0% of votes")}})
    source = both("Support was 88.0% of votes.")
    source.fail = ("8-K",)
    assert results(ask_again(db, source))[SUPPORT] == "found"  # the proxy statement states it
    source.fail, source.votes = (), {("8-K", before(no_support, 362)): vote_on_pay(900, 100)}
    ask_again(db, source)
    assert [f[0] for f in support_facts(db)] == [88.0]


@pytest.mark.parametrize("missing", ["filings", "model"])
def test_the_8k_result_stays_when_the_search_fails(no_support, db, monkeypatch, missing):
    model(monkeypatch, fail=("DEF 14A", "10-K") if missing == "model" else ())
    source = both()
    source.fail = ("DEF 14A", "10-K") if missing == "filings" else ()
    source.votes = {("8-K", before(no_support, 362)): vote_on_pay(900, 100)}
    log = ask_again(db, source)
    assert (log["status"], log["error"]) == ("failed", vote_gaps.NO_EDGAR if missing == "filings" else vote_gaps.NO_MODEL)
    assert results(log)[SUPPORT] == "found" and [f[0] for f in support_facts(db)] == [90.0]


def test_the_8k_alone_is_enough_when_nothing_else_is_asked_for(no_support, db, monkeypatch):
    monkeypatch.setattr(vote_gaps, "wanted", lambda *_: [SUPPORT])
    source = both()
    source.fail, source.votes = ("DEF 14A", "10-K"), {("8-K", before(no_support, 362)): vote_on_pay(900, 100)}
    log = ask_again(db, source)
    assert log["status"] == "done" and results(log) == {SUPPORT: "found"}


def test_an_empty_8k_is_passed_over(no_support, db, monkeypatch):
    model(monkeypatch, {})
    source = both()
    source.votes = {("8-K", before(no_support, 343)): "", ("8-K", before(no_support, 362)): vote_on_pay(900, 100)}
    assert results(ask_again(db, source))[SUPPORT] == "found"


def test_a_search_asks_for_the_inputs_of_a_computed_fact(ready, db, monkeypatch):
    with db.begin() as conn:
        conn.execute(text("DELETE FROM vote_governance_facts WHERE fact_key IN ('tsr_company_value', 'tsr_peer_value')"))
    asked = model(monkeypatch, {})
    log = search(db, both())
    assert {"tsr_company_value", "tsr_peer_value"} <= fields_of(asked)["DEF 14A"]
    assert results(log)[("tsr_gap_pct", None)] == "not_found"  # inputs read, none stated: the gap is not disclosed


def test_the_facts_of_a_batch_stay_when_a_later_batch_fails(ready, db, monkeypatch):
    monkeypatch.setattr(vote_gaps, "BATCH", 1)
    calls = []

    async def fake(text, title, company_name, settings, form="DEF 14A", only=None):
        calls.append(only)
        if len(calls) > 1:
            raise RuntimeError("no model")
        return {"targets_disclosed": Read(True, "targets are disclosed")}

    monkeypatch.setattr(vote_facts, "read_document", fake)
    log = search(db, both("Targets are disclosed."))
    assert len(calls) > 2 and log["status"] == "done"
    assert results(log)[("targets_disclosed", None)] == "found"
    assert results(log)[("undisclosed_discretion", None)] == "error"  # its batch failed


def test_the_search_is_evaluated_as_the_user_who_started_it(ready, db, monkeypatch):
    statements_item(db)
    evaluate()
    model(monkeypatch, {"10-K": {"qualified_opinion": Read(True, "The opinion is qualified")}})
    search(db, both("The opinion is qualified."), user="approver1", role="approver")
    assert items()["M1-8"]["recommendation"]["evaluated_by"] == "approver1"


def test_a_backtest_does_not_use_what_a_search_did_not_find(ready, db, monkeypatch):
    from arp.db.session import transaction
    from arp.domains.stewardiq import vote_backtest
    from arp.stewardship import voting_rules

    model(monkeypatch, {})
    evaluate()
    search(db, both())
    entry = trace("M1-3")["pay.disclosure"]
    assert entry["outcome"] == "undisclosed"
    with transaction(dsn(db)) as s:
        rows = vote_backtest.evaluate_rows(s, [2025], voting_rules.starter(), None, "npx", None)
    assert entry["rule_id"] not in next(r for r in rows if r["item_id"] == "M1-3")["rule_ids"]  # a search is no part of a past vote


def test_a_frozen_meeting_is_refused(ready, db):
    evaluate()
    assert _as("analyst1").post(f"{BASE}/meetings/M1/freeze").status_code == 201
    r = _as("analyst1").post(f"{BASE}/meetings/M1/gaps")
    assert (r.status_code, r.json()["detail"]) == (409, "Meeting is frozen")
    assert voting_gaps.get(dsn(db), "M1") is None


def test_a_search_that_crashes_ends_failed_with_the_reason(ready, db, monkeypatch):
    from arp.runtime import job_handlers

    async def crash(*args, **kwargs):
        raise KeyError("boom")

    monkeypatch.setattr(job_handlers.vote_gaps_job, "run_job", crash)
    voting_gaps.queue(dsn(db), "M1", "analyst1")
    with pytest.raises(KeyError):
        asyncio.run(job_handlers.vote_gap_fill({"meeting_id": "M1", "actor": "analyst1", "role": "analyst", "settings": {}}))
    log = voting_gaps.get(dsn(db), "M1")
    assert (log["status"], log["error"]) == ("failed", "KeyError: 'boom'")


def test_a_search_the_engine_gave_up_ends_failed_and_says_what_to_do(ready, db):
    from arp.runtime import job_handlers

    voting_gaps.queue(dsn(db), "M1", "analyst1")
    job_handlers.vote_gap_fill_gave_up({"meeting_id": "M1", "settings": {}}, "interrupted")
    log = voting_gaps.get(dsn(db), "M1")
    assert (log["status"], log["error"]) == ("failed", "The search was interrupted. Start it again.")


def test_a_search_whose_job_could_not_be_queued_ends_failed(ready, db, monkeypatch):
    from arp.api.routers import stewardship_voting

    def refuse(*args, **kwargs):
        raise OSError("no queue")

    monkeypatch.setattr(stewardship_voting, "enqueue", refuse)
    with pytest.raises(OSError):
        _as("analyst1").post(f"{BASE}/meetings/M1/gaps")
    log = voting_gaps.get(dsn(db), "M1")
    assert (log["status"], log["error"]) == ("failed", "The search could not be started")


# --- follow-ups of the re-check of PR 912 ----------------------------------------------------------------------------------


def test_the_batches_are_read_at_the_same_time_but_not_all_at_once(ready, db, monkeypatch):
    monkeypatch.setattr(vote_gaps, "BATCH", 1)
    monkeypatch.setattr(vote_gaps, "PARALLEL", 3)
    running, most = 0, 0

    async def fake(text, title, company_name, settings, form="DEF 14A", only=None):
        nonlocal running, most
        running += 1
        most = max(most, running)
        await asyncio.sleep(0.01)
        running -= 1
        return {}

    monkeypatch.setattr(vote_facts, "read_document", fake)
    log = search(db, both())
    assert log["status"] == "done" and most == 3


def test_the_names_of_one_batch_are_not_those_of_another(ready, db, monkeypatch):
    with db.begin() as conn:
        conn.execute(text("DELETE FROM vote_governance_facts WHERE fact_key IN ('attendance_pct', 'mandates')"))
    monkeypatch.setattr(vote_gaps, "BATCH", 1)
    first, second = [k for k, _ in vote_gaps.wanted(dsn(db), "M1") if k in ("attendance_pct", "mandates")][:2]
    names = {first: "Anna M. Berg", second: "Anna Berg"}  # the first batch names her otherwise than the ballot; the second must not hide it

    async def fake(text, title, company_name, settings, form="DEF 14A", only=None):
        key = next((k for k in names if f"director_1_{k}" in only), None)
        return {} if key is None else {"director_1_name": Read(names[key], None), f"director_1_{key}": Read(5, "five")}

    monkeypatch.setattr(vote_facts, "read_document", fake)
    log = search(db, both("Anna M. Berg and Anna Berg: five."))
    assert results(log)[(first, "Carl Dahl")] == "error"


def test_a_value_for_a_nominee_who_was_not_asked_leaves_the_others_not_found(ready, db, monkeypatch):
    with db.begin() as conn:
        conn.execute(text("DELETE FROM vote_governance_facts WHERE fact_key = 'attendance_pct' AND director_name = 'Carl Dahl'"))
    reads = {"director_1_name": Read("Anna Berg", None), "director_1_attendance_pct": Read(96, "attended 96 percent")}
    model(monkeypatch, {"DEF 14A": reads})
    log = search(db, both("Anna Berg attended 96 percent."))
    assert results(log)[("attendance_pct", "Carl Dahl")] == "not_found"


def test_the_proxy_statement_of_a_special_meeting_is_not_this_meetings(ready, db, monkeypatch):
    statements_item(db)  # a 10-K key, so a search reads one
    model(monkeypatch, {})
    # EDGAR's period of report is the meeting date of the statement, or often the fiscal year end or the filing date
    for period, own in (("2025-06-20", False), ("2025-05-14", True), ("2024-12-31", True), ("2025-04-01", True)):
        voting_gaps.repo(dsn(db)).delete("M1")
        statement = filing(day="2025-04-01", period=f" (period {period})")  # the meeting of the test is on 2025-05-14
        log = search(db, Filings([statement, filing(DocType.ANNUAL_REPORT_10K)]))
        assert results(log)[("targets_disclosed", None)] == ("not_found" if own else "error"), period


def test_a_computed_key_with_one_input_found_is_not_found_and_a_stored_input_is_not_asked_again(ready, db, monkeypatch):
    reads = {"tsr_company_value": Read(150, "tsr 150"), "pay_fiscal_period": Read("FY2025", "fiscal 2025")}
    asked = model(monkeypatch, {"DEF 14A": reads})
    log = search(db, both("Test Corp tsr 150 fiscal 2025."))
    assert results(log)[("tsr_company_value", None)] == "found"
    assert results(log)[("tsr_gap_pct", None)] == "not_found"  # the peer value was not found
    asked.clear()
    search(db, both("Test Corp tsr 150 fiscal 2025."))
    assert {"tsr_company_value", "tsr_peer_value"} & fields_of(asked)["DEF 14A"] == {"tsr_peer_value"}


def test_each_form_is_read_with_its_own_schema(ready, db, monkeypatch):
    statements_item(db)
    asked = model(monkeypatch, {})
    search(db, both())
    for form, fields in fields_of(asked).items():
        assert fields and fields <= {f.field_id for f in vote_facts.voting_schema(form).fields}, form
    assert "qualified_opinion" in fields_of(asked)["10-K"]


def test_an_own_criterion_of_a_filing_joins_the_search_when_a_shown_policy_reads_it(ready, db, monkeypatch):  # AC-35
    from tests.test_voting_builder_api import ENV_RULE, criterion, own_policy

    key = criterion("Climate expertise", source="filing", form="10-K", question="Does the board have climate expertise?").json()["key"]
    own_policy({**ENV_RULE, "fires_if": {"fact": key, "op": "==", "value": True}})  # an own policy that is shown, not the active one
    asked = []

    def answer(quote):
        async def fake(text, title, company_name, settings, form="DEF 14A", only=None, own=None):
            asked.append((form, only, sorted(own or ())))
            return {key: Read(True, quote)} if form == "10-K" and key in (only or ()) else {}

        monkeypatch.setattr(vote_facts, "read_document", fake)

    body = "The board has climate expertise."
    answer(body)
    log = search(db, Filings([filing(DocType.ANNUAL_REPORT_10K, body=body)]))
    assert results(log)[(key, None)] == "found" and asked[0][2] == [key]
    assert any(f["fact_key"] == key and f["grounded"] and f["source"] == "extraction" for f in _as("viewer1").get(f"{BASE}/meetings/M1").json()["facts"])
    with db.begin() as conn:
        conn.execute(text("DELETE FROM vote_governance_facts WHERE fact_key = :k"), {"k": key})
        conn.execute(text("DELETE FROM app_documents WHERE namespace = 'vote_gaps'"))
    answer("The board has no such expertise.")  # a quote that the filing does not contain
    log = search(db, Filings([filing(DocType.ANNUAL_REPORT_10K, body=body)]))
    assert log["status"] == "done" and results(log)[(key, None)] == "error"
    assert not any(f["fact_key"] == key and f["grounded"] for f in _as("viewer1").get(f"{BASE}/meetings/M1").json()["facts"])
