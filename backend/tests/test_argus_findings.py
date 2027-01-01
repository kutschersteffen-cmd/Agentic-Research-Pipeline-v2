"""The findings book: an error becomes a rule when a word tells it apart from every value known to be right, the rule goes
live in the schema, counts how often it helped, and what no rule settles stays open. The reports here are made up."""

from __future__ import annotations

import pytest

from arp.db.fields import SchemaRegistry
from arp.db.json_document_repo import JsonDocumentRepo
from arp.domains.argus.projects import store
from arp.domains.argus.projects.strategies import Known, Rule, best, candidates, try_rule
from arp.domains.argus.projects.yardstick import CheckedFact, Finding, compare
from arp.schemas.datapoints import CheckOutcome, DataPointSchema, ExtractedField
from arp.schemas.object_types import ObjectType
from tests import test_argus_calibration_checked as checked
from tests.test_argus_workbench import _field, _row

env, _project_errors = checked.env, checked._project_errors
PROJECT, MONEY = checked.PROJECT, checked.MONEY
URL = f"/api/argus/projects/{PROJECT}/findings"


# --- the strategies, without a database -----------------------------------------------------------------------------


class _Read:
    """A run as `Known` reads it: rows, page texts and traces by company id."""

    def __init__(self, rows: dict[str, list[dict]], pages: dict[str, list[str]] | None = None, traces: dict[str, dict] | None = None):
        self.records = {c: {"fields": r} for c, r in rows.items()}
        self.names = {c: f"Name{c}" for c in rows}
        self._pages, self._traces = pages or {}, traces or {}

    def page_texts(self, company_id: str) -> list[str]:
        return self._pages.get(company_id, [])

    def traces(self, company_ids) -> dict[str, dict]:
        return {c: self._traces.get(c, {}) for c in company_ids}


def _money(value: float, quote: str) -> dict:
    return _row("f1", value, unit="EUR", canonical_value=value, canonical_unit="EUR", citations=[{"doc_id": "d", "quote": quote, "page": 3}])


def _fact(company: str, value: float, **kw) -> CheckedFact:
    return CheckedFact(fact_id=f"{company}:{value}", company_id=company, field_id=kw.pop("field", "f1"), value=value, unit="EUR", checked_by="u", **kw)


def _known(rows: dict[str, list[dict]], facts: list[CheckedFact], pages=None, schema=None) -> Known:
    schema = schema or DataPointSchema(name="s", version=1, fields=MONEY)
    read = _Read(rows, pages)
    learning = [f for f in facts if not f.held_out]
    return Known(schema, facts, compare(schema.fields, rows, learning, {}, {}).findings, read)


def _right(n: int = 5) -> tuple[list[dict], list[CheckedFact]]:
    return [_money(v * 100.0, f"allocated proceeds of {v}") for v in range(1, n + 1)], [_fact("a", v * 100.0) for v in range(1, n + 1)]


def test_a_wrong_value_is_told_apart_by_a_word_no_right_value_has():
    rows, facts = _right()
    known = _known({"a": rows, "b": [_money(9.0, "Cumulative proceeds since the start")]}, [*facts, _fact("b", 9.0, right=False)])
    [finding] = known.findings
    rule, trial = best(candidates(finding, known), known)
    assert (rule.kind, rule.on, rule.word) == ("stop_word", "f1", "cumulative")
    assert trial.fixed == {"b:9.0"} and trial.harmless
    assert "proceeds" not in {r.word for r in candidates(finding, known)}  # right values stand beside it too


def test_a_word_beside_a_right_value_or_with_too_few_right_values_is_not_kept():
    wrong = _money(9.0, "Cumulative proceeds")
    rows, facts = _right()
    beside = _known({"a": [*rows, _money(700.0, "cumulative total")], "b": [wrong]}, [*facts, _fact("a", 700.0), _fact("b", 9.0, right=False)])
    rule = Rule(kind="stop_word", word="cumulative", on="f1", source="f1")
    assert try_rule(rule, beside).harmed == 1 and best(candidates(beside.findings[0], beside), beside) is None
    rows, facts = _right(4)
    few = _known({"a": rows, "b": [wrong]}, [*facts, _fact("b", 9.0, right=False)])
    assert not try_rule(rule, few).proven and best(candidates(few.findings[0], few), few) is None


