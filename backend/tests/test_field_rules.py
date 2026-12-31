"""Spec schema-workbench-a, slice 3: a schema's rules as one list (AC-56), and the mark "during extraction" (AC-33, AC-58)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from arp.checks.field_rules import rule_level, schema_rules
from arp.domains.argus.projects.rules import apply_rules
from arp.domains.argus.projects.schema_copy import build_copy
from arp.presets.registry import PRESETS
from arp.schemas.datapoints import CheckConfig, DataPointSchema
from arp.schemas.rules import RequiresRule
from tests.test_computed_fields import _field

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "field_rules.json").read_text(encoding="utf-8"))


def _listed(schema: DataPointSchema) -> list[dict]:
    return [{"key": r.key, "field_id": r.field_id, "sentence": r.sentence, "reads": list(r.reads), "during": r.during, "level": r.level} for r in schema_rules(schema)]


def test_the_list_is_the_one_the_browser_shows():  # AC-56
    assert _listed(DataPointSchema.model_validate(FIXTURE["schema"])) == FIXTURE["rules"]


def test_the_checks_every_value_gets_have_a_level_too():  # schema-template, schema-per-extraction AC-42
    field = _field("a", rules=[{"rule_id": "n", "kind": "formula", "test": {"left": {"field": "a"}, "op": "<=", "right": {"value": 1}}, "if_broken": "note"}])
    levels = {"range": 1, "non_negative": 1, "data_type": 1, "allowed_values": 1, "le_of:b": 2, "sum_of": 2, "rule:n": 3, "prior_change_max": 3, "cross_source_tolerance": 3}
    assert {key: rule_level(key, field) for key in levels} == levels


@pytest.mark.parametrize("preset_id", PRESETS)
def test_every_check_and_rule_of_a_preset_is_one_row(preset_id):  # AC-56
    schema = PRESETS[preset_id]()
    rules = schema_rules(schema)
    ids = {f.field_id for f in schema.fields} - {f.name for f in schema.fields}
    for field in schema.fields:
        c, rows = field.check_config, [r for r in rules if r.field_id == field.field_id]
        wanted = [*c.le_of, c.sum_of, c.min_value is not None or c.max_value is not None, c.non_negative, c.part_of, c.ratio_of]
        assert len(rows) == sum(map(bool, wanted)) + len(field.rules)
        assert len({r.key for r in rows}) == len(rows)
        assert not [r.sentence for r in rows for i in ids if i in r.sentence.split()]


def test_a_key_without_its_rule_is_refused():  # AC-58
    with pytest.raises(ValidationError, match="during_extraction names no rule: range"):
        _field("A", during_extraction=["range"])


def test_a_field_without_the_mark_is_stored_as_before():
    assert "during_extraction" not in _field("A").model_dump()
    assert "equals" not in RequiresRule(rule_id="r", kind="requires", field="A").model_dump()


def test_a_copy_names_its_own_fields():  # AC-33
    b = _field("B", check_config=CheckConfig(le_of=["A"], min_value=0), during_extraction=["le_of:A", "range"])
    copy = build_copy("esg", "ESG", DataPointSchema(name="S", fields=[_field("A"), b])).fields[1]
    assert copy.check_config.le_of == ["esg__A"] and copy.during_extraction == ["le_of:esg__A", "range"]


def test_a_project_that_drops_a_rule_drops_its_mark(pg):
    b = _field("B", check_config=CheckConfig(max_value=5, non_negative=True), during_extraction=["range", "non_negative"])
    schema = DataPointSchema(name="S", fields=[b])
    changed = apply_rules(schema, {"B": {"check_config": {"max_value": None}}})
    assert changed.fields[0].during_extraction == ["non_negative"]
