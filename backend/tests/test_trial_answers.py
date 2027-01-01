"""The answers of a schema's latest test (spec schema-workbench-a, slice 4: AC-71, AC-73b, AC-74, AC-75, AC-79b): built from
stored rows, then over HTTP."""

from __future__ import annotations

from typing import get_args

import pytest

from arp.api.routers import extraction
from arp.checks.runner import check_record
from arp.checks.types import CheckContext
from arp.db.fields import SchemaVersionConflict
from arp.extraction.trial_answers import CompanyRows, trial_answers, trial_state
from arp.job_runtime.job_manager import JobManager
from arp.schemas.common import CompanyRef, JobStatus, PeriodPlan, SourceDocument
from arp.schemas.datapoints import CheckConfig, ComputedFrom, DataPointSchema, ExtractedField, FieldDefinition
from tests.rules_fixtures import schema_f_with_r1_r6
from tests.schema_filled import filled
from tests.test_schema_trials import ROLE, _seed, api  # noqa: F401 -- the fixture

TRIAL = {"trial_id": "t1", "run_id": "r1"}


def _field(field_id: str, name: str, **kw) -> FieldDefinition:
    return FieldDefinition(field_id=field_id, name=name, description="d", data_type="currency_amount", unit="EUR", extraction_instructions="i", **kw)


def _schema(**kw) -> DataPointSchema:
    b = _field("b", "Green capex", check_config=CheckConfig(le_of=["a"]), **kw)
    share = FieldDefinition(field_id="s", name="Share", description="d", data_type="percentage", extraction_instructions="",
                            computed_from=ComputedFrom(formula="ratio_pct", inputs=["b", "a"]))
    return DataPointSchema(schema_id="sch_a", name="Alpha", version=1, fields=[_field("a", "Total capex"), b, share])


def _row(field_id: str, value, period="2024-12-31", page=3, **kw) -> dict:
    found = value is not None
    citation = {"doc_id": "d1", "doc_type": "annual_report", "quote": "q", "grounded": True, "page": page}
    return {"field_id": field_id, "field_name": field_id, "value": value, "confidence": 1, "period_end": period, "unit": "EUR" if found else None,
            "citations": [citation] if found else [], **kw}


def _company(name: str, rows: list[dict] | None, *, failed=False, fields_done=None) -> CompanyRows:
    record = None if rows is None else {"fields": rows, "documents": [{"doc_id": "d1", "title": "Annual report 2024"}]}
    return CompanyRows(CompanyRef(company_id=name, name=name), record, failed=failed, fields_done=fields_done)


def _answers(*companies: CompanyRows, schema: DataPointSchema | None = None):
    return trial_answers(TRIAL, "done", schema or _schema(), list(companies))


def test_a_rule_is_broken_by_any_period_and_kept_by_any_checked_one():  # AC-73b
    kept = _company("c1", [_row("a", 10), _row("b", 5)])
    broken = _company("c2", [_row("a", 10), _row("b", 5), _row("a", 4, "2023-12-31", 7), _row("b", 6, "2023-12-31", 8)])
    none = _company("c3", [_row("a", 10), _row("b", None, None, not_found_reason="no_passage")])
    (rule,) = _answers(kept, broken, none, _company("c4", None), _company("c5", None, failed=True)).rules
    assert (rule.sentence, rule.applies) == ("Green capex is not larger than Total capex", "after")
    assert [o.outcome for o in rule.outcomes] == ["kept", "broken", "no_answer", "pending", "no_answer"]
    assert [(v.name, v.value, v.page) for v in rule.outcomes[1].values] == [("Green capex", 6, 8), ("Total capex", 4, 7)]  # the period that breaks it
    assert not rule.outcomes[0].read_twice and rule.outcomes[2].values == []


def _formula_schema(**rule) -> DataPointSchema:
    test = {"left": {"field": "b"}, "op": "<=", "right": {"calc": "*", "args": [{"value": 3}, {"field": "t"}]}}
    rule = {"rule_id": "r1", "kind": "formula", "test": test, **rule}
    return DataPointSchema(schema_id="sch_a", name="Alpha", version=1, fields=[_field("t", "Taxonomy-aligned capex"), _field("b", "Green capex", rules=[rule])])


