"""Spec schema-per-extraction, slice 2: the 17 shipped presets carry the template keys and the three check levels (AC-12 to AC-18)."""

import json
from pathlib import Path

from arp.presets.registry import BUILDERS, PRESETS
from arp.schemas.datapoints import FieldDataType
from arp.schemas.schema_template import open_entries
from arp.schemas.template_fill import NOTE

FIXTURES = Path(__file__).parent / "fixtures"
NUMBERS = (FieldDataType.NUMBER, FieldDataType.CURRENCY_AMOUNT, FieldDataType.PERCENTAGE)
LEVEL_2 = ("le_of:", "sum_of", "part_of", "ratio_of", "sum_target", "rule:")


def _fields():
    return [(sid, f) for sid, build in PRESETS.items() for f in build().fields]


def _numbers():
    return [(sid, f) for sid, f in _fields() if f.data_type in NUMBERS and not (f.derived_rule or f.computed_from)]


def test_ac12_no_field_was_added_or_removed():
    expected = json.loads((FIXTURES / "schema_field_ids_ca522b5f.json").read_text())
    assert {sid: [f.field_id for f in build().fields] for sid, build in PRESETS.items()} == expected


def test_ac5_no_field_of_a_preset_misses_a_template_entry():
    assert [(sid, f.field_id, open_entries(f)) for sid, f in _fields() if open_entries(f)] == []


def test_ac13_every_field_of_a_big_schema_has_a_group():
    assert [(sid, f.field_id) for sid, build in PRESETS.items() if len(build().fields) >= 10
            for f in build().fields if not f.group or len(f.group) > 60] == []


def test_ac14_every_number_has_a_limit():
    assert [(sid, f.field_id) for sid, f in _numbers()
            if f.check_config.min_value is None and f.check_config.max_value is None and not f.check_config.non_negative] == []


def test_ac15_only_an_actual_number_is_compared_with_last_year():
    wrong = [(sid, f.field_id) for sid, f in _numbers()
             if (f.value_kind == "actual") != (f.check_config.prior_change_max == 0.5) and f.value_kind is not None]
    assert wrong == []
    assert [f.field_id for _, f in _numbers() if f.value_kind in ("base_year", "target", "change") and f.check_config.prior_change_max is not None] == []


def test_ac16_the_rules_across_fields_are_the_pinned_ones():
    pinned = json.loads((FIXTURES / "level2_ca522b5f_plus.json").read_text())
    for sid, entries in pinned.items():
        built = {f.field_id: [k for k in f.rule_keys() if k.startswith(LEVEL_2)] for f in PRESETS[sid]().fields}
        assert {i: keys for i, keys in built.items() if keys} == entries
        old = {f.field_id: [k for k in f.rule_keys() if k.startswith(LEVEL_2)] for f in BUILDERS[sid]().fields}
        assert all(set(keys) <= set(built[i]) for i, keys in old.items())  # a rule that was there stays


def test_ac17_a_changed_schema_says_who_drafted_the_keys():
    assert [sid for sid, build in PRESETS.items() if not build().description.endswith(NOTE)] == []


def test_ac18_a_field_that_gained_keys_is_one_version_higher_and_the_rest_are_as_before():
    for sid, build in PRESETS.items():
        old = {f.field_id: f for f in BUILDERS[sid]().fields}
        for f in build().fields:
            assert f.version in (old[f.field_id].version, old[f.field_id].version + 1), f.field_id
            assert (f.model_dump() == old[f.field_id].model_dump()) == (f.version == old[f.field_id].version), f.field_id


def test_a_field_shared_by_presets_is_the_same_in_each():
    seen: dict[str, dict] = {}
    for _, f in _fields():
        assert seen.setdefault(f.field_id, f.model_dump()) == f.model_dump(), f.field_id
