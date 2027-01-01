"""The pay schema against figures read by hand from real pay tables: its rules keep them and catch the usual misreadings."""

import json
from pathlib import Path

import pytest

from arp.checks.runner import CheckContext, check_format
from arp.extraction import number_checks
from arp.extraction.extractor_agent import PeriodValue
from arp.extraction.page_evidence import worded_pages
from arp.normalise.value import typed_value
from arp.presets.registry import PRESETS
from arp.schemas.common import CompanyRef
from arp.schemas.datapoints import ExtractedField

PAY = PRESETS["sch_facts_pay"]()
FIELDS = {f.field_id: f for f in PAY.fields}

# Chief executive, 2025 (Siemens: target pay of fiscal 2025), as the main pay table prints it.
EXECUTIVES = {
    "RWE": {"base_salary": 1540, "benefits": 8, "pension": 600, "fixed_total": 2148, "short_term": 2035, "long_term": 2818, "variable_total": 4853, "total_pay": 7001},
    "Mercedes-Benz": {"base_salary": 1876, "benefits": 70, "pension": 568, "fixed_total": 1946, "short_term": 1613, "variable_total": 6268, "total_pay": 8214,
                      "target_total": 7107, "target_short_term": 1876, "target_long_term": 2717},
    "SEGRO": {"base_salary": 816, "benefits": 21, "pension": 98, "fixed_total": 935, "short_term": 1213, "one_off": 5, "variable_total": 1218, "total_pay": 2153},
    "Novo Nordisk": {"base_salary": 7.1, "pension": 0.7, "benefits": 2.0, "short_term": 4.4, "long_term": 6.5, "total_pay": 20.7},
    "Nucor": {"base_salary": 1560000, "share_awards": 8895273, "option_awards": 2000000, "short_term": 2486203, "benefits": 3995, "total_pay": 14945471},
    "Siemens": {"target_total": 8537, "target_short_term": 1950, "target_long_term": 3500},
}
# Climate goals in pay: RWE LTI tranche 2023, Deutsche Telekom bonus 2025, SEGRO bonus 2025.
MEASURES = {
    "RWE": {"weight_pct": 33.33, "threshold_value": 328, "target_value": 313, "maximum_value": 298, "result_value": 318, "result_before_adjustment": 321},
    "Deutsche Telekom": {"group_weight_pct": 33.33, "weight_in_group_pct": 50, "threshold_value": 209, "target_value": 174, "maximum_value": 157, "result_value": 166},
    "SEGRO": {"group_weight_pct": 25, "group_measures": 4, "threshold_value": 308, "target_value": 292, "result_value": 271},
}


def _outcomes(type_id: str, prefix: str, values: dict) -> dict[str, str]:
    """Rule id -> outcome for one entry, for every rule whose field is filled."""
    own = [f for f in PAY.fields if f.object_type == type_id]
    facts = {f"{prefix}{k}": v for k, v in values.items()}
    forms = [f.for_formulas() for f in own]
    return {r.rule_id: r.verdict(forms, _facts(r, facts, forms)).outcome for f in own if f.field_id in facts for r in f.rules}


def _facts(rule, values, forms):
    from arp.core.rule_formula import example_facts

    keys = {r.key for r in rule.reads()}
    return example_facts({k: v for k, v in values.items() if k in keys}, forms)


@pytest.mark.parametrize("name", EXECUTIVES)
def test_the_rules_keep_real_pay_tables(name):
    outcomes = _outcomes("executive", "fp_exec_", EXECUTIVES[name])
    broken = {rule for rule, outcome in outcomes.items() if outcome == "broken"}
    # Mercedes-Benz prints five long-term lines and no sum, so the parts stay short of the total: a note, not a question
    assert broken == ({"pay_r17"} if name == "Mercedes-Benz" else set())
    assert "kept" in outcomes.values()


@pytest.mark.parametrize("name", MEASURES)
def test_the_rules_keep_real_climate_goals(name):
    assert "broken" not in _outcomes("pay_metric", "fp_metric_", MEASURES[name]).values()


