"""argus-projects-extras slice 9, over HTTP: the calibration agent reads the decided values of a project's runs and proposes
rule changes (AC-18 to AC-27, AC-39 to AC-43). The runs are stored by hand: their rows, checks and decisions."""

from __future__ import annotations

import pytest
from fastapi.responses import JSONResponse

from arp.argus.profiles import ProfileOverrides
from arp.db.fields import SchemaRegistry
from arp.domains.argus.projects import analysis, calibration, store
from arp.domains.argus.projects.model import ReviewRules
from arp.domains.argus.projects.store import ProjectError
from arp.job_runtime.job_manager import JobManager
from tests import test_argus_workbench as workbench
from tests.job_helpers import jobs, run_queued

PROJECT, ROLE, SCHEMA = workbench.PROJECT, workbench.ROLE, workbench.SCHEMA
env = workbench.env  # the fixture of the workbench tests: the app, the run store, a project with a schema
URL = f"/api/argus/projects/{PROJECT}/calibration"
D = "2024-12-31"


@pytest.fixture(autouse=True)
def _project_errors(env):
    """The answers `arp.api.main` gives a `ProjectError`, which the fixture's small app does not have."""
    env.client.app.add_exception_handler(
        ProjectError, lambda request, exc: JSONResponse({"detail": str(exc)}, status_code=exc.status_code))


def _fail(bound: str = "max_value", ref_field: str = "f1") -> dict:
    return {"check_id": "plausibility.range", "layer": 3, "outcome": "fail", "severity": "block",
            "threshold_ref": f"{ref_field}:v1:check_config.{bound}"}


def _value(field_id: str, value: float, decision: str | None, *, bound: str | None = None, reasons=(), **kw) -> dict:
    return {"field_id": field_id, "value": value, "decision": decision, "bound": bound, "reasons": list(reasons), **kw}


def _store_run(env, values: list[dict], **params) -> str:
    """One run of the project with one record (its own issuer) per value, and each value's decision stored."""
    run_id = JobManager(env.store).create_run("extraction", {"project_id": PROJECT, **params}, len(values)).run_id
    for n, v in enumerate(values):
        field = {"field_id": v["field_id"], "field_name": v["field_id"], "value": v["value"], "period_end": D,
                 "checks": [_fail(v["bound"], v["field_id"])] if v["bound"] else [], "review_reasons": v["reasons"],
                 **({"canonical_value": v["canonical"]} if "canonical" in v else {})}
        env.store.append_result(run_id, {"company_id": f"c{n}", "issuer_key": f"I{n}", "name": f"c{n}", "fields": [field]})
        if v["decision"]:
            row = {"item_key": f"I{n}:{v['field_id']}:{D}", "decision": v["decision"], "decided_at": "2026-12-01T00:00:00+00:00", "user_id": "x"}
            if v["decision"] == "correct":
                row["corrected_value"] = {"value": 1.0}
            if v.get("step"):
                row.update(step=v["step"], second_required=True)
            env.store.append_decision_row(run_id, row)
    JobManager(env.store).finish_run(run_id)
    return run_id


def _analyse(env, **body) -> dict:
    r = env.client.post(URL, json=body or None)
    assert r.status_code == 202, r.text
    assert r.json()["status"] == "running"
    done = [j["status"] for j in run_queued(env.dsn)]
    assert done == ["done"]
    got = env.client.get(f"{URL}/{r.json()['calibration_id']}")
    assert got.status_code == 200, got.text
    return got.json()


def _widen_values(*, approved=5, corrected=1, top=130.0) -> list[dict]:
    return [*(_value("f1", top - n, "approve", bound="max_value") for n in range(approved)),
            *(_value("f1", 150.0, "correct", bound="max_value") for _ in range(corrected))]


