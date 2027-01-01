"""Spec schema-per-extraction, slice 2: the shipped presets carry the template keys and the three check levels (AC-12 to AC-18)."""

import json
import re
from pathlib import Path

import pytest

from arp.extraction.extractor_agent import PeriodValue
from arp.normalise.value import typed_value
from arp.presets.registry import BUILDERS, PRESETS
from arp.schemas.datapoints import FieldDataType
from arp.schemas.schema_template import open_entries
from arp.schemas.template_fill import NOTE, _fills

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


# Released without a group while their schema was small; company profile and transition hold them as they are (spec nine-fact-schemas, AC-11 and AC-36).
WITHOUT_GROUP = {"cp_business_description", "cp_employees", "seg_revenue_external", "seg_revenue_internal", "seg_revenue_other", "seg_revenue_group",
                 "seg_nace_share_pct", "act_revenue_low", "act_revenue_high",
                 "tc_nh3_electrolytic_pct", "tc_meoh_electrolytic_pct", "tc_electrolysis_lc_power_pct", "tc_ccs_capex_share_pct", "tc_zev_sales_share_pct"}


def test_ac13_every_field_of_a_big_schema_has_a_group():
    assert [(sid, f.field_id) for sid, build in PRESETS.items() if len(build().fields) >= 10
            for f in build().fields if f.field_id not in WITHOUT_GROUP and (not f.group or len(f.group) > 60)] == []


def test_ac14_every_number_has_a_limit():
    assert [(sid, f.field_id) for sid, f in _numbers()
            if f.check_config.min_value is None and f.check_config.max_value is None and not f.check_config.non_negative] == []


def test_ac15_only_an_actual_number_is_compared_with_last_year():
    wrong = [(sid, f.field_id) for sid, f in _numbers()
             if (f.value_kind == "actual") != (f.check_config.prior_change_max == 0.5) and f.value_kind is not None]
    assert wrong == []
    assert [f.field_id for _, f in _numbers() if f.value_kind in ("base_year", "target", "change", "either") and f.check_config.prior_change_max is not None] == []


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
            most = _fills().get(f.field_id, {}).get("raised", 1) + bool(set(f.check_config.unit_texts) & {"m", "per year"}) + ("mass" in f.check_config.unit_texts)  # once more for each thing its unit learned
            assert f.version in (old[f.field_id].version, old[f.field_id].version + most), f.field_id
            assert (f.model_dump() == old[f.field_id].model_dump()) == (f.version == old[f.field_id].version), f.field_id


def test_a_field_shared_by_presets_is_the_same_in_each():
    seen: dict[str, dict] = {}
    for _, f in _fields():
        assert seen.setdefault(f.field_id, f.model_dump()) == f.model_dump(), f.field_id


def test_ac60_every_amount_a_model_reads_knows_that_a_small_m_is_million():
    amounts = [(sid, f) for sid, f in _numbers() if f.data_type is FieldDataType.CURRENCY_AMOUNT]
    assert len(amounts) > 80
    assert [(sid, f.field_id) for sid, f in amounts if f.check_config.unit_texts != {"m": "million"}] == []


@pytest.mark.parametrize(("unit", "canonical"), [
    ("€m", (8.8e6, "EUR")), ("m€", (8.8e6, "EUR")), ("m €", (8.8e6, "EUR")), ("USDm", (8.8e6, "USD")), ("SEK m", (8.8e6, "SEK")), ("$M", (None, None))])
def test_ac61_a_small_m_beside_a_currency_is_million_and_a_capital_one_goes_to_a_person(unit, canonical):
    amount = next(f for _, f in _numbers() if f.field_id == "green_revenue_total")
    read = typed_value(amount, PeriodValue(value=8.8, raw_value_text="8.8", unit_text=unit, period_text="FY2025"), fiscal_year_end="12-31", decimal="point")
    assert (read.canonical_value, read.canonical_unit) == canonical


@pytest.mark.parametrize("unit", ["EUR/m", "$ / m", "EUR p.m."])
def test_ac61_an_amount_per_metre_or_month_is_not_in_millions(unit):
    amount = next(f for _, f in _numbers() if f.field_id == "green_revenue_total")
    read = typed_value(amount, PeriodValue(value=8.8, raw_value_text="8.8", unit_text=unit, period_text="FY2025"), fiscal_year_end="12-31", decimal="point")
    assert read.canonical_value in (8.8, None)


@pytest.mark.parametrize(("field_id", "unit", "canonical"), [
    ("gbf_avoided_co2", "tonnes CO2e/year", "tCO2e"), ("gbf_avoided_co2", "metric tons CO2e p.a.", "tCO2e"), ("gbf_avoided_co2", "tCO2/year", "tCO2e"),
    ("gbf_energy_savings", "MWh/year", "MWh"), ("gbf_generation", "MWh per year", "MWh")])
def test_ac62_a_yearly_impact_figure_reads_its_yearly_unit(field_id, unit, canonical):
    impact = next(f for f in PRESETS["sch_facts_green_bonds"]().fields if f.field_id == field_id)
    read = typed_value(impact, PeriodValue(value=2523, raw_value_text="2523", unit_text=unit, period_text="FY2025"), fiscal_year_end="12-31", decimal="point")
    assert (read.canonical_value, read.canonical_unit, read.reasons) == (2523, canonical, [])


