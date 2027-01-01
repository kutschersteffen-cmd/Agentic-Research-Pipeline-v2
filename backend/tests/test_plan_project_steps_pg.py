"""The plan steps read_reports and list_gaps on an Argus project (spec task-files, decisions 6 and 7)."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from arp.argus.flows import FlowStore
from arp.domains.argus.public import list_gaps
from arp.job_runtime.review_queue import queue_for_review, record_review_decision
from arp.orchestration import plan_steps
from arp.orchestration.plan_executor import run_plan
from arp.orchestration.plan_store import PlanStore
from arp.schemas.common import JobStatus
from tests.plan_fixtures import plan, step
from tests.test_argus_project_setup import (  # noqa: F401 - fixtures
    ESG,
    NOW,
    _company,
    _computed_project,
    _decide,
    _document,
    _field,
    _key,
    _ready,
    _run,
    client,
    run_store,
    settings,
    starts,
)

READ, GAPS = step("r", "read_reports", project_id="esg"), step("g", "list_gaps", project_id="esg")
CLEAR = {"waiting": 0, "not_approved": 0, "nothing_found": 0, "not_disclosed": 0}


@pytest.fixture
def project(client, settings, run_store, starts):  # noqa: F811
    """Alpha and Beta with a report, Gamma without one: the spec's project P."""
    a, b = _ready(client, settings)
    c = _company("Gamma")
    client.patch(ESG, json={"universe": [a, b, c]})
    return a, b, c


def _found(a: str, b: str) -> dict[str, list[dict]]:
    """What a run of P finds: each company has one value ARP accepted and one that needs a person."""
    return {a: [_field("f1", 10), _field("f2", 5, route="review")], b: [_field("f1", 20), _field("f2", None, route="review")]}


def _read_already(run_store, project) -> None:  # noqa: F811
    a, b, _ = project
    _run(run_store, "extraction_1", [a, b], _found(a, b), started=NOW + timedelta(minutes=1))


def _gaps(settings, run_store, year: int | None = None):  # noqa: F811
    return list_gaps("esg", year, run_store, FlowStore(settings.postgres_dsn, settings.runs_dir / "_flows"))


def _by_name(gaps) -> dict[str, dict]:
    return {g["company"]: {k: v for k, v in g.items() if k not in {"company", "company_id"} and v} for g in (g.model_dump() for g in gaps)}


class Plans:
    def __init__(self, settings, run_store, monkeypatch) -> None:  # noqa: F811
        self.settings, self.run_store, self.store = settings, run_store, PlanStore(settings.postgres_dsn)
        self.reads = lambda run_id: None  # what the run's job does
        monkeypatch.setattr(plan_steps, "_run_as_job", lambda _settings, _store, run_id: self.reads(run_id))

    def run(self, *steps: dict) -> str:
        plan_id = self.store.create("b", plan(*steps))
        self.store.approve(plan_id, "u")
        self.again(plan_id)
        return plan_id

    def again(self, plan_id: str) -> None:
        run_plan(plan_id, self.store, plan_steps.build_steps(self.settings, self.run_store), plan_steps.build_reviewed(self.run_store), return_at_gate=True)

    def end(self, run_id: str, status: JobStatus) -> None:
        manifest = self.run_store.load_manifest(run_id)
        manifest.status = status
        self.run_store.save_manifest(manifest)


@pytest.fixture
def plans(settings, run_store, monkeypatch):  # noqa: F811
    return Plans(settings, run_store, monkeypatch)


def test_a_plan_reads_waits_for_the_decisions_and_lists_what_is_missing(client, plans, project, run_store):  # noqa: F811  AC-25 to AC-28
    a, b, _ = project

    def reads(run_id):
        for company, fields in _found(a, b).items():
            run_store.append_result(run_id, {"company_id": _key(company), "name": company, "issuer_key": company, "fields": fields, "documents": []})
            queue_for_review(run_store, run_id, f"{company}:esg__f2:2025-12-31", {"why": "low confidence"})
        plans.end(run_id, JobStatus.COMPLETED)

    plans.reads = reads
    plan_id = plans.run(READ, GAPS)
    first = plans.store.calls(plan_id)[0]
    assert plans.store.get(plan_id)["status"] == "awaiting_review"
    assert [str(c.entity_id) for c in run_store.load_companies(first["run_id"])] == [a, b]
    record_review_decision(run_store, first["run_id"], f"{a}:esg__f2:2025-12-31", "approve", "ana", None)
    plans.again(plan_id)
    assert plans.store.get(plan_id)["status"] == "awaiting_review"
    record_review_decision(run_store, first["run_id"], f"{b}:esg__f2:2025-12-31", "approve", "ana", None)
    plans.again(plan_id)
    assert plans.store.get(plan_id)["status"] == "done"
    assert plans.store.calls(plan_id)[1]["result"]["project_id"] == "esg"
    assert client.get(f"{ESG}/datasets").json() == {"datasets": []}