def test_failed_range_checks_that_people_approved_propose_a_wider_maximum(env):  # AC-18
    env.project("c1", "c2", "c3")
    _store_run(env, _widen_values())
    body = _analyse(env)
    assert body["status"] == "done" and body["runs_read"] == 1
    [p] = body["proposals"]
    assert (p["kind"], p["field_id"], p["sentence"]) == ("widen_check", "f1", "Raise the maximum from 100 to 130")
    assert p["evidence"] == ["6 failed, 5 approved"]
    assert p["change"] == {"rules": {"fields": {"f1": {"check_config": {"max_value": 130.0}}}}}
    assert env.client.get(f"{URL}/latest").json()["calibration_id"] == body["calibration_id"]


def test_the_new_maximum_is_the_largest_approved_value_rounded_outward_to_3_digits(env):  # AC-18
    env.project("c1", "c2", "c3")
    _store_run(env, [*_widen_values(approved=4, corrected=1, top=120.0), _value("f1", 1234.5, "approve", bound="max_value", canonical=1233.2)])
    [p] = _analyse(env)["proposals"]
    assert p["change"]["rules"]["fields"]["f1"]["check_config"]["max_value"] == 1240.0  # the canonical value counts
    assert p["sentence"] == "Raise the maximum from 100 to 1240"


def test_a_minimum_is_lowered_per_bound(env):  # AC-18
    env.project("c1", "c2", "c3")
    _store_run(env, [_value("f1", -2.0 - n / 10, "approve", bound="min_value") for n in range(5)] + [_value("f1", 500, "approve", bound="max_value")])
    store_cfg = SchemaRegistry(env.dsn).get(SCHEMA, 1)
    assert store_cfg.fields[0].check_config.min_value == 0
    [p] = _analyse(env)["proposals"]
    assert p["sentence"] == "Lower the minimum from 0 to -2.4" and p["evidence"] == ["5 failed, 5 approved"]
    assert p["change"]["rules"]["fields"]["f1"]["check_config"] == {"min_value": -2.4}


@pytest.mark.parametrize("approved,maximum", [(3, 100), (5, 200)])
def test_no_widening_when_too_few_were_approved_or_the_bound_is_already_looser(env, approved, maximum):  # AC-19
    env.project("c1", "c2", "c3")
    values = [*(_value("f1", 130.0, "approve", bound="max_value") for _ in range(approved)),
              *(_value("f1", 130.0, "reject", bound="max_value") for _ in range(6 - approved))]
    _store_run(env, values)
    if maximum != 100:
        env.client.put(f"/api/argus/projects/{PROJECT}/schema/rules", json={"fields": {"f1": {"check_config": {"max_value": maximum}}}})
    assert [p["kind"] for p in _analyse(env)["proposals"] if p["kind"] == "widen_check"] == []


def test_a_field_with_many_corrections_is_always_sent_to_review(env):  # AC-20
    env.project("c1", "c2", "c3")
    store.update_project(PROJECT, "u-1", review=ReviewRules(sample_pct=5))
    _store_run(env, [*(_value("f2", 1.0, "correct") for _ in range(4)), *(_value("f2", 1.0, "approve") for _ in range(6))])
    [p] = _analyse(env)["proposals"]
    assert (p["kind"], p["field_id"], p["sentence"]) == ("always_review", "f2", "Always send this field to review")
    assert p["evidence"] == ["10 decided, 4 corrected or rejected"]
    assert p["change"] == {"review": {"sample_pct": 5.0, "always_review_fields": ["f2"]}}


def test_no_proposal_for_a_field_that_is_already_always_reviewed(env):  # AC-21
    env.project("c1", "c2", "c3")
    store.update_project(PROJECT, "u-1", review=ReviewRules(always_review_fields=["f2"]))
    _store_run(env, [_value("f2", 1.0, "correct") for _ in range(10)])
    assert _analyse(env)["proposals"] == []