def test_ac63_a_field_that_may_hold_a_plan_does_not_refuse_one():
    refuses = [f.field_id for _, f in _numbers() if f.value_kind in ("either", "target") and re.search(r"\b(a plan|a forecast)\b", f.does_not_count, re.I)]
    assert refuses == []
    kinds = {f.field_id: f.value_kind for _, f in _numbers()}
    assert (kinds["ta_action_ghg_saving"], kinds["cr_amount"], kinds["hc_guidance"], kinds["ta_target_base_emissions"]) == ("either", "either", "target", "base_year")


def test_ac64_only_an_amount_is_asked_for_a_currency():
    no_amount = (FieldDataType.PERCENTAGE, FieldDataType.BOOLEAN, FieldDataType.ENUM)
    assert [f.field_id for _, f in _fields() if "ISO 4217" in f.extraction_instructions and f.data_type in no_amount] == []


def test_ac65_every_formula_has_an_example_that_keeps_it_and_one_that_breaks_it():
    assert [problem for build in PRESETS.values() if (problem := build().release_problem())] == []
    ours = {r.rule_id for _, f in _fields() for r in f.rules if r.rule_id.startswith("tpl_")}
    assert len(ours) == sum(len(keys.get("rules", [])) for keys in _fills().values()) > 30


def test_ac66_a_value_scaled_twice_or_a_wrong_year_is_outside_the_limits():
    limits = {f.field_id: f.check_config for _, f in _numbers()}
    assert [limits[i].max_value for i in ("rm_recycled_t", "es_s1_t", "revenue_total")] == [2e10, 2e10, 1e15]
    assert (limits["ta_action_year"].min_value, limits["ta_action_year"].max_value) == (1900, 2100)


def test_ac67_an_elimination_may_be_negative():
    limits = {f.field_id: f.check_config for _, f in _numbers() if f.field_id in ("seg_revenue_other", "seg_revenue_internal", "cx_net_of_disposals")}
    assert len(limits) == 3 and all(c.min_value < 0 and not c.non_negative for c in limits.values())


def test_ac68_a_share_is_compared_with_two_numbers():
    numbers = {f.field_id for _, f in _fields() if f.data_type in NUMBERS}
    assert [(f.field_id, i) for _, f in _numbers() for i in f.check_config.ratio_of if i not in numbers] == []


def test_ac69_a_segment_is_a_segment_and_the_elimination_is_not():
    part = {f.field_id: f.part for _, f in _numbers()}
    assert part["seg_revenue_external"] == part["seg_revenue_internal"] == "one reportable segment"
    assert part["seg_revenue_other"] == "consolidation, elimination and other"


def test_ac70_the_decided_definitions_stand_in_the_fields_they_concern():
    says = {f.field_id: f.extraction_instructions for _, f in _fields()}
    assert all("that the report itself calls green" in says[i] for i in ("green_revenue_total", "green_capex_total", "green_opex_total"))
    assert all("Only the part" in says[i] for i in ("gb_use_other", "gb_avoided_co2", "gbf_use_amount"))
    near = [text for field_id, text in says.items() if "The near-term target is" in text]
    assert len(near) == 8 and all("A target for Scope 1 and 2 together goes before every other" in text for text in near)


# A plan and a fact both count, and no field beside them says which: each is a rule, an assumption or a date that speaks for itself.
NOTHING_TO_TELL_APART = {
    "iv_from", "xs_from_year", "vs_combustion_end_year", "mt_flaring_end_year", "cm_dcf_cutoff_year", "sk_food_deforestation_cutoff_year",  # the year says it
    "sc_temperature", "sc_horizon", "ta_assumed_carbon_price", "ta_assumed_h2_cost",  # assumptions
    "fp_safeguard_reach_years", "fp_safeguard_build_up_years", "fp_safeguard_after_leaving_years", "fp_safeguard_limit_multiple", "fp_exec_target_total", "fp_exec_target_short_term", "fp_exec_target_long_term",  # terms of pay
    "fp_exec_target_short_term_share_pct", "fp_exec_target_long_term_share_pct", "fp_exec_maximum_total", "fp_exec_ownership_required",  # the plan has fields of its own
    "px_target_bonus", "px_target_long_term",  # terms of pay in a proxy statement
    "sk_steel_hydrogen_capacity_t", "sk_fin_sector_targets", "fe_share_pct",  # the definition asks for decided projects, targets, or an exit with its year
}


def test_ac71_an_entry_with_a_plan_or_a_fact_says_which_one_it_is():
    fields = [f for _, f in _fields()]
    stated = {f.group for f in fields if f.field_id in ("ta_action_status", "fc_project_status", "lv_status", "ec_state", "ts_status", "ns_status", "au_amount_state", "cu_status",
                                                           "fp_component_state", "fp_metric_state", "aim_status", "act_status")}
    silent = {f.field_id for f in fields if f.value_kind == "either" and "timing" not in f.distinguish and f.group not in stated}
    assert silent == NOTHING_TO_TELL_APART
