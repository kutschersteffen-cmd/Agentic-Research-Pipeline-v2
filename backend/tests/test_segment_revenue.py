"""Revenue by segment and critical activity (spec sector-schemas, slice 3): rows, checks and routes (AC-45 to AC-52)."""

from __future__ import annotations

import pytest

from arp.api.main import app  # noqa: F401 - the routes register their review kinds
from arp.config import Settings
from arp.db.fields import SchemaRegistry
from arp.db.runs import RunStore
from arp.domains.argus.projects.schema_copy import build_copy
from arp.extraction.pipeline import _extract_company, create_extraction_run, execute_extraction_run
from arp.extraction.segment_extraction import ActivityDraft, AmountsDraft, ClassifyDraft, Printed, SegmentLine, ShareDraft
from arp.ingestion.base import DocumentSource
from arp.ingestion.registry import DocumentSourceRegistry
from arp.job_runtime.review_queue import item_states
from arp.presets.segment_revenue import build_segment_revenue_schema
from arp.review.context import build_context
from arp.review.decide import decide
from arp.schemas.common import CompanyRef, DocType, PeriodPlan, SourceDocument
from arp.schemas.datapoints import FieldQuality, FieldStatus
from arp.schemas.review import ItemDecisionRequest
from arp.storage.xbrl_models import FactRow, SegmentRow
from arp.storage.xbrl_store import XbrlStore
from tests.conftest import PRINCIPAL

pytestmark = pytest.mark.usefixtures("pg")

TEXT = (
    "Fixture Power Annual Report 2025\n"
    "Segment note. The Grid segment had revenue of EUR 60 million. The Generation segment had revenue of EUR 50 million.\n"
    "Consolidation and other was EUR -10 million. Group revenue was EUR 100 million in 2025.\n"
    "Including discontinued operations, group revenue was EUR 120 million.\n"
    "Revenue from thermal coal was between 5 % and 8 % of group revenue.\n"
    "The Generation segment makes 70 % of its revenue from nuclear and gas plants.\n"
)
DOC = SourceDocument(doc_id="R1", company_id="c", doc_type=DocType.ANNUAL_REPORT, title="Fixture Power Annual Report 2025", full_text=TEXT, page_breaks=[0],
                     period_plan=PeriodPlan(current="2025-12-31"))
COMPANY = CompanyRef(company_id="c", name="Fixture Power plc", isic_code="3510", fiscal_year_end="12-31")


def _c(value, quote, unit="EUR million"):
    return Printed(value=value, unit=unit, quote=quote, page=1)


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


def _tagged_store(tmp_path, reconciling=-10.0, match=True, *, year=2025, amounts=(60.0, 50.0), total=None, earlier=()) -> None:
    store = XbrlStore(tmp_path / "xbrl")
    store.set_meta("0000000001", source_sha="x", tags=None, company_id="c", company_name="Fixture Power plc", fact_count=0)
    store.write_segments("0000000001", [
        SegmentRow(company_id="c", market="sec", fiscal_year=year, metric="revenue", concept="Revenues", axis="Segments", member=name,
                   segment=name, value=value, unit="EUR", period_start=f"{year}-01-01", period_end=f"{year}-12-31", accession="0001",
                   sum_matches_total=match, reconciling=reconciling)
        for name, value in zip(("Grid", "Generation"), amounts, strict=True)])
    if total is not None:  # the group's reported revenue, as the store keeps it; a filing's `fy` also labels its earlier years
        store.write_facts("0000000001", [FactRow(
            company_id="c", cik="0000000001", taxonomy="us-gaap", concept="Revenues", unit="EUR", value=value, period_start=f"{y}-01-01",
            period_end=f"{y}-12-31", fiscal_year=year, fiscal_period="FY", form="10-K", filed=None, accession="0001", source_sha="x")
            for y, value in [*earlier, (year, total)]])


async def _rows(tmp_path, fake_llm, script, *, store=False, copy=False, **store_args):
    schema = build_copy("esg", "ESG", build_segment_revenue_schema()) if copy else build_segment_revenue_schema()
    fields = [f.model_copy(update={"status": FieldStatus.RELEASED}) for f in schema.fields]
    qualities = {(f.field_id, f.version): FieldQuality(field_id=f.field_id, version=f.version, first_audit_passed=True) for f in fields}
    schema = schema.model_copy(update={"fields": fields, "release_flag": True})
    if store:
        _tagged_store(tmp_path, **store_args)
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


