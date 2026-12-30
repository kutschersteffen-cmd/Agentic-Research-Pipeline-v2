"""Calculations, slice 4 (spec calculation-workbench, "The single case"): a company's own case, its decisions, and the result it gives once approved.
Project P is the spec's, as in test_calculations_api."""

# ruff: noqa: F811 - the fixtures are imported
from __future__ import annotations

from datetime import timedelta

import pytest

from arp.api.auth import Principal, current_user
from arp.api.main import app
from tests.test_argus_project_setup import NOW
from tests.test_argus_projects_api import client, run_store, settings  # noqa: F401 - fixtures
from tests.test_calculations_api import CALC, W1, E, S, _f, _fid, _store, p  # noqa: F401 - fixture

GROUP = {"name": "Industry", "choices": ["Energy trading", "Power generation"]}
PARTS = {"Trading": "Energy trading", **dict.fromkeys(("Offshore", "Onshore", "Flexible", "Phaseout"), "Power generation")}
LATER = NOW.replace(year=NOW.year + 1)
SEGMENTS = {"Offshore": 1_083, "Onshore": 2_638, "Flexible": 1_185, "Phaseout": 754, "Trading": 11_965}


def _segments(values: dict[str, int], year: int = 2025) -> list[dict]:
    return [_f("Segment revenue", v, year=year, unit="EUR million", basis=f"segment:{n}") for n, v in values.items()]


def _save(p, calc: dict, company: str, body: dict, reason: str = "Checked in the report", year: int = 2025, expect: int = 201) -> dict:
    r = p.client.post(f"{CALC}/{calc['calculation_id']}/cases", json={"company_id": company, "year": year, "body": body, "reason": reason})
    assert r.status_code == expect, r.text
    return r.json()


def _decide(p, calc: dict, case: dict, decision: str, expect: int = 200, note: str | None = None) -> dict:
    r = p.client.post(f"{CALC}/{calc['calculation_id']}/cases/{case['case_id']}/decision", json={"decision": decision, "note": note})
    assert r.status_code == expect, r.text
    return r.json()


def _stored(p, calc: dict, company: str, year: int = 2025) -> dict | None:
    rows = p.client.get(f"{CALC}/{calc['calculation_id']}/results", params={"year": year}).json()["rows"]
    return next((r for r in rows if r["company_id"] == company), None)


def _approved(p, calc: dict, company: str, body: dict, year: int = 2025) -> dict:
    case = _save(p, calc, company, body, year=year)
    _decide(p, calc, case, "approve")
    p.step()
    return case


def _store_with_basis(p, run_id: str, company: str, fields: list[dict], started) -> None:
    """A run whose values have a scope as basis; the review item of such a value has no basis in its key."""
    _store(p.run_store, run_id, {company: fields}, approve=False, started=started)
    for f in fields:
        p.run_store.append_decision_row(run_id, {
            "item_key": f"{company}:{f['field_id']}:{f['period_end']}", "decision": "approve", "reason_code": "confirmed", "reviewer": "Ana", "user_id": "u_ana",
            "role": "analyst", "step": "first", "snapshot_id": "s", "decided_at": NOW.isoformat()})


def _own(value: float, source: str = "Annual report, p. 12") -> dict:
    return {"own": value, "source": source}


@pytest.fixture(autouse=True)
def one_person(client):
    """Without sign-in one person works alone and approves their own cases; the tests that sign people in say so."""
    app.dependency_overrides[current_user] = lambda: Principal(user_id="dev", name="dev", role="approver", approves_own=True)


@pytest.fixture
def e(p):
    return p.release("Emissions change", E)