def test_the_gaps_after_the_decisions(project, run_store, settings):  # noqa: F811  AC-26, AC-27
    a, b, _ = project
    _read_already(run_store, project)
    _decide(run_store, "extraction_1", a, "f2")
    _decide(run_store, "extraction_1", b, "f2", decision="reject", reason_code="not_disclosed")
    found = _gaps(settings, run_store)
    assert (found.project_id, found.year, found.ready, [g.company for g in found.gaps]) == ("esg", 2025, 1, ["Alpha", "Beta", "Gamma"])
    assert _by_name(found.gaps) == {"Alpha": {"state": "read", "not_approved": 1}, "Beta": {"state": "read", "not_approved": 1, "not_disclosed": 1},
                                    "Gamma": {"state": "no_report"}}


def test_the_step_lists_the_gaps_of_a_project_nobody_decided(plans, project, run_store):  # noqa: F811  AC-29
    _read_already(run_store, project)
    plan_id = plans.run(GAPS)
    assert plans.store.get(plan_id)["status"] == "done"
    result = plans.store.calls(plan_id)[0]["result"]
    assert (result["year"], result["ready"], result["run_id"]) == (2025, 0, None)
    counts = [{k: g[k] for k in CLEAR} for g in result["gaps"]]
    assert counts == [{**CLEAR, "waiting": 1, "not_approved": 1}] * 2 + [CLEAR]


def test_a_company_whose_report_came_after_the_run_is_not_read(project, run_store, settings):  # noqa: F811  AC-30
    _read_already(run_store, project)
    _document(project[2], seen=NOW + timedelta(hours=1))
    assert _by_name(_gaps(settings, run_store).gaps)["Gamma"] == {"state": "not_read"}


def test_a_field_nobody_found_is_a_gap_until_a_person_confirms_it(project, run_store, settings):  # noqa: F811  AC-31, AC-50
    a = project[0]
    _run(run_store, "extraction_1", [a], {a: [_field("f1", 10), _field("f2", None)]}, started=NOW + timedelta(minutes=1))
    assert _by_name(_gaps(settings, run_store).gaps)["Alpha"] == {"state": "read", "not_approved": 1, "nothing_found": 1}
    _decide(run_store, "extraction_1", a, "f2")  # approving a miss confirms it
    assert _by_name(_gaps(settings, run_store, 2025).gaps)["Alpha"] == {"state": "read", "not_approved": 1, "not_disclosed": 1}


def test_a_miss_without_a_period_that_a_person_confirmed_counts_for_every_year(project, run_store, settings):  # noqa: F811
    """Such a row lands in the year before its run, by a guess: the older, undecided one must not hide the confirmed one."""
    a = project[0]
    for run_id, started in (("extraction_1", datetime(2026, 12, 20, tzinfo=UTC)), ("extraction_2", datetime(2027, 1, 5, tzinfo=UTC))):
        _run(run_store, run_id, [a], {a: [_field("f1", 10), {**_field("f2", None), "period_end": None}]}, started=started)
    _decide(run_store, "extraction_2", a, "f2", decision="reject", reason_code="not_disclosed", item_key=f"{a}:esg__f2:unspecified")
    assert _by_name(_gaps(settings, run_store, 2025).gaps)["Alpha"] == {"state": "read", "not_approved": 1, "not_disclosed": 1}


def test_a_field_that_does_not_apply_is_no_gap(project, run_store, settings):  # noqa: F811
    a = project[0]
    _run(run_store, "extraction_1", [a], {a: [_field("f1", 10), {**_field("f2", None), "value_state": "not_applicable"}]}, started=NOW + timedelta(minutes=1))
    assert _by_name(_gaps(settings, run_store).gaps)["Alpha"] == {"state": "read", "not_approved": 1}


