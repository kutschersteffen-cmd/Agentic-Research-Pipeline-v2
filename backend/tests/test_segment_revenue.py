"""Revenue by segment and critical activity (spec sector-schemas, slice 3): rows, checks and routes (AC-45 to AC-52)."""

from __future__ import annotations

import pytest

from arp.config import Settings
from arp.extraction.pipeline import _extract_company
from arp.extraction.plan_extraction import Cited
from arp.extraction.segment_extraction import ActivityDraft, AmountsDraft, ClassifyDraft, SegmentLine, ShareDraft
from arp.ingestion.base import DocumentSource
from arp.ingestion.registry import DocumentSourceRegistry
from arp.presets.segment_revenue import build_segment_revenue_schema
from arp.schemas.common import CompanyRef, DocType, SourceDocument
from arp.schemas.datapoints import FieldQuality, FieldStatus
from arp.storage.xbrl_models import SegmentRow
from arp.storage.xbrl_store import XbrlStore

pytestmark = pytest.mark.usefixtures("pg")

TEXT = (
    "Fixture Power Annual Report 2025\n"
    "Segment note. The Grid segment had revenue of EUR 60 million. The Generation segment had revenue of EUR 50 million.\n"
    "Consolidation and other was EUR -10 million. Group revenue was EUR 100 million in 2025.\n"
    "Including discontinued operations, group revenue was EUR 120 million.\n"
    "Revenue from thermal coal was between 5 % and 8 % of group revenue.\n"
    "The Generation segment makes 70 % of its revenue from nuclear and gas plants.\n"
)
DOC = SourceDocument(doc_id="R1", company_id="c", doc_type=DocType.ANNUAL_REPORT, title="Fixture Power Annual Report 2025", full_text=TEXT, page_breaks=[0])
COMPANY = CompanyRef(company_id="c", name="Fixture Power plc", isic_code="3510", fiscal_year_end="12-31")


def _c(value, quote, unit="EUR million"):
    return Cited(value=value, unit=unit, quote=quote, page=1)


def amounts(group=100, group_quote="Group revenue was EUR 100 million") -> AmountsDraft:
    return AmountsDraft(
        segments=[
            SegmentLine(name=_c("Grid", "The Grid segment", None), external=_c(60, "revenue of EUR 60 million")),
            SegmentLine(name=_c("Generation", "The Generation segment had", None), external=_c(50, "revenue of EUR 50 million")),
        ],
        other=_c(-10, "Consolidation and other was EUR -10 million"), group=_c(group, group_quote), confidence=0.9)


def classes(*shares: ShareDraft, activities=()) -> ClassifyDraft:
    return ClassifyDraft(shares=list(shares), activities=list(activities), confidence=0.9)


GRID_ONLY = classes(ShareDraft(segment="Grid", nace="35.13", share_pct=100, estimated=True))


class _Docs(DocumentSource):
    name = "fixed"

    async def fetch(self, company, doc_types=None):
        return [DOC]


def _settings(tmp_path) -> Settings:
    return Settings(anthropic_api_key="unused", runs_dir=tmp_path / "runs", schema_registry_dir=tmp_path / "schemas",
                    documents_dir=tmp_path / "docs", cache_dir=tmp_path / "cache", discovery_state_dir=tmp_path / "disc",
                    xbrl_dir=tmp_path / "xbrl", hybrid_retrieval_enabled=False)


def _tagged_store(tmp_path, reconciling=-10.0, match=True) -> None:
    store = XbrlStore(tmp_path / "xbrl")
    store.set_meta("0000000001", source_sha="x", tags=None, company_id="c", company_name="Fixture Power plc", fact_count=0)
    store.write_segments("0000000001", [
        SegmentRow(company_id="c", market="sec", fiscal_year=2025, metric="revenue", concept="Revenues", axis="Segments", member=name,
                   segment=name, value=value, unit="EUR", period_start="2025-01-01", period_end="2025-12-31", accession="0001",
                   sum_matches_total=match, reconciling=reconciling)
        for name, value in (("Grid", 60.0), ("Generation", 50.0))])


async def _rows(tmp_path, fake_llm, script, *, store=False):
    schema = build_segment_revenue_schema()
    fields = [f.model_copy(update={"status": FieldStatus.RELEASED}) for f in schema.fields]
    qualities = {(f.field_id, f.version): FieldQuality(field_id=f.field_id, version=f.version, first_audit_passed=True) for f in fields}
    schema = schema.model_copy(update={"fields": fields, "release_flag": True})
    if store:
        _tagged_store(tmp_path)
    llm = fake_llm(script)
    result = await _extract_company(COMPANY, schema, registry=DocumentSourceRegistry([_Docs()]), llm=llm, settings=_settings(tmp_path),
                                    qualities=qualities)
    return result.record.fields, llm


def of(rows, field_id):
    return [r for r in rows if r.field_id == field_id]


