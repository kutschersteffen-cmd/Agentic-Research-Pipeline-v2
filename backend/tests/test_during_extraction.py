"""Spec schema-workbench-a, slice 3: rules that apply during extraction (AC-60 to AC-68)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from arp.checks.field_rules import schema_rules
from arp.extraction import pipeline
from arp.extraction.extractor_agent import ExtractionDraft, PeriodValue
from arp.extraction.pipeline import _extract_company
from arp.extraction.run_rules import RunFieldRules, RunRules
from arp.extraction.verifier_agent import VerifierOutput
from arp.ingestion.registry import DocumentSourceRegistry
from arp.platform.llm.base import LLMUsage
from arp.schemas.common import Citation, CompanyRef, DocType, SourceDocument
from arp.schemas.datapoints import CheckConfig, CheckOutcome, Correction, DataPointSchema, FieldDataType, RouteKind
from arp.schemas.rules import ComputedFrom, FormulaRule, RequiresRule
from tests.postgres_helpers import pg_dsn  # noqa: F401  (the pg fixture of the pipeline tests)
from tests.test_computed_fields import _field, _row, _schema, _settings
from tests.test_extraction_pipeline import _FixedDocSource

pytestmark = pytest.mark.usefixtures("pg", "reads_passages")

COMPANY = CompanyRef(company_id="c1", name="Acme Corp")
DOC = SourceDocument(company_id="c1", doc_type=DocType.ANNUAL_REPORT_10K, title="AR", full_text="Acme Corp.", sha256="s1")
P24, P23 = "2024-12-31", "2023-12-31"


def _a(**kw):
    return _field("A", **kw).model_copy(update={"name": "Total capex"})


def _b(*, during=("le_of:A",), fid="B", **kw):
    kw.setdefault("check_config", CheckConfig(le_of=["A"]))
    return _field(fid, during_extraction=list(during), **kw).model_copy(update={"name": "Green capex"})


def _needs(fid="B", rule_id="r1"):
    rule = RequiresRule(rule_id=rule_id, kind="requires", field="A")
    return _b(fid=fid, during=[f"rule:{rule_id}"], check_config=CheckConfig(), rules=[rule])


class _Reads:
    """Stands in for `extract_one_field`: the scripted readings of each field, in order; an exception is raised."""

    def __init__(self, script: dict[str, list]) -> None:
        self.script, self.asked = script, {}

    async def __call__(self, company_name, field, trace_sink=None, **_):
        asked = self.asked.setdefault(field.field_id, [])
        asked.append(field.extraction_instructions)
        if trace_sink is not None:
            trace_sink[field.field_id] = f"reading {len(asked)}"
        rows = self.script[field.field_id][len(asked) - 1]
        if isinstance(rows, Exception):
            raise rows
        return rows, False, [LLMUsage(input_tokens=1, output_tokens=1, provider="fake")]

    def counts(self) -> dict[str, int]:
        return {fid: len(asked) for fid, asked in self.asked.items()}


async def _extract(tmp_path, monkeypatch, fields, script, **kw):
    schema, quality = _schema(*fields)
    reads = _Reads(script)
    monkeypatch.setattr(pipeline, "extract_one_field", reads)
    result = await _extract_company(
        COMPANY, schema, registry=DocumentSourceRegistry([_FixedDocSource([DOC])]), llm=None, settings=_settings(tmp_path),
        qualities=quality, run_id="r1", **kw)
    return {f.field_id: [r for r in result.record.fields if r.field_id == f.field_id] for f in fields}, reads, result


def _second(row):
    return row.second_reading and row.second_reading.model_dump()


def _outcomes(row, check):
    return [c.outcome for c in row.checks if check in c.check_id]


async def test_ac60_a_second_reading_that_keeps_the_rule_replaces_the_first(tmp_path, monkeypatch):
    rows, reads, result = await _extract(tmp_path, monkeypatch, [_a(), _b()], {
        "A": [[_row("A", 3.9, P24)]], "B": [[_row("B", 4.2, P24)], [_row("B", 2.4, P24)]]})
    (b,) = rows["B"]
    assert b.value == 2.4 and b.route == RouteKind.AUTO_ACCEPT
    assert not [c for c in b.checks if c.outcome == CheckOutcome.FAIL]
    assert _second(b) == {"used": True, "value": 4.2, "unit": None, "page": 3, "rules": ["le_of:A"]}
    assert reads.counts() == {"A": 1, "B": 2}
    assert "4.2 for 2024-12-31" in reads.asked["B"][1] and "- Green capex is not larger than Total capex" in reads.asked["B"][1]
    assert "second_reading" not in rows["A"][0].model_dump()
    assert result.usage.input_tokens == 3  # the second reading is paid for too


async def test_ac61_the_same_answer_twice_goes_to_review(tmp_path, monkeypatch):
    rows, reads, _ = await _extract(tmp_path, monkeypatch, [_a(), _b()], {
        "A": [[_row("A", 3.9, P24)]], "B": [[_row("B", 4.2, P24)], [_row("B", 4.2, P24)]]})
    (b,) = rows["B"]
    assert (b.value, b.route) == (4.2, RouteKind.REVIEW)
    assert _second(b) == {"used": False, "value": 4.2, "unit": None, "page": 3, "rules": ["le_of:A"]}
    assert reads.counts()["B"] == 2


async def test_the_walkthrough_explains_the_reading_that_stands(tmp_path, monkeypatch):
    for second, explained in ((2.4, "reading 2"), (4.2, "reading 1")):
        traces: dict = {}
        await _extract(tmp_path, monkeypatch, [_a(), _b()], {
            "A": [[_row("A", 3.9, P24)]], "B": [[_row("B", 4.2, P24)], [_row("B", second, P24)]]}, traces=traces)
        assert traces["fields"] == {"A": "reading 1", "B": explained}


async def test_ac61b_an_empty_second_reading_never_replaces_a_value(tmp_path, monkeypatch):
    rows, _, _ = await _extract(tmp_path, monkeypatch, [_a(), _b()], {
        "A": [[_row("A", 3.9, P24)]], "B": [[_row("B", 4.2, P24)], [_row("B", None)]]})
    (b,) = rows["B"]
    assert (b.value, b.route) == (4.2, RouteKind.REVIEW)
    assert _second(b) == {"used": False, "value": None, "unit": None, "page": None, "rules": ["le_of:A"]}


async def test_ac61c_only_the_year_that_breaks_the_rule_is_replaced(tmp_path, monkeypatch):
    rows, _, _ = await _extract(tmp_path, monkeypatch, [_a(), _b()], {
        "A": [[_row("A", 3.9, P24), _row("A", 3.0, P23)]],
        "B": [[_row("B", 4.2, P24), _row("B", 2.0, P23)], [_row("B", 2.4, P24), _row("B", 1.0, P23)]]})
    new, old = rows["B"]
    assert (new.value, new.second_reading.used) == (2.4, True)
    assert old.value == 2.0 and "second_reading" not in old.model_dump()


async def test_a_broken_rule_is_asked_about_again_also_when_the_first_question_did_not_name_it(tmp_path, monkeypatch):
    """Spec argus-checked-reading, AC-20 and AC-21; replaces AC-62 of schema-workbench-a (such a rule asked once)."""
    rows, reads, _ = await _extract(tmp_path, monkeypatch, [_a(), _b(during=[])], {
        "A": [[_row("A", 3.9, P24)]], "B": [[_row("B", 4.2, P24)], [_row("B", 4.2, P24)]]})
    (b,) = rows["B"]
    assert (b.value, b.route, b.second_reading.used) == (4.2, RouteKind.REVIEW, False)
    assert reads.asked["B"][0] == "e" and reads.counts() == {"A": 1, "B": 2}


async def test_the_limits_of_one_value_ask_again(tmp_path, monkeypatch):  # AC-18, AC-19
    for check, wrong, right in ((CheckConfig(non_negative=True), -7, 7), (CheckConfig(max_value=5), 6, 4)):
        rows, reads, _ = await _extract(tmp_path, monkeypatch, [_b(during=[], check_config=check)],
                                        {"B": [[_row("B", wrong, P24)], [_row("B", right, P24)]]})
        assert rows["B"][0].value == right and reads.counts() == {"B": 2}


async def test_a_rule_that_only_warns_or_asks_the_report_itself_asks_no_second_time(tmp_path, monkeypatch):  # AC-22, AC-23
    limit = {"left": {"field": "B"}, "op": "<=", "right": {"field": "A"}}
    asks = {"left": {"call": "answer", "question": "Is the order firm?"}, "op": "=", "right": {"value": True}}
    b = _b(during=[], check_config=CheckConfig(prior_change_max=0.1), rules=[
        FormulaRule(rule_id="note", kind="formula", test=limit, if_broken="note"), FormulaRule(rule_id="asks", kind="formula", test=asks)])
    assert {r.key: r.asked_again for r in schema_rules(_schema(_a(), b)[0])} == {"rule:note": False, "rule:asks": False}
    only_note = b.model_copy(update={"rules": b.rules[:1]})
    _, reads, _ = await _extract(tmp_path, monkeypatch, [_a(), only_note], {"A": [[_row("A", 3.9, P24)]], "B": [[_row("B", 4.2, P24)]]})
    assert reads.counts() == {"A": 1, "B": 1}


async def test_ac63_a_needed_field_is_read_again(tmp_path, monkeypatch):
    rows, reads, _ = await _extract(tmp_path, monkeypatch, [_a(), _needs()], {
        "A": [[_row("A", None)], [_row("A", 3.9, P24)]], "B": [[_row("B", 2.4, P24)]]})
    (a,), (b,) = rows["A"], rows["B"]
    assert a.value == 3.9
    assert _second(a) == {"used": True, "value": None, "unit": None, "page": None, "rules": ["B/rule:r1"]}
    assert reads.counts() == {"A": 2, "B": 1}
    assert _outcomes(b, "r1") == [CheckOutcome.PASS]
    assert "- Green capex needs Total capex" in reads.asked["A"][0] and reads.asked["B"] == ["e"]


async def test_ac63b_two_fields_that_need_the_same_one(tmp_path, monkeypatch):
    rows, reads, _ = await _extract(tmp_path, monkeypatch, [_a(), _needs(), _needs("C", "r2")], {
        "A": [[_row("A", None)], [_row("A", None)]], "B": [[_row("B", 2.4, P24)]], "C": [[_row("C", 1.0, P24)]]})
    assert reads.counts() == {"A": 2, "B": 1, "C": 1}
    assert [rows[f][0].route for f in "BC"] == [RouteKind.REVIEW] * 2
    assert [_outcomes(rows["B"][0], "r1"), _outcomes(rows["C"][0], "r2")] == [[CheckOutcome.FAIL]] * 2
    assert _second(rows["A"][0])["rules"] == ["B/rule:r1", "C/rule:r2"]


async def test_ac64_two_broken_rules_are_one_question(tmp_path, monkeypatch):
    b = _b(during=["le_of:A", "range"], check_config=CheckConfig(le_of=["A"], max_value=4))
    rows, reads, _ = await _extract(tmp_path, monkeypatch, [_a(), b], {
        "A": [[_row("A", 3.9, P24)]], "B": [[_row("B", 4.2, P24)], [_row("B", 2.4, P24)]]})
    assert reads.counts()["B"] == 2 and rows["B"][0].second_reading.rules == ["le_of:A", "range"]


@pytest.mark.parametrize("total, if_missing, readings, outcome", [
    (3.9, "not_checked", 2, CheckOutcome.FAIL), (None, "not_checked", 1, CheckOutcome.NOT_APPLICABLE), (None, "review", 1, CheckOutcome.FAIL)])
async def test_only_a_broken_formula_asks_again(tmp_path, monkeypatch, total, if_missing, readings, outcome):  # spec rule-formulas, AC-41
    test = {"left": {"field": "B"}, "op": "<=", "right": {"field": "A"}}
    b = _b(during=["rule:r1"], check_config=CheckConfig(), rules=[FormulaRule(rule_id="r1", kind="formula", test=test, if_missing=if_missing)])
    row = _row("B", 4.2, P24)
    rows, reads, _ = await _extract(tmp_path, monkeypatch, [_a(), b], {"A": [[_row("A", total, P24 if total else None)]], "B": [[row], [row]]})
    assert reads.counts() == {"A": 1, "B": readings}
    assert _outcomes(rows["B"][0], "rule.r1") == [outcome]


async def test_a_reading_that_breaks_another_rule_is_not_kept(tmp_path, monkeypatch):
    b = _b(check_config=CheckConfig(le_of=["A"], min_value=1), during=["le_of:A", "range"])
    rows, _, _ = await _extract(tmp_path, monkeypatch, [_a(), b], {
        "A": [[_row("A", 3.9, P24)]], "B": [[_row("B", 4.2, P24)], [_row("B", 0.5, P24)]]})
    assert rows["B"][0].value == 4.2 and _second(rows["B"][0])["value"] == 0.5


async def test_a_reading_that_breaks_a_rule_after_extraction_is_not_kept(tmp_path, monkeypatch):
    b = _b(check_config=CheckConfig(le_of=["A"], min_value=1))
    rows, _, _ = await _extract(tmp_path, monkeypatch, [_a(), b], {
        "A": [[_row("A", 3.9, P24)]], "B": [[_row("B", 4.2, P24)], [_row("B", 0.5, P24)]]})
    assert rows["B"][0].value == 4.2 and not rows["B"][0].second_reading.used


@pytest.mark.parametrize(("rule", "attribute", "readings"), [("period_fill", "period_end", 2), ("unit_scale", "unit", 1)])
async def test_a_period_that_code_filled_in_does_not_settle_the_value(tmp_path, monkeypatch, rule, attribute, readings):
    first = _row("B", 4.2, P24).model_copy(update={"corrections": [
        Correction(rule=rule, attribute=attribute, original=None, corrected="x", reason="The report says so.")]})
    _, reads, _ = await _extract(tmp_path, monkeypatch, [_a(), _b()], {"A": [[_row("A", 3.9, P24)]], "B": [[first], [_row("B", 2.4, P24)]]})
    assert reads.counts() == {"A": 1, "B": readings}


async def test_ac65_no_second_reading_of_a_tagged_or_computed_value(tmp_path, monkeypatch):
    tagged = _row("B", 4.2, P24).model_copy(update={"method": "tagged"})
    k = _b(fid="K", computed_from=ComputedFrom(formula="sum", inputs=["A", "B"]))
    rows, reads, _ = await _extract(tmp_path, monkeypatch, [_a(), _b(), k], {"A": [[_row("A", 3.9, P24)]], "B": [[tagged]]})
    assert reads.counts() == {"A": 1, "B": 1}
    assert rows["K"][0].value == pytest.approx(8.1)
    assert all(r.second_reading is None for r in [*rows["B"], *rows["K"]])


async def test_ac66_a_failed_second_call_keeps_the_first_value(tmp_path, monkeypatch):
    rows, _, result = await _extract(tmp_path, monkeypatch, [_a(), _b()], {
        "A": [[_row("A", 3.9, P24)]], "B": [[_row("B", 4.2, P24)], RuntimeError("no answer")]})
    (b,) = rows["B"]
    assert (b.value, b.route) == (4.2, RouteKind.REVIEW)
    assert _second(b) == {"used": False, "value": None, "unit": None, "page": None, "rules": ["le_of:A"]}


async def test_a_new_rule_on_the_needing_field_asks_the_needed_one_afresh(tmp_path, monkeypatch):
    """The needed field's version does not change, so its input hash has to carry the rule."""
    script = {"A": [[_row("A", 3.9, P24)]], "B": [[_row("B", 2.4, P24)]]}
    without, _, _ = await _extract(tmp_path, monkeypatch, [_a(), _b(during=[], check_config=CheckConfig())], script)
    with_rule, _, _ = await _extract(tmp_path, monkeypatch, [_a(), _needs()], script)
    assert without["A"][0].input_hash != with_rule["A"][0].input_hash
    assert without["B"][0].input_hash == with_rule["B"][0].input_hash


