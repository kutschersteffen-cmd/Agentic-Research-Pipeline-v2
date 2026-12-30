"""proxy-desk-rules-builder slice 3: loading the filings, the figures of the proxy statement's tags, later filings, the profile, the memo, the
freeze with its facts, the log and the CSV, on a database at head. SEC and the model are replaced by stand-ins; nothing calls a model.
Uses the F-meeting of test_stewardship_voting_api."""

# ruff: noqa: F811  (the fixtures are imported from the other test files and used by name)
from __future__ import annotations

import asyncio
import base64
import csv
import io
import json
import re

import docx
import httpx
import pypdf
import pytest
from sqlalchemy import text

from arp.config import get_settings
from arp.db.session import transaction
from arp.domains.stewardiq import vote_figures, vote_filings, vote_season, vote_store
from arp.domains.stewardiq.vote_facts import Read
from arp.schemas.common import DocType
from tests.test_stewardship_voting_api import (  # noqa: F401
    BASE,
    CU1,
    DSN,
    _as,
    activate_starter,
    db,
    evaluate,
    evaluated,
    head_db,
    items,
    seed_facts,
)
from tests.test_vote_facts import identifiers_cleared, with_cik  # noqa: F401
from tests.test_vote_gaps import Filings, dsn, filing, model

pytestmark = pytest.mark.skipif(not DSN, reason="ARP_TEST_POSTGRES_DSN not set -- opt-in Postgres integration test")
NAMESPACES = "'vote_filings', 'vote_later_filings', 'vote_figures', 'vote_values', 'vote_committees', 'vote_unplaced', 'vote_reviews', 'vote_fact_checks', 'vote_policies_hidden', 'vote_policy_releases', 'vote_gaps', 'vote_criteria'"
REASON = "The pay is not in the table."


def tags(*years: tuple[int, list[float], float, float]) -> str:
    """The HTML of a proxy statement with the tags of its pay-versus-performance table: (year, CEO pay values, company value, peer value)."""
    out = []
    for year, pay, tsr, peer in years:
        out.append(f'<xbrli:context id="c{year}"><xbrli:period><xbrli:startDate>{year}-01-01</xbrli:startDate><xbrli:endDate>{year}-12-31</xbrli:endDate></xbrli:period></xbrli:context>')
        out += [f'<ix:nonFraction name="ecd:PeoTotalCompAmt" contextRef="c{year}" scale="0">{p:,.0f}</ix:nonFraction>' for p in pay]
        out.append(f'<ix:nonFraction name="ecd:TotalShareholderRtnAmt" contextRef="c{year}" scale="0">{tsr:,.0f}</ix:nonFraction>')
        out.append(f'<ix:nonFraction name="ecd:PeerGroupTotalShareholderRtnAmt" contextRef="c{year}" scale="0">{peer:,.0f}</ix:nonFraction>')
    return "<html><body>" + "".join(out) + "</body></html>"


PAY_TABLE = tags((2024, [10_000_000], 150, 120), (2025, [12_000_000], 180, 126))


class Edgar(Filings):
    """The SEC stand-in of test_vote_gaps with the listing, the HTML and the CIK of a ticker; `down` is an SEC that cannot be reached."""

    def __init__(self, docs=None, listing=(), html=PAY_TABLE, down=False, fail=()):
        super().__init__([filing(DocType.PROXY_DEF14A, "2025-03-01"), filing(DocType.ANNUAL_REPORT_10K, "2025-02-15", period=" (period 2024-12-31)")] if docs is None else docs, fail=fail)
        self.listing, self.html, self.down, self.calls = list(listing), html, down, []

    async def fetch(self, company, doc_types=None, filed_by=None, strict=False):
        self.calls.append(("fetch", doc_types[0].value))
        return await super().fetch(company, doc_types, filed_by, strict)

    async def list_filings(self, cik, forms):
        self.calls.append(("list", forms))
        if self.down:
            raise httpx.ConnectError("no route")
        return [r for r in self.listing if r["form"] in forms]

    async def fetch_html(self, url):
        self.calls.append(("html", url))
        return self.html

    async def resolve_cik(self, ticker):
        return "123456" if ticker.upper() == "TST" else None


class Facts:
    """Stands in for XbrlFactSource: the company facts of a company with revenue of 20 and 16 billion."""

    def __init__(self, down=False):
        self.down = down

    async def fetch_company_facts(self, cik):
        if self.down:
            raise httpx.ConnectError("no route")
        usd = lambda *rows: {"units": {"USD": [dict(zip(("start", "end", "val", "fy", "fp", "form", "filed"), r, strict=True)) for r in rows]}}  # noqa: E731
        return {"facts": {"us-gaap": {
            "Revenues": usd(("2024-01-01", "2024-12-31", 20e9, 2024, "FY", "10-K", "2025-02-15"), ("2023-01-01", "2023-12-31", 16e9, 2023, "FY", "10-K", "2024-02-15"),
                            ("2025-01-01", "2025-03-31", 5.5e9, 2025, "Q1", "10-Q", "2025-04-30"), ("2024-01-01", "2024-03-31", 5e9, 2024, "Q1", "10-Q", "2024-04-30")),
            "OperatingIncomeLoss": usd(("2024-01-01", "2024-12-31", 3e9, 2024, "FY", "10-K", "2025-02-15")),
            "NetIncomeLoss": usd(("2024-01-01", "2024-12-31", 2e9, 2024, "FY", "10-K", "2025-02-15"))}}}  # fmt: skip


def quarter_row(day="2025-04-30"):
    return {"accession": "0001-25-000010", "form": "10-Q", "filed_at": day, "items": "", "report_date": "2025-03-31", "url": "https://sec.test/q"}


def eight_k(accession, items, day):
    return {"accession": accession, "form": "8-K", "filed_at": day, "items": items, "report_date": None, "url": f"https://sec.test/{accession}"}


def later_row(accession, form, day):
    return {"accession": accession, "form": form, "filed_at": day, "items": "", "report_date": None, "url": f"https://sec.test/{accession}"}


