"""Theme Lab values: stored rows are checked again with the released schema, and warnings say a big change from before (spec theme-lab-schema-rules, slice 2)."""

# ruff: noqa: F811  (the fixtures are imported and used as arguments)
from __future__ import annotations

import csv
import io

import pytest

from arp.domains.rd_lab.theme_builder import standard_rules, values, values_check, values_view
from arp.schemas.common import CompanyRef
from arp.schemas.datapoints import CheckConfig, DataPointSchema, FieldDefinition
from arp.schemas.rules import RequiresRule
from tests.test_theme_builder_api import at, env  # noqa: F401  (the fixture)
from tests.test_theme_lab_run_settings import rate_all, six  # noqa: F401  (the fixture)
from tests.test_theme_lab_values_slice1 import execute, reader, start, values_run, view  # noqa: F401  (the fixture `reader`)
from tests.test_theme_lab_values_slice2 import field_of, read, row_of  # noqa: F401  (the fixture)

A = CompanyRef(company_id="A", name="Alpha AG")


def spec(field_id: str, **extra) -> FieldDefinition:
    return FieldDefinition(field_id=field_id, name=field_id.capitalize(), description=field_id, data_type="number", extraction_instructions=field_id, seed_keywords=[field_id], **extra)


def row(field_id: str, value, period_end: str | None = "2025-12-31", **kw) -> values.StoredValue:
    return values.StoredValue(field_id=field_id, field_version=1, activity_id=None, doc_id="d", read_at="2026-12-30T00:00:00Z", value=value, grounded=True, state="found",
                              confidence=0.9, period_end=period_end, **kw)


def earlier(value, unit=None, period_end="2024-12-31") -> values.StoredEarlier:
    return values.StoredEarlier(value=value, unit=unit, period_end=period_end)


def volume(**extra) -> FieldDefinition:
    return spec("volume", value_kind="actual", **extra)


def test_a_value_that_moved_more_than_the_limit_from_the_year_before_has_a_warning():  # AC-22, AC-23
    now = row("volume", 170, earlier=[earlier(100)])
    assert values_check.warnings_of(now, volume(), None) == ["70 % more than the year before (100 to 170)."]
    assert values_check.warnings_of(row("volume", 120, earlier=[earlier(100)]), volume(), None) == []
    report_before = row("volume", 100, period_end="2024-12-31")
    assert values_check.warnings_of(row("volume", 170), volume(), report_before) == ["70 % more than in the report before (100 to 170)."]
    assert values_check.warnings_of(row("volume", 120), volume(), report_before) == []


def test_a_value_of_another_kind_or_unit_has_no_warning_and_a_fall_is_said_as_less():  # AC-24, AC-25
    assert values_check.warnings_of(row("volume", 170, earlier=[earlier(100)]), spec("volume", value_kind="change"), None) == []
    mw = row("capacity", 1.2, unit="GW", canonical_value=1200, canonical_unit="MW", earlier=[earlier(1200, "MW", "2024-12-31")])
    mw.earlier[0].canonical_value, mw.earlier[0].canonical_unit = 1200, "MW"
    assert values_check.warnings_of(mw, spec("capacity", value_kind="actual"), None) == []
    tight = volume(check_config=CheckConfig(prior_change_max=0.3))  # a field with a limit of its own: 41 % is more
    assert values_check.warnings_of(row("volume", 100, earlier=[values.StoredEarlier(value=170, period_end="2024-12-31")]), tight, None) == ["41 % less than the year before (170 to 100)."]
    assert values_check.warnings_of(row("volume", 170, unit="t", earlier=[earlier(100, "kg")]), volume(), None) == []  # another unit: not compared


def test_a_corrected_value_counts_as_corrected_and_a_rejected_one_is_not_compared():
    now = row("volume", 170, earlier=[earlier(100)])
    assert values_check.decided(now.model_copy(update={"warnings": ["x"]}), volume(), None, "rejected", None).warnings == []
    assert values_check.decided(now, volume(), None, "corrected", 110).warnings == []
    assert values_check.decided(now, volume(), None, "corrected", 300).warnings == ["200 % more than the year before (100 to 300)."]


def test_a_rule_that_names_another_value_is_checked_with_the_stored_rows_and_a_warning_does_not_make_a_value_doubtful():  # AC-27, AC-21
    rule = RequiresRule(rule_id="rule_7f3a", kind="requires", field="stage")
    fields = [volume(rules=[rule]), spec("stage")]
    schema = DataPointSchema(name="S", fields=fields)
    rows = {"volume": row("volume", 170, earlier=[earlier(100)])}
    rechecked = values_check.recheck(schema, A, rows)["volume"]
    judged = values_view.status_of(rechecked.model_copy(update={"warnings": values_check.warnings_of(rechecked, fields[0], None)}), 0.6, values_view.rule_names(schema))
    assert judged == ("doubtful", ["A rule is broken: Volume needs Stage."])
    assert values_check.warnings_of(rechecked, fields[0], None) == ["70 % more than the year before (100 to 170)."]
    rows["stage"] = row("stage", 1)
    assert values_view.status_of(values_check.recheck(schema, A, rows)["volume"], 0.6, values_view.rule_names(schema)) == ("clear", [])


