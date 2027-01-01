"""The calibration of a project against its checked values, over HTTP: saving them, the analysis, the dry run's measure."""

from __future__ import annotations

import pytest
from sqlalchemy import text

from arp.db.session import transaction
from arp.domains.argus.projects import store
from arp.domains.argus.projects.model import ReviewRules
from arp.job_runtime.job_manager import JobManager
from arp.runtime import job_handlers
from arp.schemas.common import CompanyRef
from tests import test_argus_calibration as calibration_tests
from tests.test_argus_workbench import _field, _row
from tests.test_argus_yardstick import _advice, _Model

PROJECT, _analyse = calibration_tests.PROJECT, calibration_tests._analyse
env, _project_errors = calibration_tests.env, calibration_tests._project_errors  # the fixtures of the calibration tests
VALUES = f"/api/argus/projects/{PROJECT}/checked-values"
MONEY = [_field("f1", data_type="currency_amount", unit="EUR"), _field("f2")]


def _value(company: str, value: float, *, field="f1", page=3, **kw) -> dict:
    return {"fact_id": f"{company}:{field}:{value}", "company_id": company, "field_id": field, "value": value, "unit": "EUR", "page": page,
            "checked_by": "u-1", **kw}


def _save(env, values: list[dict]):
    return env.client.put(VALUES, json={"values": values})


def _run(env, rows: dict[str, list[dict]], pages=(3,), **params) -> str:
    """A finished run of the project: registry company id -> its rows; the run knows the companies by ids of its own."""
    companies = [CompanyRef(company_id=f"own{n}", name=f"Company {n}", entity_id=i) for n, i in enumerate(rows)]
    run_id = JobManager(env.store).create_run("extraction", {"project_id": PROJECT, **params}, len(rows), companies=companies).run_id
    for c, fields in zip(companies, rows.values(), strict=True):
        env.store.append_result(run_id, {"company_id": c.company_id, "issuer_key": c.company_id, "name": c.name, "fields": fields})
        env.store.save_trace(run_id, c.company_id, {"fields": {"f1": {"passages": [{"page_start": p, "page_end": p} for p in pages]}}})
    JobManager(env.store).finish_run(run_id)
    return run_id


def _money(value: float, unit="million EUR", canonical: float | None = None, reasons=()) -> dict:
    return _row("f1", value, unit=unit, canonical_value=canonical, canonical_unit="EUR" if canonical else None, review_reasons=list(reasons),
                citations=[{"doc_id": "d", "doc_type": "10-K", "quote": "q", "page": 3}])


def test_checked_values_are_saved_whole_and_name_fields_of_the_schema(env):
    ids = env.project("c1", "c2", "c3", fields=MONEY)
    assert env.client.get(VALUES).json() == {"values": []}
    assert _save(env, [_value(ids[0], 5e6)]).status_code == 200
    assert [v["value"] for v in env.client.get(VALUES).json()["values"]] == [5e6]
    assert _save(env, [_value(ids[0], 5e6, field="gone")]).status_code == 422
    assert _save(env, [_value(ids[0], 5e6)] * 2).status_code == 422  # two values with one id
    mixed = _save(env, [_value(ids[0], 5e6), _value(ids[0], 6e6, held_out=True)])
    assert mixed.status_code == 422 and "Hold out whole companies" in mixed.json()["detail"]
    assert [v["value"] for v in env.client.get(VALUES).json()["values"]] == [5e6]  # a refused list changes nothing