def test_the_gaps_of_an_earlier_year(project, run_store, settings):  # noqa: F811  AC-32
    a = project[0]
    _run(run_store, "extraction_1", [a], {a: [_field("f1", 10), _field("f1", 9, year=2024), _field("f2", 5)]}, started=NOW + timedelta(minutes=1))
    _decide(run_store, "extraction_1", a, "f1", year=2024)
    found = _gaps(settings, run_store, 2024)
    assert (found.year, found.ready) == (2024, 1) and _by_name(found.gaps)["Alpha"] == {"state": "read", "nothing_found": 1}


def test_a_project_nobody_read_has_no_year(project, run_store, settings):  # noqa: F811
    found = _gaps(settings, run_store)
    assert (found.year, found.ready) == (None, 0)
    assert _by_name(found.gaps) == {"Alpha": {"state": "not_read"}, "Beta": {"state": "not_read"}, "Gamma": {"state": "no_report"}}


def test_a_calculated_value_is_ready(client, settings, run_store):  # noqa: F811
    made = _computed_project(client, settings, "sum")
    a = made["company"]
    _document(a)
    used = {"computed_used": [{"field_id": f"esg__{k}", "period_end": "2025-12-31", "value": v, "unit": "t"} for k, v in (("f1", 1), ("f2", 2))]}
    _run(run_store, "extraction_1", [a], {a: [_field("f1", 1), _field("f2", 2), _field("f3", 3, **used)]}, started=NOW + timedelta(minutes=1))
    run_store.put_input("extraction_1", "schema", made["schema"])
    assert _by_name(_gaps(settings, run_store).gaps)["Alpha"] == {"state": "read", "not_approved": 3}
    for field in ("f1", "f2"):
        _decide(run_store, "extraction_1", a, field)
    found = _gaps(settings, run_store)
    assert (found.ready, found.gaps) == (3, [])


def test_nothing_new_makes_no_run_and_all_reads_again(plans, project, run_store):  # noqa: F811  AC-33, AC-34
    _read_already(run_store, project)
    nothing = plans.store.calls(plans.run(READ, GAPS))[0]
    assert (nothing["status"], nothing["run_id"]) == ("done", None) and [m.run_id for m in run_store.extraction_runs()] == ["extraction_1"]
    plans.reads = lambda run_id: plans.end(run_id, JobStatus.COMPLETED)
    again = plans.store.calls(plans.run(step("r", "read_reports", project_id="esg", scope="all")))[0]
    assert again["status"] == "done" and [str(c.entity_id) for c in run_store.load_companies(again["run_id"])] == list(project[:2])


@pytest.mark.parametrize("scope", ["new", "all"])
def test_a_resumed_step_waits_for_the_review_of_the_run_it_started_before(plans, project, run_store, scope):  # noqa: F811
    a, b, _ = project

    def reads(run_id):
        for company, fields in _found(a, b).items():
            run_store.append_result(run_id, {"company_id": _key(company), "name": company, "issuer_key": company, "fields": fields, "documents": []})
        queue_for_review(run_store, run_id, f"{a}:esg__f2:2025-12-31", {"why": "low confidence"})
        plans.end(run_id, JobStatus.COMPLETED)
        raise ConnectionError("lost after the run ended")

    plans.reads = reads
    plan_id = plans.run(step("r", "read_reports", project_id="esg", scope=scope))
    assert plans.store.get(plan_id)["status"] == "failed"
    plans.reads = lambda run_id: None
    plans.again(plan_id)
    assert plans.store.get(plan_id)["status"] == "awaiting_review" and len(run_store.extraction_runs()) == 1


def test_a_run_that_is_going_fails_the_plan(plans, project, run_store):  # noqa: F811  AC-35
    _run(run_store, "extraction_1", [project[0]], {}, status="running")
    assert "A run of this project is still going." in plans.store.get(plans.run(READ, GAPS))["error"]


@pytest.mark.parametrize("status", [JobStatus.CANCELLED, JobStatus.FAILED])
def test_a_run_that_did_not_finish_fails_the_plan(plans, project, status):  # AC-36
    plans.reads = lambda run_id: plans.end(run_id, status)
    found = plans.store.get(plans.run(READ, GAPS))
    assert found["status"] == "failed" and f"The run ended {status.value}." in found["error"]


def test_a_project_without_a_schema_has_no_gaps_to_list(plans, pg):
    assert "Copy a schema first." in plans.store.get(plans.run(GAPS))["error"]