LISTING = [quarter_row("2025-04-10"), eight_k("A-502", "5.02,9.01", "2025-03-10"), eight_k("A-901", "9.01", "2025-03-12"), later_row("A-DEFA", "DEFA14A", "2025-03-15"),
           eight_k("A-LATE", "5.02", "2025-05-20")]  # fmt: skip


def run(db, edgar, xbrl=None, user="analyst1", role="analyst"):
    vote_filings.queue(dsn(db), "M1", user)
    asyncio.run(vote_filings.run_job(dsn(db), get_settings(), edgar, xbrl or Facts(), "M1", user, role))
    return vote_filings.log_of(dsn(db), "M1")


def post_load(edgar, body, user="analyst1"):
    from arp.api.deps import get_edgar_source
    from arp.api.main import app

    app.dependency_overrides[get_edgar_source] = lambda: edgar
    try:
        return _as(user).post(f"{BASE}/filings/load", json=body)
    finally:
        app.dependency_overrides.pop(get_edgar_source, None)


def later(edgar, method="post", accession="", **json_):
    from arp.api.deps import get_edgar_source
    from arp.api.main import app

    app.dependency_overrides[get_edgar_source] = lambda: edgar
    try:
        path = f"{BASE}/meetings/M1/later-filings" + (f"/{accession}" if accession else "")
        return getattr(_as("analyst1"), method)(path, **({"json": json_} if json_ else {}))
    finally:
        app.dependency_overrides.pop(get_edgar_source, None)


def get(path, user="viewer1"):
    return _as(user).get(f"{BASE}{path}")


@pytest.fixture(autouse=True)
def cleared(db):
    with db.begin() as conn:
        conn.execute(text(f"DELETE FROM app_documents WHERE namespace IN ({NAMESPACES})"))
    yield
    with db.begin() as conn:
        conn.execute(text(f"DELETE FROM app_documents WHERE namespace IN ({NAMESPACES})"))


@pytest.fixture
def ready(db, with_cik):
    with db.begin() as conn:
        conn.execute(text("INSERT INTO company_identifiers (company_id, scheme, value) VALUES (:c, 'TICKER', 'TST')"), {"c": CU1})
    seed_facts()
    activate_starter(db)


@pytest.fixture
def ruled(db):
    seed_facts()
    activate_starter(db)
    evaluate()


@pytest.fixture
def loaded(ready, db, monkeypatch):
    model(monkeypatch)
    assert run(db, Edgar(listing=LISTING))["status"] == "done"


# --- Loading -----------------------------------------------------------------------------------------------------


def test_a_load_by_ticker_runs_the_steps_and_evaluates_the_meeting(ready, db, monkeypatch):  # AC-60
    model(monkeypatch, {"DEF 14A": {"director_1_name": Read("Anna Berg", None)}})
    queued, edgar = [], Edgar(listing=LISTING)
    monkeypatch.setattr("arp.api.routers.stewardship_voting_filings.enqueue", lambda dsn_, kind, params: queued.append((kind, params["meeting_id"])))
    r = post_load(edgar, {"ticker": "tst"})
    assert (r.status_code, r.json()) == (202, {"meeting_id": "M1", "status": "queued"}) and queued == [("vote_filings", "M1")]
    again = post_load(edgar, {"meeting_id": "M1"})  # a load that is queued: 200 with its status, no second job
    assert (again.status_code, again.json()["status"]) == (200, "queued") and len(queued) == 1
    log = asyncio.run(_job(db, edgar))
    assert log["status"] == "done" and all(s["status"] == "done" for s in log["steps"].values())
    assert [d["form"] for d in log["documents"]] == ["DEF 14A", "10-K"] and log["quarter"]["accession"] == "0001-25-000010"
    assert items()["M1-1"]["recommendation"] is not None
    done = post_load(edgar, {"ticker": "TST"})
    assert (done.status_code, done.json()["status"]) == (200, "done") and len(queued) == 1
    shown = get("/meetings/M1/filings").json()
    assert (shown["status"], shown["company"], [d["form"] for d in shown["documents"]]) == ("done", "Test Corp", ["DEF 14A", "10-K"])
    assert get("/filings?status=active").json() == []


async def _job(db, edgar):
    await vote_filings.run_job(dsn(db), get_settings(), edgar, Facts(), "M1", "analyst1", "analyst")
    return vote_filings.log_of(dsn(db), "M1")


def test_an_unknown_ticker_is_a_404_and_a_viewer_may_not_load(ready):  # AC-61
    r = post_load(Edgar(), {"ticker": "ZZZZ"})
    assert (r.status_code, r.json()["detail"]) == (404, "No annual meeting found for ZZZZ. No values are filled in.")
    assert post_load(Edgar(), {"ticker": "TST"}, user="viewer1").status_code == 403
    assert post_load(Edgar(), {}).status_code == 422 and post_load(Edgar(), {"ticker": "TST", "meeting_id": "M1"}).status_code == 422
    assert post_load(Edgar(), {"meeting_id": "nope"}).status_code == 404


def test_a_model_that_cannot_be_reached_fails_one_step_and_a_second_load_runs_only_that_step(ready, db, monkeypatch):  # AC-62, AC-62a
    edgar = Edgar(listing=LISTING)
    asked = model(monkeypatch, fail=("DEF 14A",))
    log = run(db, edgar)
    assert (log["status"], log["steps"]["facts"]["status"], log["steps"]["facts"]["message"]) == ("done", "failed", "The model could not be reached")
    assert {s for s, v in log["steps"].items() if v["status"] == "done"} == {"documents", "figures", "later_filings", "evaluate"}
    assert vote_filings.is_loaded(dsn(db), "M1") is False and vote_figures.get(dsn(db), "M1")["series"] and items()["M1-1"]["recommendation"] is not None
    first = len(edgar.calls)
    model(monkeypatch, {"DEF 14A": {"director_1_name": Read("Anna Berg", None)}})
    log = run(db, edgar)
    assert log["steps"]["facts"]["status"] == "done" and vote_filings.is_loaded(dsn(db), "M1")
    assert len(edgar.calls) == first and len(asked) == 1  # steps 1 to 3 did not run again, and the model was asked once more


