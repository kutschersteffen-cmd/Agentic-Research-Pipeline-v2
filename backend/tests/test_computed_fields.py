"""Spec sector-schemas, slice 1: formulas, typed `computed` rules, computed fields, all_found, sum_partial
(AC-7..24, 81..84, 97, 100)."""

from __future__ import annotations

import pytest

from arp.checks import formulas
from arp.checks.runner import CheckContext, check_record
from arp.config import Settings
from arp.extraction import pipeline
from arp.extraction.pipeline import _extract_company
from arp.ingestion.base import DocumentSource
from arp.ingestion.registry import DocumentSourceRegistry
from arp.schemas.common import Citation, CompanyRef, DocType, SourceDocument
from arp.schemas.datapoints import (
    CheckConfig,
    DataPointSchema,
    ExtractedField,
    FieldDataType,
    FieldDefinition,
    FieldQuality,
    FieldStatus,
    ValueState,
)
from arp.schemas.rules import ComputedFrom, ComputedRule
from tests.postgres_helpers import pg_dsn  # noqa: F401  (the pg fixture of the pipeline tests)

pytestmark = pytest.mark.usefixtures("pg")

DOC = SourceDocument(company_id="c1", doc_type=DocType.ANNUAL_REPORT_10K, title="AR", full_text="Acme Corp.")
COMPANY = CompanyRef(company_id="c1", name="Acme Corp")


class _Docs(DocumentSource):
    name = "fixed"

    async def fetch(self, company, doc_types=None):
        return [DOC]


def _settings(tmp_path) -> Settings:
    return Settings(
        anthropic_api_key="unused", runs_dir=tmp_path / "runs", schema_registry_dir=tmp_path / "schemas",
        documents_dir=tmp_path / "docs", cache_dir=tmp_path / "cache", discovery_state_dir=tmp_path / "disc",
    )


def _field(fid, dt=FieldDataType.NUMBER, **kw) -> FieldDefinition:
    return FieldDefinition(field_id=fid, name=fid, description="d", data_type=dt, extraction_instructions="e",
                           seed_keywords=["x"], status=FieldStatus.RELEASED, **kw)


def _schema(*fields) -> tuple[DataPointSchema, dict]:
    quality = {(f.field_id, f.version): FieldQuality(field_id=f.field_id, version=f.version, first_audit_passed=True) for f in fields}
    return DataPointSchema(name="S", fields=list(fields), release_flag=True), quality


def _row(fid, value, period="2025-12-31", *, state=None, reason=None, unit=None, grounded=True) -> ExtractedField:
    found = value is not None
    numeric = found and not isinstance(value, bool)
    return ExtractedField(
        field_id=fid, field_name=fid, value=value, value_state=state or (ValueState.FOUND if found else ValueState.NOT_FOUND),
        confidence=0.95, grounded=grounded and found, canonical_value=float(value) if numeric else None, canonical_unit=unit,
        period_end=period if found else None, not_found_reason=reason,
        citations=[Citation(doc_id=DOC.doc_id, doc_type=DOC.doc_type, quote=f"quote {fid} {value}", page=3, grounded=True)] if found else [],
    )


async def _run(tmp_path, monkeypatch, schema, quality, script, *, project_review=None, trial=False, docs=None):
    asked = []
    source = _Docs()
    if docs:
        async def fetch(company, doc_types=None):
            return docs
        source.fetch = fetch

    async def _stub(company_name, field, **_):
        asked.append(field.field_id)
        return script.get(field.field_id, [_row(field.field_id, None)]), False, []

    monkeypatch.setattr(pipeline, "extract_one_field", _stub)
    result = await _extract_company(
        COMPANY, schema, registry=DocumentSourceRegistry([source]), llm=None, settings=_settings(tmp_path), qualities=quality,
        project_review=project_review, run_id="r1", trial=trial,
    )
    return {f.field_id: [r for r in result.record.fields if r.field_id == f.field_id] for f in schema.fields}, asked


def _quotient_schema(**c_kw):
    c = _field("C", FieldDataType.PERCENTAGE, unit="%", computed_from=ComputedFrom(formula="quotient", inputs=["A", "B"], factor=100 / 8784), **c_kw)
    return _schema(_field("A"), _field("B"), c)


# --- formulas ----------------------------------------------------------------------------------------------------

def test_ac7_ac8_ac9_formulas():
    assert formulas.annual_reduction_pct(50, 2020, 2030) == pytest.approx(6.70, abs=0.005)
    assert formulas.actual_reduction_pct(100, 80, 2020, 2025) == pytest.approx(4.36, abs=0.005)
    assert formulas.path_gap_pct(100, 50, 2020, 2030, 80, 2025) == pytest.approx(6.67, abs=0.005)


