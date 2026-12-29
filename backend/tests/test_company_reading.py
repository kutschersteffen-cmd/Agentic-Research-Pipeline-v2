"""theme-company-reading slice 1: the two model calls, which report is read, what is stored, and what is derived from it.
The model is a stand-in; the evidence index is real Postgres with the full-text profile."""

import asyncio
import json

import pytest

from arp.config import Settings
from arp.domains.rd_lab.theme_builder import reading as derive
from arp.llm.factory import build_llm_client
from arp.research.company_reading import CompanyReadingCheck, CompanyReadingDraft, level_of, newest_report, share_range
from arp.research.pipeline import create_theme_run, execute_theme_run
from arp.research.risk_mode import build_risk_theme
from arp.schemas.common import CompanyRef, DocType, SourceDocument
from arp.schemas.thematic import ActivityDefinition, ThemeDefinition

pytestmark = pytest.mark.usefixtures("pg")

TEXT = """Annual report 2025
Segment revenue
Electrolyser sales were 71 million and total net sales were 100 million.
Risk factors
Copper prices could rise and delay our projects.
We hedge copper with long-term supply contracts.
Growth
Demand for electrolysers grows every year.
"""
THEME = ThemeDefinition(name="Hydrogen", description="Water splitting.", activities=[ActivityDefinition(
    name="Electrolysers", in_scope_description="Makes electrolysers.", out_of_scope_description="Sells gas.",
    seed_keywords=["electrolysers", "copper"])])
ITEM = {"title": "Copper prices", "text": "Copper prices could rise.", "evidence": {"quote": "Copper prices could rise and delay our projects.", "passage_id": "x"},
        "management": "Hedges copper.", "management_evidence": {"quote": "We hedge copper with long-term supply contracts.", "passage_id": "x"}}
DRAFT = {"businesses": [{"name": "Electrolysers", "revenue": "71 million", "matches": "fully",
                         "evidence": {"quote": "Electrolyser sales were 71 million", "passage_id": "x"}}],
         "share_low_pct": 71, "share_high_pct": 71, "calculation": "71 / 100", "risks": [ITEM], "opportunities": []}
CHECK = {"share_low_pct": 71, "share_high_pct": 71, "share_note": "Own sum.",
         "items": [{"kind": "risk", "index": 0, "supported": True, "management_supported": True}]}


def doc(name="d1", text=TEXT, doc_type=DocType.ANNUAL_REPORT, **kw):
    return SourceDocument(doc_id=name, company_id="x", doc_type=doc_type, title=kw.pop("title", name), full_text=text, **kw)


class Registry:
    def __init__(self, *documents):
        self.documents = documents

    async def fetch_all(self, company):
        return list(self.documents)

    def unread_error(self, company):
        return None