@pytest.mark.parametrize(("group", "quote", "other"), [
    (110, "Group revenue was EUR 110 million", []),  # 60 + 50: the -10 only removes sales between the segments
    (109.95, "Group revenue was EUR 109.95 million", []),  # rounded figures
    (100, "Group revenue was EUR 100 million", [-10]),
])
async def test_an_elimination_is_left_out_when_the_external_revenues_are_the_group_revenue(tmp_path, fake_llm, monkeypatch, group, quote, other):
    monkeypatch.setattr(DOC, "full_text", TEXT + f"{quote}.\n")
    rows, _ = await _rows(tmp_path, fake_llm, {"AmountsDraft": [amounts(group, quote)], "ClassifyDraft": [GRID_ONLY]})
    assert [r.value for r in of(rows, "seg_revenue_other")] == other
    assert [c.outcome for r in of(rows, "seg_revenue_group") for c in r.checks if c.check_id == "segments.sum"] == ["pass"]


@pytest.mark.parametrize(("printed", "clean"), [
    ("Africa- \x07Mediterranean- \x07Western Asia", "Africa- Mediterranean- Western Asia"),
    ("Africa- \u00adMediterranean- \u00adWestern Asia", "Africa- Mediterranean- Western Asia"),
    ("Medi\u00adterranean", "Mediterranean"),
])
async def test_an_unseen_character_in_a_name_does_not_part_a_segment_from_its_classes(tmp_path, fake_llm, printed, clean):
    draft = amounts()
    draft.segments[0].name.value = printed
    share = classes(ShareDraft(segment=clean, nace="35.13", share_pct=100, estimated=True))
    rows, _ = await _rows(tmp_path, fake_llm, {"AmountsDraft": [draft], "ClassifyDraft": [share]})
    assert [r.basis for r in of(rows, "seg_revenue_external")][0] == f"segment:{clean}"
    assert [r.basis for r in of(rows, "seg_nace_share_pct")] == [f"segment:{clean} nace:35.13"]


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


async def test_a_group_figure_the_store_does_not_have_is_marked_calculated_and_not_checked(tmp_path, fake_llm):  # review blocker 4
    rows, _ = await _rows(tmp_path, fake_llm, {"ClassifyDraft": [GRID_ONLY]}, store=True)
    (group,) = of(rows, "seg_revenue_group")
    assert group.qualifiers == ["calculated"]
    assert [c.outcome for c in group.checks if c.check_id == "segments.sum"] == ["not_applicable"]


async def test_the_reported_group_revenue_is_published_as_reported(tmp_path, fake_llm):  # review blocker 4
    rows, _ = await _rows(tmp_path, fake_llm, {"ClassifyDraft": [GRID_ONLY]}, store=True, reconciling=0.0, amounts=(6060.0, 5000.0), total=11000.0,
                            earlier=[(2023, 9000.0), (2024, 10000.0)])
    (group,) = of(rows, "seg_revenue_group")
    assert (group.value, group.qualifiers) == (11000, [])
    assert [c.outcome for c in group.checks if c.check_id == "segments.sum"] == ["pass"]  # 11,060 against 11,000 is within 1 %


async def test_a_share_written_as_text_does_not_fail_the_company(tmp_path, fake_llm):  # review blocker 2
    coal = ActivityDraft(activity="thermal_coal_mining", share_low_pct=_c("5 %", "between 5 % and 8 % of group revenue", "%"),
                         share_high_pct=_c("n/a", "between 5 % and 8 % of group revenue", "%"))
    rows, _ = await _rows(tmp_path, fake_llm, {"AmountsDraft": [amounts()], "ClassifyDraft": [classes(activities=[coal])]})
    assert of(rows, "act_revenue_low") == [] and len(of(rows, "seg_revenue_external")) == 2  # the activity is dropped, nothing else
    ok = ActivityDraft(activity="thermal_coal_mining", share_low_pct=_c("5 %", "between 5 % and 8 % of group revenue", "%"),
                       share_high_pct=_c("8,0 %", "between 5 % and 8 % of group revenue", "%"))
    rows, _ = await _rows(tmp_path, fake_llm, {"AmountsDraft": [amounts()], "ClassifyDraft": [classes(activities=[ok])]})
    assert [r.value for r in of(rows, "act_revenue_low") + of(rows, "act_revenue_high")] == [5, 8]


async def test_xbrl_of_an_older_year_does_not_date_the_rows_of_the_newest_report(tmp_path, fake_llm):  # review blocker 3
    coal = ActivityDraft(activity="thermal_coal_mining", share_low_pct=_c(5, "between 5 % and 8 % of group revenue", "%"),
                         share_high_pct=_c(8, "between 5 % and 8 % of group revenue", "%"))
    rows, llm = await _rows(tmp_path, fake_llm, {"AmountsDraft": [amounts()], "ClassifyDraft": [classes(GRID_ONLY.shares[0], activities=[coal])]},
                            store=True, year=2022)
    assert llm.calls == ["AmountsDraft", "ClassifyDraft"]  # the report is read, not the XBRL data of 2022
    assert {r.period_end for r in rows} == {"2025-12-31"} and all(r.method != "tagged" for r in rows)
    assert [r.value for r in of(rows, "act_revenue_low")] == [5]