def test_two_copies_of_a_meeting_load_the_one_of_our_own_votes(ready, db):  # AC-62b
    with db.begin() as conn:
        conn.execute(text("UPDATE vote_meetings SET source = 'vds' WHERE meeting_id = 'M1'"))
        conn.execute(text("INSERT INTO vote_meetings (meeting_id, source, company_id, company_uuid, issuer_name, meeting_date) SELECT 'M0', 'npx', company_id, company_uuid, issuer_name, meeting_date FROM vote_meetings WHERE meeting_id = 'M1'"))
        conn.execute(text("INSERT INTO vote_items (item_id, source, meeting_id, item_number, description, categories, proponent) VALUES ('M0-1', 'npx', 'M0', '1', 'Elect Anna Berg', '{}', 'issuer')"))
    assert asyncio.run(vote_filings.find_meeting(dsn(db), Edgar(), "TST")) == "M1"
    with db.begin() as conn:
        conn.execute(text("UPDATE vote_meetings SET source = 't' WHERE meeting_id = 'M1'"))
        conn.execute(text("DELETE FROM vote_items WHERE meeting_id = 'M0'"))
        conn.execute(text("DELETE FROM vote_meetings WHERE meeting_id = 'M0'"))


def test_a_meeting_with_facts_read_from_a_filing_counts_as_loaded(ready, db):
    assert vote_filings.is_loaded(dsn(db), "M1") is False
    with db.begin() as conn:
        conn.execute(text("UPDATE vote_governance_facts SET source = 'demo' WHERE meeting_id = 'M1'"))
    assert vote_filings.is_loaded(dsn(db), "M1") is True
    r = post_load(Edgar(), {"ticker": "TST"})
    assert (r.status_code, r.json()["status"]) == (200, "done")


# --- Figures -----------------------------------------------------------------------------------------------------


def sec_tag_facts(db) -> dict:
    with db.connect() as conn:
        return {k: v for k, v in conn.execute(text("SELECT fact_key, value_num FROM vote_governance_facts WHERE meeting_id = 'M1' AND source = 'sec_tag'")).all()}


def test_the_figures_come_from_the_tags_of_the_proxy_statement_and_the_company_facts(loaded, db):  # AC-63
    figures = vote_figures.get(dsn(db), "M1")
    assert [(r["year"], r["ceo_pay"]) for r in figures["series"]] == [(2024, 10_000_000), (2025, 12_000_000)]
    assert sec_tag_facts(db) == {"ceo_total_pay": 12_000_000, "tsr_company_value": 180, "tsr_peer_value": 126}
    page = get("/meetings/M1/profile").json()["figures"]
    assert (page["tsr_pct"], page["peer_tsr_pct"], page["fiscal_year"]) == (20.0, 5.0, 2024)
    assert (page["revenue"], page["revenue_change_pct"], page["operating_income"], page["net_income"]) == (20e9, 25.0, 3e9, 2e9)
    assert page["quarter"] == {"label": "Quarter ended 31 Mar 2025", "revenue": 5.5e9, "revenue_change_pct": 10.0}
    with transaction(dsn(db)) as s:
        assert vote_store.vote_context.pay_tsr_gap_pts(s, "M1") == 0


def test_two_ceos_in_a_year_leave_its_pay_missing(ready, db, monkeypatch):  # AC-64
    model(monkeypatch)
    run(db, Edgar(html=tags((2024, [10_000_000], 150, 120), (2025, [12_000_000, 3_000_000], 180, 126))))
    assert [r["ceo_pay"] for r in vote_figures.get(dsn(db), "M1")["series"]] == [10_000_000, None]
    assert "ceo_total_pay" not in sec_tag_facts(db) and sec_tag_facts(db)["tsr_company_value"] == 180


def test_a_failed_figures_step_keeps_the_figures_stored_before(loaded, db, monkeypatch):  # AC-73 F3
    before = vote_figures.get(dsn(db), "M1")
    with db.begin() as conn:
        conn.execute(text("UPDATE app_documents SET payload = jsonb_set(jsonb_set(payload, '{steps,figures,status}', '\"pending\"'), '{status}', '\"done\"') WHERE namespace = 'vote_filings'"))
    model(monkeypatch)

    class Broken(Edgar):
        async def fetch_html(self, url):
            raise httpx.ConnectError("no route")

    log = run(db, Broken(listing=LISTING))
    assert log["steps"]["figures"]["status"] == "failed" and vote_figures.get(dsn(db), "M1")["series"] == before["series"]
    assert sec_tag_facts(db)["ceo_total_pay"] == 12_000_000


def test_a_documents_step_that_cannot_reach_sec_keeps_the_forms_and_the_quarter_stored_before(loaded, db, monkeypatch):  # AC-73 F3
    model(monkeypatch)
    run(db, Edgar(listing=LISTING))
    with db.begin() as conn:
        conn.execute(text("UPDATE app_documents SET payload = jsonb_set(payload, '{steps,documents,status}', '\"pending\"') WHERE namespace = 'vote_filings'"))
    log = run(db, Edgar(listing=[], fail=("DEF 14A", "10-K"), down=True))
    assert log["steps"]["documents"]["status"] == "failed"
    assert {d["form"] for d in log["documents"]} == {"DEF 14A", "10-K"} and log["quarter"]["accession"] == "0001-25-000010"
    assert {d["form"] for d in get("/meetings/M1/profile").json()["filings"]} >= {"DEF 14A"}