@pytest.fixture
def standins(tmp_path, monkeypatch):
    for key in ("ARP_ANTHROPIC_API_KEY", "ARP_GEMINI_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    root = tmp_path / "standins"
    (root / "model").mkdir(parents=True)

    def write(name, entry):
        (root / "model" / f"{name}.json").write_text(json.dumps([{"output": entry}]))

    write("AdjudicatorOutput", {"verdict": "include", "confidence": 0.9, "adjudicator_rationale": "r", "exposure_estimate": "significant", "citations": []})
    write("AgentOpinion", {"stance": "s", "rationale": "r", "citations": [], "exposure_estimate": "significant"})
    write("CompanyReadingDraft", DRAFT)
    write("CompanyReadingCheck", CHECK)
    write("MitigationQuotes", {"quotes": []})
    settings = Settings(standins_dir=root, hybrid_retrieval_enabled=False, models_universe_funnel_enabled=False, evidence_profile="fulltext",
                        anthropic_api_key=None, gemini_api_key=None)
    return settings, write, root


def calls(root, name):
    path = root / "calls.jsonl"
    return [c for c in (json.loads(line) for line in path.read_text().splitlines()) if c.get("name") == name] if path.exists() else []


def run(standins, run_store, registry, *, theme=THEME, companies=None, reading=True, create=None):
    settings, _, _ = standins
    companies = companies or [CompanyRef(company_id="x", name="X Co")]
    run_id = (create or (lambda: create_theme_run(theme, companies, settings, run_store, company_reading=reading)))()
    llm = build_llm_client(settings)
    asyncio.run(execute_theme_run(run_id, theme, companies, llm=llm, verifier_llm=llm, registry=registry, settings=settings, run_store=run_store))
    return run_id


def test_a_run_with_the_reading_stores_both_calls_and_where_each_quote_stands(standins, run_store):  # AC-1
    run_id = run(standins, run_store, Registry(doc()))
    [row] = run_store.read_results(run_id)
    stored = row["company_reading"]
    assert stored["document"] == {"doc_id": "d1", "title": "d1", "url": None}
    assert stored["draft"]["businesses"][0]["evidence"] | {"passage_id": "-"} == {
        "quote": "Electrolyser sales were 71 million", "passage_id": "-", "found": True, "page": None}
    assert stored["draft"]["risks"][0]["management_evidence"]["found"] is True
    assert stored["check"]["share_note"] == "Own sum."
    view = derive.view(derive.stored_reading(stored))
    assert (view.share_low, view.share_high, [r.title for r in view.risks], view.risks[0].management_state) == (71, 71, ["Copper prices"], "stated")


def test_a_quote_that_stands_in_no_passage_is_not_found(standins, run_store):
    _, write, _ = standins
    write("CompanyReadingDraft", DRAFT | {"risks": [ITEM | {"evidence": {"quote": "Tariffs ruined everything.", "passage_id": "x"}}]})
    [row] = run_store.read_results(run(standins, run_store, Registry(doc())))
    assert row["company_reading"]["draft"]["risks"][0]["evidence"]["found"] is False
    assert derive.view(derive.stored_reading(row["company_reading"])).risks_left_out == 1


def test_without_the_reading_no_call_is_made(standins, run_store):  # AC-2, AC-3
    run_id = run(standins, run_store, Registry(doc()), reading=False)
    assert "company_reading" not in run_store.read_results(run_id)[0]
    assert calls(standins[2], "CompanyReadingDraft") == []


def test_a_company_the_match_leaves_out_is_not_read(standins, run_store):  # AC-4
    _, write, root = standins
    write("AdjudicatorOutput", {"verdict": "exclude", "confidence": 0.9, "adjudicator_rationale": "r", "exposure_estimate": "none", "citations": []})
    run(standins, run_store, Registry(doc()))
    assert calls(root, "CompanyReadingDraft") == []


def test_a_company_without_a_report_is_not_read(standins, run_store):  # AC-48
    run_id = run(standins, run_store, Registry())
    assert "company_reading" not in run_store.read_results(run_id)[0]
    assert calls(standins[2], "CompanyReadingDraft") == []


def test_a_risk_theme_gets_no_reading(standins, run_store):  # AC-49
    theme = build_risk_theme("Water scarcity", ["electrolysers"])
    refs = [CompanyRef(company_id="x", name="X Co")]
    run_id = run(standins, run_store, Registry(doc()), theme=theme, create=lambda: create_theme_run(theme, refs, standins[0], run_store, company_reading=True))
    assert "company_reading" not in run_store.read_results(run_id)[0]


def test_only_the_newest_report_is_read(standins, run_store):  # AC-5
    old = doc("d_old", TEXT.replace("Copper prices could rise", "Zinc prices could rise"), title="Example 10-K (period 2024-12-31)")
    new = doc("d_new", title="Example 10-K (period 2025-12-31)")
    run(standins, run_store, Registry(old, new))
    [call] = calls(standins[2], "CompanyReadingDraft")
    assert "doc_id=d_new" in call["prompt"] and "d_old" not in call["prompt"] and "Zinc" not in call["prompt"]
    assert len(calls(standins[2], "CompanyReadingCheck")) == 1


def test_three_items_are_kept_of_four(standins, run_store):  # AC-62
    _, write, _ = standins
    write("CompanyReadingDraft", DRAFT | {"risks": [ITEM | {"title": f"Risk {i}"} for i in range(4)]})
    [row] = run_store.read_results(run(standins, run_store, Registry(doc())))
    assert [r["title"] for r in row["company_reading"]["draft"]["risks"]] == ["Risk 0", "Risk 1", "Risk 2"]


def test_a_continued_run_reads_the_companies_it_had_not_reached(standins, run_store):  # AC-8
    refs = [CompanyRef(company_id=c, name=c.upper()) for c in "xyz"]
    run_id = run(standins, run_store, Registry(doc()), companies=refs[:1], create=lambda: create_theme_run(
        THEME, refs, standins[0], run_store, company_reading=True))
    assert len(run_store.read_results(run_id)) == 1
    llm = build_llm_client(standins[0])
    asyncio.run(execute_theme_run(run_id, THEME, refs, llm=llm, verifier_llm=llm, registry=Registry(doc()), settings=standins[0], run_store=run_store))
    assert [bool(r.get("company_reading")) for r in run_store.read_results(run_id)] == [True, True, True]


def test_the_newest_report_is_the_one_with_the_latest_period():  # AC-50
    in_title = doc("a", title="Example Corp 10-K (period 2024-12-31)", fiscal_period="2025-02-20")
    fiscal = doc("b", fiscal_period="FY2025")
    assert newest_report([in_title, fiscal]).doc_id == "b"
    assert newest_report([doc("a", title="R (2024-12-31)"), doc("b", title="R (2023-12-31)")]).doc_id == "a"
    assert newest_report([doc("a"), doc("b", fiscal_period="FY2020")]).doc_id == "b"  # a document without a period comes last
    assert newest_report([doc("a", published_at="2025-01-01"), doc("b", published_at="2025-02-01")]).doc_id == "b"
    other = doc("o", doc_type=DocType.OTHER, title="Slides (2030-12-31)")
    assert newest_report([doc("a", fiscal_period="FY2020"), other]).doc_id == "a"  # an annual report before any other document
    assert newest_report([other]).doc_id == "o" and newest_report([]) is None


@pytest.mark.parametrize(("shares", "level", "low", "high"), [
    ((71, 78, 71, 78), "High", 71, 78),  # AC-9
    ((61.3, 61.3, 38.1, 61.3), "Unclear", 38.1, 61.3),  # AC-10
    ((100, 100, None, None), "High", 100, 100),  # AC-11
    ((None, None, None, None), "Unclear", None, None),  # AC-12
    ((0, 0, 0, 0), "Unclear", 0, 0),  # AC-13
    ((50, 50, 50, 50), "High", 50, 50), ((20, 20, 20, 20), "Medium", 20, 20),  # AC-14
    ((19.9, 19.9, 19.9, 19.9), "Low", 19.9, 19.9), ((0.4, 0.4, 0.4, 0.4), "Low", 0.4, 0.4),
    ((77.1, 101.4, 52.2, None), "High", 52.2, 100),  # AC-15
    ((0, 0.4, 0, 0), "Low", 0, 0.4),
    ((15, 25, 15, 25), "Unclear", 15, 25),
])
def test_the_level_follows_the_shares_of_both_readings(shares, level, low, high):
    draft, check = CompanyReadingDraft(share_low_pct=shares[0], share_high_pct=shares[1]), CompanyReadingCheck(share_low_pct=shares[2], share_high_pct=shares[3])
    assert share_range(draft, check) == (low, high)
    assert level_of(low, high, Settings()) == level


def test_a_very_small_business_counts_when_a_new_run_reads_its_revenue(standins):  # AC-55
    from arp.research.match_graph import _finalize_from_revenue
    from arp.schemas.revenue_exposure import MetricExposure, RevenueExposureResult
    from arp.schemas.thematic import ExposureEstimate, MatchVerdict

    activity = THEME.activities[0]
    revenue = RevenueExposureResult(activity_id=activity.activity_id, revenue=MetricExposure(value_pct=0.01, source="reported", confidence=0.9),
                                    capex=MetricExposure(), sector_relevant=True)
    state = {"company": CompanyRef(company_id="x", name="X Co"), "activity": activity, "settings": standins[0], "indirect": None,
             "revenue_exposure": revenue, "rd_exposure": None}
    match = asyncio.run(_finalize_from_revenue(state))["match"]
    assert (match.verdict, match.exposure_estimate) == (MatchVerdict.INCLUDE, ExposureEstimate.MINOR)


def test_the_golden_set_reads_stored_passages_and_counts_what_went_wrong(standins):  # AC-31, with a stand-in model
    from arp.domains.rd_lab.theme_builder.reading_golden import ReadingCase, run_company_reading

    case = ReadingCase.model_validate({"company": "X Co", "theme": THEME.model_dump(mode="json"), "level": "High",
                                       "passages": [{"passage_id": "p1", "text": TEXT, "page": 1}]})
    llm = build_llm_client(standins[0])
    report = asyncio.run(run_company_reading([case, case.model_copy(update={"level": "Low"})], llm, llm, standins[0]))
    assert [(r.got, r.quotes, r.quotes_found, r.items, r.items_accepted) for r in report.results] == [("High", 3, 3, 1, 1)] * 2
    assert (report.wrong, report.unclear, report.quotes_found, report.items_accepted, report.ok) == (1, 0, 1.0, 1.0, True)  # one wrong is allowed


def test_a_run_with_the_reading_is_refused_with_a_budget():  # AC-6
    from fastapi.testclient import TestClient

    from arp.api.main import app

    with TestClient(app) as client:
        for budget in ({"deep_check_budget": 5}, {"field_request_budget": 2}):
            res = client.post("/api/themes/runs", json={"taxonomy_id": "t", "companies": [{"company_id": "x", "name": "X"}], "company_reading": True, **budget})
            assert (res.status_code, res.json()["detail"]) == (400, "The company reading does not work with a deep-check or field-request budget.")


def test_a_report_links_to_its_raw_file_only_when_it_is_an_upload(tmp_path):
    from arp.research.company_reading import document_url

    uploads = tmp_path / "documents"
    upload = doc("u", local_path=str(uploads / "x" / "annual_report" / "my report.pdf"), source_url="https://example.org/r")
    cached = doc("e", local_path=str(tmp_path / "cache" / "esef" / "abc.zip"), source_url="https://example.org/esef")
    assert document_url(upload, uploads) == "/api/documents/x/annual_report/my%20report.pdf/raw"
    assert document_url(cached, uploads) == "https://example.org/esef"  # a cached package is not served
    assert document_url(doc("w", source_url="https://example.org/10k"), uploads) == "https://example.org/10k"


def test_a_failing_check_fails_the_company(standins, run_store):  # AC-7
    _, write, _ = standins
    (standins[2] / "model" / "CompanyReadingCheck.json").write_text(json.dumps({"error": "The model service did not answer."}))
    run_id = run(standins, run_store, Registry(doc()))
    assert run_store.read_results(run_id) == [] and [e["key"] for e in run_store.read_errors(run_id)] == ["x"]


def test_the_golden_set_counts_the_items_of_the_draft_not_the_entries_of_the_check(standins):
    from arp.domains.rd_lab.theme_builder.reading_golden import ReadingCase, run_company_reading

    _, write, _ = standins
    write("CompanyReadingCheck", CHECK | {"items": [*CHECK["items"], *({"kind": "risk", "index": i, "supported": True} for i in (1, 2, 3))]})
    case = ReadingCase.model_validate({"company": "X Co", "theme": THEME.model_dump(mode="json"), "level": "High",
                                       "passages": [{"passage_id": "p1", "text": TEXT, "page": 1}]})
    llm = build_llm_client(standins[0])
    [result] = asyncio.run(run_company_reading([case], llm, llm, standins[0])).results
    assert (result.items, result.items_accepted) == (1, 1)
