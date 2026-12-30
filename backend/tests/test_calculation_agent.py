"""Calculations, slice 5 (spec calculation-workbench, "The agent"): the five capabilities, suggestions and what a person does with them.
Project P is the spec's, as in test_calculations_api."""

# ruff: noqa: F811 - the fixtures are imported
from __future__ import annotations

import pytest

from arp.api.auth import Principal, current_user
from arp.api.main import app
from arp.domains.argus.projects.store import Invalid
from arp.platform.agent.catalog import catalog
from arp.runtime.container import wire
from tests.test_argus_project_setup import ESG, NOW, _run
from tests.test_argus_projects_api import client, run_store, settings  # noqa: F401 - fixtures
from tests.test_calculation_cases_api import _decide, _own, _stored
from tests.test_calculations_api import CALC, W1, E, _approve, _f, _fid, p  # noqa: F401 - fixture

PROJECT = ESG.rsplit("/", 1)[1]
AGENT = Principal(user_id="agent", name="Agent", role="analyst")
VIEWER = Principal(user_id="ann", name="Ann", role="viewer")
HALF, THIRD = "[Renewable energy] / [Total energy use] * 50", "[Renewable energy] / [Total energy use] * 33"
LATER = NOW.replace(year=NOW.year + 1)
CITED = {"doc_id": "d1", "grounded": True, "page": 41, "source_filename": "Beta annual report 2025.pdf", "quote": "Total energy use 5,263,457 MWh"}


@pytest.fixture(autouse=True)
def one_person(client):
    """Without sign-in one person works alone and approves their own cases."""
    app.dependency_overrides[current_user] = lambda: Principal(user_id="dev", name="dev", role="approver", approves_own=True)
    wire()


def call(name: str, who: Principal = AGENT, **args):
    cap = next(c for c in catalog() if c.id == name)
    return cap.handler(cap.input_model.model_validate({"project_id": PROJECT, **args}), who)


def mcp(client, name: str, **args) -> dict:
    method, headers = "tools/call", {"MCP-Protocol-Version": "2026-07-28", "Mcp-Method": "tools/call", "Mcp-Name": name}
    body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": {"name": name, "arguments": {"project_id": PROJECT, **args},
                                                                   "_meta": {"io.modelcontextprotocol/protocolVersion": "2026-07-28"}}}
    return client.post("/api/mcp", json=body, headers=headers).json()["result"]


def _view(p, calc: dict) -> dict:
    return p.client.get(f"{CALC}/{calc['calculation_id']}").json()


def _take(p, calc: dict, take: bool, rev: int | None = None, expect: int = 200) -> dict:
    r = p.client.post(f"{CALC}/{calc['calculation_id']}/suggestion", json={"rev": _view(p, calc)["rev"] if rev is None else rev, "take": take})
    assert r.status_code == expect, r.text
    return r.json()


def _cited(p) -> None:
    """Beta's two inputs, read from a page of a document (a later run, so it is the one the project shows)."""
    rows = {p.b: [{**_f("Renewable energy", 1_260_860), "citations": [CITED | {"page": 40}]}, {**_f("Total energy use", 5_263_457), "citations": [CITED]}]}
    _run(p.run_store, "r2", [p.b], rows, started=LATER, read={p.b: ["d1"]})
    for f in rows[p.b]:
        _approve(p.run_store, "r2", p.b, f)


def test_the_agent_explains_a_result_with_its_working_and_the_page_of_each_input(p, client):  # AC-58
    p.release("Renewable share", W1)
    _cited(p)
    p.step()
    beta = mcp(client, "explain_calculation", calculation="Renewable share", company="Beta")["structuredContent"]
    assert (beta["state"], beta["worked"], beta["calculation"], beta["company"]) == ("calculated", "1,260,860 ÷ 5,263,457 × 100 = 23.955", "Renewable share", "Beta")
    assert beta["value"] == pytest.approx(23.955, abs=1e-3)
    assert [(i["name"], i["document"], i["page"]) for i in beta["inputs"]] == [
        ("Renewable energy", "Beta annual report 2025.pdf", 40), ("Total energy use", "Beta annual report 2025.pdf", 41)]
    alpha = mcp(client, "explain_calculation", calculation="Renewable share", company=p.a)["structuredContent"]
    assert (alpha["state"], alpha["value"], alpha["reason"]) == ("missing", None, "Missing: Total energy use")
    listed = mcp(client, "list_calculations")["structuredContent"]["calculations"][0]
    assert (listed["name"], listed["counts"]["calculated"], listed["formulas"]) == ("Renewable share", 1, {"released": [W1], "draft": None, "suggestion": None})
    refused = mcp(client, "explain_calculation", calculation="Renewable share", company="Nobody")
    assert refused["isError"] and "no company of this project" in refused["content"][0]["text"]


def test_a_result_without_a_stored_row_says_why(p):
    p.create("Renewable share")
    assert call("explain_calculation", calculation="Renewable share", company="Beta")["reason"] == "Renewable share has no released formula."
    p.release("Fossil energy", "[Renewable energy] * 2")
    assert "run the calculations" in call("explain_calculation", calculation="Fossil energy", company="Beta")["reason"]


