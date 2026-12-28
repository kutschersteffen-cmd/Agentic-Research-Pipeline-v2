"""What an agent reads of a company's SEC filings (spec agent-reads-filings)."""
from datetime import date

import pytest

from arp.agent.router import TurnRouting, run_read
from arp.core.auth import Principal
from arp.db.companies import resolve
from arp.db.session import transaction
from arp.domains.data_hub import sec_library
from arp.domains.data_hub.sec_sections import Section
from arp.ingestion.edgar import SecFiling
from arp.runtime.container import wire

WHO = Principal(user_id="u", name="u", role="analyst")
FILLER = "\n".join(f"Our plant number {i} makes steel for builders in many states and sells it under long contracts. " * 5 for i in range(20))
RISKS = f"Copper prices may rise faster than we can pass them on.\n{FILLER}\nTariffs raised our cost of copper by $31 million in 2025.\nWe may lose key people and cannot replace them soon.\n{FILLER}"


def _filing(form, day, items=""):
    return SecFiling(accession=f"{form}-{day}", form=form, filed_at=day, report_date=None, items=items, url=f"https://www.sec.gov/{day}.htm")


@pytest.fixture
def ids(pg):
    wire()
    with transaction() as s:
        alpha, beta = (str(resolve(s, [i], name=n, allow_create=True).company_id)
                       for n, i in (("Alpha Steel Inc", ("CIK", "1")), ("Beta AG", ("LEI", "529900PM64WH8AF1E917"))))
    sec_library.store_report(pg, "1", _filing("10-K", "2026-02-20"), [
        Section("risk_factors", "found", RISKS), Section("business", "elsewhere", "See page 9.")])
    sec_library.store_filings(pg, "1", sec_library.StoredFilings(as_of=date(2026, 5, 2), since=date(2024, 1, 1), filings=[
        _filing("8-K", "2026-05-01", "2.02,9.01"), _filing("DEF 14A", "2026-03-15"), _filing("8-K", "2025-06-01", "5.02")]))
    return alpha, beta


def _read(capability, **args):
    return run_read(TurnRouting(route="read", capability=capability, args=args, standalone_question="q", reason="r"), {}, "accepted", WHO)


def test_the_passage_that_answers_comes_first_with_its_filing(ids):
    out = _read("read_annual_report", company_ids=list(ids), query="cost of copper tariffs", limit=2)["result"]
    first = out["rows"][0]
    assert "$31 million" in first["text"]
    assert (first["company_name"], first["section"], first["form"], first["url"]) == ("Alpha Steel Inc", "risk_factors", "10-K", "https://www.sec.gov/2026-02-20.htm")
    assert out["notes"] == ["Beta AG: ARP holds no annual report text"]


def test_a_section_without_a_query_gives_its_headings(ids):
    row, = _read("read_annual_report", company_ids=[ids[0]], section="risk_factors")["result"]["rows"]
    assert row["text"].split("\n") == ["Copper prices may rise faster than we can pass them on.", "Tariffs raised our cost of copper by $31 million in 2025.",
                                       "We may lose key people and cannot replace them soon."]


def test_what_is_not_held_is_said(ids):
    alpha = ids[0]
    assert _read("read_annual_report", company_ids=[alpha], query="zebra")["result"] == {"rows": [], "notes": ["Alpha Steel Inc: no passage holds these words"]}
    assert _read("read_annual_report", company_ids=[alpha], section="business")["result"]["notes"] == ["Alpha Steel Inc: ARP holds no text of this section"]
    refused = _read("read_annual_report", company_ids=[alpha])
    assert refused["retry"] and "give a query, a section or both" in refused["error"]


def test_filings_by_kind_and_day(ids):
    out = _read("list_filings", company_ids=list(ids), kinds=["event"], filed_from="2026-01-01")["result"]
    assert [(r["form"], r["filed_at"], r["about"]) for r in out["rows"]] == [("8-K", "2026-05-01", "results")]
    assert out["notes"] == ["Alpha Steel Inc: filings since 2024-01-01, as SEC listed them on 2026-05-02", "Beta AG: ARP holds no list of filings"]