def test_a_saved_case_gives_its_own_result_and_changes_nothing_until_it_is_approved(p, e):  # AC-39, AC-41
    case = _save(p, e, p.g, {"values": {_fid("Base year"): _own(2005)}})
    assert case["state"] == "proposed" and case["body"] == {"values": {_fid("Base year"): _own(2005)}}
    assert (case["result"]["state"], case["result"]["value"]) == ("calculated", pytest.approx(-68.509, abs=1e-3))
    assert case["result"]["inputs"][1]["origin"] == "own" and case["result"]["case_id"] == case["case_id"]
    p.step()
    assert _stored(p, e, p.g)["state"] == "missing" and _stored(p, e, p.g)["open_case"] == case["case_id"]
    _save(p, e, p.g, {"values": {_fid("Base year"): _own(2005)}}, reason="", expect=422)
    _save(p, e, p.g, {"values": {_fid("Base year"): {"own": 2005}}}, expect=422)
    _save(p, e, p.g, {"values": {_fid("Base year"): {"own": 2005, "source": "x" * 301}}}, expect=422)
    _save(p, e, p.g, {}, expect=422)


def test_an_approved_case_changes_the_stored_result_until_it_ends(p, e):  # AC-40, AC-43
    case = _approved(p, e, p.g, {"values": {_fid("Base year"): _own(2005)}})
    row = _stored(p, e, p.g)
    assert (row["state"], row["case_id"], row["open_case"]) == ("calculated", case["case_id"], None)
    assert row["value"] == pytest.approx(-68.509, abs=1e-3)
    assert p.cell(p.g, "Base year") is None  # the cell the project shows is not changed
    assert p.cell(p.g, "Emissions change")["calculation"]["case_id"] == case["case_id"]
    ended = _decide(p, e, case, "end")
    assert ended["state"] == "ended"
    p.step()
    assert _stored(p, e, p.g)["state"] == "missing" and _stored(p, e, p.g)["case_id"] is None


def test_the_second_person_decides_when_people_sign_in(p, e):  # AC-42
    def sign_in(user: str) -> None:
        app.dependency_overrides[current_user] = lambda: Principal(user_id=user, name=user, role="analyst")

    sign_in("u_one")
    case = _save(p, e, p.g, {"values": {_fid("Base year"): _own(2005)}})
    reply = p.client.post(f"{CALC}/{e['calculation_id']}/cases/{case['case_id']}/decision", json={"decision": "approve"})
    assert (reply.status_code, reply.json()["detail"]) == (409, "Someone else has to decide this case.")
    assert p.client.post(f"{CALC}/{e['calculation_id']}/cases/{case['case_id']}/decision", json={"decision": "reject"}).status_code == 409
    sign_in("u_two")
    assert p.client.post(f"{CALC}/{e['calculation_id']}/cases/{case['case_id']}/decision", json={"decision": "withdraw"}).status_code == 409
    assert _decide(p, e, case, "approve")["state"] == "approved"


def test_a_new_case_withdraws_the_proposed_one_and_an_approval_ends_the_approved_one(p, e):
    first = _save(p, e, p.g, {"values": {_fid("Base year"): _own(2005)}})
    second = _save(p, e, p.g, {"values": {_fid("Base year"): _own(2004)}})
    states = {c["case_id"]: c["state"] for c in p.client.get(f"{CALC}/{e['calculation_id']}/cases", params={"company_id": p.g, "year": 2025}).json()["cases"]}
    assert states == {first["case_id"]: "withdrawn", second["case_id"]: "proposed"}
    _decide(p, e, second, "approve")
    third = _save(p, e, p.g, {"values": {_fid("Base year"): _own(2003)}})
    _decide(p, e, third, "approve")
    cases = p.client.get(f"{CALC}/{e['calculation_id']}/cases").json()["cases"]
    assert [c["case_id"] for c in cases] == [third["case_id"], second["case_id"], first["case_id"]]  # newest first
    assert [c["state"] for c in cases] == ["approved", "ended", "withdrawn"]
    for case, decision in ((first, "approve"), (second, "end"), (first, "withdraw")):  # these never change again
        _decide(p, e, case, decision, expect=409)


def test_a_case_is_rejected_or_taken_back(p, e):
    case = _save(p, e, p.g, {"values": {_fid("Base year"): _own(2005)}})
    assert _decide(p, e, case, "reject", note="Not the base year")["note"] == "Not the base year"
    again = _save(p, e, p.g, {"values": {_fid("Base year"): _own(2005)}})
    assert _decide(p, e, again, "withdraw")["state"] == "withdrawn"
    _decide(p, e, again, "end", expect=409)
    assert _decide(p, e, again, "take", expect=409)["detail"].startswith("This case is withdrawn")