def test_held_out_values_never_reach_the_book():
    rows, facts = _right()
    known = _known({"a": rows, "h": [_money(9.0, "Cumulative")]}, [*facts, _fact("h", 9.0, right=False, held_out=True)])
    assert known.findings == [] and "h:9.0" not in known.facts


def _worded(words: list[str]) -> DataPointSchema:
    kind = ObjectType(type_id="pool", name="Pool", description="A pool of projects with its refurbishment.", search_queries=["pool"],
                      page_units=["tCO2"], page_words=words)
    return DataPointSchema(name="s", version=1, fields=[_field("f1", unit="tCO2e", object_type="pool", required=False)], object_types=[kind])


def _lost(pages: list[str]) -> Known:
    schema = _worded(["wind"])
    fact = CheckedFact(fact_id="a:1", company_id="a", field_id="f1", value=1.0, unit="tCO2e", page=2, checked_by="u")
    return Known(schema, [fact], [Finding(cause="page_not_found", company_id="a", field_id="f1", fact_id="a:1", expected="1 tCO2e")], _Read({"a": []}, {"a": pages}))


def test_a_lost_page_is_found_again_by_one_of_its_words():
    page = "Refurbishment 12 34 56 tCO2"
    known = _lost(["wind 1 2 3 tCO2", page, "Letter to shareholders 1 2 3"])
    rule, trial = best(candidates(known.findings[0], known), known)
    assert (rule.kind, rule.on, rule.word, trial.cost) == ("page_word", "pool", "refurbishment", 1)
    everywhere = _lost(["wind 1 2 3 tCO2", page, *["Refurbishment 1 2 3 tCO2"] * 12])  # it would add 13 pages to one report
    assert best(candidates(everywhere.findings[0], everywhere), everywhere) is None


def test_figures_the_readers_explain_alike_are_closed_and_values_of_the_loop_are_counted():
    def said(figure: str, *answers) -> dict:
        return {"doc_id": "d", "page": 1, "figure": figure, "label": "", "features": ["f1"], "said": list(answers)}
    trace = {"fields": {"f1": {"unread": [said("1", "f1", "f1"), said("2", "a target", "a goal"), said("3", "f1", "a goal"), said("4", None, "f1")]}}}
    known = Known(DataPointSchema(name="s", version=1, fields=MONEY), [], [], _Read({"a": []}, traces={"a": trace}))
    assert known.unread_figures() == (1, 2)


# --- the book, over HTTP ---------------------------------------------------------------------------------------------


def _wrong_run(env, a: str, b: str) -> str:
    rows, _ = _right()
    return checked._run(env, {a: rows, b: [_money(9.0, "Cumulative proceeds")]})


def _values(a: str, b: str) -> list[dict]:
    return [*(checked._value(a, v * 100.0) for v in range(1, 6)), checked._value(b, 9.0, right=False), checked._value(b, 77.0)]


def _schema(project_id: str = PROJECT) -> DataPointSchema:
    ref = store.get_project(project_id).schema_ref
    return SchemaRegistry().get(ref.schema_id, ref.version)


@pytest.fixture
def learned(env):
    a, b, _ = env.project("c1", "c2", "c3", fields=MONEY)
    assert env.client.get(URL).json()["entries"] == []
    checked._save(env, _values(a, b))
    _wrong_run(env, a, b)
    body = checked._analyse(env)
    assert body["status"] == "done", body["error"]
    env.a, env.b = a, b
    return env


def test_an_analysis_puts_the_rule_live_and_keeps_open_what_no_rule_settles(learned):
    book = learned.client.get(URL).json()
    [rule] = book["rules"]
    assert (rule["word"], rule["active"], rule["helped"], rule["fired_wrongly"]) == ("cumulative", True, 1, 0)
    assert _schema().fields[0].check_config.stop_words == ["cumulative"]
    states = {e["cause"]: e["state"] for e in book["entries"]}
    assert states == {"wrong_value": "learned", "value_missed": "ask_model"} and book["open_cases"] == 2
    checked._analyse(learned)
    assert learned.client.get(URL).json()["rules"] == [rule]  # learned once


def test_a_case_is_settled_by_a_run_that_has_it_right(learned):
    rows, _ = _right()
    checked._run(learned, {learned.a: rows, learned.b: [_money(77.0, "proceeds")]})
    checked._analyse(learned)
    book = learned.client.get(URL).json()
    assert (book["open_cases"], book["settled_cases"]) == (0, 2) and {e["state"] for e in book["entries"]} == {"settled"}