def test_both_reasons_give_one_always_review_proposal_with_both_evidence_lines(env):  # AC-22
    env.project("c1", "c2", "c3")
    disagreed = ("verifier_disagrees",)
    values = [*(_value("f2", 1.0, "correct", reasons=disagreed) for _ in range(2)), *(_value("f2", 1.0, "approve", reasons=disagreed) for _ in range(3)),
              *(_value("f2", 1.0, "correct") for _ in range(2)), *(_value("f2", 1.0, "approve") for _ in range(3))]
    _store_run(env, values)
    [p] = _analyse(env)["proposals"]
    assert p["kind"] == "always_review"
    assert p["evidence"] == ["10 decided, 4 corrected or rejected", "5 with the verifier disagreeing, 2 corrected"]


def test_a_verifier_disagreement_alone_gives_its_own_kind(env):  # AC-22
    env.project("c1", "c2", "c3")
    disagreed = ("verifier_disagrees",)
    _store_run(env, [*(_value("f2", 1.0, "correct", reasons=disagreed) for _ in range(2)), *(_value("f2", 1.0, "approve", reasons=disagreed) for _ in range(3)),
                     *(_value("f2", 1.0, "approve") for _ in range(30))])
    [p] = _analyse(env)["proposals"]
    assert (p["kind"], p["sentence"]) == ("verifier_disagrees", "Always send this field to review")
    assert p["evidence"] == ["5 with the verifier disagreeing, 2 corrected"]


def test_dry_runs_trials_and_add_on_runs_count_nowhere(env):  # AC-23
    env.project("c1", "c2", "c3")
    for params in ({"workbench_id": "wb_x", "variant": "A"}, {"trial": True}, {"project_addon": "a1"}):
        _store_run(env, _widen_values(), **params)
    body = _analyse(env)
    assert (body["proposals"], body["runs_read"]) == ([], 0)


def test_a_correction_waiting_for_its_second_reviewer_counts_nowhere(env):  # AC-39
    env.project("c1", "c2", "c3")
    _store_run(env, [_value("f2", 1.0, "correct", step="first") for _ in range(6)])
    assert _analyse(env)["proposals"] == []


def test_values_of_fields_outside_the_projects_schema_are_ignored(env):
    env.project("c1", "c2", "c3")
    _store_run(env, [_value("gone", 1.0, "correct") for _ in range(8)])
    assert _analyse(env)["proposals"] == []


def test_a_project_without_a_schema_cannot_be_analysed(env):  # AC-40
    r = env.client.post(URL)
    assert (r.status_code, r.json()["detail"]) == (409, "Copy a schema first.")


def test_latest_is_404_before_a_finished_analysis_and_an_unknown_id_is_404(env):  # AC-41
    env.project("c1", "c2", "c3")
    assert env.client.get(f"{URL}/latest").status_code == 404
    assert env.client.get(f"{URL}/cal_nope").status_code == 404
    env.client.post(URL)  # running, not done
    assert env.client.get(f"{URL}/latest").status_code == 404


def test_a_failing_job_leaves_a_failed_analysis(env, monkeypatch):  # AC-42
    env.project("c1", "c2", "c3")
    monkeypatch.setattr(analysis, "analyse", lambda *a: (_ for _ in ()).throw(RuntimeError("boom")))
    cid = env.client.post(URL).json()["calibration_id"]
    run_queued(env.dsn)
    got = env.client.get(f"{URL}/{cid}").json()
    assert got["status"] == "failed" and "boom" in got["error"]


def test_a_given_up_job_and_the_sweep_fail_a_running_analysis(env):  # AC-42
    env.project("c1", "c2", "c3")
    cid = env.client.post(URL).json()["calibration_id"]
    assert calibration.sweep(env.dsn) == 0  # young
    assert calibration.finish(env.dsn, cid, error=calibration.INTERRUPTED)
    assert env.client.get(f"{URL}/{cid}").json()["status"] == "failed"
    assert not calibration.finish(env.dsn, cid, proposals=[])  # only a running analysis takes a result