def test_ac10_no_result_when_the_years_do_not_span_a_year():
    assert formulas.annual_reduction_pct(50, 2020, 2020) is None
    assert formulas.path_gap_pct(100, 50, 2020, 2020, 80, 2020) is None


@pytest.mark.parametrize("args", [(100, 150, 2020, 2030), (0, 50, 2020, 2030), (100, -1, 2020, 2030)])
def test_no_result_outside_the_formula_domain(args):
    base, reduction, y0, y1 = args
    assert formulas.path_gap_pct(base, reduction, y0, y1, 80, 2025) is None
    assert formulas.quotient(1, 0) is None and formulas.ratio_pct(1, 0) is None
    assert formulas.path_gap_pct(100, 50, 2020, 2030, 80, 2031) is None


# --- typed rules -------------------------------------------------------------------------------------------------

def _water(**rule_kw):
    rule = ComputedRule(rule_id="W", kind="computed", formula="difference", inputs=["w", "d"], tolerance_pct=5, **rule_kw)
    fields = [_field("w"), _field("d"), _field("c", rules=[rule])]
    return DataPointSchema(name="W", fields=fields)


async def _rule_result(schema, rows, rule_id="W", field="c"):
    ctx = CheckContext(company=COMPANY, issuer_key="k", schema=schema, documents_by_id={}, record_fields=rows)
    out = await check_record(schema, rows, ctx)
    row = next(r for r in out if r.field_id == field and r.value_state in (ValueState.FOUND, ValueState.ZERO))
    return next(c for c in row.checks if c.check_id == f"rule.{rule_id}")


async def test_ac11_ac12_tolerance_pct_is_relative_to_the_expected_value():
    ok = await _rule_result(_water(), [_row("w", 100), _row("d", 60), _row("c", 41)])
    bad = await _rule_result(_water(), [_row("w", 100), _row("d", 60), _row("c", 50)])
    assert ok.outcome == "pass" and bad.outcome == "fail" and "Expected 40." in bad.detail


def _land(**kw):
    rule = ComputedRule(rule_id="L", kind="computed", formula="roll_forward", inputs=["add", "rem"], tolerance_pct=5, **kw)
    return DataPointSchema(name="L", fields=[_field("land", rules=[rule]), _field("add"), _field("rem")])


def _land_rows():
    return [_row("land", 100, "2024-12-31"), _row("land", 118, "2025-12-31"), _row("add", 30), _row("rem", 10)]


async def test_ac13_ac14_roll_forward():
    ctx_rows = _land_rows()
    schema = _land()
    ctx = CheckContext(company=COMPANY, issuer_key="k", schema=schema, documents_by_id={}, record_fields=ctx_rows)
    out = {r.period_end: next(c for c in r.checks if c.check_id == "rule.L") for r in await check_record(schema, ctx_rows, ctx) if r.field_id == "land"}
    assert out["2025-12-31"].outcome == "pass"
    assert out["2024-12-31"].outcome == "fail" and "Not found:" in out["2024-12-31"].detail


async def test_ac83_ac100_skip_missing_needs_the_same_period():
    schema = _water(skip_missing=True)
    assert (await _rule_result(schema, [_row("w", 100), _row("c", 41)])).outcome == "not_applicable"
    other_year = [_row("w", 100), _row("c", 41), _row("d", 60, "2024-12-31")]
    assert (await _rule_result(schema, other_year)).outcome == "not_applicable"


# --- computed fields ---------------------------------------------------------------------------------------------

async def test_ac15_ac16_a_computed_row(tmp_path, monkeypatch):
    schema, quality = _quotient_schema()
    rows, asked = await _run(tmp_path, monkeypatch, schema, quality, {"A": [_row("A", 4392000)], "B": [_row("B", 1000)]})
    (c,) = rows["C"]
    assert (c.value, c.canonical_value, c.canonical_unit, c.period_end) == (pytest.approx(50.0), pytest.approx(50.0), "%", "2025-12-31")
    assert c.grounded and c.verifier_notes == "Computed from A, B." and c.route == "auto_accept" and c.confidence == 1
    assert {x.quote for x in c.citations} == {"quote A 4392000", "quote B 1000"}
    assert "C" not in asked


async def test_ac17_a_failed_check_sends_the_inputs_to_review(tmp_path, monkeypatch):
    schema, quality = _quotient_schema()
    schema.fields[2].check_config = CheckConfig(max_value=100)
    rows, _ = await _run(tmp_path, monkeypatch, schema, quality, {"A": [_row("A", 43920000)], "B": [_row("B", 1000)]})
    assert [rows[k][0].route for k in "ABC"] == ["review"] * 3
    assert "check:computed.C" in rows["A"][0].route_reasons and "check:computed.C" in rows["B"][0].route_reasons