@pytest.mark.parametrize(("name", "change"), [
    ("RWE", {"total_pay": 5646}),  # the total of the year before
    ("RWE", {"variable_total": 2818}),  # one tranche instead of the sum
    ("SEGRO", {"fixed_total": 682}),  # the line of another person
    ("SEGRO", {"total_pay": 2153000}),  # thousands counted twice
    ("Nucor", {"share_awards": 889527}),  # a digit lost
    ("Novo Nordisk", {"long_term": 22.5}),  # the line of another group
    ("Mercedes-Benz", {"target_total": 3829}),  # the column of another person
])
def test_the_rules_catch_usual_misreadings(name, change):
    assert "broken" in _outcomes("executive", "fp_exec_", {**EXECUTIVES[name], **change}).values()


def test_a_goal_outside_its_own_range_is_caught():
    assert "broken" in _outcomes("pay_metric", "fp_metric_", {**MEASURES["RWE"], "target_value": 252}).values()  # the goal of the 2025 tranche


def test_every_rule_does_what_its_examples_say():
    for f in PAY.fields:
        own = [x.for_formulas() for x in PAY.fields if x.object_type == f.object_type]
        assert [p for r in f.rules if hasattr(r, "release_problem") and (p := r.release_problem(own))] == []


def test_the_mix_of_target_pay_adds_up_to_no_more_than_all_of_it():  # AC-10
    mix = [_outcomes("executive", "fp_exec_", {"target_short_term_share_pct": a, "target_long_term_share_pct": b})["pay_r18"] for a, b in ((20, 70), (60, 50))]
    assert mix == ["kept", "broken"]


@pytest.mark.parametrize(("total", "outcome"), [(300, "kept"), (350, "kept"), (400, "broken")])
def test_the_total_may_be_printed_with_or_without_pension(total, outcome):  # AC-17
    assert _outcomes("executive", "fp_exec_", {"fixed_total": 100, "variable_total": 200, "pension": 50, "total_pay": total})["pay_r11"] == outcome


@pytest.mark.parametrize("state", ["ended", "running", "planned"])
@pytest.mark.parametrize(("value", "rule"), [("result_value", "pay_r20"), ("multiplier_applied", "pay_r21"), ("achievement_pct", "pay_r22")])
def test_only_a_goal_that_has_ended_may_hold_a_realised_value(value, rule, state):  # AC-17a
    assert _outcomes("pay_metric", "fp_metric_", {value: 1, "state": state})[rule] == ("kept" if state == "ended" else "broken")


@pytest.mark.parametrize(("state", "outcome"), [("earlier", "kept"), ("reporting_year", "kept"), ("planned", "broken")])
def test_planned_terms_hold_no_payout(state, outcome):  # AC-17b
    assert _outcomes("pay_component", "fp_component_", {"payout_pct_of_target": 110, "state": state})["pay_r23"] == outcome


def test_one_off_payments_beside_the_printed_sums_are_no_question():  # AC-17c
    table = {"fixed_total": 100, "variable_total": 200, "one_off": 40, "pension": 50}
    assert [_outcomes("executive", "fp_exec_", {**table, "total_pay": t})["pay_r11"] for t in (340, 390, 440)] == ["kept", "kept", "broken"]


def test_a_rounded_weight_is_no_question():  # AC-17d
    a_third_of_twenty = {"group_weight_pct": 20, "weight_in_group_pct": 33.33}
    assert [_outcomes("pay_metric", "fp_metric_", {**a_third_of_twenty, "weight_pct": w})["pay_r03"] for w in (7, 6.67, 9)] == ["kept", "kept", "broken"]


def test_pay_is_asked_in_this_schema_only_and_the_others_say_so():  # AC-3, AC-4, AC-7
    for schema_id, gone in (("sch_facts_esg_general", {"pay_plan", "pay_total"}), ("sch_transition_numbers", {"tn_pay_climate_weight_pct"})):
        schema = PRESETS[schema_id]()
        assert not gone & ({f.field_id for f in schema.fields} | {t.type_id for t in schema.object_types or []})
        assert PAY.name in schema.description


def test_every_number_has_search_words_in_three_languages():  # AC-14
    listed = json.loads(Path(number_checks.__file__).with_name("field_words.json").read_text(encoding="utf-8"))
    full = {i for entry in listed.values() if all(entry.get(language) for language in ("en", "de", "fr")) for i in entry["fields"]}
    assert [f.field_id for f in PAY.fields if f.data_type in number_checks.NUMBER_TYPES and f.field_id not in full] == []