def test_a_case_needs_a_released_formula_a_company_of_the_project_and_inputs_it_reads(p):
    draft = p.create("Emissions change")
    _save(p, draft, p.g, {"values": {_fid("Base year"): _own(2005)}}, expect=409)
    made = p.release_into(draft, E)
    _save(p, made, "nobody", {"values": {_fid("Base year"): _own(2005)}}, expect=422)
    _save(p, made, p.g, {"values": {_fid("Grid power"): _own(5)}}, expect=422)  # not read by the formula
    _save(p, made, p.g, {"values": {_fid("Base year") + "@x": _own(5)}}, expect=422)
    _save(p, made, p.g, {"parts": {"A": "B"}}, expect=422)  # no group list
    _save(p, made, p.g, {"values": {_fid("Base year"): {"pick": {"run_id": "r1", "item_key": "nothing"}}}}, expect=422)
    _save(p, made, p.g, {"formula": "[Target emissions] +"}, expect=422)


@pytest.fixture
def shares(p):
    return p.release("Revenue by industry", S, group=GROUP)


def test_parts_sort_the_segments_into_the_group_list(p, shares):  # AC-13
    case = _approved(p, shares, p.b, {"parts": PARTS})
    row = _stored(p, shares, p.b)
    assert (row["state"], row["value"], row["case_id"]) == ("calculated", "Energy trading 67.9 %, Power generation 32.1 %", case["case_id"])
    assert [s["name"] for s in row["parts"]] == ["Energy trading", "Power generation"]


def test_parts_that_add_up_to_more_than_the_total_need_a_look(p, shares):  # AC-14
    _approved(p, shares, p.b, {"parts": PARTS})
    _store(p.run_store, "r2", {p.b: [_f("Total revenue", 21_460, unit="EUR million"),
                                      *_segments({"Offshore": 11_194, "Onshore": 5_250, "Flexible": 5_652, "Trading": 2_700})]}, started=LATER)
    p.step()
    row = _stored(p, shares, p.b)
    assert (row["state"], row["reason"]) == ("check", "The parts add up to 115.5 % of Total revenue.")
    assert sum(s["share"] for s in row["parts"]) == pytest.approx(100)


def test_parts_that_leave_a_rest_show_it_as_not_in_a_segment(p, shares):  # AC-15
    _approved(p, shares, p.b, {"parts": PARTS})
    _store(p.run_store, "r2", {p.b: [_f("Total revenue", 20_000, unit="EUR million")]}, started=LATER)
    p.step()
    row = _stored(p, shares, p.b)
    assert row["state"] == "check" and {s["name"]: s["share"] for s in row["parts"]}["Not in a segment"] == pytest.approx(11.875)


def test_a_corrected_part_takes_the_value_out_at_once(p, shares):  # AC-23b
    _approved(p, shares, p.b, {"parts": PARTS})
    assert _stored(p, shares, p.b)["state"] == "calculated"
    p.run_store.append_decision_row("r1", {
        "item_key": f"{p.b}:{_fid('Segment revenue')}:2025-12-31|segment|Trading", "decision": "correct", "reason_code": "confirmed", "reviewer": "Ana",
        "user_id": "u_ana", "role": "analyst", "step": "resolution", "snapshot_id": "s", "decided_at": (NOW + timedelta(minutes=5)).isoformat(),
        "corrected_value": {"value": 3_000}})
    assert _stored(p, shares, p.b) is None


def test_the_parts_of_a_year_count_for_the_years_without_parts(p, shares):  # AC-48
    _approved(p, shares, p.b, {"parts": PARTS})
    _store(p.run_store, "r2", {p.b: [_f("Total revenue", 17_628, year=2024, unit="EUR million"), *_segments(SEGMENTS, 2024)]}, started=LATER)
    p.step()
    row = _stored(p, shares, p.b, 2024)
    assert (row["state"], row["value"], row["case_id"]) == ("calculated", "Energy trading 67.9 %, Power generation 32.1 %", None)


@pytest.fixture
def w1(p):
    return p.release("Renewable share", W1)


