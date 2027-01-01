"""The cards of the schema crate (spec schema-crate, AC-1 to AC-6)."""

import pytest
from fastapi.testclient import TestClient

from arp.api.main import app
from arp.db.fields import SchemaRegistry
from arp.presets.registry import PRESETS
from arp.runtime.schema_cards import schema_cards
from arp.schemas.datapoints import CheckConfig, DataPointSchema, FieldDefinition

COUNTS = ("version", "released", "fields", "numbers", "groups", "level_1", "level_2", "level_3", "with_gaps")
TEXT = {"description": "D.", "extraction_instructions": "Find it.", "seed_keywords": ["a", "b", "c"], "whose": "company"}


@pytest.fixture
def registry(pg):
    return SchemaRegistry(pg)


def cards(registry, of_theme=lambda _id: False):
    return schema_cards(registry, of_theme)


def card(registry, card_id):
    return next(c for c in cards(registry) if c["id"] == card_id)


def own(schema_id="sch_my_own", **first):
    return DataPointSchema(schema_id=schema_id, name="My own", description="", fields=[
        FieldDefinition(**{"field_id": "s_a", "name": "Share", "data_type": "percentage", "group": "Shares",
                           "check_config": CheckConfig(max_value=10, prior_change_max=None), **TEXT, **first}),
        FieldDefinition(field_id="s_b", name="Kind", data_type="enum", allowed_values=["x", "y"], **TEXT),
        FieldDefinition(field_id="s_c", name="Part", data_type="number", unit="t", check_config=CheckConfig(le_of=["s_a"]), **TEXT),
    ])


def test_ac1_an_empty_register_gives_the_kinds_in_their_groups_without_numbers(registry):
    rows = cards(registry)
    assert [c["group"] for c in rows] == ["standard"] * 18 + ["domain"] * 8 + ["research"] * 4 + ["rulebook"] * 2
    assert all(c[key] is None for c in rows for key in COUNTS)
    assert card(registry, "sch_risk_factors_v1")["name"] == "Risk factors"
    assert card(registry, "theme_activity_values")["schema_id"] is None


def test_ac2_a_released_preset_shows_its_name_and_size(registry):
    registry.release_builtin(PRESETS["sch_company_profile"](), released_by="test")
    row = card(registry, "sch_company_profile")
    assert (row["group"], row["released"], row["fields"], row["name"]) == ("standard", True, 24, "Company profile")


def test_ac3_a_field_counts_once_for_each_level_that_checks_it(registry):
    registry.save(own())
    row = card(registry, "sch_my_own")
    assert (row["group"], row["kind"], row["version"]) == ("own", None, 1)
    assert [row[k] for k in ("fields", "numbers", "groups", "level_1", "level_2", "level_3")] == [3, 2, 1, 2, 1, 1]


def test_ac4_the_card_shows_the_latest_version(registry):
    registry.release_builtin(own(), released_by="test")
    registry.save(own().model_copy(update={"description": "Changed."}))
    row = card(registry, "sch_my_own")
    assert (row["version"], row["released"]) == (2, False)


def test_ac5_fields_with_gaps_are_counted(registry):
    filled = own().model_copy(update={"fields": [f.model_copy(update={"field_id": f"s_{i}"}) for i, f in enumerate([own().fields[1]] * 3)]})
    registry.save(filled)
    assert card(registry, "sch_my_own")["with_gaps"] == 0
    registry.save(filled.model_copy(update={"fields": [filled.fields[0].model_copy(update={"whose": None}), *filled.fields[1:]]}))
    assert card(registry, "sch_my_own")["with_gaps"] == 1


def test_ac6_a_schema_made_from_a_theme_stands_with_the_rule_book(registry):
    registry.save(own("sch_tax_v1"))
    rows = cards(registry, lambda schema_id: schema_id == "sch_tax_v1")
    assert rows[-1]["id"] == "sch_tax_v1" and rows[-1]["group"] == "rulebook"


def test_the_endpoint_answers_the_cards(registry):
    registry.save(own())
    rows = TestClient(app).get("/api/extraction/schema-cards").json()
    assert len(rows) == 33 and rows[-1]["id"] == "sch_my_own"
