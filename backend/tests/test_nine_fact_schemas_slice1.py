"""Spec nine-fact-schemas, slice 1: pay, green bonds, nature and EU taxonomy ask for printed facts only (AC-1 to AC-4, AC-6).
AC-5, the Green Bonds page, is in test_green_bonds_from_reading.py."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from arp.api.deps import get_run_store
from arp.api.main import app
from arp.config import Settings
from arp.db.fields import SchemaRegistry
from arp.extraction import pipeline
from arp.normalise.value import PeriodValue, typed_value
from arp.presets.registry import PRESETS
from arp.schemas.common import DocType
from arp.schemas.datapoints import DataPointSchema, ExtractedField, ValueState
from tests import test_object_types_run
from tests.test_object_types import _document, _fact, _Models, _object, _page
from tests.test_object_types import _run as _extract

EARLIER_PAY = Path(__file__).parent / "fixtures" / "sch_facts_pay_d342a6e8.json"  # the preset as built on main d342a6e8
LEFT_PAY = {
    "fp_metric_class", "fp_metric_esg_topic", "fp_metric_quantified", "fp_metric_result_before_adjustment",
    "fp_exec_climate_share_total_pct", "fp_exec_climate_share_variable_pct", "fp_exec_esg_share_variable_pct",
}
CHANGED_PAY = {  # an id that left -> the ids that ask for its facts
    "fp_metric_target_level": {"fp_metric_group_target"}, "fp_metric_method_published": {"fp_metric_formula"}, "fp_metric_outside_check": {"fp_metric_result_source"},
    "fp_metric_adjusted": {"fp_metric_goal_adjusted", "fp_metric_result_adjusted"}, "fp_gov_planned_changes": {"fp_gov_changes_planned"},
    "fp_safeguard_limit_years": {"fp_safeguard_reach_years", "fp_safeguard_build_up_years", "fp_safeguard_after_leaving_years"},
}


def _ids(preset_id: str) -> list[str]:
    body = TestClient(app).get(f"/api/extraction/presets/{preset_id}")
    assert body.status_code == 200, body.text
    return [f["field_id"] for f in body.json()["fields"]]


def test_pay_asks_for_87_printed_facts():  # AC-1
    ids = _ids("sch_facts_pay")
    assert len(ids) == len(set(ids)) == 87
    assert not (LEFT_PAY | set(CHANGED_PAY)) & set(ids)
    assert set().union(*CHANGED_PAY.values()) <= set(ids)


def test_green_bonds_keep_the_use_category_and_ask_for_heat_apart():  # AC-2
    ids = _ids("sch_facts_green_bonds")
    assert len(ids) == len(set(ids)) == 33
    assert {"gbf_use_category", "gbf_generation", "gbf_heat_generation"} <= set(ids) and not [i for i in ids if i.startswith("gbf_pillar_")]


def test_nature_reads_every_printed_target_as_an_entry_of_a_list():  # AC-3
    schema = PRESETS["sch_nature_numbers"]()
    assert len(_ids("sch_nature_numbers")) == 31
    assert [t.type_id for t in schema.object_types] == ["nature_goal"]
    assert [f.field_id for f in schema.fields if f.object_type] == ["nt_measure", "nt_value", "nt_base_year", "nt_target_year"]
    assert not [f.field_id for f in schema.fields if f.field_id.startswith("na_target_")]


@pytest.mark.parametrize("preset_id", ["sch_facts_pay", "sch_facts_green_bonds", "sch_nature_numbers", "sch_eu_taxonomy"])
def test_a_number_printed_in_the_unit_of_its_field_is_read(preset_id):
    """A unit the reader does not know sends every value of the field to a person."""
    def read(field):
        printed = PeriodValue(value=5, raw_value_text="5", unit_text=field.unit, period_text="2025")
        return typed_value(field, printed, fiscal_year_end=None).canonical_value

    numbers = [f for f in PRESETS[preset_id]().fields if f.data_type in ("number", "percentage") and f.unit]
    assert numbers and [f.field_id for f in numbers if read(f) != 5] == []


@pytest.mark.usefixtures("pg", "reads_passages")
async def test_a_run_on_nature_reads_the_single_facts_and_the_list(monkeypatch):  # AC-3
    async def single(company_name, field, **_):
        return [ExtractedField(field_id=field.field_id, field_name=field.name, value=12.0, confidence=0.99, grounded=True, value_state=ValueState.FOUND)], False, []

    monkeypatch.setattr(pipeline, "extract_one_field", single)
    water, land = "Reduce water withdrawal by 20% by 2030 from 2019", "Restore 500 hectares of land by 2035"

    def goal(name, quote, **values):
        return _object(*(_fact(v, quote, field_id=f"nt_{k}", unit=None, year=None, page=1) for k, v in values.items()), name=name)

    llm = _Models(lambda *_: [goal("Water withdrawal", water, measure="water withdrawal", target_year=2030, base_year=2019), goal("Land", land, measure="land", target_year=2035)])
    schema = PRESETS["sch_nature_numbers"]()
    kept = [f for f in schema.fields if f.object_type or f.field_id == "na_sites_total"]
    rows = await _extract(llm, schema.model_copy(update={"fields": kept}), _document([_page("Nature targets", water, land)]))
    assert [r.value for r in rows if r.field_id == "na_sites_total"] == [12.0]
    assert {(r.object_name, r.value) for r in rows if r.field_id == "nt_target_year"} == {("Water withdrawal", 2030), ("Land", 2035)}


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(anthropic_api_key="unused", gemini_api_key="unused", evidence_profile="fulltext", runs_dir=tmp_path / "runs",
                    cache_dir=tmp_path / "cache", documents_dir=tmp_path / "docs", discovery_state_dir=tmp_path / "disc")


@pytest.mark.usefixtures("pg", "reads_passages")
async def test_a_finished_pay_run_keeps_its_91_fields_and_values_after_the_new_version_is_released(settings, monkeypatch):  # AC-6
    earlier = DataPointSchema.model_validate_json(EARLIER_PAY.read_text(encoding="utf-8"))
    quote = "CO2 goal of the annual bonus with a weight of 25%"
    report = _document([_page("Remuneration report", quote)]).model_copy(update={"doc_type": DocType.ANNUAL_REPORT_10K})
    monkeypatch.setattr(test_object_types_run, "REPORT", report)

    def answer(_reading, prompt):
        if "Object type: Performance measure" not in prompt:
            return []
        return [_object(_fact(25.0, quote, field_id="fp_metric_weight_pct", unit="%", page=1), _fact(True, quote, field_id="fp_metric_quantified", unit=None, page=1), name="CO2 goal")]

    store, run_id = await test_object_types_run._run(settings, earlier, _Models(answer))
    monkeypatch.setitem(app.dependency_overrides, get_run_store, lambda: store)
    client = TestClient(app)

    def opened() -> tuple[dict, dict]:
        summary = client.get(f"/api/extraction/runs/{run_id}/results/summary").json()
        (row,) = client.get(f"/api/extraction/runs/{run_id}/results").json()["results"]
        return summary, {f["field_id"]: f["value"] for f in row["fields"]}

    before = opened()
    registry = SchemaRegistry(settings.postgres_dsn)
    new, released = registry.release_builtin(PRESETS["sch_facts_pay"](), released_by="system:builtin")
    assert released and len(new.fields) == 87
    summary, values = opened()
    assert (summary, values) == before
    assert len(summary["field_names"]) == 91 and {"fp_metric_quantified", "fp_safeguard_limit_years"} <= set(summary["field_names"])
    assert (values["fp_metric_weight_pct"], values["fp_metric_quantified"]) == (25.0, True)
