"""Design Studio part 2, slice 7: a live framework assesses its companies (spec design-studio-part2, AC-201 to AC-238).
Fixture F2 is built through the API as the spec describes it; its numbers are worked out in the spec."""

from __future__ import annotations

import csv
import io
import re

import pytest
from fastapi import Request
from fastapi.testclient import TestClient

from arp.api.auth import authorize, current_user
from arp.api.main import app
from arp.config import get_settings
from arp.core.auth import Principal
from arp.db.json_document_repo import JsonDocumentRepo
from arp.domains.transition.frameworks import default_scoring, version_key
from arp.domains.transition.handoffs import live_grades, ratified_grades

FW = "/api/design-studio/frameworks"
USERS = {"analyst1": "analyst", "approver1": "approver", "viewer1": "viewer"}
ALPHA, BETA = "f2a-1", "f2b-1"


@pytest.fixture
def client(pg, monkeypatch, tmp_path):
    from arp.runtime.container import wire

    monkeypatch.setenv("ARP_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setenv("ARP_TAXONOMIES_DIR", str(tmp_path / "tax"))
    get_settings.cache_clear()
    wire()

    def who(request: Request) -> Principal:
        name = request.headers.get("x-user", "analyst1")
        return Principal(user_id=name, name=name, role=USERS[name])

    app.dependency_overrides.pop(authorize, None)  # the autouse fixture signs every request in; the roles are under test here
    app.dependency_overrides[current_user] = who
    yield TestClient(app)
    app.dependency_overrides.pop(current_user, None)
    get_settings.cache_clear()


def as_(user: str) -> dict:
    return {"x-user": user}


def make_live(client, name, **fields) -> dict:
    body = {"name": name, "theme": {"source": "blank"}, "sectors": ["Steel"], "schema_id": "transition_plan_indicators", **fields}
    doc = client.post(FW, json=body, headers=as_("analyst1")).json()
    base = f"{FW}/{doc['framework_id']}/versions/{doc['version']}"
    assert client.post(base + "/submit", headers=as_("analyst1")).status_code == 200
    res = client.post(base + "/ratify", headers=as_("approver1"))
    assert res.status_code == 200, res.text
    return res.json()


def f2(client, name="F2 a1b2c3d4") -> dict:
    fw = make_live(client, name)
    project = f"/api/transition-projects/{fw['project_id']}"
    for code, pillar, text in (("FTW-R1", "regulation", "Carbon price"), ("FTW-T1", "technology", "Scrap EAF"),
                               ("FTW-D1", "demand", "Green steel offtake"), ("FTW-E1", "economics", "Power cost")):
        body = {"code": code, "sector": "Steel", "category": pillar, "criterion": text, "pillar": pillar}
        assert client.post(f"{project}/barriers/criteria", json=body, headers=as_("analyst1")).status_code == 201
        assert client.post(f"{project}/barriers/criteria/{code}/ratify", headers=as_("approver1")).status_code == 200
    for region, ratings in (("European Union", "HMHL"), ("United States", "LHMM")):
        for code, rating in zip(("FTW-R1", "FTW-T1", "FTW-D1", "FTW-E1"), ratings, strict=True):
            cell = f"{project}/barriers/cells/{code}/{region}"
            assert client.put(cell, json={"rating": rating}, headers=as_("analyst1")).status_code == 200
            assert client.post(cell + "/ratify", headers=as_("approver1")).status_code == 200
    alpha = {"company": "F2 Alpha", "sector": "Steel", "region": "European Union", "walk_pct": 80, "talk_pct": 50, "coverage_pct": 60,
             "levers": [{"name": "EAF switch", "status": "Implemented", "region": "European Union", "promised_abatement_share": 60},
                        {"name": "Hydrogen DRI", "status": "Planned", "region": "United States", "promised_abatement_share": 40,
                         "capex_allocated": 50, "capex_needed": 100}]}
    beta = {"company": "F2 Beta", "sector": "Steel", "region": "European Union", "walk_pct": 90, "talk_pct": 90, "coverage_pct": 80}
    for ref, body in ((ALPHA, alpha), (BETA, beta)):
        assert client.put(f"{project}/companies/{ref}/inputs", json=body, headers=as_("analyst1")).status_code == 200
    return fw


def get(client, fw, tail, user="analyst1"):
    return client.get(f"{FW}/{fw['framework_id']}{tail}", headers=as_(user))


def post(client, fw, tail, body=None, user="analyst1"):
    return client.post(f"{FW}/{fw['framework_id']}{tail}", json=body, headers=as_(user))


def test_a_new_framework_has_its_own_project_and_climate_transition_the_flagship(client):
    doc = client.post(FW, json={"name": "AC-201 abc", "theme": {"source": "blank"}}, headers=as_("analyst1")).json()
    assert re.fullmatch(r"prj_[0-9a-f]{12}", doc["project_id"])
    assert client.get(f"/api/transition-projects/{doc['project_id']}").status_code == 200  # AC-201
    assert client.get(f"{FW}/fw_climate_transition").json()["project_id"] == "climate_transition"  # AC-202


def test_barriers_of_a_framework_are_its_own_and_climate_keeps_the_bundled_ones(client):
    fw = f2(client)
    view = get(client, fw, "/barriers").json()
    assert [(c["code"], c["pillar"]) for c in view["criteria"]] == [
        ("FTW-R1", "regulation"), ("FTW-T1", "technology"), ("FTW-D1", "demand"), ("FTW-E1", "economics")]  # AC-203
    assert view["cells"]["FTW-E1"]["European Union"] == {"rating": "L", "status": "ratified", "proposed_rating": None}
    climate = client.get(f"{FW}/fw_climate_transition/barriers").json()
    assert len(climate["criteria"]) >= 35 and {c["code"]: c["pillar"] for c in climate["criteria"]}["STL-D1"] == "demand"  # AC-203b
    assert "ACX-E1" not in {c["code"] for c in climate["criteria"]}


def test_the_matrix_endpoint_is_unchanged_for_a_custom_project(client):
    made = client.post("/api/transition-projects", json={"name": "AC-236b abc", "theme": "custom"}, headers=as_("analyst1")).json()
    matrix = client.get(f"/api/transition-projects/{made['project_id']}/barriers/matrix").json()
    assert len([c for c in matrix["criteria"] if c["status"] == "bundled"]) == 35
    stl = next(c for c in matrix["criteria"] if c["code"] == "STL-D1")
    assert stl["pillar"] == "Demand & Economics"  # AC-236


def test_criterion_codes_may_name_the_economics_pillar(client):
    project = client.post("/api/transition-projects", json={"name": "AC-204 abc", "theme": "custom"}, headers=as_("analyst1")).json()
    body = {"code": "ACX-E1", "sector": "Steel", "category": "economics", "criterion": "x", "pillar": "economics"}
    assert client.post(f"/api/transition-projects/{project['project_id']}/barriers/criteria", json=body).status_code == 201


def test_alpha_actions_pillars_and_feasibility(client):
    alpha = get(client, f2(client), f"/companies/{ALPHA}").json()
    eaf, dri = alpha["actions"]
    assert (eaf["environment"], eaf["readiness"], eaf["feasibility"]) == (51.7, 1.0, 51.7)  # AC-205
    assert (dri["environment"], dri["readiness"], dri["feasibility"], dri["funded"]) == (44.4, 0.5, 22.2, False)
    assert eaf["pillars"]["economics"] == {"rating": "blocks", "criterion_code": "FTW-E1"}
    assert (alpha["feasibility"], alpha["feasibility_tier"], alpha["blocked_share_pct"]) == (39.9, "Low", 100.0)  # AC-206
    assert alpha["pillars"] == {"regulation": "blocks", "technology": "partly", "demand": "partly", "economics": "blocks",
                                "any_pillar": "blocks"}  # AC-207


def test_alpha_credibility_rules_grade_and_conclusion(client):
    alpha = get(client, f2(client), f"/companies/{ALPHA}").json()
    assert (alpha["credibility"], alpha["credibility_tier"], alpha["final_score"], alpha["capped"], alpha["grade"],
            alpha["stewardiq_grade"], alpha["provisional"]) == (70.0, "Intermediate", 55.0, True, "B", "B", True)  # AC-208
    first, second = alpha["rules"]
    assert (first["text"], first["fired"], first["score_before"], first["score_after"]) == (
        "Any pillar = Blocks → Cap the score at 55", True, 70.0, 55.0)  # AC-209
    assert second["fired"] is False
    assert alpha["conclusion"] == "High risk, weak plan meets hard barriers"  # AC-210


def test_beta_has_no_actions_and_is_not_placed(client):
    beta = get(client, f2(client), f"/companies/{BETA}").json()
    assert (beta["feasibility"], beta["pillars"]["economics"], beta["credibility"], beta["final_score"], beta["conclusion"],
            beta["actions"]) == (None, "blocks", 90.0, 55.0, "Not placed", [])  # AC-211


def test_component_points_come_from_the_ratified_scorecard(client):
    fw = f2(client)
    project = f"/api/transition-projects/{fw['project_id']}"
    groups = [{"id": gid, "name": gid, "weight": 50, "indicators": [
        {"id": ind, "name": ind, "weight": 1, "rule": {"type": "yes_no"}}]} for gid, ind in (("ambition", "f2_amb"), ("levers", "f2_lev"))]
    made = client.post(f"{project}/scorecards", json={"name": "F2 card", "scorecard": {"groups": groups}}, headers=as_("analyst1"))
    assert made.status_code == 201, made.text
    card = made.json()
    assert client.post(f"{project}/scorecards/{card['id']}/versions/1/ratify", headers=as_("approver1")).status_code == 200
    alpha = {"company": "F2 Alpha", "sector": "Steel", "region": "European Union", "walk_pct": 80, "talk_pct": 50, "coverage_pct": 60,
             "indicators": {"f2_amb": True, "f2_lev": False}}
    client.put(f"{project}/companies/{ALPHA}/inputs", json=alpha, headers=as_("analyst1"))
    got = get(client, fw, f"/companies/{ALPHA}").json()
    scores = {c["id"]: c["score"] for c in got["components"]}
    assert scores == {"ambition": 100.0, "levers": 0.0, "resources": None, "governance": None, "delivery": None}  # AC-212
    assert (got["credibility"], got["final_score"], got["capped"], got["grade"], got["provisional"]) == (50.0, 50.0, False, "C", False)


def test_a_component_with_no_scorecard_group_is_refused_at_submit(client):  # S6-01
    fw = f2(client)
    project = f"/api/transition-projects/{fw['project_id']}"
    groups = [{"id": gid, "name": gid, "weight": 50, "indicators": [
        {"id": ind, "name": ind, "weight": 1, "rule": {"type": "yes_no"}}]} for gid, ind in (("ambition", "f2_amb"), ("G2", "f2_lev"))]
    card = client.post(f"{project}/scorecards", json={"name": "F2 card", "scorecard": {"groups": groups}}, headers=as_("analyst1")).json()
    assert client.post(f"{project}/scorecards/{card['id']}/versions/1/ratify", headers=as_("approver1")).status_code == 200
    draft = client.post(f"{FW}/{fw['framework_id']}/versions", headers=as_("analyst1")).json()
    res = client.post(f"{FW}/{fw['framework_id']}/versions/{draft['version']}/submit", headers=as_("analyst1"))
    assert res.status_code == 422
    assert res.json()["detail"] == ("No scorecard group has the id of: Levers (levers), Resources (resources), Governance (governance), Delivery (delivery). "
                                    "Add a group with that id in the Scorecard Builder, or remove the component. The ratified scorecard has: G2, ambition.")
    only = [c for c in draft["scoring"]["components"] if c["id"] == "ambition"]
    edit = {"scoring": {**draft["scoring"], "components": [{**only[0], "weight": 100}]}}
    assert client.put(f"{FW}/{fw['framework_id']}/versions/{draft['version']}", json=edit, headers=as_("analyst1")).status_code == 200
    ok = client.post(f"{FW}/{fw['framework_id']}/versions/{draft['version']}/submit", headers=as_("analyst1"))
    assert (ok.status_code, ok.json()["status"]) == (200, "to_ratify")


def test_companies_list_and_climate_companies_match_plan_analysis(client):
    fw = f2(client)
    rows = get(client, fw, "/companies").json()["companies"]
    assert [r["company"] for r in rows] == ["F2 Alpha", "F2 Beta"]  # AC-213
    assert rows[0]["feasibility"] == 39.9 and "components" not in rows[0]
    refs = {r["issuer_ref"] for r in client.get(f"{FW}/fw_climate_transition/companies").json()["companies"]}
    analysis = client.get("/api/transition-projects/climate_transition/analysis").json()["companies"]
    assert refs == {c["issuer_ref"] for c in analysis}  # AC-213b


def test_company_refs_name_the_assessed_companies_without_assessing_them(client, monkeypatch):
    from arp.domains.transition import argus_values

    real = argus_values.argus_companies
    only_argus = {"company": "Argus Only", "sector": "Power & Utilities", "region": "European Union", "indicators": {}, "levers": [],
                  "origin": "argus", "argus": {}}
    # like the real query, which finds nothing for an empty field list
    monkeypatch.setattr(argus_values, "argus_companies",
                        lambda field_ids, *a, **k: {**real(field_ids, *a, **k), "isin_DE000PROBE01": only_argus} if field_ids else {})
    fw = f2(client)
    refs = get(client, fw, "/company-refs").json()
    assert refs["refs"] == sorted(r["issuer_ref"] for r in get(client, fw, "/companies").json()["companies"])
    climate = client.get(f"{FW}/fw_climate_transition/company-refs").json()["refs"]
    assert climate == sorted(r["issuer_ref"] for r in client.get(f"{FW}/fw_climate_transition/companies").json()["companies"])
    assert "isin_DE000PROBE01" in climate and "isin_DE000PROBE01" not in refs["refs"]  # Argus facts count for Climate only
    assert client.get(f"{FW}/fw_000000000000/company-refs").status_code == 404


def test_try_runs_other_scoring_and_stores_nothing(client):
    fw = f2(client)
    path = f"/companies/{ALPHA}/try"

    def tried(rules):
        return post(client, fw, path, {"scoring": {**default_scoring(), "rules": rules}})

    low = tried([{"reads": "feasibility", "field": "score", "comparator": "lt", "value": 45, "action": "subtract", "amount": 10}])
    assert (low.status_code, low.json()["final_score"], low.json()["rules"][0]["fired"]) == (200, 60.0, True)  # AC-214
    assert get(client, fw, f"/companies/{ALPHA}").json()["final_score"] == 55.0  # AC-214b
    grade = tried([{"reads": "barrier", "field": "any_pillar", "comparator": "eq", "value": "blocks", "action": "set_grade", "amount": "A"}]).json()
    assert (grade["grade"], grade["final_score"]) == ("A", 70.0)  # AC-215
    floor = tried([{"reads": "indicator", "field": "f2_none", "comparator": "missing", "value": None, "action": "floor", "amount": 90}])
    assert floor.json()["final_score"] == 90.0  # AC-216
    tech = tried([{"reads": "barrier", "field": "technology", "comparator": "lt", "value": "supports", "action": "cap", "amount": 60}]).json()
    assert (tech["rules"][0]["fired"], tech["final_score"]) == (True, 60.0)  # AC-217
    metric = tried([{"reads": "metric", "field": "waci", "comparator": "gt", "value": 0, "action": "cap", "amount": 10}]).json()
    assert (metric["rules"][0]["fired"], metric["final_score"]) == (False, 70.0)  # AC-217b
    bad = tried([{"reads": "feasibility", "field": "speed", "comparator": "lt", "value": 1, "action": "add", "amount": 1}])
    assert bad.status_code == 422


def test_a_feasibility_rule_is_checked_on_save(client):
    fw = f2(client)
    doc = client.post(f"{FW}/{fw['framework_id']}/versions", headers=as_("analyst1")).json()
    rule = {"reads": "feasibility", "field": "speed", "comparator": "lt", "value": 1, "action": "add", "amount": 1}
    res = client.put(f"{FW}/{fw['framework_id']}/versions/{doc['version']}", json={"scoring": {**default_scoring(), "rules": [rule]}},
                     headers=as_("analyst1"))
    assert res.status_code == 422  # AC-218
    ok = {**rule, "field": "blocked_share_pct"}
    res = client.put(f"{FW}/{fw['framework_id']}/versions/{doc['version']}", json={"scoring": {**default_scoring(), "rules": [ok]}},
                     headers=as_("analyst1"))
    assert res.status_code == 200 and res.json()["scoring"]["rules"] == [ok]


def test_a_framework_without_a_live_version_and_an_unknown_company(client):
    draft = client.post(FW, json={"name": "AC-219 abc", "theme": {"source": "blank"}}, headers=as_("analyst1")).json()
    res = client.get(f"{FW}/{draft['framework_id']}/companies")
    assert (res.status_code, res.json()["detail"]) == (409, "This framework has no live version.")  # AC-219
    res = get(client, f2(client), "/companies/nope")
    assert (res.status_code, res.json()["detail"]) == (404, "Unknown company: nope.")  # AC-220
    assert client.get(f"{FW}/fw_000000000000/companies").status_code == 404


def test_an_assessment_is_stored_listed_exported_and_handed_off(client):
    fw = f2(client)
    run = post(client, fw, "/assessments")
    assert run.status_code == 201
    body = run.json()
    assert re.fullmatch(r"fwa_[0-9a-f]{12}", body["assessment_id"])
    extra = {"computed_grade", "override_status", "overrides", "asks"}  # a saved run adds the override state to each company
    live = get(client, fw, "/companies").json()["companies"]
    assert [{k: v for k, v in c.items() if k not in extra} for c in body["companies"]] == live  # AC-221
    listed = get(client, fw, "/assessments").json()["assessments"]
    assert (listed[0]["assessment_id"], listed[0]["company_count"]) == (body["assessment_id"], 2)  # AC-221b
    assert get(client, fw, "/assessments/fwa_000000000000").status_code == 404  # AC-221c
    text = get(client, fw, f"/assessments/{body['assessment_id']}/export.csv").text
    lines = text.splitlines()
    assert lines[0] == ("issuer_ref,company,sector,region,credibility,feasibility,blocked_share_pct,regulation,technology,demand,"
                        "economics,final_score,capped,grade,stewardiq_grade,conclusion,provisional,override_status")
    assert lines[1] == (f'{ALPHA},F2 Alpha,Steel,European Union,70.0,39.9,100.0,blocks,partly,partly,blocks,55.0,true,B,B,'
                        '"High risk, weak plan meets hard barriers",true,')  # AC-222
    assert next(csv.reader(io.StringIO(lines[2])))[:3] == [BETA, "F2 Beta", "Steel"]

    sent = post(client, fw, f"/assessments/{body['assessment_id']}/handoff", {"issuer_refs": None})
    assert sent.status_code == 201
    assert (sent.json()["sent"], sent.json()["skipped"]) == ({ALPHA: "B", BETA: "B"}, [])  # AC-223
    assert live_grades()[ALPHA] == "B" and ratified_grades(fw["project_id"])[ALPHA] == ("B", 1)  # AC-224
    some = post(client, fw, f"/assessments/{body['assessment_id']}/handoff", {"issuer_refs": [BETA, "nobody"]}).json()
    assert some["sent"] == {BETA: "B"} and some["skipped"] == [{"issuer_ref": "nobody", "reason": "Not in this assessment."}]


def test_a_viewer_cannot_try_assess_or_hand_off(client):
    fw = f2(client)
    run = post(client, fw, "/assessments").json()
    for res in (post(client, fw, f"/companies/{ALPHA}/try", {"scoring": default_scoring()}, "viewer1"),
                post(client, fw, "/assessments", None, "viewer1"),
                post(client, fw, f"/assessments/{run['assessment_id']}/handoff", {"issuer_refs": None}, "viewer1")):
        assert res.status_code == 403  # AC-225b


def test_pillar_map_is_checked_and_only_climate_has_one(client):
    base = f"{FW}/fw_climate_transition"
    draft = client.post(f"{base}/versions", headers=as_("analyst1")).json()
    url = f"{base}/versions/{draft['version']}"
    try:
        ok = client.put(url, json={"pillar_map": {"STL-D1": "economics"}}, headers=as_("analyst1"))
        assert ok.status_code == 200 and client.get(f"{base}?version={draft['version']}").json()["pillar_map"] == {"STL-D1": "economics"}  # AC-226
        res = client.put(url, json={"pillar_map": {"FTW-R1": "economics"}}, headers=as_("analyst1"))
        assert (res.status_code, res.json()["detail"]) == (422, "Unknown bundled criterion: FTW-R1.")  # AC-227
        res = client.put(url, json={"pillar_map": {"STL-D1": "water"}}, headers=as_("analyst1"))
        assert (res.status_code, res.json()["detail"]) == (422, "Unknown pillar: water.")  # AC-227b
    finally:
        client.delete(url, headers=as_("analyst1"))
    own = client.post(FW, json={"name": "AC-228 abc", "theme": {"source": "blank"}}, headers=as_("analyst1")).json()
    res = client.put(f"{FW}/{own['framework_id']}/versions/1", json={"pillar_map": {"STL-D1": "economics"}}, headers=as_("analyst1"))
    assert (res.status_code, res.json()["detail"]) == (422, "Only Climate transition has bundled criteria.")  # AC-228


def test_pillars_are_read_only_and_listed_from_the_project(client):
    own = client.post(FW, json={"name": "AC-230 abc", "theme": {"source": "blank"}}, headers=as_("analyst1")).json()
    res = client.put(f"{FW}/{own['framework_id']}/versions/1", json={"pillars": {"regulation": ["x"]}}, headers=as_("analyst1"))
    assert (res.status_code, res.json()["detail"]) == (422, "Barrier criteria are edited on the Barriers step.")  # AC-230
    made = post(client, own, "/barriers/criteria", {"pillar": "economics", "sector": "Steel", "criterion": "Power cost"})
    assert made.status_code == 422  # sectors of the draft are empty, so no sector is offered
    fw = f2(client)
    assert client.get(f"{FW}/{fw['framework_id']}").json()["pillars"] == {
        "regulation": ["Carbon price"], "technology": ["Scrap EAF"], "demand": ["Green steel offtake"], "economics": ["Power cost"]}


def test_a_pending_change_on_a_ratified_criterion_does_not_take_it_out_of_the_pillars(client):
    from arp.db.postgres_models import ProjectBarrierCriterionModel
    from arp.domains.transition.overlays import _propose, ratified_criterion_codes
    from arp.domains.transition.store import tx

    fw = f2(client)
    value = {"code": "FTW-R1", "sector": "Steel", "category": "regulation", "criterion": "Carbon price, changed", "pillar": "regulation"}
    with tx() as session:
        _propose(session, ProjectBarrierCriterionModel, {"project_id": fw["project_id"], "code": "FTW-R1"}, None, value, "analyst1")
    assert "FTW-R1" in ratified_criterion_codes(fw["project_id"])
    view = get(client, fw, "/barriers").json()
    assert {c["code"]: c["status"] for c in view["criteria"]}["FTW-R1"] == "proposed"
    assert get(client, fw, f"/companies/{ALPHA}").json()["pillars"]["regulation"] == "blocks"


def test_a_criterion_is_added_with_a_generated_code(client):
    fw = make_live(client, "Water AC-262 abc", sectors=["Steel"])
    res = post(client, fw, "/barriers/criteria", {"pillar": "economics", "sector": "Steel", "criterion": "AC-262 abc"})
    assert (res.status_code, res.json()["code"], res.json()["status"], res.json()["pillar"]) == (201, "WAT-E1", "proposed", "economics")
    view = get(client, fw, "/barriers").json()
    assert [(c["code"], c["status"]) for c in view["criteria"]] == [("WAT-E1", "proposed")]
    cement = make_live(client, "Cement AC-262b abc", sectors=["Cement"])
    res = post(client, cement, "/barriers/criteria", {"pillar": "technology", "sector": "Cement", "criterion": "x"})
    assert (res.status_code, res.json()["code"]) == (201, "CEM-T3")  # CEM-T1, CEM-T2 are bundled


def test_adding_a_criterion_refuses_an_unknown_pillar_or_sector(client):
    fw = f2(client)
    res = post(client, fw, "/barriers/criteria", {"pillar": "water", "sector": "Steel", "criterion": "x"})
    assert (res.status_code, res.json()["detail"]) == (422, "Unknown pillar: water.")  # AC-231
    res = post(client, fw, "/barriers/criteria", {"pillar": "economics", "sector": "Cement", "criterion": "x"})
    assert (res.status_code, res.json()["detail"]) == (422, "Unknown sector: Cement.")
    assert post(client, fw, "/barriers/criteria", {"pillar": "economics", "sector": "Steel", "criterion": "  "}).status_code == 422


def test_templates_carry_definitions_only(client):
    templates = client.get(f"{FW.rsplit('/', 1)[0]}/framework-templates").json()["templates"]
    assert [(t["template_id"], t["name"]) for t in templates] == [
        ("nature_biodiversity", "Nature and biodiversity"), ("critical_minerals", "Critical minerals")]  # AC-235
    assert "initial_barrier_facts" not in str(templates)
    assert templates[1]["sectors"][0] == "EV battery OEM" and templates[1]["unit"] == "kt_mineral_eq"


def test_a_copy_gets_its_own_project_and_a_new_version_keeps_it(client):
    fw = f2(client)
    copy = client.post(FW, json={"name": "F2 copy", "theme": {"source": "copy", "framework_id": fw["framework_id"]}}, headers=as_("analyst1")).json()
    assert copy["project_id"] != fw["project_id"] and copy["pillars"] == {"regulation": [], "technology": [], "demand": [], "economics": []}
    v2 = client.post(f"{FW}/{fw['framework_id']}/versions", headers=as_("analyst1")).json()
    assert v2["project_id"] == fw["project_id"] and v2["pillars"]["regulation"] == ["Carbon price"]


def test_a_framework_from_before_slice_7_gets_its_project_even_when_edited_first(client):
    doc = client.post(FW, json={"name": "Older", "theme": {"source": "blank"}}, headers=as_("analyst1")).json()
    repo = JsonDocumentRepo(get_settings().postgres_dsn, "design_studio_frameworks")
    repo.update(version_key(doc["framework_id"], 1), lambda cur: {k: v for k, v in cur.items() if k not in ("project_id", "pillar_map")})
    res = client.put(f"{FW}/{doc['framework_id']}/versions/1", json={"description": "x"}, headers=as_("analyst1"))
    assert res.status_code == 200 and res.json()["project_id"].startswith("prj_") and res.json()["pillar_map"] == {}


def test_the_stored_inputs_of_a_custom_framework_are_read_once_per_request(client, monkeypatch):
    from arp.domains.transition import framework_companies

    fw, calls, real = f2(client), [], framework_companies.stored_inputs
    monkeypatch.setattr(framework_companies, "stored_inputs", lambda project_id: calls.append(project_id) or real(project_id))
    assert client.get(f"{FW}/{fw['framework_id']}/companies").status_code == 200
    assert len(calls) == 1


def _what_if(client, fw, ref, scores, rules=(), scoring=None):
    scoring = {**(scoring or default_scoring()), "rules": list(rules)}
    return post(client, fw, f"/companies/{ref}/try", {"scoring": scoring, "scores": scores})


def test_what_if_scores_replace_the_company_s_own_component_scores(client):  # AC-14 to AC-17
    fw = f2(client)
    every = {c["id"]: 100 for c in default_scoring()["components"]}
    for ref in (ALPHA, BETA):
        body = _what_if(client, fw, ref, every).json()
        assert (body["credibility"], body["final_score"], body["grade"]) == (100.0, 100.0, "A")
    one = _what_if(client, fw, ALPHA, {"ambition": 100, "levers": 0, "resources": 0, "governance": 0, "delivery": 0}).json()
    assert (one["credibility"], one["final_score"], one["grade"]) == (25.0, 25.0, "C")
    assert {c["id"]: c["score"] for c in one["components"]} == {"ambition": 100.0, "levers": 0.0, "resources": 0.0, "governance": 0.0, "delivery": 0.0}
    assert _what_if(client, fw, ALPHA, {c: 55 for c in every}).json()["grade"] == "B"
    assert _what_if(client, fw, ALPHA, {c: 54.9 for c in every}).json()["grade"] == "C"
    own = get(client, fw, f"/companies/{ALPHA}").json()
    plain = post(client, fw, f"/companies/{ALPHA}/try", {"scoring": default_scoring()}).json()
    assert plain == own
    mixed = _what_if(client, fw, ALPHA, {"ambition": 90}, rules=default_scoring()["rules"]).json()
    assert {c["id"]: c["score"] for c in mixed["components"] if c["id"] != "ambition"} == {c["id"]: c["score"] for c in own["components"] if c["id"] != "ambition"}
    assert mixed["components"][0]["score"] == 90.0


def test_what_if_starts_from_each_company_s_own_scores(client, monkeypatch):  # AC-28
    from arp.domains.transition import framework_companies

    monkeypatch.setattr(framework_companies, "_group_scores", lambda *_: {ALPHA: {"levers": 40.0}, BETA: {"levers": 80.0}})
    fw = f2(client)
    credibility = [_what_if(client, fw, ref, {"ambition": 100}).json()["credibility"] for ref in (ALPHA, BETA)]
    assert credibility == [70.0, 90.0]


def test_what_if_refuses_what_it_cannot_score_or_check(client):  # AC-18 to AC-20
    fw = f2(client)
    unknown = _what_if(client, fw, ALPHA, {"nope": 50})
    assert (unknown.status_code, unknown.json()["detail"]) == (422, "Unknown component: nope.")
    for bad in (120, -1, "50", True, None):
        res = _what_if(client, fw, ALPHA, {"ambition": bad})
        assert (res.status_code, res.json()["detail"]) == (422, "A score is between 0 and 100."), bad
    compound = {**default_scoring()["rules"][0], "logic": "AND", "conditions": [{"reads": "barrier", "field": "technology", "comparator": "eq", "value": "blocks"}]}
    unscored = _what_if(client, fw, ALPHA, {}, rules=[compound])
    assert (unscored.status_code, unscored.json()["detail"]) == (422, "Not scored yet: compound rule conditions.")
    assert post(client, fw, "/companies/nobody/try", {"scoring": default_scoring()}).status_code == 404


def test_what_if_route_and_the_other_removed_routes_are_gone(client):  # AC-6
    fw = f2(client)
    base = f"{FW}/{fw['framework_id']}"
    ds = "/api/design-studio"
    for method, url in (("post", f"{base}/companies/{ALPHA}/what-if"), ("post", f"{ds}/reference-library/custom-indicators"),
                        ("delete", f"{ds}/reference-library/custom-indicators/x"), ("post", f"{base}/versions/1/import-indicators"),
                        ("get", f"{base}/schema.json"), ("post", f"{base}/validate-payload"),
                        ("post", f"{base}/versions/1/validate-architecture"), ("post", f"{base}/versions/1/compare-paradigms"),
                        ("post", f"{base}/versions/1/canvas/validate"), ("post", f"{base}/versions/1/canvas/evaluate")):
        res = getattr(client, method)(url, headers=as_("analyst1"), **({"json": {}} if method == "post" else {}))
        assert res.status_code == 404, (method, url)
    paths = client.get("/openapi.json").json()["paths"]
    assert not [p for p in paths if p.startswith(ds) and p.endswith(("/what-if", "custom-indicators", "custom-indicators/{key}", "import-indicators", "schema.json",
                                                  "validate-payload", "validate-architecture", "compare-paradigms", "canvas/validate",
                                                  "canvas/evaluate"))]


def test_a_draft_with_unscored_settings_can_be_saved_but_not_submitted(client):  # AC-8 to AC-12
    def draft(scoring, name=iter("ABCDE")):
        doc = client.post(FW, json={"name": f"AC-8 {next(name)}bc", "theme": {"source": "blank"}, "sectors": ["Steel"], "scoring": scoring,
                                    "schema_id": "transition_plan_indicators"}, headers=as_("analyst1"))
        assert doc.status_code == 201, doc.text
        return doc.json()

    def submit(doc):
        return client.post(f"{FW}/{doc['framework_id']}/versions/{doc['version']}/submit", headers=as_("analyst1"))

    base = default_scoring()
    rule = {**base["rules"][0], "logic": "AND", "conditions": [{"reads": "barrier", "field": "technology", "comparator": "eq", "value": "blocks"}]}
    cases = [({**base, "rules": [rule]}, "compound rule conditions")]
    for scoring, said in cases:
        doc = draft(scoring)
        res = submit(doc)
        assert (res.status_code, res.json()["detail"]) == (422, f"Not scored yet: {said}."), said
        assert client.get(f"{FW}/{doc['framework_id']}").json()["status"] == "draft"
    ok = draft({**base, "rules": [{**base["rules"][0], "logic": "AND", "conditions": []}]})
    res = submit(ok)
    assert (res.status_code, res.json()["status"]) == (200, "to_ratify")


def test_a_stored_architecture_is_refused_until_the_scoring_is_saved_again(client):  # AC-33, S6-08
    doc = client.post(FW, json={"name": "AC-33 abc", "theme": {"source": "blank"}, "sectors": ["Steel"], "schema_id": "transition_plan_indicators"},
                      headers=as_("analyst1")).json()
    repo = JsonDocumentRepo(get_settings().postgres_dsn, "design_studio_frameworks")
    repo.update(version_key(doc["framework_id"], 1), lambda cur: {**cur, "scoring": {**cur["scoring"], "architecture": "flat", "canvas_graph": {"nodes": [], "edges": []},
                                                                                         "scale_config": {"min": 0, "max": 100, "unit": "%"}}})
    base = f"{FW}/{doc['framework_id']}/versions/1"
    refused = client.post(base + "/submit", headers=as_("analyst1"))
    assert (refused.status_code, refused.json()["detail"]) == (422, "Not scored yet: architecture flat.")
    saved = client.put(base, json={"scoring": client.get(f"{FW}/{doc['framework_id']}?version=1").json()["scoring"]}, headers=as_("analyst1"))
    assert saved.status_code == 200, saved.text
    assert not {"architecture", "canvas_graph", "scale_config"} & set(client.get(f"{FW}/{doc['framework_id']}?version=1").json()["scoring"])
    assert client.post(base + "/submit", headers=as_("analyst1")).status_code == 200