def test_a_changed_input_after_the_approval_needs_a_look(p, w1):  # AC-44
    _approved(p, w1, p.b, {"values": {_fid("Total energy use"): _own(5_000_000)}})
    assert _stored(p, w1, p.b)["value"] == pytest.approx(25.2172, abs=1e-3)
    _store(p.run_store, "r2", {p.b: [_f("Total energy use", 5_100_000)]}, started=LATER)
    p.step()
    row = _stored(p, w1, p.b)
    assert (row["state"], row["reason"]) == ("check", "Total energy use changed after the case was approved.")
    assert row["value"] == pytest.approx(25.2172, abs=1e-3)


def test_an_input_is_left_out_of_a_sum(p):  # AC-45
    calc = p.release("Renewable share", "sum_found([Renewable energy], [Nuclear energy]) / [Fossil energy] * 100")
    _approved(p, calc, p.a, {"values": {_fid("Nuclear energy"): {"leave_out": True}}})
    row = _stored(p, calc, p.a)
    assert (row["state"], row["value"]) == ("calculated", pytest.approx(79.0875, abs=1e-3))
    assert next(i for i in row["inputs"] if i["field_id"] == _fid("Nuclear energy"))["origin"] == "left_out"


def test_another_stored_value_is_picked(p, w1):  # AC-46
    _store(p.run_store, "r0", {p.b: [_f("Total energy use", 5_000_000)]}, started=NOW - timedelta(days=1))
    pick = {"run_id": "r0", "item_key": f"{p.b}:{_fid('Total energy use')}:2025-12-31"}
    _approved(p, w1, p.b, {"values": {_fid("Total energy use"): {"pick": pick}}})
    row = _stored(p, w1, p.b)
    assert (row["state"], row["value"]) == ("calculated", pytest.approx(25.2172, abs=1e-3))
    used = next(i for i in row["inputs"] if i["field_id"] == _fid("Total energy use"))
    assert (used["origin"], used["run_id"], used["value"]) == ("pick", "r0", 5_000_000)


def test_a_check_is_accepted_until_its_text_changes(p, w1):  # AC-47
    _store_with_basis(p, "r2", p.b, [_f("Renewable energy", 1_260_860, basis="location-based"), _f("Total energy use", 5_263_457, basis="market-based")], LATER)
    p.step()
    note = "Check scope: Renewable energy is location-based, Total energy use is market-based."
    assert (_stored(p, w1, p.b)["state"], _stored(p, w1, p.b)["reason"]) == ("check", note)
    _approved(p, w1, p.b, {"accepted": note})
    assert (_stored(p, w1, p.b)["state"], _stored(p, w1, p.b)["reason"]) == ("calculated", None)
    _store_with_basis(p, "r3", p.b, [_f("Renewable energy", 1_260_860, basis="gross")], LATER + timedelta(days=1))
    p.step()
    assert _stored(p, w1, p.b)["reason"] == "Check scope: Renewable energy is gross, Total energy use is market-based."
    assert _stored(p, w1, p.b)["state"] == "check"


def test_a_case_has_a_formula_of_its_own(p, w1):  # AC-49
    _approved(p, w1, p.b, {"formula": "[Renewable energy] / ([Renewable energy] + [Total energy use]) * 100"})
    assert _stored(p, w1, p.b)["value"] == pytest.approx(19.3255, abs=1e-3)
    assert [c["body"] for c in p.client.get(f"{CALC}/{w1['calculation_id']}/cases").json()["cases"]] == [
        {"formula": "[Renewable energy] / ([Renewable energy] + [Total energy use]) * 100"}]


def test_try_shows_a_case_for_one_company_and_stores_nothing(p, w1):
    r = p.client.post(f"{CALC}/{w1['calculation_id']}/try", json={
        "body": {"ways": [W1]}, "year": 2025, "case": {"company_id": p.b, "body": {"values": {_fid("Total energy use"): _own(5_000_000)}}}})
    rows = {x["company_id"]: x for x in r.json()["rows"]}
    assert rows[p.b]["value"] == pytest.approx(25.2172, abs=1e-3) and rows[p.a]["state"] == "missing"
    assert p.client.get(f"{CALC}/{w1['calculation_id']}/cases").json() == {"cases": []}
    bad = p.client.post(f"{CALC}/{w1['calculation_id']}/try", json={"body": {"ways": [W1]}, "year": 2025, "case": {"company_id": p.b, "body": {}}})
    assert bad.status_code == 422