def _amount(field_id: str, value, period="2024-12-31", **kw) -> dict:
    return _row(field_id, value, period, grounded=True, canonical_value=value, canonical_unit="EUR", **kw)


def test_a_formula_says_why_it_was_not_checked():  # spec rule-formulas, AC-42, AC-43b, AC-43c
    two_years = [_amount("b", 6, "2023-12-31"), _amount("b", 6), _amount("t", 1, basis="x"), _amount("t", 2, basis="y")]
    companies = [
        _company("c1", [_amount("b", 6), _amount("t", 1.9)]), _company("c2", [_amount("b", 6)]), _company("c3", [_amount("t", 1)]),
        _company("c4", two_years), _company("c5", [_amount("b", 3), _amount("t", 1.9), _amount("b", 3, "2023-12-31")])]
    (rule,) = _answers(*companies, schema=_formula_schema()).rules
    assert [(o.outcome, o.reason) for o in rule.outcomes] == [
        ("broken", None), ("no_answer", "missing"), ("no_answer", "missing"), ("no_answer", "several_values"), ("kept", None)]
    assert [o.detail for o in rule.outcomes[:4]] == [
        "Found Green capex = 6 EUR (p. 3), Taxonomy-aligned capex = 1.9 EUR (p. 3).", "Not found: Taxonomy-aligned capex.",
        "Not found: Green capex.", "Several values for Taxonomy-aligned capex."]
    assert [(v.name, v.value, v.unit, v.page) for v in rule.outcomes[0].values] == [("Green capex", 6, "EUR", 3), ("Taxonomy-aligned capex", 1.9, "EUR", 3)]
    steel = _company("c1", [_amount("b", 6), _amount("t", 1.9)])
    steel.company.isic_code = "2410"
    ((outcome,),) = [r.outcomes for r in _answers(steel, schema=_formula_schema(sectors=["351"])).rules]
    assert (outcome.outcome, outcome.reason, outcome.detail) == ("no_answer", "does_not_apply", "Other sector.")


@pytest.mark.parametrize("used", [True, False])
def test_both_readings_are_shown_in_their_order(used):  # AC-74
    kept, other = (5, 12) if used else (12, 5)
    second = {"used": used, "value": other, "unit": "EUR", "page": 9, "rules": ["le_of:a"]}
    company = _company("c1", [_row("a", 10), _row("b", kept, second_reading=second)])
    ((outcome,),) = [r.outcomes for r in _answers(company, schema=_schema(during_extraction=["le_of:a"])).rules]
    assert (outcome.outcome, outcome.read_twice) == ("kept" if used else "broken", True)
    pages = (9, 3) if used else (3, 9)
    assert [(r.value, r.unit, r.page) for r in (outcome.first, outcome.second)] == [(12, "EUR", pages[0]), (5, "EUR", pages[1])]


@pytest.mark.asyncio
@pytest.mark.parametrize("keeps", [True, False])
async def test_every_kind_of_rule_reads_as_in_the_run(keeps):
    """The report year of a rule "over several years" comes from the documents of the run, which the answers do not have."""
    values = {"ambition": True, "pct": 60 if keeps else 40, "year": 2030, "nz": keeps, "nz2050": True, "declined": True, "s1": True,
              "kind": "standalone" if keeps else "combined", "green": 5, "other": 5, "total": 10 if keeps else 20, "share": 50}
    schema, company = schema_f_with_r1_r6(), CompanyRef(company_id="c1", name="c1")
    rows = [_row(k, v, grounded=True, canonical_value=None if isinstance(v, (bool, str)) else v) for k, v in values.items()]
    rows += [_row("int1", n, f"{y}-12-31", grounded=True, canonical_value=n) for y, n in zip(range(2020, 2025), (9, 8, 7, 6, 5 if keeps else 10), strict=True)]
    fields = [ExtractedField.model_validate(r) for r in rows]
    report = SourceDocument(doc_id="d1", company_id="c1", doc_type="annual_report", title="t", full_text="",
                            period_plan=PeriodPlan(current="2024-12-31"))
    checked = await check_record(schema, fields, CheckContext(
        company=company, issuer_key="c1", schema=schema, documents_by_id={"d1": report}, record_fields=fields))
    in_run = {f"rule:{r.check_id.removeprefix('rule.')}": r.outcome for f in checked for r in f.checks if r.check_id.startswith("rule.")}
    shown = {r.key: r.outcomes[0].outcome for r in _answers(_company("c1", [f.model_dump(mode="json") for f in checked]), schema=schema).rules}
    assert shown == {key: "kept" if outcome == "pass" else "broken" for key, outcome in in_run.items()}
    assert len(shown) == 6 and shown["rule:R3"] == ("kept" if keeps else "broken")


