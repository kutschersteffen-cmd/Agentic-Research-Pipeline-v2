"""Transition Intel workbench API, slice 1 of spec transition-intel-workbench: projects, overlays with
propose/ratify/history, company inputs, scorecard versions and preview (AC-1 to AC-36, AC-90)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from arp.api.auth import Principal, current_user
from arp.api.main import app

BASE = "/api/transition-projects/climate_transition"
CELL = BASE + "/barriers/cells/PWR-T1/European%20Union"
PATHWAY = BASE + "/pathways/Power%20%26%20Utilities"
ANALYST = Principal(user_id="analyst1", name="analyst1", role="analyst")
APPROVER = Principal(user_id="approver1", name="approver1", role="approver")
FORBIDDEN = {"detail": "Requires role 'approver' or higher"}


@pytest.fixture
def api(pg):
    """TestClient plus `as_(principal)`, which switches the signed-in user for the next requests."""
    client = TestClient(app)

    def as_(principal: Principal) -> TestClient:
        app.dependency_overrides[current_user] = lambda: principal
        return client

    client.as_ = as_
    return client


def _cell(api):
    return api.get(BASE + "/barriers/matrix").json()["cells"]["PWR-T1"]["European Union"]


def test_flagship_project_created_once(api):  # AC-1
    for _ in range(2):
        projects = [p for p in api.get("/api/transition-projects").json() if p["project_id"] == "climate_transition"]
        assert [p["theme"] for p in projects] == ["climate_transition"]


def test_flagship_has_64_bundled_indicators(api):  # AC-2, AC-90
    items = api.get(BASE + "/indicators").json()
    assert len(items) == 64 and {i["status"] for i in items} == {"bundled"}
    assert next(i for i in items if i["id"] == "tp_a_ambition_4")["identifier"] == "A_ambition_4"


def test_new_project_and_theme_check(api):  # AC-3, AC-4, AC-5
    res = api.as_(ANALYST).post("/api/transition-projects", json={"name": "Nature pilot", "theme": "nature_tnfd"})
    assert res.status_code == 201
    pid = res.json()["project_id"]
    assert pid != "climate_transition"
    assert api.get(f"/api/transition-projects/{pid}/indicators").json() == []
    assert api.post("/api/transition-projects", json={"name": "W", "theme": "water"}).status_code == 422
    assert api.get("/api/transition-projects/prj_missing/indicators").status_code == 404


def test_posted_climate_project_gets_the_bundled_data(api):  # AC-94
    pid = api.as_(ANALYST).post("/api/transition-projects", json={"name": "C2", "theme": "climate_transition"}).json()[
        "project_id"]
    items = api.get(f"/api/transition-projects/{pid}/indicators").json()
    assert len(items) == 64 and {i["status"] for i in items} == {"bundled"}
    assert len(api.get(f"/api/transition-projects/{pid}/barriers/matrix").json()["cells"]) == 35
    assert len(api.get(f"/api/transition-projects/{pid}/pathways").json()) > 0


def test_barrier_cell_propose_ratify_history(api):  # AC-6 to AC-10
    res = api.as_(ANALYST).put(CELL, json={"rating": "L", "rationale": "x"})
    assert res.status_code == 200
    cell = _cell(api)
    assert (cell["rating"], cell["proposed"]["rating"], cell["status"]) == ("H", "L", "proposed")
    assert api.post(CELL + "/ratify").status_code == 403
    assert api.post(CELL + "/ratify").json() == FORBIDDEN
    assert api.as_(APPROVER).post(CELL + "/ratify").status_code == 200
    cell = _cell(api)
    assert (cell["rating"], cell["proposed"], cell["status"]) == ("L", None, "ratified")
    history = api.get(CELL + "/history").json()
    assert [h["origin"] for h in history] == ["bundled", "analyst_assessment", "ratified"]
    assert (history[1]["previous_value"]["rating"], history[1]["value"]["rating"]) == ("H", "L")
    assert (history[2]["previous_value"]["rating"], history[2]["value"]["rating"]) == ("H", "L")
    assert (history[1]["by"], history[2]["by"], history[1]["rationale"]) == ("analyst1", "approver1", "x")
    assert api.get("/api/transition-barrier/matrix").json()["cells"]["PWR-T1"]["European Union"]["rating"] == "H"
    assert api.post(CELL + "/ratify").status_code == 409  # nothing left to ratify


def test_unknown_cell_and_region(api):
    assert api.as_(ANALYST).put(BASE + "/barriers/cells/PWR-T1/Mars", json={"rating": "L"}).status_code == 404
    assert api.put(BASE + "/barriers/cells/XXX-T1/China", json={"rating": "L"}).status_code == 404
    assert api.put(CELL, json={"rating": "Z"}).status_code == 422


def test_new_criterion_is_proposed(api):  # AC-11
    body = {"code": "PWR-T9", "sector": "Power & Utilities", "category": "Technology", "criterion": "Storage"}
    assert api.as_(ANALYST).post(BASE + "/barriers/criteria", json=body).status_code == 201
    crit = next(c for c in api.get(BASE + "/barriers/matrix").json()["criteria"] if c["code"] == "PWR-T9")
    assert crit["status"] == "proposed"
    assert api.post(BASE + "/barriers/criteria", json=body).status_code == 409
    assert api.post(BASE + "/barriers/criteria", json={**body, "code": "PWR-T1"}).status_code == 409
    assert api.as_(APPROVER).post(BASE + "/barriers/criteria/PWR-T9/ratify").status_code == 200
    crit = next(c for c in api.get(BASE + "/barriers/matrix").json()["criteria"] if c["code"] == "PWR-T9")
    assert (crit["status"], crit["criterion"]) == ("ratified", "Storage")


def test_a_custom_project_starts_with_the_bundled_criteria(api):
    pid = api.as_(ANALYST).post("/api/transition-projects", json={"name": "Custom", "theme": "custom"}).json()["project_id"]
    criteria = api.get(f"/api/transition-projects/{pid}/barriers/matrix").json()["criteria"]
    assert len([c for c in criteria if c["status"] == "bundled"]) == 35
    assert next(c for c in criteria if c["code"] == "STL-D1")["pillar"] == "Demand & Economics"


def test_criterion_codes_may_name_the_economics_pillar(api):
    pid = api.as_(ANALYST).post("/api/transition-projects", json={"name": "Custom", "theme": "custom"}).json()["project_id"]
    body = {"code": "ACX-E1", "sector": "Steel", "category": "economics", "criterion": "x", "pillar": "economics"}
    assert api.post(f"/api/transition-projects/{pid}/barriers/criteria", json=body).status_code == 201


def test_pathway_propose_ratify(api):  # AC-12 to AC-14
    def power():
        return next(p for p in api.get(BASE + "/pathways").json() if p["sector"] == "Power & Utilities")

    before = power()["low_carbon_capex_pct"]
    assert api.as_(ANALYST).put(PATHWAY, json={"low_carbon_capex_pct": 40}).status_code == 200
    assert (power()["low_carbon_capex_pct"], power()["proposed"]["low_carbon_capex_pct"]) == (before, 40)
    assert api.post(PATHWAY + "/ratify").json() == FORBIDDEN
    assert api.as_(APPROVER).post(PATHWAY + "/ratify").status_code == 200
    assert (power()["low_carbon_capex_pct"], power()["status"]) == (40, "ratified")
    assert api.put(BASE + "/pathways/Nowhere", json={"low_carbon_capex_pct": 1}).status_code == 404


def test_indicator_rules_checked_and_ratify_needs_approver(api):  # AC-15, AC-16
    bad = {"rules": [{"kind": "requires", "rule_id": "r1", "field": "tp_nonexistent", "equals": "YES"}]}
    res = api.as_(ANALYST).put(BASE + "/indicators/tp_a_ambition_4", json=bad)
    assert res.status_code == 422 and "tp_nonexistent" in res.text
    good = {"rules": [{"kind": "requires", "field": "tp_a_ambition_3", "equals": "YES"}]}
    assert api.put(BASE + "/indicators/tp_a_ambition_4", json=good).status_code == 200
    item = next(i for i in api.get(BASE + "/indicators").json() if i["id"] == "tp_a_ambition_4")
    assert (item["status"], item["rules"], item["proposed"]["rules"][0]["field"]) == ("proposed", [], "tp_a_ambition_3")
    assert api.post(BASE + "/indicators/tp_a_ambition_4/ratify").json() == FORBIDDEN
    assert api.put(BASE + "/indicators/tp_unknown", json={"question": "?"}).status_code == 404


def test_custom_indicator_lifecycle(api):  # D20: ratified with no bundled entry shows as Custom
    body = {"id": "tp_custom_1", "data_type": "boolean", "classification": "walk", "question": "Q?"}
    assert api.as_(ANALYST).post(BASE + "/indicators", json=body).status_code == 201
    assert api.post(BASE + "/indicators", json=body).status_code == 409
    assert api.as_(APPROVER).post(BASE + "/indicators/tp_custom_1/ratify").status_code == 200
    item = next(i for i in api.get(BASE + "/indicators").json() if i["id"] == "tp_custom_1")
    assert (item["status"], item["has_bundled"], item["question"]) == ("ratified", False, "Q?")


YES_NO = {"type": "yes_no"}


def test_inputs_save_and_normalise_the_region(api):  # D21
    inputs = {"company": "Gamma", "sector": "Power & Utilities", "region": "European Union",
              "indicators": {"i1": "YES"}, "levers": [{"name": "Wind", "status": "Pilot", "region": "EU",
                                                       "promised_abatement_share": 40}],
              "redlines_breached": 1, "consistency_flags": 0, "walk_pct": 10, "talk_pct": 80, "coverage_pct": 30}
    res = api.as_(ANALYST).put(BASE + "/companies/iss_1/inputs", json=inputs)
    assert res.status_code == 200 and res.json()["levers"][0]["region"] == "European Union"
    assert res.json()["origin"] == "analyst_assessment"
    assert api.put(BASE + "/companies/iss_1/inputs", json={"region": "Mars"}).status_code == 422


@pytest.mark.parametrize(("method", "path"), [
    ("get", "/scorecards"), ("post", "/scorecards"), ("post", "/scorecards/preview"), ("get", "/scorecards/sc_1"),
    ("post", "/scorecards/sc_1/versions"), ("put", "/scorecards/sc_1/versions/1"), ("post", "/scorecards/sc_1/versions/1/ratify"),
    ("post", "/assessments"), ("get", "/assessments"), ("get", "/assessments/a_1"), ("post", "/assessments/a_1/overrides"),
    ("post", "/assessments/a_1/overrides/o_1/ratify"), ("get", "/assessments/a_1/export.csv"),
    ("post", "/assessments/a_1/handoff/stewardship-grades"), ("post", "/assessments/a_1/handoff/stewardship-programme"),
])
def test_the_scorecard_and_assessment_paths_are_gone(api, method, path):  # AC-24 (one-verdict-engine)
    assert getattr(api.as_(ANALYST), method)(BASE + path).status_code == 404
