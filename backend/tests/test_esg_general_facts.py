"""Spec esg-general-facts, slice 2: the preset `sch_facts_esg_general` and the data file that holds it."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

import arp.presets.fact_vocabulary as vocabulary
from arp.cli.extraction import extract_app
from arp.db.fields import SchemaRegistry
from arp.planning.applicability import plan_fields
from arp.presets.fact_vocabulary import build_esg_general_facts_schema
from arp.presets.registry import PRESETS
from arp.schemas.common import CompanyRef
from arp.schemas.datapoints import DataPointSchema, FieldDefinition
from arp.schemas.rules import FormulaRule
from tests.test_presets_infra import _client

DATA = Path(vocabulary.__file__).parent / "data"
HASH = "1cb5df46f2264322afe7af940bb54d993b3cc20514cff9f11c4d9db57a560da5"
EVERYONE = {"governance_body", "capital_spend", "ai_use", "ai_topic", "ai_rules", "ai_training", "revenue_split"}
SCHEMA = build_esg_general_facts_schema()


def _asked(isic_code: str | None) -> list[str]:
    asked, _ = plan_fields(SCHEMA, CompanyRef(company_id="c1", name="A", isic_code=isic_code))
    return [f.field_id for f in asked]


def test_the_data_file_is_the_one_the_spec_names():  # AC-25
    assert hashlib.sha256((DATA / "facts_esg_general.json").read_bytes()).hexdigest() == HASH


def test_the_preset_has_37_types_225_fields_and_48_formula_rules():  # AC-18
    rules = [r for f in SCHEMA.fields for r in f.rules]
    assert (len(SCHEMA.object_types), len(SCHEMA.fields), len(rules), len({r.rule_id for r in rules})) == (37, 225, 48, 48)
    assert all(isinstance(r, FormulaRule) for r in rules)


def test_the_preset_is_served_with_its_object_types_fields_and_rules(tmp_path):  # AC-18
    body = _client(tmp_path, "viewer").get("/api/extraction/presets/sch_facts_esg_general")
    assert body.status_code == 200
    schema = body.json()
    rules = [r for f in schema["fields"] for r in f.get("rules", [])]
    assert (len(schema["object_types"]), len(schema["fields"]), len(rules), len({r["rule_id"] for r in rules})) == (37, 225, 55, 55)
    assert {r["kind"] for r in rules} == {"formula"}


def test_the_preset_list_keeps_the_earlier_presets_and_adds_the_new_one():  # AC-19
    out = CliRunner().invoke(extract_app, ["presets", "list"]).output.splitlines()
    ids = [line.split("\t")[0] for line in out]
    assert ids == list(PRESETS) and ids[ids.index("sch_facts_green_bonds") + 1] == "sch_facts_esg_general"
    assert "sch_facts_esg_general\tESG general facts\t225 fields" in out


def test_a_company_in_cement_is_asked_everything():  # AC-21
    assert _asked("2394") == [f.field_id for f in SCHEMA.fields]


def test_a_hotel_is_asked_only_what_has_no_sector():  # AC-22
    asked = set(_asked("5510"))
    assert asked == {f.field_id for f in SCHEMA.fields if f.object_type in EVERYONE} and len(asked) == 41


def test_a_company_without_a_sector_code_is_asked_everything():  # AC-23
    assert len(_asked(None)) == 225


def test_every_rule_does_what_its_examples_say_and_has_both_kinds():  # AC-24
    assert SCHEMA.release_problem() is None
    for f in SCHEMA.fields:
        for rule in f.rules:
            assert {e.expect for e in rule.examples} >= {"kept", "broken"}, rule.rule_id


def _file(rule: dict) -> dict:
    return {
        "schema_id": "sch_x", "name": "X", "description": "d", "sector_codes": [], "doc_types": [],
        "object_types": [{
            "type_id": "emissions", "name": "Emissions", "description": "d", "search_queries": ["q"],
            "features": [{"id": "f1", "name": "Scope 1", "type": "number", "definition": "d", "keywords": ["k"], "unit": "tCO2e", "rules": [rule]}]}]}


def test_a_rule_that_reads_a_field_that_does_not_exist_stops_the_build_and_names_the_rule(tmp_path, monkeypatch):  # AC-26
    (tmp_path / "x.json").write_text(json.dumps(_file({"rule_id": "r1", "formula": "[Scope 1] = [No such field]", "examples": []})))
    monkeypatch.setattr(vocabulary, "_DATA", tmp_path)
    with pytest.raises(ValueError, match="r1"):
        vocabulary._schema("x.json")


def test_a_type_without_a_sector_list_takes_the_one_of_the_file(tmp_path, monkeypatch):
    data = _file({"rule_id": "r1", "formula": "[Scope 1] >= 0", "examples": [{"values": {"f1": 1}, "expect": "kept"}, {"values": {"f1": -1}, "expect": "broken"}]})
    data["sector_codes"] = ["24"]
    (tmp_path / "x.json").write_text(json.dumps(data))
    monkeypatch.setattr(vocabulary, "_DATA", tmp_path)
    assert vocabulary._schema("x.json").fields[0].applicability_rules.sector_codes == ["24"]


MAIN = {  # sha256 of the JSON of each preset (without `created_at`) as built on main a324d34, before the data file gained rules; pay as of spec executive-pay-schema; green bonds as of 2027-01-01 (loans, eligible amounts and regions told apart)
    "build_cement_facts_schema": "a2aefd263b086bb02caa596353b0f648b0b4fc8aef60fa1e8e5346772c2501fc",
    "build_pay_facts_schema": "374905d3f76bc0da5c45d7850a5d459d1b863f2b3c5d5846b9dc7d2b1dfda4e3",
    "build_green_bond_facts_schema": "85729a50672ee71814a880e89eb0a2923d86964bc7c5025d40afa88ace0e8eb7",
}


@pytest.mark.parametrize("builder", MAIN)
def test_the_three_earlier_presets_are_as_on_main(builder):  # AC-27
    dump = getattr(vocabulary, builder)().model_dump(mode="json", exclude={"created_at"})
    assert hashlib.sha256(json.dumps(dump, sort_keys=True).encode()).hexdigest() == MAIN[builder]


def test_the_preset_is_installed_and_released(pg, tmp_path):  # AC-20
    installed = _client(tmp_path, "analyst").post("/api/extraction/presets/sch_facts_esg_general/install")
    assert installed.status_code == 200
    released = _client(tmp_path, "approver").post(f"/api/extraction/schemas/sch_facts_esg_general/versions/{installed.json()['version']}/release")
    assert released.status_code == 200 and DataPointSchema.model_validate(released.json()).release_flag


def test_the_version_that_asked_about_pay_keeps_its_fields(pg):  # executive-pay-schema AC-15
    registry, now = SchemaRegistry(pg), PRESETS["sch_facts_esg_general"]()
    pay = FieldDefinition(field_id="pp_target_value", name="Goal of the climate measure in pay", description="d", data_type="number", extraction_instructions="i")
    registry.release_builtin(now.model_copy(update={"fields": [*now.fields, pay]}), released_by="a")
    after, released = registry.release_builtin(now, released_by="a")
    assert released and (after.version, len(after.fields)) == (2, 225)
    assert registry.get("sch_facts_esg_general", 1).fields[-1].field_id == "pp_target_value"


# --- A run with the preset and a stand-in for the model (AC-28, AC-29) ---

LINES = [  # field, quote, value, answers
    ("es_s1_t", "Scope 1 emissions of the group were 100 tCO2e", 100, {"level": "group", "net": "gross", "gas": "co2e"}),
    ("es_s2_t", "Scope 2 market-based emissions of the group were 10 tCO2e", 10, {"level": "group", "s2": "market"}),
    ("es_s2_t", "Scope 2 location-based emissions of the group were 90 tCO2e", 90, {"level": "group", "s2": "location"}),
]


async def _run_with_total(total: int):
    from tests.test_object_types import _document, _fact, _Models, _object, _page, _run

    together = f"Scope 1 and 2 emissions together were {total} tCO2e"
    page = _page(*(quote for _, quote, _, _ in LINES), together)
    facts = [_fact(value, quote, field_id=field_id, unit="tCO2e", page=1, **answers) for field_id, quote, value, answers in LINES]
    facts.append(_fact(total, together, field_id="es_s12_t", unit="tCO2e", page=1, level="group", s2="market", net="gross"))
    llm = _Models(lambda _reading, prompt: [_object(*facts)] if "Object type: Greenhouse gas emissions" in prompt else [])
    return await _run(llm, SCHEMA, _document([page]))


def _total_row(rows):
    return next(r for r in rows if r.field_id == "es_s12_t")


@pytest.mark.usefixtures("pg")
async def test_a_total_that_does_not_add_up_goes_to_review():  # AC-28
    rows = await _run_with_total(190)
    (check,) = [c for c in _total_row(rows).checks if c.check_id == "rule.esg_r01"]
    assert check.outcome == "fail" and _total_row(rows).route == "review"
    assert [r.field_id for r in rows if "check:rule.esg_r01" in r.route_reasons] == ["es_s12_t"]


@pytest.mark.usefixtures("pg")
async def test_a_total_that_adds_up_is_kept():  # AC-29
    rows = await _run_with_total(110)
    (check,) = [c for c in _total_row(rows).checks if c.check_id == "rule.esg_r01"]
    assert check.outcome == "pass" and not [r for r in rows if "check:rule.esg_r01" in r.route_reasons]


async def test_a_negative_revenue_line_such_as_eliminations_passes_the_plausibility_checks():
    from arp.checks.runner import run_checks
    from arp.checks.types import CheckContext
    from arp.schemas.datapoints import ExtractedField, is_failing

    spec = next(f for f in SCHEMA.fields if f.field_id == "rv_amount")
    row = ExtractedField(field_id="rv_amount", field_name=spec.name, value=-500_000_000, canonical_value=-5e8, canonical_unit=spec.unit, confidence=1,
                         grounded=True, value_state="found", period_end="2025-12-31")
    ctx = CheckContext(company=CompanyRef(company_id="c1", name="A"), issuer_key="k", schema=SCHEMA, documents_by_id={}, record_fields=[row])
    assert [c.check_id for c in await run_checks(spec, row, ctx) if is_failing(c) and c.check_id.startswith("plausibility.")] == []


@pytest.mark.usefixtures("pg")
def test_a_register_that_released_the_first_content_takes_the_corrected_revenue_field_and_the_sector_preset():
    """`rv_amount` once had no range; its changed content is field version 2, so a released register accepts it."""
    from arp.db.fields import SchemaRegistry
    from arp.schemas.datapoints import CheckConfig

    first = SCHEMA.model_copy(update={"fields": [
        f.model_copy(update={"version": 1, "check_config": CheckConfig(non_negative=True)}) if f.field_id == "rv_amount" else f for f in SCHEMA.fields]})
    registry = SchemaRegistry()
    registry.release_builtin(first, released_by="system:builtin")
    for preset_id in ("sch_facts_esg_general", "sch_facts_esg_sector"):
        _, released = registry.release_builtin(PRESETS[preset_id](), released_by="system:builtin")
        assert released
    revenue = next(f for f in registry.latest_released("sch_facts_esg_general").fields if f.field_id == "rv_amount")
    assert (revenue.version, revenue.check_config.min_value) == (4, -1e15)  # 4: the template keys and the reading of "m" as million moved it up one version each (spec schema-per-extraction)