# --- the prompt, through the real extraction graph -----------------------------------------------------------------

REPORT = SourceDocument(doc_id="d1", company_id="c1", doc_type=DocType.SUSTAINABILITY_REPORT, title="Report",
                        full_text="Total capex was 3.9 million in fiscal 2024.\n\nGreen capex was 4.2 million, of which 2.4 million new.")
PROMPTS = Path(__file__).parent / "fixtures" / "extract_prompts_without_rules.json"


class _Model:
    """Answers by the field a prompt asks about, and keeps the prompts."""

    def __init__(self, answers: dict[str, list[tuple[float, str]]]) -> None:
        self.answers, self.prompts = {k: list(v) for k, v in answers.items()}, []

    async def complete_structured(self, *, system, prompt, output_model, **_):
        self.prompts.append((output_model.__name__, prompt))
        usage = LLMUsage(input_tokens=1, output_tokens=1, provider="fake")
        if output_model.__name__ != "ExtractionDraft":
            return VerifierOutput(agrees=True, confidence=0.95, notes="ok"), usage
        value, quote = self.answers[next(n for n in self.answers if f"Field: {n}\n" in prompt)].pop(0)
        return ExtractionDraft(confidence=0.95, values=[PeriodValue(
            value=value, raw_value_text=quote, period_text="fiscal 2024", unit_text="million",
            citations=[Citation(doc_id="d1", doc_type=REPORT.doc_type, quote=quote)])]), usage

    def of(self, kind: str, name: str) -> list[str]:
        return [p for k, p in self.prompts if k == kind and f"Field: {name}\n" in p]