def test_pay_change_after_a_year_without_pay_is_missing_not_compared_with_two_years_back():
    rows = vote_figures.with_returns([{"year": y, "tsr": t, "peer_tsr": t, "ceo_pay": p} for y, t, p in ((2023, 120.0, None), (2024, 150.0, 10.0), (2025, 180.0, 12.0))])
    assert [r["pay_change_pct"] for r in rows] == [None, None, 20.0]
    rows = vote_figures.with_returns([{"year": y, "tsr": 100.0, "peer_tsr": 100.0, "ceo_pay": p} for y, p in ((2023, 10.0), (2024, None), (2025, 12.0))])
    assert [r["pay_change_pct"] for r in rows] == [None, None, None]


# --- Later filings -----------------------------------------------------------------------------------------------


def test_later_filings_are_the_defa14a_and_the_8k_of_item_502_filed_between_the_proxy_statement_and_the_meeting(loaded, db):  # AC-65, AC-66, AC-66a
    edgar = Edgar(listing=LISTING)
    r = later(edgar)
    assert r.status_code == 200 and sorted(f["accession"] for f in r.json()["filings"]) == ["A-502", "A-DEFA"]
    marked = later(edgar, "put", "A-502", checked=True)
    assert marked.status_code == 200
    again = {f["accession"]: f for f in later(edgar).json()["filings"]}
    assert (again["A-502"]["checked"], again["A-502"]["checked_by"]) == (True, "analyst1") and again["A-502"]["checked_at"] and again["A-DEFA"]["checked"] is False
    down = later(Edgar(down=True))
    assert (down.status_code, down.json()["detail"]) == (502, "EDGAR could not be reached")
    assert {f["accession"]: f["checked"] for f in vote_filings.later_of(dsn(db), "M1")} == {"A-502": True, "A-DEFA": False}
    assert later(edgar, "put", "nope", checked=True).status_code == 404
    assert sorted(f["accession"] for f in get("/meetings/M1/profile").json()["later_filings"]) == ["A-502", "A-DEFA"]
    assert _as("viewer1").post(f"{BASE}/meetings/M1/later-filings").status_code == 403


def test_a_meeting_without_a_load_log_takes_the_date_of_the_proxy_statement_its_facts_name(ready, db):
    with db.begin() as conn:
        conn.execute(text("UPDATE vote_documents SET form = 'DEF 14A', filed_at = '2025-03-01' WHERE document_id = 'D1'"))
    old = later_row("A-OLD", "DEFA14A", "2015-03-01")
    r = later(Edgar(listing=[*LISTING, old]))
    assert r.status_code == 200 and sorted(f["accession"] for f in r.json()["filings"]) == ["A-502", "A-DEFA"]
    with db.begin() as conn:
        conn.execute(text("UPDATE vote_documents SET form = 'other' WHERE document_id = 'D1'"))
    r = later(Edgar(listing=[*LISTING, old, later_row("A-LAST", "DEFA14A", "2025-02-20")]))  # no proxy date at all: the last months only
    assert sorted(f["accession"] for f in r.json()["filings"]) == ["A-502", "A-DEFA", "A-LAST"]


def test_a_meeting_never_loaded_shows_the_documents_its_facts_were_read_from_as_its_filings(ready, db):
    with db.begin() as conn:
        conn.execute(text("UPDATE vote_documents SET form = 'DEF 14A', filed_at = '2025-03-01' WHERE document_id = 'D1'"))
    filings = get("/meetings/M1/profile").json()["filings"]
    assert [(f["form"], f["document_id"], f["filed_at"]) for f in filings] == [("DEF 14A", "D1", "2025-03-01")]
    vote_figures.store(dsn(db), "M1", {"fiscal_year": 2024, "revenue": 20e9, "revenue_before": 16e9, "quarter": {"end": "2025-03-31", "revenue": 5.5e9, "revenue_before": 5e9}, "series": []}, "t")
    filings = get("/meetings/M1/profile").json()["filings"]
    assert [(f["form"], f["document_id"]) for f in filings] == [("DEF 14A", "D1"), ("10-K", None), ("10-Q", None)]
    assert filings[2]["title"] == "Test Corp 10-Q, quarter ended 31 Mar 2025"
    with db.begin() as conn:
        conn.execute(text("UPDATE vote_documents SET source_url = 'https://sec.test/d1' WHERE document_id = 'D1'"))
    assert [f["url"] for f in get("/meetings/M1/profile").json()["filings"]] == ["https://sec.test/d1", None, None]


def test_a_meeting_without_facts_shows_the_newest_stored_proxy_statement_filed_by_the_meeting_day(ready, db):  # AC-82
    with db.begin() as conn:
        conn.execute(text("UPDATE vote_governance_facts SET document_id = NULL"))
        conn.execute(text("UPDATE vote_documents SET form = 'DEF 14A', filed_at = '2025-03-01' WHERE document_id = 'D1'"))
        for doc, day in (("D0", "2024-03-01"), ("D2", "2025-06-01")):  # an older statement, and one filed after the meeting (2025-05-14)
            conn.execute(text("INSERT INTO vote_documents (document_id, company_id, title, form, filed_at, sha256, text) VALUES (:d, 'TC1', 't', 'DEF 14A', :f, 'x', 'x')"), {"d": doc, "f": day})
    assert [f["document_id"] for f in get("/meetings/M1/profile").json()["filings"]] == ["D1"]
    with db.begin() as conn:
        conn.execute(text("DELETE FROM vote_documents WHERE document_id IN ('D0', 'D2')"))
        conn.execute(text("UPDATE vote_documents SET filed_at = NULL WHERE document_id = 'D1'"))
    assert [f["document_id"] for f in get("/meetings/M1/profile").json()["filings"]] == ["D1"]  # the only one counts without a date
    with db.begin() as conn:  # a statement filed after the meeting, or years before it, is not this meeting's
        conn.execute(text("UPDATE vote_documents SET filed_at = '2025-06-01' WHERE document_id = 'D1'"))
    assert get("/meetings/M1/profile").json()["filings"] == []
    with db.begin() as conn:
        conn.execute(text("UPDATE vote_documents SET filed_at = '2022-03-01' WHERE document_id = 'D1'"))
    assert get("/meetings/M1/profile").json()["filings"] == []


