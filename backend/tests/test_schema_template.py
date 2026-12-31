"""The one template of every extraction schema: what a field still misses, and what the model reads."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from arp.api.main import app
from arp.db.fields import SchemaRegistry
from arp.schemas.datapoints import CheckConfig, ComputedFrom, DataPointSchema, FieldDefinition
from arp.schemas.schema_template import TEMPLATE, open_entries, template_problem

FULL = {
    "field_id": "capex_share", "name": "Low-carbon capex share", "description": "Low-carbon capex in percent of total capex.",
    "data_type": "percentage", "unit": "%", "extraction_instructions": "Take the Taxonomy-aligned share.", "whose": "company", "value_kind": "actual",
    "measured_against": "Total capex", "does_not_count": "Spending that is only Taxonomy-eligible",
    "seed_keywords": ["low-carbon capex", "green capex", "CapEx KPI"], "check_config": CheckConfig(min_value=0, max_value=100),
}


def field(**change) -> FieldDefinition:
    return FieldDefinition(**{**FULL, **change})


# The same cases hold for the screen: frontend/tests/schemaTemplate.test.tsx.
GAPS = json.loads((Path(__file__).parent / "fixtures" / "schema_template_gaps.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", GAPS["cases"], ids=lambda c: ", ".join(c["missing"]) or "complete")
def test_open_entries(case):
    keys = {k: v for k, v in {**GAPS["field"], **case["change"]}.items() if v is not None}
    assert open_entries(FieldDefinition(**keys)) == case["missing"]


def test_a_field_of_an_object_type_needs_no_whose_and_a_made_field_nothing():
    assert open_entries(field(whose=None, object_type="bond")) == []
    made = FieldDefinition(name="Sum", description="", data_type="number", extraction_instructions="", computed_from=ComputedFrom(formula="sum", inputs=["a", "b"]))
    assert open_entries(made) == []


def test_template_problem_names_the_first_field_and_counts_the_rest():
    bad = [field(field_id=f"f{n}", name=f"F{n}", whose=None, value_kind=None) for n in range(3)]
    assert template_problem(DataPointSchema(name="S", fields=[field()])) is None
    assert template_problem(DataPointSchema(name="S", fields=bad[:1])) == "“F0” is not filled yet: Whose value, Which value."
    assert template_problem(DataPointSchema(name="S", fields=bad[:2])) == "“F0” is not filled yet: Whose value, Which value. 1 more field has gaps."
    assert template_problem(DataPointSchema(name="S", fields=bad)) == "“F0” is not filled yet: Whose value, Which value. 2 more fields have gaps."


def test_every_entry_names_real_keys_and_every_gap_is_an_entry():
    assert {k for e in TEMPLATE for k in e.keys} <= FieldDefinition.model_fields.keys()
    empty = field(name="", description="", extraction_instructions="", whose="part", value_kind=None, measured_against=None, does_not_count=None,
                  seed_keywords=[], check_config=CheckConfig())
    assert set(open_entries(empty)) <= {e.name for e in TEMPLATE}
    assert {e.level for e in TEMPLATE} == {None, 1, 2, 3}


def test_the_model_is_told_whose_value_it_is_even_before_the_part_has_a_name():
    assert "Whose value: only a part of the company, never the total of the company." in field(whose="part").model_instructions
    assert "copy the words that say which one into basis_text." in field(whose="either").model_instructions


def test_unset_keys_stay_out_of_the_dump():
    plain = FieldDefinition(name="A", description="a", data_type="string", extraction_instructions="a").model_dump()
    assert not {"group", "whose", "part", "part_words", "value_kind", "measured_against", "does_not_count", "unit_as_printed"} & plain.keys()
    assert field().model_dump()["whose"] == "company"


def test_the_model_reads_the_meaning():
    assert field(whose="part", part="the cement business", part_words=["cement", "clinker"], exclusion_keywords=["pro forma"]).model_instructions == (
        "Take the Taxonomy-aligned share.\n"
        "Whose value: only the cement business (named as: cement; clinker), never the total of the company.\n"
        "Which value: the actual value the company reached or spent, never a target or a plan.\n"
        "Measured against: Total capex.\n"
        "Does not count: Spending that is only Taxonomy-eligible.\n"
        "Never take the value from a sentence or table row that contains: pro forma.")
    assert field(whose=None, value_kind=None, measured_against=None, does_not_count=None).model_instructions == "Take the Taxonomy-aligned share."


def test_the_api_gives_the_template():
    entries = TestClient(app).get("/api/extraction/schema-template").json()
    assert [e["name"] for e in entries] == [e.name for e in TEMPLATE]
    assert entries[-1]["level"] == 3 and entries[0]["level"] is None


def test_a_version_with_gaps_is_not_released_and_its_first_field_says_what_misses(pg):  # AC-37, AC-38, AC-42
    registry = SchemaRegistry(pg)
    gaps = dict(whose=None, value_kind=None, does_not_count=None, check_config=CheckConfig(), data_type="currency_amount", measured_against=None)
    schema = DataPointSchema(name="S", fields=[field(field_id="total", name="Total capex", **gaps), field(field_id="green", name="Green capex", **gaps)])
    saved = registry.save(schema)
    url = f"/api/extraction/schemas/{saved.schema_id}/versions/1/release"
    refused = TestClient(app).post(url)
    assert (refused.status_code, refused.json()["detail"]) == (
        422, "“Total capex” is not filled yet: Whose value, Which value, What does not count, Limits of the value. 1 more field has gaps.")
    assert registry.get(saved.schema_id, 1).release_flag is False
    registry.save_draft(saved, schema.model_copy(update={"fields": [field(field_id="total"), field(field_id="green")]}))
    assert TestClient(app).post(url).json()["release_flag"] is True
    other = registry.save(DataPointSchema(name="T", fields=[field(field_id="other", **gaps)]))
    assert registry.release(other.schema_id, 1).release_flag  # ARP's own ways to release do not ask