@pytest.mark.parametrize("why", get_args(ExtractedField.model_fields["not_found_reason"].annotation.__args__[0]))
def test_every_reason_a_run_stores_has_a_sentence(why):
    ((answer, *_), *_) = [f.answers for f in _answers(_company("c1", [_row("a", None, None, not_found_reason=why)])).fields]
    assert answer.reason and answer.reason != "No answer found."


def test_one_answer_per_field_and_company_with_the_reason_when_there_is_none():
    rows = [_row("a", 1, "2023-12-31"), _row("a", 0, "2024-12-31", 5), _row("b", None, None, not_found_reason="passages_silent")]
    out = _answers(_company("c1", rows), _company("c2", None, fields_done=1), _company("c3", None), _company("c4", None, failed=True))
    a, b, s = out.fields
    assert (a.answers[0].state, a.answers[0].value, a.answers[0].period_end, a.answers[0].page, a.answers[0].document) == (
        "found", 0, "2024-12-31", 5, "Annual report 2024")  # the latest period; a zero is an answer
    assert (b.answers[0].reason, s.answers[0].reason) == ("The passages found do not give an answer.", "The fields it is made from were not found.")
    assert [x.state for x in b.answers] == ["not_found", "pending", "pending", "not_found"] and b.answers[3].reason == "Reading failed."
    assert (out.found, out.total) == (1, 12)
    assert [(c.state, c.fields_done, c.fields_total) for c in out.companies] == [("done", 3, 3), ("reading", 1, 3), ("waiting", 0, 3), ("failed", 0, 3)]


def test_a_field_that_was_not_asked_or_has_no_row_says_so():
    not_asked = _row("a", None, None) | {"value_state": "not_applicable"}
    out = _answers(_company("c1", [not_asked]))
    assert [f.answers[0].reason for f in out.fields[:2]] == ["Not asked for this company.", "No answer found."]


@pytest.mark.parametrize(("status", "asked", "expected"), [
    ("running", False, "running"), ("pending", False, "running"), ("running", True, "stopped"), ("cancelled", True, "stopped"),
    ("completed", False, "done"), ("completed", True, "done"), ("partially_completed", False, "done"), ("failed", False, "failed"),
])
def test_the_state_of_a_test(status, asked, expected):
    companies = [_company("c1", []), _company("c2", None, failed=True)]
    assert trial_state(JobStatus(status), cancel_requested=asked, companies=companies) == expected
    assert trial_state(JobStatus.PARTIALLY_COMPLETED, cancel_requested=False, companies=companies[1:]) == "failed"


# --- over HTTP -----------------------------------------------------------------------------------------------------

BASE = "/api/extraction/schemas/sch_a/versions/1"


def _started(api):  # noqa: F811
    c, store, registry, dsn = api
    registry.save(_schema())
    e1 = _seed(dsn, "e1", "Energy", "10-K")
    return c, store, registry, e1, BASE, c.post(f"{BASE}/trials", json={"companies": [e1]}).json()


def test_answers_over_http_and_none_before_a_test(api):  # noqa: F811 -- AC-71
    c, store, registry, _ = api
    registry.save(_schema())
    missing = c.get(f"{BASE}/trial-answers")
    assert (missing.status_code, missing.json()["detail"]) == (404, "No trial run for this version yet.")
    c, store, _, e1, _, trial = _started(api)
    ROLE["role"] = "viewer"  # everybody may read them
    running = c.get(f"{BASE}/trial-answers").json()
    assert (running["state"], running["companies"][0]["state"], running["found"], running["total"]) == ("running", "waiting", 0, 3)
    key = store.load_companies(trial["run_id"])[0].company_id
    store.append_result(trial["run_id"], {"company_id": key, "name": "e1", "fields": [_row("a", 10), _row("b", 12)], "documents": []})
    JobManager(store).finish_run(trial["run_id"])
    done = c.get(f"{BASE}/trial-answers").json()
    assert (done["state"], done["found"], done["companies"][0]["company_id"]) == ("done", 2, e1)
    assert [o["outcome"] for r in done["rules"] for o in r["outcomes"]] == ["broken"]