def test_a_meeting_and_a_document_without_a_company_never_match(ready, db):
    with db.begin() as conn:
        conn.execute(text("UPDATE vote_governance_facts SET document_id = NULL"))
        conn.execute(text("UPDATE vote_documents SET form = 'DEF 14A', filed_at = '2025-03-01', company_id = NULL WHERE document_id = 'D1'"))
        conn.execute(text("UPDATE vote_meetings SET company_id = NULL WHERE meeting_id = 'M1'"))
    assert get("/meetings/M1/profile").json()["filings"] == []


def test_the_non_audit_share_is_other_fees_against_audit_fees_the_stored_ratio_first():
    from arp.domains.stewardiq import vote_views

    fact = {"fact_key": "non_audit_to_audit_fee_ratio", "grounded": True, "director_name": None, "source": "demo", "value_num": 0.0661, "value_bool": None, "value_text": None}
    assert vote_views._non_audit_pct([fact], 100.0, 40.0) == 6.6  # what the rule checks, not 40 of 140 and not 40 of 100
    assert vote_views._non_audit_pct([], 100.0, 40.0) == 40.0 and vote_views._non_audit_pct([], None, 40.0) is None


def test_a_frozen_meeting_refuses_a_load_and_later_filings(ruled, db, with_cik):
    assert _as("analyst1").post(f"{BASE}/meetings/M1/freeze").status_code == 201
    assert post_load(Edgar(), {"meeting_id": "M1"}).status_code == 409
    assert later(Edgar(listing=LISTING)).status_code == 409 and later(Edgar(), "put", "A-502", checked=True).status_code == 409


# --- The filing workflow -----------------------------------------------------------------------------------


def test_filing_workflow_invariants(ready, db, monkeypatch):  # AC-73 F1, F2
    model(monkeypatch)
    vote_filings.queue(dsn(db), "M1", "analyst1")
    with pytest.raises(vote_filings.AlreadyRunning):  # F1: at most one running load
        vote_filings.queue(dsn(db), "M1", "analyst2")
    vote_filings.fail(dsn(db), "M1", "The load was interrupted. Load it again.")
    assert vote_filings.log_of(dsn(db), "M1")["status"] == "failed"
    edgar = Edgar(listing=LISTING)
    log = run(db, edgar)
    assert log["status"] == "done" and log["error"] is None
    before = len(edgar.calls)
    r = post_load(edgar, {"meeting_id": "M1"})  # F2: a load that is done never runs again by itself
    assert (r.status_code, r.json()["status"]) == (200, "done") and len(edgar.calls) == before
    vote_filings.fail(dsn(db), "M1", "late")  # a finished load is not failed afterwards
    assert vote_filings.log_of(dsn(db), "M1")["status"] == "done"


def test_a_load_without_a_proxy_statement_fails_with_the_reason(ready, db, monkeypatch):
    model(monkeypatch)
    log = run(db, Edgar(docs=[]))
    assert log["status"] == "failed" and "No DEF 14A of Test Corp filed for the meeting of 2025-05-14" in log["error"]
    assert [m["meeting_id"] for m in get("/filings?status=active").json()] == ["M1"]
    assert _as("viewer1").get(f"{BASE}/meetings/nope/filings").status_code == 404


# --- The page, the memo -----------------------------------------------------------------------------------


def test_the_profile_shows_the_stored_values_and_the_summary_leaves_out_what_is_missing(ready, db):  # AC-67
    evaluate()
    p = get("/meetings/M1/profile").json()
    assert (p["company"], p["ticker"], p["cik"], p["record_date"], p["figures"]) == ("Test Corp", "TST", "123456", None, None)
    assert (p["key_figures"]["independence_pct"], p["key_figures"]["women_pct"], p["key_figures"]["ceo_pay"]) == (45, 36, None)
    assert "45% of the board is independent" in p["summary"] and not any(w in p["summary"] for w in ("null", "None", "NaN"))
    assert _as("viewer1").get(f"{BASE}/meetings/nope/profile").status_code == 404


def test_an_unplaced_finding_stays_with_its_meeting_and_a_next_election_goes_to_the_companys_next_one(ready, db):  # AC-67a
    with db.begin() as conn:
        conn.execute(text("INSERT INTO vote_meetings (meeting_id, source, company_id, company_uuid, issuer_name, meeting_date) SELECT 'M9', 't', company_id, company_uuid, issuer_name, '2026-05-14T00:00:00+00' FROM vote_meetings WHERE meeting_id = 'M1'"))
    finding = {"kind": "next_election", "text": "Carl Dahl is up for election again in 2027."}
    with transaction(dsn(db)) as s:
        vote_store.store_unplaced(s, "M1", [finding])
    assert [f["kind"] for f in get("/meetings/M1/profile").json()["unplaced"]] == ["next_election"]
    assert [(f["kind"], f["meeting_id"]) for f in get("/meetings/M9/profile").json()["kept"]] == [("next_election", "M1")]
    evaluate()  # evaluates again without the finding
    assert get("/meetings/M1/profile").json()["unplaced"] == [] and get("/meetings/M9/profile").json()["kept"] == []
    with db.begin() as conn:
        conn.execute(text("DELETE FROM vote_meetings WHERE meeting_id = 'M9'"))


def test_the_memo_lists_the_recommendations_against_and_what_is_open_the_same_every_time(ruled):  # AC-68
    one = get("/meetings/M1/memo").json()["text"]
    assert one == get("/meetings/M1/memo").json()["text"] == get("/meetings/M1/memo?version=1").json()["text"]
    assert one.startswith("PROXY RESEARCH MEMO: TEST CORP\nPolicy:")  # no ticker, so no brackets
    against = one.split("2. RECOMMENDATIONS TO VOTE AGAINST (")[1].split("3. STILL TO DECIDE")[0]
    assert against.startswith("3)") and all(f"• Item {n}," in against for n in "123")
    assert "3. STILL TO DECIDE (1)\n• Items 6:" in one and "4. PAY AND AUDITOR" in one and "not found" in one
    assert get("/meetings/M1/memo?version=99").status_code == 404 and get("/meetings/nope/memo").status_code == 404


