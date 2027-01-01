"""One run on the company profile reads the segments in their own step and the single figures beside them (spec nine-fact-schemas, AC-9 to AC-11)."""

from __future__ import annotations

import pytest

from arp.db.fields import SchemaRegistry
from arp.db.runs import RunStore
from arp.extraction import checked_group, pipeline
from arp.extraction.pipeline import create_extraction_run, execute_extraction_run
from arp.extraction.segment_extraction import extract_segments
from arp.ingestion.registry import DocumentSourceRegistry
from arp.presets.registry import install_preset
from arp.schemas.common import Citation
from arp.schemas.datapoints import ExtractedField, ExtractionRecord, ValueState
from arp.schemas.segment_fields import SEGMENT_FIELDS
from tests.test_extraction_pipeline import _FixedDocSource
from tests.test_segment_revenue import COMPANY, DOC, GRID_ONLY, _settings, amounts

pytestmark = pytest.mark.usefixtures("pg")

QUOTE = "capital expenditures were EUR 20 million in 2025"
GROUP = amounts(100, "Group revenue was EUR 100 million in 2025")


async def _read(tmp_path, fake_llm, monkeypatch, schema_id):
    async def one_by_one(*args, **kw):  # no field read together with others
        return {}

    async def single(company_name, field, **kw):
        if field.field_id != "capex_total":
            return [ExtractedField(field_id=field.field_id, field_name=field.name, value=None, confidence=0.9, value_state=ValueState.NOT_FOUND)], False, []
        cite = Citation(doc_id=DOC.doc_id, doc_type=DOC.doc_type, quote=QUOTE, grounded=True)
        return [ExtractedField(field_id=field.field_id, field_name=field.name, value=20, unit="EUR million", confidence=0.9,
                               value_state=ValueState.FOUND, citations=[cite])], False, []

    async def undated_group(*args, **kw):
        rows, usages = await extract_segments(*args, **kw)
        return [r.model_copy(update={"period_end": None}) if r.field_id == "seg_revenue_group" else r for r in rows], usages

    monkeypatch.setattr(pipeline, "extract_segments", undated_group)
    monkeypatch.setattr(checked_group, "read_group", one_by_one)
    monkeypatch.setattr(pipeline, "extract_one_field", single)
    registry, settings = SchemaRegistry(), _settings(tmp_path)
    schema = install_preset(schema_id, registry)
    registry.release(schema.schema_id, schema.version)
    for f in schema.fields:
        registry.record_first_audit(f.field_id, f.version, "auditor")
    run_store = RunStore(settings.postgres_dsn, settings.runs_dir)
    run_id = create_extraction_run(schema, [COMPANY], settings, run_store)
    await execute_extraction_run(
        run_id, schema, [COMPANY], registry=DocumentSourceRegistry([_FixedDocSource([DOC])]), settings=settings, run_store=run_store,
        llm=fake_llm({"AmountsDraft": [GROUP], "ClassifyDraft": [GRID_ONLY]}))
    return ExtractionRecord.model_validate(run_store.read_results(run_id)[0]).fields


async def test_segments_and_single_figures_come_from_one_run(tmp_path, fake_llm, monkeypatch):  # AC-9, AC-10
    rows = await _read(tmp_path, fake_llm, monkeypatch, "sch_company_profile")
    assert {r.field_id for r in rows} >= {"capex_total", "cp_employees", "eut_opex_aligned_pct"}
    segments = [r for r in rows if r.field_id == "seg_revenue_external"]
    assert [(r.basis, r.value) for r in segments] == [("segment:Grid", 60), ("segment:Generation", 50)]
    capex = next(r for r in rows if r.field_id == "capex_total")
    assert (capex.value, capex.period_end, [c.rule for c in capex.corrections]) == (20, "2025-12-31", ["period_fill"])
    (group,) = [r for r in rows if r.field_id == "seg_revenue_group"]
    assert "2025" in group.citations[0].quote and (group.value, group.period_end, group.corrections) == (100, None, [])


async def test_the_segment_schema_reads_the_same_rows_as_the_profile(tmp_path, fake_llm, monkeypatch):  # AC-11
    alone = await _read(tmp_path, fake_llm, monkeypatch, "sch_segment_revenue")
    beside = await _read(tmp_path, fake_llm, monkeypatch, "sch_company_profile")
    assert {r.field_id for r in alone} <= set(SEGMENT_FIELDS) and len(alone) > 4
    assert [(r.field_id, r.basis, r.value) for r in alone] == [(r.field_id, r.basis, r.value) for r in beside if r.field_id in SEGMENT_FIELDS]
