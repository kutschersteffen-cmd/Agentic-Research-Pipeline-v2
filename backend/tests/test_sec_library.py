"""`arp db companies load-filings` and what the company page reads of it (spec sec-filings)."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from arp.api.main import app
from arp.cli.db import db_app
from arp.db.companies import resolve
from arp.db.session import transaction
from arp.platform import sec_client
from arp.standins import StandInSec

LIST = "https://data.sec.gov/submissions/CIK{:010d}.json"
TEXT = "https://www.sec.gov/Archives/edgar/data/{}/{}/a.htm"
PROSE = "<p>" + "We make steel in the United States and sell it to builders. " * 80 + "</p>"  # longer than a mere pointer
RISKS = PROSE.replace("steel", "risks")
REPORT = f"<html><body><p>Item 1. Business</p>{PROSE}<p>Item 1A. Risk Factors</p>{RISKS}<p>Item 2. Properties</p><p>Two mills.</p><p>Item 3. Legal Proceedings</p><p>None that matter.</p><p>Item 4. Mine Safety</p></body></html>"


MEETING = "<p>Item 5.07</p><p>Advisory vote on executive compensation</p><table><tr><td>For</td><td>Against</td></tr><tr><td>{}</td><td>{}</td></tr></table>"


def _list(cik, *filings):
    columns = {"form": [f[0] for f in filings], "filingDate": [f[1] for f in filings], "items": [f[2] if len(f) > 2 else "" for f in filings],
               "accessionNumber": [f"{cik}-{i}" for i in range(len(filings))], "primaryDocument": ["a.htm"] * len(filings), "reportDate": [""] * len(filings)}
    return {LIST.format(cik): {"body": {"filings": {"recent": columns, "files": []}}}}


ALPHA = _list(1, ("8-K", "2026-05-01", "5.07"), ("4", "2026-04-01"), ("DEF 14A", "2026-03-15"), ("10-K", "2026-02-20"), ("10-K", "2019-02-20"))


class Desk:
    def __init__(self, folder):
        self.folder, self.api = folder, TestClient(app)

    def sec(self, *answers):
        (self.folder / "sec.json").write_text(json.dumps({url: a for part in answers for url, a in part.items()}))

    def load(self, *args, code=0):
        result = CliRunner().invoke(db_app, ["companies", "load-filings", *args])
        assert result.exit_code == code, result.output
        return result.output

    def get(self, path, cik=1):
        return self.api.get(f"/api/companies/CIK:{cik}/sec/{path}").json()

    def asked(self):
        return [json.loads(line).get("url") for line in (self.folder / "calls.jsonl").read_text().splitlines()]


@pytest.fixture
def desk(pg, tmp_path, monkeypatch):
    monkeypatch.setenv("ARP_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("ARP_EDGAR_SUBMISSIONS_TTL_HOURS", "0")
    with transaction(pg) as s:
        resolve(s, [("CIK", "1")], name="Alpha", allow_create=True)
        resolve(s, [("CIK", "2")], name="Beta", allow_create=True)
    sec_client.use_stand_in(StandInSec(tmp_path))
    yield Desk(tmp_path)
    sec_client.use_stand_in(None)


def test_the_stored_list_answers_when_sec_does_not(desk):
    desk.sec(ALPHA, _list(2))
    assert "Alpha: 3 filings" in desk.load() and desk.get("filings")["stored_on"] is None
    desk.sec({LIST.format(1): {"status": 403}, LIST.format(2): {"status": 403}})
    kept = desk.get("filings")
    assert [f["form"] for f in kept["filings"]] == ["8-K", "DEF 14A", "10-K"] and kept["stored_on"]  # no insider trade, nothing before 2024
    assert [f["form"] for f in desk.get("filings?form=8-K&item=5.07")["filings"]] == ["8-K"]
    stored = desk.get("filings/stored")
    assert [f["kind"] for f in stored["filings"]] == ["event", "proxy", "annual"] and stored["since"] == "2024-01-01"
    assert desk.get("filings/stored", cik=2)["filings"] == []
    assert desk.get("filings?filed_to=2026-03-01")["filings"][0]["filed_at"] == "2026-02-20"
    for not_kept in ("form=4", "form=8-K&form=4", "filed_to=2023-12-31"):  # an empty answer would read as "there is none"
        assert "filings" not in desk.get(f"filings?{not_kept}")


def test_the_sections_of_the_newest_annual_report_are_kept_once(desk):
    desk.sec(ALPHA, {TEXT.format(1, 13): {"body": REPORT}, TEXT.format(1, 10): {"body": MEETING.format(900, 100)}})
    assert "Alpha: 3 filings; management_discussion not_found" in desk.load("--texts", "--company", "CIK:1")
    kept = desk.get("annual-report?section=business")
    assert kept["filing"]["filed_at"] == "2026-02-20"
    texts = {s["name"]: s["text"] for s in kept["sections"]}
    assert texts["business"].startswith("Item 1. Business") and not texts["risk_factors"]
    assert {s["name"]: s["status"] for s in kept["sections"]}["legal_proceedings"] == "found"
    desk.load("--texts", "--company", "CIK:1")
    assert desk.asked().count(TEXT.format(1, 13)) == 1


def test_the_last_vote_on_pay_is_kept_and_its_filing_read_once(desk):
    old, new = ("8-K", "2025-05-01", "5.07"), ("8-K", "2026-05-01", "5.07,9.01")
    desk.sec(_list(1, new, old), {TEXT.format(1, 10): {"body": MEETING.format(900, 100)}, TEXT.format(1, 11): {"body": MEETING.format(800, 200)}})
    desk.load("--company", "CIK:1")
    assert desk.get("filings/stored")["vote_on_pay"] is None
    desk.load("--texts", "--company", "CIK:1")
    assert desk.get("filings/stored")["vote_on_pay"] == {"accession": "1-0", "support_pct": 90.0, "votes_for": 900, "votes_against": 100}
    merger = _list(1, ("8-K", "2026-09-01", "5.07"))[LIST.format(1)]["body"]["filings"]["recent"]
    kept = _list(1, new, old)[LIST.format(1)]["body"]["filings"]["recent"]
    both = {k: merger[k] + kept[k] for k in kept} | {"accessionNumber": ["1-9", "1-0", "1-1"]}
    desk.sec({LIST.format(1): {"body": {"filings": {"recent": both, "files": []}}}, TEXT.format(1, 19): {"body": "<p>Item 5.07</p><p>Merger</p>"}})
    desk.load("--texts", "--company", "CIK:1")
    assert desk.get("filings/stored")["vote_on_pay"]["support_pct"] == 90.0 and desk.asked().count(TEXT.format(1, 10)) == 1


def test_an_empty_filing_costs_only_its_company(desk):
    desk.sec(_list(1, ("8-K", "2026-05-01", "5.07")), {TEXT.format(1, 10): {"body": " "}}, _list(2, ("SD", "2026-02-20")))
    out = desk.load("--texts", code=1)
    assert "Alpha: failed: ParserError" in out and "Beta: 1 filings" in out


def test_a_company_without_a_stored_report_has_none(desk):
    assert desk.get("annual-report", cik=2) == {"cik": "2", "filing": None, "sections": []}


def test_a_failure_costs_one_company_and_a_refusal_ends_the_run(desk):
    desk.sec({LIST.format(1): {"status": 503}}, _list(2, ("10-K", "2026-02-20")))
    out = desk.load(code=1)
    assert "Alpha: failed" in out and "Beta: 1 filings" in out and "2 companies, 1 failed" in out
    desk.sec({LIST.format(1): {"status": 403}})
    assert "stopped after 0 of 2 companies" in desk.load(code=1)