@pytest.mark.parametrize("fmt", ["docx", "pdf"])
def test_the_memo_is_a_file_that_says_what_the_screen_says(ruled, fmt):
    memo = get("/meetings/M1/memo").json()["text"]
    file = get(f"/meetings/M1/memo/file?format={fmt}")
    assert file.status_code == 200 and f'filename="Test Corp proxy research memo.{fmt}"' in file.headers["content-disposition"]
    if fmt == "docx":
        said = " ".join(p.text for p in docx.Document(io.BytesIO(file.content)).paragraphs)
    else:
        said = " ".join(page.extract_text() for page in pypdf.PdfReader(io.BytesIO(file.content)).pages)

    def letters(t: str) -> str:  # a PDF breaks lines and draws its own hyphens
        return re.sub(r"[^a-z0-9$%.]", "", t.lower())

    said = letters(said)
    for line in memo.splitlines()[1:]:
        if line.startswith("• "):
            assert letters(line) in said
    assert letters("Recommendations to vote against (3)") in said and letters("Policy: House policy, version 1") in said
    assert get(f"/meetings/M1/memo/file?format={fmt}&version=99").status_code == 404


def test_a_memo_under_a_version_without_stored_recommendations_evaluates_it_and_writes_nothing(ruled, db):
    with db.connect() as conn:
        before = conn.execute(text("SELECT count(*), max(updated_at) FROM vote_recommendations")).one()
    other = get("/meetings/M1/memo?version=0").json()["text"]
    assert other.startswith("PROXY RESEARCH MEMO") and "Policy: House policy, version 0" in other
    with db.connect() as conn:
        assert conn.execute(text("SELECT count(*), max(updated_at) FROM vote_recommendations")).one() == before


# --- The freeze -------------------------------------------------------------------------------------------


def test_a_new_freeze_names_the_facts_each_recommendation_rests_on(ruled, db):  # AC-69
    assert _as("analyst1").post(f"{BASE}/meetings/M1/freeze").status_code == 201
    freeze = get("/meetings/M1/freeze").json()
    entry = next(r for r in freeze["snapshot"] if r["item_id"] == "M1-2")
    mandates = next(f for f in entry["facts"] if f["key"] == "mandates")
    with db.connect() as conn:
        sha = conn.execute(text("SELECT sha256 FROM vote_documents WHERE document_id = 'D1'")).scalar()
    assert (mandates["value"], mandates["document_sha256"]) == (6, sha) and mandates["quote"]
    assert freeze["valid"] is True and freeze["sha256"] == vote_season.snapshot_sha256(freeze["snapshot"])


def test_a_freeze_stored_before_the_facts_still_verifies(evaluated, db):  # AC-70
    old = [{"item_id": "M1-1", "policy_direction": "against", "trace": []}]
    with db.begin() as conn:
        conn.execute(text("INSERT INTO vote_meeting_freezes (meeting_id, version, frozen_at, frozen_by, policy_version, snapshot, sha256) VALUES ('M1', 1, now(), 'analyst1', 1, CAST(:s AS jsonb), :h)"),
                     {"s": json.dumps(old), "h": vote_season.snapshot_sha256(old)})
    got = get("/meetings/M1/freeze").json()
    assert got["valid"] is True and got["snapshot"] == old


# --- The log, the CSV -------------------------------------------------------------------------------------


def test_the_log_lists_newest_first_who_did_what(ruled, db):  # AC-71
    from tests.test_vote_policies import save

    assert _as("analyst1").put(f"{BASE}/items/M1-1/rating", json={"direction": "for", "cause": "judgement", "reason": REASON}).status_code == 200
    assert _as("analyst1").delete(f"{BASE}/items/M1-1/rating").status_code == 204
    assert save("House policy, draft", 1).status_code == 201
    log = get("/log").json()
    top = [(e["action"], e["by"]) for e in log["entries"][:3]]
    assert top == [("POLICY", "analyst1"), ("RATING_REMOVED", "analyst1"), ("RATED", "analyst1")] and log["next"] is None
    rated = next(e for e in log["entries"] if e["action"] == "RATED")
    assert rated["company"] == "Test Corp" and rated["detail"].startswith("Item 1, Elect Director Anna Berg: for") and "M1-1" not in rated["detail"] and rated["at"]
    assert "EVALUATED" in {e["action"] for e in log["entries"]}


def test_the_log_filters_by_company_pages_with_a_cursor_and_writes_nothing(ruled, db):
    for n in range(3):
        assert _as("analyst1").put(f"{BASE}/items/M1-{n + 1}/rating", json={"direction": "for", "cause": "judgement", "reason": REASON}).status_code == 200
    with db.connect() as conn:
        before = conn.execute(text("SELECT count(*) FROM app_documents")).scalar()
    first = get("/log?limit=2").json()
    assert len(first["entries"]) == 2 and first["next"]
    second = get(f"/log?limit=2&before={first['next']}").json()
    assert {(e["at"], e["detail"]) for e in first["entries"]}.isdisjoint({(e["at"], e["detail"]) for e in second["entries"]}) and second["entries"]
    assert {e["company"] for e in get("/log?company=TEST").json()["entries"] if e["company"]} == {"Test Corp"}
    assert [e for e in get("/log?company=nothing").json()["entries"] if e["company"]] == []
    assert get("/log?before=garbage").status_code == 422
    assert get("/log?before=" + base64.urlsafe_b64encode(b"[1, 2]").decode()).status_code == 422
    get("/meetings/M1/memo")
    with db.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM app_documents")).scalar() == before