def test_a_rule_that_stops_a_right_value_counts_it_and_a_person_can_turn_it_off_for_good(learned):
    stopped = {**_money(500.0, "cumulative proceeds"), "period_end": "2024-12-31",
               "checks": [{"check_id": "learned.stop_word", "layer": 3, "outcome": "fail", "severity": "block"}]}
    run_id = checked._run(learned, {learned.a: [stopped]})
    learned.store.append_decision_row(run_id, {"item_key": "own0:f1:2024-12-31", "decision": "approve", "decided_at": "2026-12-01T00:00:00+00:00", "user_id": "x"})
    checked._analyse(learned)
    [rule] = learned.client.get(URL).json()["rules"]
    assert rule["fired_wrongly"] == 1 and rule["active"]  # the agent never lets more values through by itself
    r = learned.client.put(f"{URL}/rules/{rule['rule_id']}", json={"active": False})
    assert r.status_code == 200 and not r.json()["rules"][0]["active"]
    assert _schema().fields[0].check_config.stop_words == []
    _wrong_run(learned, learned.a, learned.b)
    checked._analyse(learned)
    assert _schema().fields[0].check_config.stop_words == [] and len(learned.client.get(URL).json()["rules"]) == 1
    assert learned.client.put(f"{URL}/rules/none", json={"active": True}).status_code == 404


def test_the_check_stops_a_value_beside_a_learned_word():
    from arp.checks.stop_words import check_stop_words
    field = _field("f1", check_config={"stop_words": ["cumulative"]})
    value = ExtractedField(field_id="f1", field_name="f1", value=9.0, confidence=1.0, citations=[{"doc_id": "d", "doc_type": "10-K", "quote": "Cumulative proceeds"}])
    [result] = check_stop_words(field, value, None)
    assert result.outcome == CheckOutcome.FAIL and '"cumulative"' in result.detail
    [passed] = check_stop_words(field, value.model_copy(update={"citations": []}), None)
    assert passed.outcome == CheckOutcome.PASS and check_stop_words(_field("f1"), value, None) == []


def test_a_rule_that_works_in_another_project_is_taken_over_where_it_does_no_harm(env):
    a, *_ = env.project("c1", "c2", "c3", fields=MONEY)
    rows, _ = _right()
    rows[4] = _money(500.0, "estimated proceeds")
    rule = {"kind": "stop_word", "on": "their_f1", "source": "f1", "cases": [], "active": True, "learned_at": "2026-12-01", "helped": 3, "fired_wrongly": 0}
    others = [{**rule, "rule_id": f"r{n}", "word": w} for n, w in enumerate(("cumulative", "estimated"))]
    JsonDocumentRepo(env.dsn, "argus_findings").put("other-project", {"rules": [*others, {**others[0], "source": "f9", "word": "target"}]})
    checked._save(env, [checked._value(a, v * 100.0) for v in range(1, 6)])
    checked._run(env, {a: rows})
    checked._analyse(env)
    assert [(r["word"], r["on"], r["cases"]) for r in env.client.get(URL).json()["rules"]] == [("cumulative", "f1", [])]


def test_the_kinds_of_special_case_a_run_met_are_counted_the_unknown_ones_first():
    def met(*kinds: tuple[str, bool]) -> dict:
        return _money(1.0, "q") | {"special_cases": [{"kind": k, "needs_person": person, "detail": ""} for k, person in kinds]}

    known = _known({"a": [met(("unit", True), ("unit", False)), _money(2.0, "q")], "b": [met(("unknown", True)), met(("unit", True))]}, [])
    assert [(c.kind, c.by_rule, c.to_person) for c in known.special_cases()] == [("unknown", 0, 1), ("unit", 1, 2)]


def test_what_the_critical_review_found_open_in_the_schema_is_listed_by_field_and_text():  # spec critical-review, AC-16
    def noted(*texts: str) -> dict:
        return _money(1.0, "q") | {"checks": [{"check_id": "critical_review", "detail": "no"}, *({"check_id": "critical_review.schema", "detail": t} for t in texts)]}

    known = _known({"a": [noted("Net?"), noted("Gross?"), _money(2.0, "q")], "b": [noted("Gross?"), noted("Gross?")]}, [])
    assert [(n.field_id, n.text, n.values) for n in known.schema_notes()] == [("f1", "Gross?", 3), ("f1", "Net?", 1)]