def test_a_suggestion_touches_neither_the_draft_nor_the_released_formula(p):  # AC-59
    made = p.release("Renewable share", W1)
    saved = p.client.put(f"{CALC}/{made['calculation_id']}/draft", json={"rev": made["rev"], "body": {"ways": ["[Renewable energy] / 2"]}}).json()
    made = call("propose_calculation", calculation="Renewable share", formula="[Renewable energy] / [Total energy use] * 50")
    after = _view(p, made | {"calculation_id": made["calculation_id"]})
    assert after["draft"] == saved["draft"] and after["released"] == saved["released"]
    assert after["suggestion"]["ways"] == ["[Renewable energy] / [Total energy use] * 50"]
    assert p.client.get(CALC).json()["calculations"][0]["has_suggestion"] is True
    assert call("propose_calculation", calculation=made["calculation_id"], formula="[Renewable energy] / [Total energy use] * 25")["suggestion"]["ways"] == [
        "[Renewable energy] / [Total energy use] * 25"]


def test_a_formula_with_an_error_is_refused_and_nothing_is_stored(p):  # AC-60
    made = p.release("Renewable share", W1)
    with pytest.raises(Invalid) as why:
        call("propose_calculation", calculation="Renewable share", formula="[Hydro power] * 2")
    assert str(why.value) == "No field “Hydro power” in this schema."
    assert _view(p, made)["suggestion"] is None
    with pytest.raises(Invalid):
        call("propose_calculation", calculation="Fossil energy", formula="[Hydro power] * 2")
    with pytest.raises(Invalid, match="No calculation or field called “Nothing”"):
        call("propose_calculation", calculation="Nothing", formula="[Renewable energy]")
    assert [c["name"] for c in p.client.get(CALC).json()["calculations"]] == ["Renewable share"]


def test_a_formula_for_a_field_without_a_calculation_makes_one_that_only_has_a_suggestion(p):
    made = call("propose_calculation", calculation="Fossil energy", formula="[Renewable energy] * 2")
    line = next(c for c in p.client.get(CALC).json()["calculations"] if c["calculation_id"] == made["calculation_id"])
    assert (line["name"], line["has_suggestion"], line["has_draft"], line["released_version"]) == ("Fossil energy", True, False, None)


def test_the_agent_proposes_a_case_that_counts_only_after_a_person_takes_it_and_approves(p):  # AC-61
    e = p.release("Emissions change", E)
    body = {"values": {_fid("Base year"): _own(2005)}}
    suggested = call("propose_calculation_case", calculation="Emissions change", company="Gamma", year=2025, body=body, reason="The report names 2005")
    assert suggested["state"] == "suggested" and suggested["author"] == "Agent"
    p.step()
    assert (_stored(p, e, p.g)["state"], _stored(p, e, p.g)["open_case"]) == ("missing", None)
    taken = _decide(p, e, suggested, "take")
    assert (taken["state"], taken["author"]) == ("proposed", "dev")
    _decide(p, e, taken, "approve")
    p.step()
    assert (_stored(p, e, p.g)["state"], _stored(p, e, p.g)["value"]) == ("calculated", pytest.approx(-68.509, abs=1e-3))
    second = call("propose_calculation_case", calculation="Emissions change", company="Gamma", year=2025, body=body, reason="Once more")
    third = call("propose_calculation_case", calculation="Emissions change", company="Gamma", year=2025, body=body, reason="Third")
    states = {c["case_id"]: c["state"] for c in p.client.get(f"{CALC}/{e['calculation_id']}/cases", params={"company_id": p.g}).json()["cases"]}
    assert (states[second["case_id"]], states[third["case_id"]]) == ("withdrawn", "suggested")  # a new suggestion takes the old one's place
    again = call("propose_calculation_case", calculation="Emissions change", company="Gamma", year=2025, body=body, reason="Again")
    _decide(p, e, again, "discard")
    assert p.client.get(f"{CALC}/{e['calculation_id']}/cases", params={"company_id": p.g}).json()["cases"][0]["state"] == "rejected"


def test_a_person_uses_or_discards_a_suggestion_when_the_calculation_has_not_changed(p):  # AC-61b
    made = p.release("Renewable share", W1)
    call("propose_calculation", calculation="Renewable share", formula=HALF)
    rev = _view(p, made)["rev"]
    _take(p, made, True, rev=rev - 1, expect=409)
    taken = _take(p, made, True)
    assert taken["suggestion"] is None and taken["draft"]["ways"] == [HALF] and taken["released"]["ways"] == [W1]
    assert taken["rev"] == rev + 1
    _take(p, made, True, expect=409)  # nothing left to take
    call("propose_calculation", calculation="Renewable share", formula=THIRD)
    dropped = _take(p, made, False)
    assert dropped["suggestion"] is None and dropped["draft"]["ways"] == [HALF]
    assert p.client.get(CALC).json()["calculations"][0]["has_suggestion"] is False


def test_the_agent_runs_the_step_and_a_viewer_changes_nothing(p):
    assert call("run_calculations") == {"queued": True}
    assert call("run_calculations") == {"queued": False}  # one waits already
    for name, args in (("run_calculations", {}), ("propose_calculation", {"calculation": "Renewable share", "formula": HALF}),
                       ("propose_calculation_case", {"calculation": "Renewable share", "company": "Beta", "year": 2025, "body": {"formula": "1"}, "reason": "r"})):
        with pytest.raises(PermissionError):
            call(name, VIEWER, **args)


def test_the_five_capabilities_are_the_agents_and_none_releases_or_approves(client):  # AC-62
    found = [c for c in client.get("/api/capabilities").json() if c["domain"] == "argus" and "calculation" in c["id"]]
    assert {c["id"]: c["effect"] for c in found} == {
        "list_calculations": "read", "explain_calculation": "read", "run_calculations": "run",
        "propose_calculation": "propose", "propose_calculation_case": "propose"}