async def test_ac45_46_tagged_amounts_need_no_model_call(tmp_path, fake_llm):  # AC-45, AC-46
    rows, llm = await _rows(tmp_path, fake_llm, {"ClassifyDraft": [GRID_ONLY]}, store=True)
    external = of(rows, "seg_revenue_external")
    assert [(r.basis, r.value, r.method) for r in external] == [("segment:Grid", 60, "tagged"), ("segment:Generation", 50, "tagged")]
    assert all(r.qualifiers == ["may_include_internal"] for r in external)
    assert [r.value for r in of(rows, "seg_revenue_other")] == [-10] and [r.value for r in of(rows, "seg_revenue_group")] == [100]
    assert llm.calls == ["ClassifyDraft"]
    assert "Generation" in llm.prompts[0] and "Grid" in llm.prompts[0]


async def test_ac47_note_read_gives_four_grounded_rows_with_a_passing_sum(tmp_path, fake_llm):  # AC-47
    rows, llm = await _rows(tmp_path, fake_llm, {"AmountsDraft": [amounts()], "ClassifyDraft": [GRID_ONLY]})
    four = [*of(rows, "seg_revenue_external"), *of(rows, "seg_revenue_other"), *of(rows, "seg_revenue_group")]
    assert len(four) == 4 and all(r.grounded for r in four)
    assert all([c.outcome for c in r.checks if c.check_id == "segments.sum"] == ["pass"] for r in four)
    assert llm.calls == ["AmountsDraft", "ClassifyDraft"]
    assert all("unverified_list_item" in r.route_reasons and r.route == "review" for r in four)  # a person confirms segments


async def test_ac48_a_group_figure_that_does_not_add_up_fails_the_sum_on_every_row(tmp_path, fake_llm):  # AC-48
    rows, _ = await _rows(tmp_path, fake_llm, {"AmountsDraft": [amounts(120, "group revenue was EUR 120 million")], "ClassifyDraft": [GRID_ONLY]})
    four = [*of(rows, "seg_revenue_external"), *of(rows, "seg_revenue_other"), *of(rows, "seg_revenue_group")]
    assert [r.value for r in of(rows, "seg_revenue_group")] == [120]
    assert len(four) == 4 and all("check:segments.sum" in r.route_reasons for r in four)
    assert all([c.outcome for c in r.checks if c.check_id == "segments.sum"] == ["fail"] for r in four)


async def test_ac49_nace_shares_must_add_up_per_segment(tmp_path, fake_llm):  # AC-49
    shares = classes(ShareDraft(segment="Grid", nace="35.13", share_pct=100), ShareDraft(segment="Generation", nace="35.11", share_pct=70),
                     ShareDraft(segment="Generation", nace="35.21", share_pct=20))
    rows, _ = await _rows(tmp_path, fake_llm, {"AmountsDraft": [amounts()], "ClassifyDraft": [shares]})
    outcome = {r.basis: [c.outcome for c in r.checks if c.check_id == "segments.nace_shares"] for r in of(rows, "seg_nace_share_pct")}
    assert outcome == {"segment:Grid nace:35.13": ["pass"], "segment:Generation nace:35.11": ["fail"], "segment:Generation nace:35.21": ["fail"]}


async def test_ac50_a_class_nace_rev_2_does_not_know_is_dropped(tmp_path, fake_llm):  # AC-50
    rows, _ = await _rows(tmp_path, fake_llm, {"AmountsDraft": [amounts()], "ClassifyDraft": [classes(
        ShareDraft(segment="Grid", nace="99.98", share_pct=100), ShareDraft(segment="Grid", nace="3513", share_pct=100))]})
    assert [r.basis for r in of(rows, "seg_nace_share_pct")] == ["segment:Grid nace:35.13"]


async def test_ac51_an_estimated_share_says_so_and_goes_to_review(tmp_path, fake_llm):  # AC-51
    rows, _ = await _rows(tmp_path, fake_llm, {"AmountsDraft": [amounts()], "ClassifyDraft": [GRID_ONLY]})
    (share,) = of(rows, "seg_nace_share_pct")
    assert share.qualifiers == ["estimated"] and "unverified_list_item" in share.route_reasons and share.route == "review"


async def test_ac52_a_stated_share_of_revenue_becomes_an_amount(tmp_path, fake_llm):  # AC-52
    coal = ActivityDraft(activity="thermal_coal_mining", share_low_pct=_c(5, "between 5 % and 8 % of group revenue", "%"),
                         share_high_pct=_c(8, "between 5 % and 8 % of group revenue", "%"))
    rows, _ = await _rows(tmp_path, fake_llm, {"AmountsDraft": [amounts(1000, "group revenue was EUR 100 million")], "ClassifyDraft": [classes(activities=[coal])]})
    (low,), (high,) = of(rows, "act_revenue_low"), of(rows, "act_revenue_high")
    assert (low.basis, low.value, high.basis, high.value) == ("activity:thermal_coal_mining", 50, "activity:thermal_coal_mining", 80)