def test_stop_ends_the_run_for_good(api):  # noqa: F811 -- AC-75
    c, store, _, _, base, trial = _started(api)
    ROLE["role"] = "viewer"
    assert c.post(f"{base}/trials/stop").status_code == 403
    ROLE["role"] = "analyst"
    assert c.post(f"{base}/trials/stop").json()["state"] == "stopped"
    JobManager(store).finish_run(trial["run_id"])  # the reading that was in flight ends later
    assert store.load_manifest(trial["run_id"]).status == "cancelled"
    assert c.get(f"{base}/trial-answers").json()["state"] == "stopped"
    assert c.post(f"{base}/trials/stop").json()["state"] == "stopped"  # nothing left to stop


def test_a_draft_that_changes_while_its_test_starts_is_not_tested(api, monkeypatch):  # noqa: F811
    c, store, registry, dsn = api
    first = registry.save(_schema())
    e1 = _seed(dsn, "e1", "Energy", "10-K")
    create = extraction.create_extraction_run

    def saved_meanwhile(schema, *args, **kwargs):  # after the schema was read, before the run's row is there
        registry.save_draft(first, first.model_copy(update={"description": "changed meanwhile"}))
        return create(schema, *args, **kwargs)

    monkeypatch.setattr(extraction, "create_extraction_run", saved_meanwhile)
    refused = c.post(f"{BASE}/trials", json={"companies": [e1]})
    assert (refused.status_code, refused.json()["detail"]) == (409, "Alpha was changed while the run was starting. Start it again.")
    assert [r.status for r in store.list_runs()] == ["failed"]


def test_release_refuses_other_content_than_the_person_saw(api):  # noqa: F811 -- AC-79b
    c, _, registry, _ = api
    seen = registry.save(filled(_schema()))
    ROLE["role"] = "approver"
    now = registry.save_draft(seen, seen.model_copy(update={"description": "changed meanwhile"}))
    message = "Alpha was changed since you opened it. Reload before releasing."
    refused = c.post(f"{BASE}/release", json={"expected": seen.model_dump(mode="json")})
    assert (refused.status_code, refused.json()["detail"]) == (409, message)
    with pytest.raises(SchemaVersionConflict):
        registry.release("sch_a", 1, expected=seen)
    assert registry.get("sch_a").release_flag is False
    assert c.post(f"{BASE}/release", json={"expected": now.model_dump(mode="json")}).json()["release_flag"] is True


def test_a_question_shows_what_the_report_answered():  # spec rule-formulas, slice 3
    said = {"question": "Is it firm?", "answer": "no", "quote": "We aim to exit coal.", "page": 4, "document": "Report 2024", "src": None}
    checks = [{"check_id": "rule.r1", "layer": 3, "outcome": "fail", "severity": "warn", "answers": [said]}]
    schema = _formula_schema(test={"call": "answer", "question": "Is it firm?"})
    (rule,) = _answers(_company("c1", [_amount("b", 6, checks=checks)]), _company("c2", [_amount("b", 6)]), schema=schema).rules
    asked, silent = rule.outcomes
    assert (asked.outcome, asked.detail) == ("broken", "Found “Is it firm?” = no (p. 4).")
    assert [a.model_dump() for a in asked.answers] == [said] and [v.name for v in asked.values] == ["Green capex"]
    assert (silent.outcome, silent.detail, silent.answers) == ("no_answer", "Not found: an answer to “Is it firm?”.", [])


def test_an_answer_names_its_quote_and_the_file_it_was_read_from():
    cited = {"doc_id": "d1", "doc_type": "annual_report", "quote": "Capex was EUR 10.", "grounded": True, "page": 3, "company_id": "acme", "source_filename": "r 24.pdf"}
    (field, *_) = _answers(_company("c1", [_row("a", 10, citations=[cited])]), _company("c2", [_row("a", 10)]), _company("c3", [_row("a", None)])).fields
    assert [(a.quote, a.src) for a in field.answers] == [("Capex was EUR 10.", "/api/documents/acme/annual_report/r%2024.pdf/raw"), ("q", None), (None, None)]