def _capex_schema(**b) -> DataPointSchema:
    def field(fid, name, **kw):
        return _field(fid, FieldDataType.CURRENCY_AMOUNT, unit="EUR millions", **kw).model_copy(
            update={"name": name, "seed_keywords": ["capex"]})
    return DataPointSchema(schema_id="s1", name="Capex", fields=[field("A", "Total capex"), field("B", "Green capex", **b)])


async def _ask(tmp_path, schema, answers):
    model = _Model(answers)
    settings = _settings(tmp_path).model_copy(update={"hybrid_retrieval_enabled": False, "extraction_group_size": 1})
    result = await _extract_company(
        COMPANY, schema, registry=DocumentSourceRegistry([_FixedDocSource([REPORT.model_copy(deep=True)])]), llm=model, settings=settings)
    return result.record.fields, model


TOTAL, GREEN, NEW = (3.9, "Total capex was 3.9 million"), (4.2, "Green capex was 4.2 million"), (2.4, "2.4 million new")


def test_a_run_that_takes_a_rule_away_reads_without_it():
    schema, _ = _schema(_a(), _b())
    kept = RunRules(fields={"B": RunFieldRules(check_config=CheckConfig(le_of=["A"], max_value=5), auto_accept_min=0.9)}).apply(schema)
    gone = RunRules(fields={"B": RunFieldRules(check_config=CheckConfig(), auto_accept_min=0.9)}).apply(schema)
    assert [DataPointSchema.model_validate(s.model_dump(mode="json")).fields[1].during_extraction for s in (kept, gone)] == [["le_of:A"], []]