async def test_ac87_a_project_copy_of_the_schema_gives_the_same_rows_under_its_own_field_ids(tmp_path, fake_llm):  # AC-87
    rows, _ = await _rows(tmp_path, fake_llm, {"AmountsDraft": [amounts()], "ClassifyDraft": [GRID_ONLY]}, copy=True)
    four = [*of(rows, "esg__seg_revenue_external"), *of(rows, "esg__seg_revenue_other"), *of(rows, "esg__seg_revenue_group")]
    assert [(r.basis, r.value) for r in four] == [("segment:Grid", 60), ("segment:Generation", 50), ("", -10), ("", 100)]
    assert all([c.outcome for c in r.checks if c.check_id == "segments.sum"] == ["pass"] for r in four)
    assert [r.basis for r in of(rows, "esg__seg_nace_share_pct")] == ["segment:Grid nace:35.13"]


async def test_ac88_approving_one_segment_leaves_the_other_open(tmp_path, fake_llm):  # AC-88
    settings = _settings(tmp_path)
    run_store = RunStore(settings.postgres_dsn, settings.runs_dir)
    schema = build_segment_revenue_schema()
    registry = SchemaRegistry()
    saved = registry.save(schema)
    registry.release(saved.schema_id, saved.version)
    for f in saved.fields:
        registry.record_first_audit(f.field_id, f.version, "auditor")
    run_id = create_extraction_run(schema, [COMPANY], settings, run_store)
    await execute_extraction_run(run_id, schema, [COMPANY], llm=fake_llm({"AmountsDraft": [amounts()], "ClassifyDraft": [GRID_ONLY]}),
                                 registry=DocumentSourceRegistry([_Docs()]), settings=settings, run_store=run_store)
    keys = {q["field"]["basis"]: q["item_key"] for q in run_store.read_review_queue(run_id) if q["field_id"] == "seg_revenue_external"}
    assert set(keys) == {"segment:Grid", "segment:Generation"}
    etag = build_context(run_store, run_id, keys["segment:Grid"], PRINCIPAL, settings=settings, content_store=None)["etag"]
    decide(run_store, run_id, keys["segment:Grid"], ItemDecisionRequest(decision="approve", reason_code="confirmed", context_etag=etag),
           PRINCIPAL, settings=settings, content_store=None)
    decided = item_states(run_store, run_id)
    assert keys["segment:Grid"] in decided and keys["segment:Generation"] not in decided


async def test_xbrl_data_newer_than_the_report_are_used(tmp_path, fake_llm):
    coal = ActivityDraft(activity="thermal_coal_mining", share_low_pct=_c(5, "between 5 % and 8 % of group revenue", "%"),
                         share_high_pct=_c(8, "between 5 % and 8 % of group revenue", "%"))
    shares = classes(ShareDraft(segment="Grid", nace="35.13", share_pct=100, quote="Grid", page=1), activities=[coal])
    rows, llm = await _rows(tmp_path, fake_llm, {"ClassifyDraft": [shares]}, store=True, year=2026)
    assert llm.calls == ["ClassifyDraft"] and {r.method for r in of(rows, "seg_revenue_external")} == {"tagged"}
    assert {r.period_end for r in of(rows, "seg_revenue_external")} == {"2026-12-31"}
    # the report is of 2025: its shares are estimates for 2026, and its activities (2025 shares of 2026 revenue) are left out
    (share,) = of(rows, "seg_nace_share_pct")
    assert share.qualifiers == ["estimated"] and share.period_end == "2026-12-31"
    assert of(rows, "act_revenue_low") == [] and of(rows, "act_revenue_high") == []


@pytest.mark.parametrize("draft", [AmountsDraft, ClassifyDraft])
def test_the_model_is_asked_for_the_line_of_every_amount(draft):
    """Seen with Gemini Flash: it left the quote out where it was optional, or gave the bare number, and no segment amount was confirmed."""
    asked = draft.model_json_schema()["$defs"]["Printed"]
    assert asked["required"] == ["value", "quote"]
    assert "whole printed line" in asked["properties"]["quote"]["description"]


def test_an_amount_without_its_line_is_kept_for_review():
    line = SegmentLine.model_validate({"name": {"value": "Grid"}, "external": {"value": 70}})
    assert (line.external.value, line.external.quote) == (70, "")