@pytest.mark.parametrize(("field_id", "printed", "unit_text", "value"), [
    ("fp_component_terms_year", 2025, None, 2025), ("fp_exec_ownership_required", 6, "x", 6), ("fp_exec_ownership_required", 6, "times base salary", 6),
    ("fp_gov_pay_ratio", 303, ":1", 303), ("fp_gov_pay_ratio", 303, "to 1", 303), ("fp_safeguard_limit_multiple", 3, "times", 3), ("fp_metric_goal_year", 2027, "year", 2027),
    ("fp_exec_ownership_required", 200, "% of salary", 2), ("fp_exec_ownership_multiple", 81, "% of base salary", 0.81), ("fp_safeguard_limit_multiple", 180, "% of fixed annual salary", 1.8),
    ("fp_component_target_pct_of_base", 150, "% of base salary", 150), ("fp_component_max_pct_of_base", 200, "% of salary", 200)])
def test_a_year_or_a_multiple_needs_no_unit(field_id, printed, unit_text, value):
    read = PeriodValue(value=printed, raw_value_text=str(printed), unit_text=unit_text, period_text="2025")
    typed = typed_value(FIELDS[field_id], read, fiscal_year_end=None)
    assert (typed.canonical_value, typed.canonical_unit) == (value, FIELDS[field_id].unit)


@pytest.mark.parametrize(("field_id", "unit_text"), [
    ("fp_exec_ownership_required", "%"), ("fp_exec_ownership_required", "shares"), ("fp_exec_ownership_required", "bps"),
    ("fp_component_terms_year", "days"), ("fp_component_terms_year", "weeks")])
def test_any_other_unit_of_a_year_or_a_multiple_waits_for_a_person(field_id, unit_text):
    read = PeriodValue(value=600, raw_value_text="600", unit_text=unit_text, period_text="2025")
    assert typed_value(FIELDS[field_id], read, fiscal_year_end=None).canonical_value is None


@pytest.mark.parametrize("unit_text", ["€m", "EUR m", "£m", "SEKm"])
def test_a_goal_in_millions_of_a_currency_is_read(unit_text):
    read = PeriodValue(value=12, raw_value_text="12", unit_text=unit_text, period_text="2025")
    assert typed_value(FIELDS["fp_metric_target_value"], read, fiscal_year_end=None).canonical_value == 12e6


def test_a_goal_may_be_a_percentage_but_a_number_of_measures_may_not():
    def outcome(field_id):
        row = ExtractedField(field_id=field_id, field_name=field_id, value=12.0, unit="%", confidence=0.9)
        return check_format(FIELDS[field_id], row, CheckContext(CompanyRef(company_id="c", name="C"), "c", PAY, {}, [row]))[0].outcome
    assert outcome("fp_metric_target_value") == outcome("fp_metric_result_value") == "pass"
    assert outcome("fp_metric_group_measures") == outcome("fp_metric_multiplier_applied") == "fail"


@pytest.mark.parametrize(("type_id", "text"), [
    ("pay_metric", "Joe Vorih was granted an LTIP award. TSR 25% of the award, 0.093, 0.086, 57.4%"),
    ("pay_metric", "The CO2 multiplier ranges between 0.7 and 1.3: 547 kg, cap at 200%"),
    ("executive", "the total value of the remuneration package in relation to 2026: £1,713,697, £2,948,720, £732,012")])
def test_a_page_with_pay_goals_or_amounts_is_read_whatever_the_search_finds(type_id, text):
    kind = next(t for t in PAY.object_types if t.type_id == type_id)
    assert worded_pages([text, "Revenue grew by 5% to £1,200,000 from £1,100,000"], kind.page_units, kind.page_words) == [1]


def test_an_accident_rate_or_a_climate_target_does_not_make_a_pay_page():
    kind = next(t for t in PAY.object_types if t.type_id == "pay_metric")
    assert worded_pages(["LTIFR 1.0, 1.2, 1.5; target achievement 95% of 1,200 million", "nothing"], kind.page_units, kind.page_words) == []


def test_a_weight_in_percent_of_salary_waits_for_a_person():
    read = PeriodValue(value=40, raw_value_text="40%", unit_text="% of salary", period_text="2025")
    assert typed_value(FIELDS["fp_metric_weight_pct"], read, fiscal_year_end=None).canonical_value is None