async def test_ac67_without_such_a_rule_the_prompts_stay_as_they_were(tmp_path):
    _, model = await _ask(tmp_path, _capex_schema(check_config=CheckConfig(le_of=["A"])), {"Total capex": [TOTAL], "Green capex": [GREEN]})
    first = [p for p in map(list, model.prompts) if "This is a second reading." not in p[1]]  # the broken rule asks again after them
    assert sorted(first) == json.loads(PROMPTS.read_text(encoding="utf-8"))


async def test_ac68_the_question_names_the_rules_the_answer_must_keep(tmp_path):
    fields, model = await _ask(
        tmp_path, _capex_schema(check_config=CheckConfig(le_of=["A"]), during_extraction=["le_of:A"]),
        {"Total capex": [TOTAL], "Green capex": [GREEN, NEW]})
    first, second = model.of("ExtractionDraft", "Green capex")
    assert "Rules this answer must keep:\n- Green capex is not larger than Total capex\n" in first
    assert "This is a second reading." in second and "This is a second reading." not in first
    assert "Rules this answer must keep:" not in model.of("ExtractionDraft", "Total capex")[0]
    (b,) = [f for f in fields if f.field_id == "B"]
    assert (b.value, b.second_reading.used, b.second_reading.value) == (2.4, True, 4.2)