def test_cleared_fact_checks_values_committees_and_checked_filings_are_in_the_log(loaded, db):
    from tests.test_voting_builder_api import BERG, committee, put_committees, put_value

    with db.begin() as conn:
        conn.execute(text("UPDATE vote_documents SET text = text || :t WHERE document_id = 'D1'"), {"t": " " + BERG})
    fact = next(f["fact_id"] for f in get("/meetings/M1").json()["facts"] if f["fact_key"] == "mandates")
    assert _as("analyst1").put(f"{BASE}/facts/{fact}/check", json={"verdict": "wrong"}).status_code in (200, 204)
    assert _as("analyst1").put(f"{BASE}/facts/{fact}/check", json={"verdict": None}).status_code in (200, 204)
    assert put_value("environmental_severity", 4).status_code == 200 and put_value("environmental_severity", None).status_code == 200
    assert put_committees(committee()).status_code == 200
    later(Edgar(listing=LISTING))
    later(Edgar(listing=LISTING), "put", "A-502", checked=True)
    actions = [(e["action"], e["by"]) for e in get("/log").json()["entries"]]
    for wanted in ("FILINGS_LOADED", "FILING_CHECKED", "FACT_CHECKED", "VALUE_ENTERED", "COMMITTEES_ENTERED"):
        assert (wanted, "analyst1") in actions, wanted
    assert sum(a == "VALUE_ENTERED" for a, _ in actions) == 2
    assert sorted(e["detail"].rsplit(" ", 1)[-1] for e in get("/log").json()["entries"] if e["action"] == "FACT_CHECKED") == ["cleared", "wrong"]


def rows_of(response) -> list[dict]:
    assert response.content.startswith(b"\xef\xbb\xbf")
    return list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig"))))


def test_the_csv_has_one_row_per_item_with_the_final_direction_and_a_safe_reason(ruled, db):  # AC-72
    with db.begin() as conn:
        conn.execute(text("UPDATE vote_items SET item_number = '10' WHERE item_id = 'M1-2'"))  # the ballot order, not the order of the ids
    reason = "=cmd|' /C calc'!A0 is not a reason"
    assert _as("analyst1").put(f"{BASE}/items/M1-1/rating", json={"direction": "for", "cause": "judgement", "reason": reason}).status_code == 200
    r = get("/recommendations.csv")
    assert r.headers["content-type"].startswith("text/csv")
    rows = rows_of(r)
    assert list(rows[0]) == ["Ticker", "Company", "Meeting date", "Item", "Proposal", "Proponent", "Management", "Engine", "Final", "Changed by a person", "Reason", "Policy"]
    assert len(rows) == 7 and {x["Company"] for x in rows} == {"Test Corp"}
    first = next(x for x in rows if x["Item"] == "1")
    assert (first["Final"], first["Changed by a person"], first["Reason"]) == ("for", "yes", "'" + reason)
    assert [x["Item"] for x in rows] == ["1", "3", "4", "5", "6", "7", "10"]
    assert all(x["Changed by a person"] == "no" for x in rows if x["Item"] != "1") and len(rows_of(get("/recommendations.csv?meeting_id=M1"))) == 7
    assert get("/recommendations.csv?meeting_id=nope").status_code == 404


def test_the_memo_and_the_csv_give_reasons_in_words(ruled, db):
    from arp.domains.stewardiq import vote_words

    overboarded = next(x for x in rows_of(get("/recommendations.csv")) if x["Item"] == "2")
    assert overboarded["Final"] == "against" and "Board seats 6 is above the limit" in overboarded["Reason"]
    memo = get("/meetings/M1/memo").json()["text"]
    reasons = [memo, *(x["Reason"] for x in rows_of(get("/recommendations.csv")))]
    assert not any("applies without a condition" in r or "_" in r for r in reasons)
    assert all(x["Reason"] for x in rows_of(get("/recommendations.csv")) if x["Final"] in ("against", "refer"))
    entry = {"outcome": "fired", "level": "house", "result": "against", "reason": "own_x true matches true"}
    decided = {"outcome": "decided", "level": None, "result": None, "reason": "missing: ungc_fail, own_x"}
    default = {"outcome": "fired", "level": "default", "result": "for", "reason": "applies without a condition"}
    names = {"own_x": "Coal phase-out plan"}
    assert vote_words.reason_of([entry, default, decided], "against", names) == "Coal phase-out plan: yes"
    assert vote_words.reason_of([default, decided], "refer", names) == "Missing: breach of the UN Global Compact, Coal phase-out plan"
    assert vote_words.reason_of([default, {**decided, "reason": "not checked: pay.quantum"}], "refer") == "No rule checks pay quantum"
    assert vote_words.reason_of([{**decided, "reason": "conflict: a.b_c (against), d.e (refer)"}], "refer") == "Rules disagree: a b c (against), d e (refer)"
    assert vote_words.reason_of([{**decided, "reason": "no default rule for shareholder_proposal_environmental"}], "refer") == "No default rule for shareholder proposal environmental"
    own_default = [{**default, "result": "against"}, {**decided, "reason": "default: own.no_pledge"}]
    assert vote_words.reason_of(own_default, "against") == "Default rule: own no pledge"
    old = {"outcome": "fired", "reason": "mandates 6 is above the limit 5"}  # a version without rules: no level, no decision
    scope = {"outcome": "out_of_scope", "reason": "Only director elections get an automatic direction"}
    assert vote_words.reason_of([old], "against") == "Board seats 6 is above the limit 5" and vote_words.reason_of([old, scope], "refer") == scope["reason"]
    assert vote_words.reason_of([{"outcome": "passed", "reason": "x"}], "refer") == "The policy asks for a case-by-case decision"
    assert vote_words.reason_of([default, decided], "for") == "" and vote_words.reason_of([], None) == ""


def test_an_override_that_waits_for_approval_says_so_in_the_csv(ruled, db):
    set_status = "UPDATE vote_recommendations SET status = :s, final_direction = 'for', override_by = 'analyst1', override_reason = 'The seat ends in June.' WHERE item_id = 'M1-2'"
    for status, reason in (("override_requested", "Requested, not approved yet: The seat ends in June."), ("approved", "The seat ends in June.")):
        with db.begin() as conn:
            conn.execute(text(set_status), {"s": status})
        assert next(x for x in rows_of(get("/recommendations.csv")) if x["Item"] == "2")["Reason"] == reason


