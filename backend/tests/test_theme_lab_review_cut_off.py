# ruff: noqa: F811  (the fixtures are imported and used as arguments)
"""Theme Lab quarterly review, slice 1: the cut-off of a run (spec theme-lab-quarterly-review, rows AC-27, AC-29, AC-52, AC-78)."""
from __future__ import annotations

import json

import httpx
import pytest

from arp.api.routers import themes
from arp.config import Settings
from arp.db.runs import RunStore
from arp.ingestion.edgar import without_later_documents
from arp.ingestion.esef import EsefDocumentSource
from arp.ingestion.registry import DocumentSourceRegistry
from arp.orchestration.resume import resume_run
from arp.platform.llm.base import LLMUsage
from arp.research import pipeline as research_pipeline
from arp.research.matcher_agents import AdjudicatorOutput
from arp.research.pipeline import CompanyMatchesResult, _match_company, create_theme_run
from arp.research.wide_search import WideSearch
from arp.schemas.common import Citation, CompanyRef, DocType, SourceDocument
from arp.schemas.thematic import AgentOpinion, ExposureEstimate, MatchVerdict
from tests.taxonomy_schema_helpers import registered_schema
from tests.test_edgar_forms import _source, requests_seen  # noqa: F401  (fixture)
from tests.test_esef import COMPANY, LEI, PACKAGE, no_ssrf  # noqa: F401  (fixture)
from tests.test_research_pipeline import _FixedDocSource, _settings, _theme

pytestmark = pytest.mark.usefixtures("pg")

QUOTE = "leading manufacturer of battery electric vehicles"
OLD, NEW = "2026-03-01", "2027-03-05"


def _doc(day: str, text: str) -> SourceDocument:
    return SourceDocument(company_id="c1", doc_type=DocType.ANNUAL_REPORT_10K, title=f"10-K ({day})", published_at=day, full_text=text)


async def test_a_run_with_a_cut_off_reads_the_report_filed_by_then(tmp_path, fake_llm):  # AC-27
    old, new = _doc(OLD, f"We are a {QUOTE} for the mass market."), _doc(NEW, "We sell shoes.")
    theme, _ = _theme()
    cite = [Citation(doc_id=old.doc_id, doc_type=old.doc_type, quote=QUOTE)]
    llm = fake_llm({
        "AgentOpinion": [AgentOpinion(stance="include", rationale="Core.", citations=cite, exposure_estimate=ExposureEstimate.PURE_PLAY),
                         AgentOpinion(stance="no strong counter-argument", rationale="Fine.", citations=[], exposure_estimate=ExposureEstimate.PURE_PLAY)],
        "AdjudicatorOutput": [AdjudicatorOutput(verdict=MatchVerdict.INCLUDE, exposure_estimate=ExposureEstimate.PURE_PLAY, confidence=0.9,
                                                adjudicator_rationale="Clear.", citations=cite)]})
    registry = DocumentSourceRegistry([_FixedDocSource([new, old])])
    result = await _match_company(CompanyRef(company_id="c1", name="Acme", ticker="ACME"), theme, registry=registry, llm=llm,
                                  settings=_settings(tmp_path), cut_off="2027-02-26")
    assert result.report["published_at"] == OLD and result.report["doc_id"] == old.doc_id
    assert result.matches[0].verdict == MatchVerdict.INCLUDE and result.matches[0].citations[0].doc_id == old.doc_id
    only_new = DocumentSourceRegistry([_FixedDocSource([new])])
    company = CompanyRef(company_id="c1", name="Acme", ticker="ACME")
    later = await _match_company(company, theme, registry=only_new, llm=fake_llm({}), settings=_settings(tmp_path), cut_off="2027-02-26")
    assert later.report is None and [m.evidence_status for m in later.matches] == ["no_documents"]
    today = await _match_company(company, theme, registry=only_new, llm=fake_llm({}), settings=_settings(tmp_path))
    assert today.report["published_at"] == NEW  # no cut-off: the newest report, as before


async def test_the_sec_lists_a_later_10k_and_the_run_reads_the_earlier_one(tmp_path, requests_seen, fake_llm):  # AC-52
    source = _source(tmp_path, ["10-K", "10-K"], dates=[NEW, OLD])
    path = tmp_path / "submissions_0000000123.json"
    payload = json.loads(path.read_text())
    payload["data"]["filings"]["recent"]["acceptanceDateTime"] = [f"{day}T10:00:00.000Z" for day in (NEW, OLD)]
    path.write_text(json.dumps(payload))
    theme, _ = _theme()
    result = await _match_company(CompanyRef(company_id="tstw", name="Test W", cik="123"), theme, registry=DocumentSourceRegistry([source]),
                                  llm=fake_llm({}), settings=_settings(tmp_path), cut_off="2027-02-26")
    assert result.report["published_at"].startswith(OLD)
    assert not any("doc0.htm" in u for u in requests_seen)  # the later filing is not even downloaded


