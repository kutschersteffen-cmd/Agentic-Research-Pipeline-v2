"""Spec esg-sector-facts: the preset `sch_facts_esg_sector`, who is asked for what, and a negative percentage where a field allows one."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

import arp.presets.fact_vocabulary as vocabulary
from arp.checks.plausibility import check_percentage
from arp.cli.extraction import extract_app
from arp.planning.applicability import plan_fields
from arp.presets.fact_vocabulary import build_esg_general_facts_schema, build_esg_sector_facts_schema
from arp.presets.registry import BUILDERS, PRESETS
from arp.schemas.common import CompanyRef
from arp.schemas.datapoints import ExtractedField, FieldDataType, FieldDefinition
from arp.schemas.rules import FormulaRule
from tests.test_presets_infra import _client

HASH = "6674e9b102c87f029f07c9318b60f2110241bfedafa072474c2c2a1e82a65c47"
SCHEMA, GENERAL = build_esg_sector_facts_schema(), build_esg_general_facts_schema()
CEMENT_TYPES = {"sector_intensity", "product_output", "land_use", "land_conversion", "recycled_material", "ccus", "fossil_capex", "fossil_exit", "kiln_fuel",
                "low_carbon_product"}
EARLIER = {  # sha256 of the JSON of each earlier preset (without `created_at`) as built on the base of this change; transition numbers as of spec executive-pay-schema; green, EU taxonomy, nature, pay, green bonds and company profile as of spec nine-fact-schemas
    "sch_green_lowcarbon": "218a793a43470a270a41942f0ea12a86e4659e057a4c058cbef01abe165462af",
    "sch_eu_taxonomy": "e656fb5e6cc1fce586ffb273719e0bc69392b6f6f0cb58dcab2fdcc6b05204c7",
    "transition_plan_indicators": "129822801ed17521c58968e4455f8efe51fed3cc40e2ff44551daeca0726d0d0",
    "sch_transition_capex": "70b88f7a7fb84b1c11717033cba343ba9c1ec5eac6b3e68b8d59c8237bfabda2",
    "sch_transition_plan_actions": "3b240d85c87e2c269bf81bcca139b9fb95fa45974bd6c7e8ebcdd27bcb2a3d0e",
    "sch_transition_delivery_kpis": "c59c025b97c242041cc0f57220f983b8a98f8d05603613cea1b84c7a7f2a2fc6",
    "sch_sector_kpis": "719aabd0527d17ebb06d94d0de9284edb3f6870e51540fdc290300fb661f77e6",
    "sch_segment_revenue": "3d44bb72bfb5cc2479aaeafcfefce563230aed50147dce084ce2da4c97edc324",
    "sch_transition_numbers": "6cd8734a6a1f76c337274da28e6144bb2cfcc000ffcaec4302e4fc32ac0faead",
    "sch_nature_numbers": "f34ced91af207a541e91ba89605f567d77a586c584e534f7e05e3cd0e578e91e",
    "sch_company_profile": "bed16c3192d8d0787d8c6196848723280c198a8dfeb250bf3303ccfcaf1f4592",
    "sch_green_bond_report": "acba8d67b5512f48ac166f3573c90ec24102b5afbab975e10ed974676fdc221f",
    "sch_facts_cement": "a2aefd263b086bb02caa596353b0f648b0b4fc8aef60fa1e8e5346772c2501fc",
    "sch_facts_pay": "f169b5ab2028b67120a71ec1258fe192eca28e43104524623ff622d3a6abeb16",
    "sch_facts_green_bonds": "772ca0a919392b0dcb75f3306ccc41077c5b5e9e653a961c2bb50aa222db6c07",
}
GENERAL_WITHOUT_REVENUE = "d73023b61864e29dadfd862896801e5918cfa40f49067bdb5bf2fd2d8a037446"  # the general preset without `rv_amount`, after the corrections of its first run


def _asked(isic_code: str) -> list[str]:
    asked, _ = plan_fields(SCHEMA, CompanyRef(company_id="c1", name="A", isic_code=isic_code))
    return [f.field_id for f in asked]


def _field(field_id: str) -> FieldDefinition:
    return next(f for f in SCHEMA.fields if f.field_id == field_id)


def test_the_preset_is_served_with_its_object_types_fields_and_rules(tmp_path):  # AC-1
    body = _client(tmp_path, "viewer").get("/api/extraction/presets/sch_facts_esg_sector")
    assert body.status_code == 200
    schema = body.json()
    rules = [r for f in schema["fields"] for r in f.get("rules", [])]
    assert (len(schema["object_types"]), len(schema["fields"]), len(rules), len({r["rule_id"] for r in rules})) == (56, 237, 91, 91)
    assert {r["kind"] for r in rules} == {"formula"}


def test_the_preset_list_holds_the_sector_preset_after_the_general_one():  # AC-2
    ids = [line.split("\t")[0] for line in CliRunner().invoke(extract_app, ["presets", "list"]).output.splitlines()]
    assert ids == list(PRESETS) and ids[ids.index("sch_facts_esg_general") + 1] == "sch_facts_esg_sector" and ids[-4:] == ["sch_facts_esg_sector", "sch_ai", "sch_proxy", "sch_transition"]


def test_the_preset_is_installed_and_released(pg, tmp_path):  # AC-3
    installed = _client(tmp_path, "analyst").post("/api/extraction/presets/sch_facts_esg_sector/install")
    assert installed.status_code == 200
    released = _client(tmp_path, "approver").post(f"/api/extraction/schemas/sch_facts_esg_sector/versions/{installed.json()['version']}/release")
    assert released.status_code == 200 and released.json()["release_flag"] is True


def test_a_cement_company_is_asked_the_ten_types_of_its_industry():  # AC-4
    asked = set(_asked("2394"))
    assert asked == {f.field_id for f in SCHEMA.fields if f.object_type in CEMENT_TYPES} and len(asked) == 36


def test_a_software_company_is_asked_nothing():  # AC-5
    assert _asked("6201") == []


def test_the_sector_preset_shares_no_id_with_any_other_preset():  # AC-6
    def ids(schema) -> list[set[str]]:
        return [{f.field_id for f in schema.fields}, {t.type_id for t in schema.object_types}, {r.rule_id for f in schema.fields for r in f.rules}]

    for preset_id, build in PRESETS.items():
        if preset_id != "sch_facts_esg_sector":
            assert [a & b for a, b in zip(ids(build()), ids(SCHEMA), strict=True)] == [set(), set(), set()], preset_id


def test_every_rule_does_what_its_examples_say_and_has_both_kinds():  # AC-7
    assert SCHEMA.release_problem() is None
    for f in SCHEMA.fields:
        for rule in f.rules:
            assert isinstance(rule, FormulaRule) and {e.expect for e in rule.examples} >= {"kept", "broken"}, rule.rule_id


def test_the_data_file_is_the_one_the_spec_names():  # AC-8
    assert hashlib.sha256((Path(vocabulary.__file__).parent / "data" / "facts_esg_sector.json").read_bytes()).hexdigest() == HASH


@pytest.mark.parametrize("preset_id", EARLIER)
def test_the_earlier_presets_are_as_before(preset_id):  # AC-9
    dump = BUILDERS[preset_id]().model_dump(mode="json", exclude={"created_at"})  # the builders; PRESETS adds the template keys
    assert hashlib.sha256(json.dumps(dump, sort_keys=True).encode()).hexdigest() == EARLIER[preset_id]


def test_the_general_preset_is_as_before_except_for_the_revenue_of_a_part():  # AC-9
    dump = GENERAL.model_dump(mode="json", exclude={"created_at"})
    dump["fields"] = [f for f in dump["fields"] if f["field_id"] != "rv_amount"]
    assert hashlib.sha256(json.dumps(dump, sort_keys=True).encode()).hexdigest() == GENERAL_WITHOUT_REVENUE


def _percentage(field: FieldDefinition, value: float):
    row = ExtractedField(field_id=field.field_id, field_name=field.name, value=value, confidence=1, grounded=True)
    return check_percentage(field, row, None)[0].outcome


def test_a_percentage_may_be_negative_down_to_the_start_of_its_range():  # AC-10, AC-11
    field = _field("bd_lfl_pct")
    assert field.check_config.min_value == -100
    assert (_percentage(field, -10), _percentage(field, -150)) == ("pass", "fail")


def test_a_percentage_without_a_range_may_not_be_negative():  # AC-12
    field = FieldDefinition(field_id="p", name="P", description="d", data_type=FieldDataType.PERCENTAGE, extraction_instructions="i")
    assert _percentage(field, -10) == "fail"