def test_a_viewer_cannot_start_an_analysis_but_can_read_it(env):  # AC-26
    env.project("c1", "c2", "c3")
    ROLE["role"] = "viewer"
    assert env.client.post(URL).status_code == 403
    assert env.client.get(f"{URL}/latest").status_code == 404
    assert jobs(env.dsn, "kind = 'project_calibration'") == []


def test_the_analysis_applies_nothing(env):  # AC-27
    env.project("c1", "c2", "c3")
    _store_run(env, _widen_values())
    before = store.get_project(PROJECT)
    assert _analyse(env)["proposals"]
    assert store.get_project(PROJECT) == before


def _proposal(env) -> str:
    _store_run(env, _widen_values())
    return _analyse(env)["proposals"][0]["proposal_id"]


def test_a_proposal_is_tried_in_the_workbench_and_changes_nothing_until_adopt(env):  # AC-24
    ids = env.project("c1", "c2", "c3")
    pid = _proposal(env)
    before = store.get_project(PROJECT)
    r = env.client.post(f"/api/argus/projects/{PROJECT}/workbench", json={"companies": ids, "from_proposal": pid})
    assert r.status_code == 202, r.text
    runs = env.runs(r.json()["workbench_id"])
    assert [env.store.load_manifest(runs[v]).params["schema_version"] for v in "AB"] == [f"{SCHEMA}:v1", f"{SCHEMA}:v2"]
    draft = SchemaRegistry(env.dsn).get(SCHEMA, 2)
    assert (draft.fields[0].check_config.max_value, draft.release_flag) == (130.0, False)
    assert store.get_project(PROJECT) == before


def test_a_dry_run_takes_a_variant_or_a_proposal_not_both_or_neither(env):  # AC-43
    ids = env.project("c1", "c2", "c3")
    pid = _proposal(env)
    url = f"/api/argus/projects/{PROJECT}/workbench"
    assert env.client.post(url, json={"companies": ids, "variant": {}, "from_proposal": pid}).status_code == 422
    assert env.client.post(url, json={"companies": ids}).status_code == 422
    assert env.store.list_runs("extraction", ) and not [m for m in env.store.list_runs("extraction") if m.params.get("workbench_id")]


def test_a_proposal_id_of_an_older_analysis_is_refused(env):  # AC-25
    ids = env.project("c1", "c2", "c3")
    old = _proposal(env)
    new = _analyse(env)["proposals"][0]["proposal_id"]
    assert old != new
    r = env.client.post(f"/api/argus/projects/{PROJECT}/workbench", json={"companies": ids, "from_proposal": old})
    assert (r.status_code, r.json()["detail"]) == (422, "Unknown proposal.")


def test_an_unknown_proposal_is_refused(env):  # AC-25
    ids = env.project("c1", "c2", "c3")
    url = f"/api/argus/projects/{PROJECT}/workbench"
    r = env.client.post(url, json={"companies": ids, "from_proposal": "cal_x.p1"})  # no analysis yet
    assert (r.status_code, r.json()["detail"]) == (422, "Unknown proposal.")
    _proposal(env)
    r = env.client.post(url, json={"companies": ids, "from_proposal": "cal_other.p1"})
    assert (r.status_code, r.json()["detail"]) == (422, "Unknown proposal.")


def test_a_review_proposal_is_a_valid_workbench_variant(env):  # AC-20
    ids = env.project("c1", "c2", "c3")
    _store_run(env, [_value("f2", 1.0, "correct") for _ in range(6)])
    pid = _analyse(env)["proposals"][0]["proposal_id"]
    r = env.client.post(f"/api/argus/projects/{PROJECT}/workbench", json={"companies": ids, "from_proposal": pid})
    assert r.status_code == 202, r.text
    runs = env.runs(r.json()["workbench_id"])
    assert env.store.load_manifest(runs["B"]).params["project_review"]["always_review_fields"] == ["f2"]
    assert ProfileOverrides() == store.get_project(PROJECT).settings