async def test_a_european_report_added_after_the_cut_off_is_no_document(tmp_path, no_ssrf, fake_llm):  # AC-78
    def handler(request):
        if request.url.path == f"/api/entities/{LEI}/filings":
            return httpx.Response(200, json={"data": [{"attributes": {"period_end": "2026-12-31", "date_added": f"{NEW}T08:00:00Z",
                                                                     "package_url": "/p.zip"}}]})
        return httpx.Response(200, content=PACKAGE)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    source = EsefDocumentSource("https://filings.example", tmp_path / "cache", client=client)
    assert [d.published_at for d in await source.fetch(COMPANY)] == [NEW]
    theme, _ = _theme()
    result = await _match_company(COMPANY, theme, registry=DocumentSourceRegistry([source]), llm=fake_llm({}),
                                  settings=_settings(tmp_path), cut_off="2027-02-26")
    assert [m.evidence_status for m in result.matches] == ["no_documents"] and result.report is None
    await client.aclose()


async def test_a_continued_run_uses_the_cut_off_it_was_created_with(tmp_path, monkeypatch, pg):  # AC-29
    settings = Settings(anthropic_api_key="unused", gemini_api_key="unused", runs_dir=tmp_path / "runs", cache_dir=tmp_path / "cache")
    store = RunStore(pg, settings.runs_dir)
    theme, _ = _theme()
    companies = [CompanyRef(company_id="c1", name="Acme")]
    run_id = create_theme_run(theme, companies, settings, store, extraction_schema=registered_schema(*theme.activities), cut_off="2027-02-26")
    seen = []

    async def match(company, *_args, cut_off=None, **_kwargs):
        seen.append(cut_off)
        return CompanyMatchesResult([], LLMUsage(), 0.0)

    monkeypatch.setattr(research_pipeline, "_match_company", match)
    await resume_run(run_id, settings=settings, run_store=store, registry=DocumentSourceRegistry([]), llm=object(), verifier_llm=object())
    assert seen == ["2027-02-26"]
    assert themes.RunRequest(company_ids=["c1"], cut_off="2027-02-26").cut_off.isoformat() == "2027-02-26"


def test_the_day_of_the_cut_off_counts_and_a_document_without_a_day_is_kept():  # AC-27
    on_the_day, after, undated = _doc("2027-02-26", "a"), _doc("2027-02-27", "b"), _doc("2026-01-01", "c").model_copy(update={"published_at": None})
    assert without_later_documents([on_the_day, after, undated], "2027-02-26") == [on_the_day, undated]
    assert without_later_documents([after], None) == [after]


async def test_similar_meaning_ranks_by_the_reports_filed_by_the_cut_off(tmp_path, monkeypatch):  # AC-27
    import asyncio

    from arp.research import meaning_search

    seen = []
    monkeypatch.setattr(meaning_search, "_score_documents", lambda company_id, documents, theme, settings: seen.append([d.published_at for d in documents]) or [])
    theme, _ = _theme()
    registry = DocumentSourceRegistry([_FixedDocSource([_doc(OLD, "Old report."), _doc(NEW, "New report.")])])
    company, gate = CompanyRef(company_id="c1", name="Acme"), asyncio.Semaphore(1)
    await meaning_search._score_company(company, theme, registry, _settings(tmp_path), gate, "2027-02-26")
    await meaning_search._score_company(company, theme, registry, _settings(tmp_path), gate, None)
    assert seen == [[OLD], [OLD, NEW]]


async def test_a_run_hands_its_cut_off_to_similar_meaning(tmp_path, monkeypatch, pg):  # AC-27
    settings = Settings(anthropic_api_key="unused", gemini_api_key="unused", runs_dir=tmp_path / "runs", cache_dir=tmp_path / "cache")
    store = RunStore(pg, settings.runs_dir)
    theme, _ = _theme()
    wide = WideSearch(can_find=["meaning"], meaning_companies=["c1"])
    run_id = create_theme_run(theme, [CompanyRef(company_id="c1", name="Acme")], settings, store, extraction_schema=registered_schema(*theme.activities),
                              wide=wide, cut_off="2027-02-26")
    seen = []

    async def hits(*_args, cut_off=None, **_kwargs):
        seen.append(cut_off)
        return {}

    async def match(*_args, **_kwargs):
        return CompanyMatchesResult([], LLMUsage(), 0.0)

    monkeypatch.setattr(research_pipeline.meaning_search, "meaning_hits", hits)
    monkeypatch.setattr(research_pipeline, "_match_company", match)
    await resume_run(run_id, settings=settings, run_store=store, registry=DocumentSourceRegistry([]), llm=object(), verifier_llm=object())
    assert seen == ["2027-02-26"]
