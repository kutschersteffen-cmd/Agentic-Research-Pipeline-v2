"""Readiness per field (spec sector-schemas, slice 5: AC-65 to AC-72), over HTTP. The runs and their decisions are stored by hand."""

from __future__ import annotations

import pytest
from fastapi.responses import JSONResponse

from arp.domains.argus.projects import store
from arp.domains.argus.projects.model import ReviewRules
from arp.domains.argus.projects.store import ProjectError
from arp.schemas.datapoints import DerivedRule, FieldDataType
from tests import test_argus_project_review_run as review_run
from tests import test_argus_workbench as workbench
from tests.test_argus_calibration import _store_run, _value

PROJECT = workbench.PROJECT
answers = review_run.answers  # the stand-in extractor of the run tests
env = workbench.env  # the app, the run store and a project with its own schema (`f1` between 0 and 100, `f2`)
URL = f"/api/argus/projects/{PROJECT}/readiness"


@pytest.fixture(autouse=True)
def _project_errors(env):
    env.client.app.add_exception_handler(
        ProjectError, lambda request, exc: JSONResponse({"detail": str(exc)}, status_code=exc.status_code))


def _decided(field_id: str, approved: int, wrong: int = 0, decision: str = "correct") -> list[dict]:
    return [*(_value(field_id, 5.0, "approve", bound=None) for _ in range(approved)),
            *(_value(field_id, 5.0, decision, bound=None) for _ in range(wrong))]


def _field(env, field_id: str = "f1", addon: str = "") -> dict:
    r = env.client.get(URL, params={"addon": addon})
    assert r.status_code == 200, r.text
    return next(f for f in r.json()["fields"] if f["field_id"] == field_id)


def test_20_decided_values_of_which_19_approved_are_ready(env):  # AC-65
    env.project("c1")
    _store_run(env, _decided("f1", 19, 1, "correct"))
    body = env.client.get(URL).json()
    assert (body["min_decided"], body["min_right_pct"]) == (20, 95)
    assert [f["field_id"] for f in body["fields"]] == ["f1", "f2"]
    f1 = body["fields"][0]
    assert (f1["decided"], f1["right"], f1["right_pct"], f1["status"], f1["sector"]) == (20, 19, 95.0, "ready", None)
    f2 = body["fields"][1]
    assert (f2["decided"], f2["right_pct"], f2["status"]) == (0, None, "needs_checks")


def test_19_approved_values_are_too_few(env):  # AC-66
    env.project("c1")
    _store_run(env, _decided("f1", 19))
    f1 = _field(env)
    assert (f1["decided"], f1["right_pct"], f1["status"]) == (19, 100.0, "needs_checks")


def test_two_rejected_values_in_20_are_below_the_target(env):  # AC-67
    env.project("c1")
    _store_run(env, _decided("f1", 18, 2, "reject"))
    f1 = _field(env)
    assert (f1["decided"], f1["right"], f1["right_pct"], f1["status"]) == (20, 18, 90.0, "below_target")


def test_the_decisions_of_a_dry_run_do_not_count(env):  # AC-68
    env.project("c1")
    _store_run(env, _decided("f1", 19, 1), workbench_id="wb_1", trial=True)
    f1 = _field(env)
    assert (f1["decided"], f1["right_pct"]) == (0, None)


def test_misses_and_undecided_values_do_not_count(env):
    env.project("c1")
    _store_run(env, [*_decided("f1", 20), {**_value("f1", 0, "approve"), "value": None}, _value("f1", 5.0, None)])
    assert _field(env)["decided"] == 20


def test_an_add_on_counts_only_its_own_runs(env):
    env.project("c1")
    source = store.get_project(PROJECT).schema_ref.model_dump()
    assert env.client.post(f"/api/argus/projects/{PROJECT}/addons", json={"label": "Allocation", "from": source}).status_code == 200
    _store_run(env, _decided("esg__a1__f1", 20), project_addon="a1")
    _store_run(env, _decided("f1", 3))
    assert (_field(env)["decided"], _field(env, "esg__a1__f1", "a1")["decided"]) == (3, 20)
    assert env.client.get(URL, params={"addon": "a9"}).status_code == 404


def test_computed_derived_and_segment_fields_are_left_out(env):
    boolean = lambda i, **kw: workbench._field(i, data_type=FieldDataType.BOOLEAN, **kw)  # noqa: E731
    env.project("c1", fields=[workbench._field("f1"), boolean("b1"), boolean("d", derived_rule=DerivedRule(all_of=["b1"])),
                              workbench._field("seg_revenue_external")])
    assert [f["field_id"] for f in env.client.get(URL).json()["fields"]] == ["f1", "b1"]


def test_a_project_without_a_schema_has_no_readiness(env):
    r = env.client.get("/api/argus/projects/themes/readiness")
    assert (r.status_code, r.json()["detail"]) == (409, "Copy a schema first.")


def test_a_viewer_cannot_turn_the_switch_on(env):  # AC-72
    env.project("c1")
    workbench.ROLE["role"] = "viewer"
    assert env.client.put(f"/api/argus/projects/{PROJECT}/review-rules", json={"require_ready": True}).status_code == 403