def test_the_check_failed_the_reading_set_for_a_jump_from_the_year_before_does_not_make_the_value_doubtful():  # AC-22, AC-26
    schema = DataPointSchema(name="S", fields=[volume()])
    jump = values.StoredCheck(check_id="prior.comparative_jump", layer=5, severity="warn", detail="changed 70% vs 2024-12-31 (100 -> 170)")
    stored = row("volume", 170, earlier=[earlier(100)], review_reasons=["check_failed"], checks=[jump])
    assert values_view.status_of(values_check.recheck(schema, A, {"volume": stored})["volume"], 0.6) == ("clear", [])
    other = values.StoredCheck(check_id="cross_source", layer=5, severity="warn", detail="differs from another source")
    kept = values_check.recheck(schema, A, {"volume": stored.model_copy(update={"checks": [jump, other]})})["volume"]
    assert kept.review_reasons == ["check_failed"] and values_view.status_of(kept, 0.6)[0] == "doubtful"


# --- in the app ----------------------------------------------------------------------------------------------------------------


@pytest.mark.usefixtures("pg")
def test_a_changed_limit_counts_at_once_without_a_model_call_and_nothing_is_read_for_it(read, monkeypatch):  # AC-19
    released = values.ThemeValues.schema

    def limited(max_value):
        def schema(self):
            made = released(self)
            return made.model_copy(update={"fields": [f.model_copy(update={"version": f.version + 1, "check_config": f.check_config.model_copy(update={"max_value": max_value})})
                                                      if f.field_id.endswith("_revenue_pct") else f for f in made.fields]})
        return schema

    assert row_of(read, "A", "revenue_pct")["status"] == "clear"
    monkeypatch.setattr(values.ThemeValues, "schema", limited(50))
    assert row_of(read, "A", "revenue_pct")["status"] == "doubtful" and view(read)["missing"] == 0
    assert start(read, 409)["detail"] == values.NOTHING_MISSING
    monkeypatch.setattr(values.ThemeValues, "schema", limited(100))
    assert row_of(read, "A", "revenue_pct")["status"] == "clear"


@pytest.mark.usefixtures("pg")
def test_a_clear_value_with_a_warning_stands_first_and_the_approval_counts_for_it(read, monkeypatch):  # AC-26
    word = "70 % more than the year before (100 to 170)."
    monkeypatch.setattr(values_check, "warnings_of", lambda row, spec, before, new_value=None: [word] if row.field_id.endswith("_revenue_pct") and row.value == 4 else [])
    shown = view(read)["rows"]
    assert [r["warnings"] for r in shown if r["warnings"]] == [[word]] and next(r for r in shown if r["warnings"])["status"] == "clear"
    items = next(g for g in read.call("GET", f"{at(read.state)}/clear") if g["group"] == "values")["items"]
    assert items[0]["warnings"] == [word] and items[0]["company_id"] == "B" and not any(i["warnings"] for i in items[1:])
    approved = read.call("PUT", f"{at(read.state)}/clear", {"values": [["B", field_of(read, "revenue_pct")]], "approved": True})
    assert next(g for g in approved if g["group"] == "values")["items"][0]["approved_by"] == "Ana"
    lines = list(csv.reader(io.StringIO(read.http.get(f"/api/theme-builder{at(read.state)}/values.csv").text)))
    assert lines[0][-1] == "Warnings" and [line[-1] for line in lines[1:] if line[-1]] == [word]


@pytest.mark.usefixtures("pg")
def test_planned_capacity_makes_a_company_invest_when_its_share_is_rejected(six, reader):  # AC-7
    rate_all(six)
    reader.table["capacity_planned"] = {"value": 500}
    reader.table["revenue_pct"] = {"value": 62}
    start(six)
    execute(six, values_run(six))
    pct = next(f["field_id"] for f in view(six)["fields"] if f["key"] == "revenue_pct")
    six.call("PUT", f"{at(six.state)}/values/A/{pct}", {"decision": "reject"})
    classified = {c["company_id"]: c for c in six.call("GET", f"{at(six.state)}/classification")["companies"]}
    assert (classified["A"]["kind"], classified["A"]["decided_by"]) == ("investing", "capacity")


def test_a_value_read_with_the_old_instruction_is_missing_once_the_standard_rules_changed_it():  # AC-20
    old = spec("capacity").model_copy(update={"extraction_instructions": standard_rules.OLD_INSTRUCTION["capacity"]})
    new = old.model_copy(update={"extraction_instructions": "Installed capacity in the unit of the report.", "whose": "part", "version": 2})
    stored = values.Stored({("A", "capacity"): row("capacity", 5, asked=values.asked_of(old))}, {"A"})
    assert stored.has("A", old, "d") and not stored.has("A", new, "d")
    limits_only = old.model_copy(update={"version": 3, "check_config": CheckConfig(non_negative=True)})
    assert stored.has("A", limits_only, "d")  # limits and rules do not ask the model anything