def test_the_memo_calls_the_active_version_the_house_policy(ruled, db):
    with db.begin() as conn:
        conn.execute(text("UPDATE stw_policy_versions SET content = content || '{\"name\": \"House policy, draft\"}' WHERE policy_id = 'voting_guidelines' AND version = 1"))
    assert "Policy: House policy, version 1 |" in get("/meetings/M1/memo").json()["text"]


# --- The demo folder --------------------------------------------------------------------------------------


def test_load_demo_stores_committees_and_figures_of_both_meetings_once(db, tmp_path):  # AC-74
    from arp.domains.stewardiq import vote_builder
    from arp.domains.stewardiq.vote_demo import load_demo
    from tests.test_stewardship_voting_api import demo_dir

    quotes = {"US0000000001": "Christopher J. Kearney chairs the Governance and Nominating Committee.", "US0000000002": "Robert F. Vagt chairs the EHS Committee."}
    with db.begin() as conn:
        for meeting, isin, day in (("OWN", "US0000000001", "2025-05-14"), ("KMI", "US0000000002", "2025-05-13")):
            conn.execute(text("INSERT INTO vote_meetings (meeting_id, source, isin, meeting_date) VALUES (:m, 'vds', :i, :d)"), {"m": meeting, "i": isin, "d": f"{day}T00:00:00+00"})
    folder = demo_dir(tmp_path, quote_text=quotes["US0000000001"])
    (folder / "documents" / "kmi.htm").write_text(f"<html><body><p>{quotes['US0000000002']}</p></body></html>")
    docs = json.loads((folder / "documents.json").read_text())
    (folder / "documents.json").write_text(json.dumps([*docs, {**docs[0], "file": "kmi.htm", "isin": "US0000000002", "title": "Kinder DEF 14A"}]))
    where = {"OWN": ("US0000000001", "2025-05-14", "def14a.htm", "Governance and Nominating Committee", "Christopher J. Kearney"),
             "KMI": ("US0000000002", "2025-05-13", "kmi.htm", "EHS Committee", "Robert F. Vagt")}  # fmt: skip
    (folder / "committees.json").write_text(json.dumps([{"isin": i, "meeting_date": d, "file": f, "committees": [{"name": n, "topics": ["environment"], "chair": c, "quote": quotes[i]}]} for i, d, f, n, c in where.values()]))
    series = [{"year": 2024, "ceo_pay": 10_000_000, "tsr": 150, "peer_tsr": 120}, {"year": 2025, "ceo_pay": 12_000_000, "tsr": 180, "peer_tsr": 126}]
    (folder / "figures.json").write_text(json.dumps([{"isin": i, "meeting_date": d, "file": f, "fiscal_year": 2024, "revenue": 20e9, "revenue_before": 16e9, "operating_income": 3e9, "net_income": 2e9, "quarter": None, "series": series} for i, d, f, _, _ in where.values()]))
    for expected in ((2, 2), (0, 0)):
        extras: dict[str, int] = {}
        load_demo(folder, dsn(db), extras)
        assert (extras["committees"], extras["figures"]) == expected
    for meeting, (_, _, _, name, chair) in where.items():
        with transaction(dsn(db)) as s:
            assert [(c["name"], c["chair"]) for c in vote_builder.committees_of(s, meeting)] == [(name, chair)]
        assert [(r["year"], r["ceo_pay"]) for r in vote_figures.get(dsn(db), meeting)["series"]] == [(2024, 10_000_000), (2025, 12_000_000)]
        assert len(vote_figures.get(dsn(db), meeting)["history"]) == 1
        with db.connect() as conn:
            assert conn.execute(text("SELECT count(*) FROM vote_governance_facts WHERE meeting_id = :m AND source = 'sec_tag'"), {"m": meeting}).scalar() == 3
    with transaction(dsn(db)) as s:  # a list an analyst corrected stays
        corrected = [{**c, "chair": "Someone Else"} for c in vote_builder.committees_of(s, "OWN")]
        vote_builder.put_committees(s, "OWN", corrected, "analyst1")
    extras = {}
    load_demo(folder, dsn(db), extras)
    with transaction(dsn(db)) as s:
        assert extras["committees"] == 0 and [c["chair"] for c in vote_builder.committees_of(s, "OWN")] == ["Someone Else"]
    (folder / "committees.json").write_text(json.dumps([{"isin": "US0000000001", "meeting_date": "2025-05-14", "file": "def14a.htm", "committees": [{"name": "X", "topics": ["environment"], "chair": "Y", "quote": "not in the file"}]}]))
    with db.begin() as conn:
        conn.execute(text("DELETE FROM app_documents WHERE namespace = 'vote_committees' AND doc_key = 'OWN'"))
    with pytest.raises(vote_builder.VoteRefused):
        load_demo(folder, dsn(db))


def test_the_demo_folder_figures_and_committee_quotes_match_its_documents():
    """No database: the series in figures.json are what the tags of the stored statements give, and every committee quote stands in its statement."""
    from pathlib import Path

    from arp.domains.stewardiq.vote_demo import html_text

    folder = Path(__file__).parents[2] / "data" / "voting" / "proxy_2026"
    for entry in json.loads((folder / "figures.json").read_text()):
        assert vote_figures.series_of((folder / "documents" / entry["file"]).read_text(errors="replace")) == entry["series"]
        text_ = " ".join(html_text((folder / "documents" / entry["file"]).read_text(errors="replace")).split())
        assert set(entry["evidence"]) == {"ceo_total_pay", "tsr_company_value", "tsr_peer_value"} and all(e["quote"] in text_ for e in entry["evidence"].values())
    for entry in json.loads((folder / "committees.json").read_text()):
        text_ = " ".join(html_text((folder / "documents" / entry["file"]).read_text(errors="replace")).split())
        assert all(" ".join(c["quote"].split()) in text_ for c in entry["committees"])