async def test_review_a_second_computed_field_on_an_input_sent_to_review_goes_to_review_too(tmp_path, monkeypatch):
    schema, quality = _quotient_schema()
    schema.fields[2].check_config = CheckConfig(max_value=100)
    schema.fields.append(_field("D", computed_from=ComputedFrom(formula="sum", inputs=["A", "B"])))
    schema, quality = _schema(*schema.fields)
    rows, _ = await _run(tmp_path, monkeypatch, schema, quality, {"A": [_row("A", 43920000)], "B": [_row("B", 1000)]})
    assert rows["A"][0].route == "review"
    assert rows["D"][0].route == "review" and "input_not_accepted" in rows["D"][0].route_reasons


async def test_review_the_workbench_sends_the_inputs_of_a_failed_computed_row_to_review(tmp_path, monkeypatch):
    from arp.extraction.computed import reroute_computed
    from arp.schemas.datapoints import RouteKind

    schema, quality = _quotient_schema()
    schema.fields[2].check_config = CheckConfig(max_value=100)
    schema, quality = _schema(*schema.fields)
    rows, _ = await _run(tmp_path, monkeypatch, schema, quality, {"A": [_row("A", 43920000)], "B": [_row("B", 1000)]})
    stored = [r.model_copy(update={"route": RouteKind.AUTO_ACCEPT, "route_reasons": []}) if r.field_id != "C" else r
              for fid in "ABC" for r in rows[fid]]
    again = {r.field_id: r for r in reroute_computed(schema, stored, project_review=None, run_id="r1", company_id="c1")}
    assert [again[k].route for k in "ABC"] == ["review"] * 3
    assert "check:computed.C" in again["A"].route_reasons


async def test_ac18_a_missing_input_gives_one_not_found_row(tmp_path, monkeypatch):
    schema, quality = _quotient_schema()
    rows, _ = await _run(tmp_path, monkeypatch, schema, quality, {"A": [_row("A", 4392000)]})
    (c,) = rows["C"]
    assert c.value_state == ValueState.NOT_FOUND and c.route == "auto_accept"


async def test_ac19_ac81_one_row_per_period_with_every_input(tmp_path, monkeypatch):
    schema, quality = _quotient_schema()
    both = {"A": [_row("A", 4392000, "2024-12-31"), _row("A", 4392000)], "B": [_row("B", 1000, "2024-12-31"), _row("B", 1000)]}
    rows, _ = await _run(tmp_path, monkeypatch, schema, quality, both)
    assert sorted(r.period_end for r in rows["C"]) == ["2024-12-31", "2025-12-31"]
    only_b_2025 = {"A": both["A"], "B": [_row("B", 1000)]}
    rows, _ = await _run(tmp_path, monkeypatch, schema, quality, only_b_2025)
    assert [r.period_end for r in rows["C"]] == ["2025-12-31"]


async def test_ac82_plan_inputs_come_from_other_periods(tmp_path, monkeypatch):
    f = _field("G", unit=None, computed_from=ComputedFrom(formula="path_gap_pct", inputs=["base", "red", "y0", "y1", "cur"]))
    schema, quality = _schema(*(_field(i) for i in ("base", "red", "y0", "y1", "cur")), f)
    script = {
        "base": [_row("base", 100, "2020-12-31")], "red": [_row("red", 50, "2020-12-31")], "y0": [_row("y0", 2020, "2020-12-31")],
        "y1": [_row("y1", 2030, "2030-12-31")], "cur": [_row("cur", 80)],
    }
    rows, _ = await _run(tmp_path, monkeypatch, schema, quality, script)
    (g,) = rows["G"]
    assert g.period_end == "2025-12-31" and g.value == pytest.approx(6.667, abs=0.001)


def _all_found_schema():
    d = _field("D", FieldDataType.BOOLEAN, computed_from=ComputedFrom(formula="all_found", inputs=["A", "B"]))
    return _schema(_field("A"), _field("B"), d)


async def test_ac20_all_found_true(tmp_path, monkeypatch):
    schema, quality = _all_found_schema()
    rows, _ = await _run(tmp_path, monkeypatch, schema, quality, {"A": [_row("A", 1)], "B": [_row("B", 2)]})
    assert rows["D"][0].value is True