def test_the_newest_run_is_measured_and_every_error_says_who_can_remove_it(env):
    a, b, c = env.project("c1", "c2", "c3", fields=MONEY)
    _save(env, [_value(a, 5e6), _value(a, 7e6), _value(b, 3e6), _value(c, 9e6, held_out=True)])
    run_id = _run(env, {a: [_money(5, canonical=5e6)], b: [_money(3, unit="EURm")], c: [_money(1, canonical=1e6)]})
    body = _analyse(env)
    assert body["status"] == "done", body["error"]
    m = body["measured"]
    assert (m["run_id"], m["companies"]) == (run_id, 2)  # the company set aside is not counted
    assert (m["learning"]["found"], m["learning"]["missed"]) == (1, 2) and "held_out" not in m
    assert m["causes"] == {"unit": 1, "value_missed": 1}
    assert [p["kind"] for p in body["proposals"]] == ["unit_text"] and body["proposals"][0]["proposal_id"].endswith(".p1")
    assert {(e["company"], e["cause"], e["fix"]) for e in body["errors"]} == {  # nothing of the company set aside
        ("Company 0", "value_missed", "wording"), ("Company 1", "unit", "proposal")}
    assert body["cost_usd"] == 0


def test_a_model_is_asked_for_wording_only_when_a_person_says_so(env, monkeypatch):
    a, *_ = env.project("c1", "c2", "c3", fields=MONEY)
    _save(env, [_value(a, 5e6)])
    _run(env, {a: []})
    model = _Model(_advice("Every row counts."))
    model.advice.fields[0].field_id = "f1"
    monkeypatch.setattr(job_handlers, "build_verifier_llm_client", lambda settings: model)
    assert _analyse(env)["proposals"] == [] and model.prompts == []
    body = _analyse(env, wording=True)
    assert [p["kind"] for p in body["proposals"]] == ["instruction"] and body["cost_usd"] == pytest.approx(1.5)
    assert body["errors"][0]["fix"] == "proposal"


def test_review_decisions_count_as_checked_values(env):
    a, *_ = env.project("c1", "c2", "c3", fields=MONEY)
    run_id = _run(env, {a: [{**_money(5, canonical=5e6), "period_end": "2024-12-31"}, {**_money(8, canonical=8e6), "period_end": "2023-12-31"}]})
    for year, kind in (("2024", "approve"), ("2023", "reject")):
        env.store.append_decision_row(run_id, {"item_key": f"own0:f1:{year}-12-31", "decision": kind, "decided_at": "2026-12-01T00:00:00+00:00", "user_id": "x"})
    body = _analyse(env)
    m = body["measured"]
    assert (m["learning"]["right"], m["learning"]["wrong"]) == (1, 1)
    assert [e["item_key"] for e in body["errors"]] == ["own0:f1:2023-12-31"]  # the item of the run that shows the source


def _dry_run(env, ids: list[str], variant: dict, a: list[dict], b: list[dict]) -> str:
    wid = env.start(ids, **variant)["workbench_id"]
    runs = env.runs(wid)
    with transaction(env.dsn) as s:  # the two runs' rows are stored by hand
        s.execute(text("DELETE FROM jobs WHERE kind = 'run'"))
    for name, rows in (("A", a), ("B", b)):
        env.finish(runs[name], {i: rows for i in ids})
    return wid


def test_a_dry_run_shows_what_each_variant_got_right_and_a_better_tool_is_recommended(env):
    ids = env.project("c1", "c2", "c3", fields=MONEY)
    store.update_project(PROJECT, "u-1", review=ReviewRules())
    amounts = [n * 1e6 for n in range(1, 9)]
    _save(env, [_value(i, v) for i in ids for v in amounts])
    rows = [_money(v / 1e6, canonical=v) for v in amounts]
    wid = _dry_run(env, ids, {"settings": {"parser": "hybrid"}}, rows[:4], rows)
    variants = env.get(wid)["variants"]
    assert [variants[n]["measured"]["learning"]["found"] for n in "AB"] == [12, 24]
    _run(env, {ids[0]: rows})
    [p] = [p for p in _analyse(env)["proposals"] if p["kind"] == "tools"]
    assert p["change"] == {"settings": {"parser": "hybrid"}} and p["field_id"] == ""
    r = env.client.post(f"/api/argus/projects/{PROJECT}/workbench", json={"companies": ids, "from_proposal": p["proposal_id"]})
    assert r.status_code == 202, r.text