def test_review_rules_never_set_have_no_key_and_the_switch_is_kept(env):  # AC-71
    env.project("c1")
    put = lambda body: env.client.put(f"/api/argus/projects/{PROJECT}/review-rules", json=body)  # noqa: E731
    assert "require_ready" not in put({"sample_pct": 10}).json()["review"]
    assert "require_ready" not in store.get_project(PROJECT).review.model_dump()
    assert put({"require_ready": True}).json()["review"]["require_ready"] is True
    assert store.get_project(PROJECT).review == ReviewRules(require_ready=True)


def test_a_flow_is_made_with_the_switch_but_without_a_list(env):  # AC-71
    env.project("c1")
    flow = lambda: env.client.post(f"/api/argus/projects/{PROJECT}/flows").json()["project_review"]  # noqa: E731
    assert "require_ready" not in flow() and "not_ready_fields" not in flow()
    store.update_project(PROJECT, "u-1", review=ReviewRules(require_ready=True))
    assert flow() == {"sample_pct": 0, "always_review_fields": [], "require_ready": True}  # the list is made when the run starts


def test_the_switch_and_the_not_ready_list_of_a_dry_run_and_of_an_adopted_variant(env):  # AC-91
    ids = env.project("c1", "c2", "c3")
    store.update_project(PROJECT, "u-1", review=ReviewRules(require_ready=True))
    wid = env.start(ids, review={"sample_pct": 10, "always_review_fields": []})["workbench_id"]
    for run_id in env.runs(wid).values():
        env.finish(run_id, {i: [workbench._row("f1", 5)] for i in ids})
    got = env.get(wid)["variants"]
    assert got["A"]["counts"]["review"] == got["A"]["counts"]["values"] == 3  # no field is ready: a real run would review them all
    adopted = env.client.post(f"/api/argus/projects/{PROJECT}/workbench/{wid}/adopt", json={"variant": "B"})
    assert adopted.status_code == 200, adopted.text
    assert store.get_project(PROJECT).review == ReviewRules(sample_pct=10, require_ready=True)


async def test_a_value_of_a_field_that_is_not_ready_goes_to_review_first(pg, tmp_path, answers):  # AC-69, AC-71
    for prefix in ("a", "b", "c"):
        review_run._answers(answers, prefix)
    rows = await review_run._run(pg, tmp_path, review_run._schema("a"), {"project_review": {"sample_pct": 0, "always_review_fields": [], "not_ready_fields": ["a__f2"]}})
    assert review_run._route(rows["a__f2"]) == ("review", ("field_not_ready",))
    assert {review_run._route(rows[i]) for i in ("a__f1", "a__b1", "a__b2", "a__d")} == {("auto_accept", ())}  # the derived field follows its inputs
    both = {"sample_pct": 100, "always_review_fields": ["b__f2", "b__f1"], "not_ready_fields": ["b__f2"]}
    rows = await review_run._run(pg, tmp_path, review_run._schema("b"), {"project_review": both})
    assert (review_run._route(rows["b__f2"]), review_run._route(rows["b__f1"])) == (("review", ("field_not_ready",)), ("review", ("project_always_review",)))
    assert review_run._route(rows["b__b1"]) == ("review", ("project_sample",))
    unset = await review_run._run(pg, tmp_path, review_run._schema("c"), {"project_review": {"sample_pct": 0, "always_review_fields": []}})
    assert {review_run._route(f) for f in unset.values()} == {("auto_accept", ())}


async def test_a_computed_row_follows_its_inputs_and_the_reason_is_not_field_not_ready(pg, tmp_path, answers):  # AC-90
    from arp.schemas.datapoints import DataPointSchema
    from arp.schemas.rules import ComputedFrom
    fields = [review_run._field("k__f1"), review_run._field("k__f2"),
              review_run._field("k__c", FieldDataType.BOOLEAN, computed_from=ComputedFrom(formula="all_found", inputs=["k__f1", "k__f2"]))]
    answers.update({"k__f1": 5, "k__f2": 7})
    review = {"sample_pct": 0, "always_review_fields": [], "not_ready_fields": ["k__f2"]}
    rows = await review_run._run(pg, tmp_path, DataPointSchema(schema_id="k__s", name="s", fields=fields), {"project_review": review})
    assert review_run._route(rows["k__f1"]) == ("auto_accept", ())
    assert review_run._route(rows["k__f2"]) == ("review", ("field_not_ready",))
    route, reasons = review_run._route(rows["k__c"])
    assert route == "review" and "field_not_ready" not in reasons and "input_not_accepted" in reasons


def test_a_schema_picked_in_a_flow_is_judged_by_its_own_fields(env):
    from arp.domains.argus.projects import readiness
    from arp.schemas.datapoints import DataPointSchema
    env.project("c1")
    _store_run(env, _decided("f1", 20))
    other = DataPointSchema(schema_id="other", name="other", fields=[workbench._field("f1"), workbench._field("x1")])
    project = store.get_project(PROJECT)
    assert readiness.not_ready_fields(project, env.store) == ["f2"]
    assert readiness.not_ready_fields(project, env.store, schema=other) == ["x1"]  # f1 is ready by its decisions, x1 has none