def test_a_viewer_reads_cases_and_cannot_write_them(p, e):
    case = _save(p, e, p.g, {"values": {_fid("Base year"): _own(2005)}})
    app.dependency_overrides[current_user] = lambda: Principal(user_id="v", name="V", role="viewer")
    assert p.client.get(f"{CALC}/{e['calculation_id']}/cases").status_code == 200
    assert p.client.post(f"{CALC}/{e['calculation_id']}/cases/{case['case_id']}/decision", json={"decision": "reject"}).status_code == 403


def test_an_accepted_check_does_not_let_unreviewed_inputs_through(p, w1):  # AC-47, AC-71
    _store(p.run_store, "r2", {p.g: [_f("Renewable energy", 1_260_860, basis="location-based"), _f("Total energy use", 5_263_457, basis="market-based")]},
           approve=False, started=LATER)
    p.step()
    note = "Check scope: Renewable energy is location-based, Total energy use is market-based."
    assert _stored(p, w1, p.g)["reason"] == note
    _approved(p, w1, p.g, {"accepted": note})
    row = _stored(p, w1, p.g)
    assert (row["state"], row["reason"]) == ("waiting", "Waits for review of Renewable energy, Total energy use")


def test_an_accepted_check_hides_no_other_check(p, shares):  # AC-47
    _store(p.run_store, "r2", {p.b: [_f("Total revenue", 21_460, unit="EUR million"),
                                      *_segments({"Offshore": 11_194, "Onshore": 5_250, "Flexible": 5_652, "Trading": 2_700})]}, started=LATER)
    parts = {**PARTS}
    del parts["Flexible"]  # a part nobody sorted: a second reason to look
    _approved(p, shares, p.b, {"parts": parts, "accepted": "The parts add up to 115.5 % of Total revenue."})
    row = _stored(p, shares, p.b)
    assert (row["state"], row["reason"]) == ("check", "1 part has no Industry.")


def test_a_rejected_picked_value_takes_the_result_out_at_once(p, w1):  # AC-46
    _store(p.run_store, "r0", {p.b: [_f("Total energy use", 5_000_000)]}, started=NOW - timedelta(days=1))
    key = f"{p.b}:{_fid('Total energy use')}:2025-12-31"
    _approved(p, w1, p.b, {"values": {_fid("Total energy use"): {"pick": {"run_id": "r0", "item_key": key}}}})
    assert _stored(p, w1, p.b)["value"] == pytest.approx(25.2172, abs=1e-3)
    p.run_store.append_decision_row("r0", {
        "item_key": key, "decision": "reject", "reason_code": "wrong_value", "reviewer": "Ana", "user_id": "u_ana", "role": "analyst", "step": "resolution",
        "snapshot_id": "s", "decided_at": (NOW + timedelta(minutes=5)).isoformat()})
    assert _stored(p, w1, p.b) is None  # before the step has run again


def test_without_your_change_is_what_the_company_has_now(p, w1):
    _approved(p, w1, p.b, {"values": {_fid("Total energy use"): _own(5_000_000)}})
    r = p.client.post(f"{CALC}/{w1['calculation_id']}/try", json={
        "body": {"ways": [W1]}, "year": 2025, "case": {"company_id": p.b, "body": {"values": {_fid("Total energy use"): _own(4_000_000)}}}})
    row = next(x for x in r.json()["rows"] if x["company_id"] == p.b)
    assert row["value"] == pytest.approx(31.5215, abs=1e-3) and row["released_value"] == pytest.approx(25.2172, abs=1e-3)


def test_a_year_of_unicode_digits_is_refused_not_a_server_error(p, w1):
    _save(p, w1, p.b, {"values": {_fid("Total energy use") + "@\u00b2": _own(5)}}, expect=422)