async def test_a_target_year_in_a_document_title_does_not_date_the_yes_no_fact(tmp_path, monkeypatch):
    schema, quality = _all_found_schema()
    docs = [SourceDocument(company_id="c1", doc_type=DocType.ANNUAL_REPORT_10K, title=t, full_text=f"{t}. Acme Corp.")
            for t in ("Annual report 2025", "Climate Transition Plan 2030")]
    rows, _ = await _run(tmp_path, monkeypatch, schema, quality, {"A": [_row("A", 1)], "B": [_row("B", 2)]}, docs=docs)
    assert [(r.value, r.period_end) for r in rows["D"]] == [(True, "2025-12-31")]
    rows, _ = await _run(tmp_path, monkeypatch, schema, quality, {"A": [_row("A", 1)], "B": [_row("B", 2)]})  # no year in any title
    assert [(r.value, r.period_end) for r in rows["D"]] == [(True, "2025-12-31")]


@pytest.mark.parametrize("reason, want", [("passages_silent", False), ("extraction_failed", None)])
async def test_ac21_ac22_all_found_false_needs_a_person(tmp_path, monkeypatch, reason, want):
    schema, quality = _all_found_schema()
    b = _row("B", None, reason=reason)
    rows, _ = await _run(tmp_path, monkeypatch, schema, quality, {"A": [_row("A", 1)], "B": [b]})
    (d,) = rows["D"]
    assert d.value is want
    if want is False:
        assert d.route == "review" and "absence_needs_confirmation" in d.route_reasons


async def test_review_all_found_is_not_false_for_a_value_that_is_found_but_not_grounded(tmp_path, monkeypatch):
    schema, quality = _all_found_schema()
    rows, _ = await _run(tmp_path, monkeypatch, schema, quality, {"A": [_row("A", 1)], "B": [_row("B", 2, grounded=False)]})
    assert rows["D"][0].value is None and rows["D"][0].value_state == ValueState.NOT_FOUND


async def test_ac97_always_review_reaches_the_computed_row(tmp_path, monkeypatch):
    schema, quality = _quotient_schema()
    review = {"sample_pct": 0, "always_review_fields": ["A"]}
    rows, _ = await _run(tmp_path, monkeypatch, schema, quality, {"A": [_row("A", 4392000)], "B": [_row("B", 1000)]}, project_review=review)
    assert rows["A"][0].route == "review" and rows["C"][0].route == "review"


# --- sum_partial -------------------------------------------------------------------------------------------------

async def _sum(parts):
    total = _field("T", check_config=CheckConfig(sum_of=["A", "B", "C"], sum_partial=True))
    schema = DataPointSchema(name="S", fields=[total, _field("A"), _field("B"), _field("C")])
    rows = [_row("T", 100), *[_row(k, v) for k, v in parts.items()]]
    ctx = CheckContext(company=COMPANY, issuer_key="k", schema=schema, documents_by_id={}, record_fields=rows)
    out = next(r for r in await check_record(schema, rows, ctx) if r.field_id == "T")
    return next(c for c in out.checks if c.check_id == "plausibility.sum_identity")


async def test_ac23_ac24_partial_sum():
    assert (await _sum({"A": 80, "B": 30})).outcome == "fail"
    assert (await _sum({"A": 60})).outcome == "not_applicable"


# --- schema rules ------------------------------------------------------------------------------------------------

def test_ac26_a_computed_input_that_is_computed_is_refused():
    e = _field("E", computed_from=ComputedFrom(formula="sum", inputs=["A", "B"]))
    c = _field("C", computed_from=ComputedFrom(formula="sum", inputs=["E", "A"]))
    with pytest.raises(ValueError, match=r"C: "):
        DataPointSchema(name="S", fields=[_field("A"), _field("B"), e, c])


def test_ac84_a_rule_that_names_a_computed_field_is_refused():
    rule = ComputedRule(rule_id="R", kind="computed", formula="sum", inputs=["B", "C"])
    c = _field("C", computed_from=ComputedFrom(formula="sum", inputs=["B", "B2"]))
    with pytest.raises(ValueError, match=r"A: "):
        DataPointSchema(name="S", fields=[_field("A", rules=[rule]), _field("B"), _field("B2"), c])


def test_computed_field_rules():
    c = _field("C", computed_from=ComputedFrom(formula="sum", inputs=["A", "B"]))
    for bad in (c.model_copy(update={"data_type": FieldDataType.BOOLEAN}),
                c.model_copy(update={"computed_from": ComputedFrom(formula="sum", inputs=["A", "C"])})):
        with pytest.raises(ValueError, match=r"C: "):
            DataPointSchema(name="S", fields=[_field("A"), _field("B"), bad])
    with pytest.raises(ValueError, match="roll_forward"):
        ComputedFrom(formula="roll_forward", inputs=["A", "B"])
