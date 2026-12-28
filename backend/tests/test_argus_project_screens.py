"""Argus project screens, slice 2 (spec argus-project-screens): what the Runs, Review and Calibration pages read."""

# ruff: noqa: F811 - the fixtures are imported
from __future__ import annotations

from datetime import timedelta

from tests.test_argus_project_setup import ESG, NOW, _decide, _field, _run
from tests.test_argus_projects_api import _company, _copy, _source, client, run_store, settings  # noqa: F401 - fixtures


def test_the_companies_of_a_run_say_who_failed_and_what_is_open(client, run_store):  # AC-40
    a, b = _company("Alpha"), _company("Beta")
    _run(run_store, "r1", [a, b], {a: [_field("f1", 1, route="review"), _field("f2", 2, route="review"), _field("f3", 3)]}, status="partially_completed")
    _decide(run_store, "r1", a, "f1")
    rows = client.get(f"{ESG}/runs/r1/companies").json()["companies"]
    assert {r["company_id"]: (r["status"], r["fields"], r["open"]) for r in rows} == {a: ("completed", 3, 1), b: ("failed", 0, 0)}
    _run(run_store, "r2", [a], {}, status="running")
    assert client.get(f"{ESG}/runs/r2/companies").json()["companies"][0]["status"] == "running"
    run_store.append_error("r2", {"key": run_store.load_companies("r2")[0].company_id, "error": "boom"})
    assert client.get(f"{ESG}/runs/r2/companies").json()["companies"][0]["status"] == "failed"
    _run(run_store, "r3", [b], {}, status="cancelled")
    assert client.get(f"{ESG}/runs/r3/companies").json()["companies"][0]["status"] == "not_read"
    assert client.get("/api/argus/projects/themes/runs/r1/companies").status_code == 404
    assert client.get(f"{ESG}/runs/nope/companies").status_code == 404


def test_the_reviewed_values_are_counted_by_decision_and_run(client, settings, run_store):  # AC-41, AC-43
    assert client.get(f"{ESG}/calibration/status").json() == {"reviewed": 0, "needed": 20, "checked": 0, "runs": []}
    a, b = _company("Alpha"), _company("Beta")
    _copy(client, _source(settings))
    _run(run_store, "new", [a], {a: [_field("f1", 1)]}, started=NOW + timedelta(days=1))
    _run(run_store, "old", [a, b], {a: [_field("f1", 1, route="review"), _field("f2", 2, route="review")], b: [_field("f1", 3, route="review")]})
    _run(run_store, "going", [a], {}, status="running")
    _decide(run_store, "old", a, "f1")
    _decide(run_store, "old", a, "f2", decision="correct", corrected_value={"value": 5})
    _decide(run_store, "old", b, "f1", decision="reject")
    status = client.get(f"{ESG}/calibration/status").json()
    assert (status["reviewed"], [(r["run_id"], r["values"], r["review"], r["share_pct"]) for r in status["runs"]]) == (3, [("old", 3, 3, 100.0), ("new", 1, 0, 0.0)])
    assert client.get(f"{ESG}/decisions").json() == {"approved": 1, "overridden": 1, "rejected": 1}


def test_planned_years_come_on_top_of_the_last_years_in_the_matrix(client, settings, run_store):  # decision 9
    a = _company("Alpha")
    client.patch(ESG, json={"universe": [a]})
    _copy(client, _source(settings))
    planned = [_field("f1", 1, year=y) for y in (2026, 2027, 2028)]
    _run(run_store, "r1", [a], {a: [*planned, *(_field(f, 2, year=y) for y in (2025, 2024) for f in ("f1", "f2")), _field("f3", 3)]})
    table = client.get(f"{ESG}/matrix", params={"years": 3}).json()
    assert (table["default_year"], table["years"]) == (2025, [2028, 2027, 2026, 2025, 2024])
    assert client.get(f"{ESG}/matrix", params={"years": 1}).json()["years"] == [2028, 2027, 2026, 2025]


def test_the_matrix_names_the_base_of_every_unit_it_knows(client, settings, run_store):
    a, b = _company("Alpha"), _company("Beta")
    client.patch(ESG, json={"universe": [a, b]})
    _copy(client, _source(settings))
    _run(run_store, "r1", [a, b], {a: [_field("f1", 2, unit="€ million"), _field("f2", 3, unit="$ million")], b: [_field("f1", 1, unit="EUR bn")]})
    table = client.get(f"{ESG}/matrix").json()
    assert {c["unit"] for c in table["cells"]} == {"€ million", "$ million", "EUR bn"}  # shown as stored
    assert table["units"]["€ million"] == {"base": "EUR", "factor": 1e6}
    assert table["units"]["EUR bn"] == {"base": "EUR", "factor": 1e9}
    assert "$ million" not in table["units"]


def test_a_value_whose_scale_only_the_report_states_is_marked_until_a_person_names_another_unit(client, settings, run_store):
    a, b = _company("Alpha"), _company("Beta")
    client.patch(ESG, json={"universe": [a, b]})
    _copy(client, _source(settings))
    row = {"unit": "€", "raw_value_text": "€1.2 billion", "route": "review"}
    _run(run_store, "r1", [a, b], {a: [_field("f1", 1.2, **row), _field("f2", 1.2, **row)], b: [_field("f1", 1.2, **row)]})
    _decide(run_store, "r1", a, "f1")
    _decide(run_store, "r1", a, "f2", decision="correct", corrected_value={"value": "1.3"})  # as the override form sends it
    _decide(run_store, "r1", b, "f1", decision="correct", corrected_value={"value": 1.3, "unit": "€ billion"})
    cells = {(c["company_id"], c["field_id"]): (c["value"], c["hidden_scale"]) for c in client.get(f"{ESG}/matrix").json()["cells"]}
    assert cells == {(a, "esg__f1"): (1.2, True), (a, "esg__f2"): (1.3, True), (b, "esg__f1"): (1.3, False)}


def test_a_company_whose_only_answer_is_not_disclosed_is_covered(client, settings, run_store):
    a, b = _company("Alpha"), _company("Beta")
    client.patch(ESG, json={"universe": [a, b]})
    _copy(client, _source(settings))
    _run(run_store, "r1", [a, b], {a: [_field("f1", None, route="review")], b: [_field("f1", None, route="review")]})
    _decide(run_store, "r1", a, "f1")
    assert next(p for p in client.get("/api/argus/projects").json()["projects"] if p["project_id"] == "esg")["covered"] == 1


def test_a_company_whose_every_value_was_rejected_is_not_covered(client, settings, run_store):
    a, b, c = _company("Alpha"), _company("Beta"), _company("Gamma")
    client.patch(ESG, json={"universe": [a, b, c]})
    _copy(client, _source(settings))
    _run(run_store, "old", [a, b, c], {x: [_field("f1", 1, route="review")] for x in (a, b, c)})
    for x in (a, b):
        _decide(run_store, "old", x, "f1", decision="reject")
    _decide(run_store, "old", c, "f1")
    # a later miss nobody decided: Beta has nothing else, Gamma keeps its approved value
    _run(run_store, "new", [b, c], {x: [_field("f1", None)] for x in (b, c)}, started=NOW + timedelta(days=1))
    assert next(p for p in client.get("/api/argus/projects").json()["projects"] if p["project_id"] == "esg")["covered"] == 1
