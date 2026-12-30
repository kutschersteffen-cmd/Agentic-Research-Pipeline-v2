"""Calculations, slice 6 (spec calculation-workbench, "Several checks"): a result can have several checks at once and a case accepts a list of them.
Project P is the spec's, as in test_calculations_api."""

# ruff: noqa: F811 - the fixtures are imported
from __future__ import annotations

import pytest

from arp.api.auth import Principal, current_user
from arp.api.main import app
from tests.test_argus_project_setup import NOW
from tests.test_argus_projects_api import client, run_store, settings  # noqa: F401 - fixtures
from tests.test_calculation_cases_api import GROUP, LATER, PARTS, _approved, _save, _segments, _store_with_basis, _stored
from tests.test_calculations_api import CALC, W1, S, _approve, _f, _fid, _store, p  # noqa: F401 - fixture

SCOPE = "Check scope: Total revenue is proportionate, not statutory."
SUM = "The parts add up to 115.5 % of Total revenue."
OVER = {"Offshore": 11_194, "Onshore": 5_250, "Flexible": 5_652, "Trading": 2_700}


@pytest.fixture(autouse=True)
def one_person(client):
    app.dependency_overrides[current_user] = lambda: Principal(user_id="dev", name="dev", role="approver", approves_own=True)


def _store_scoped(p, run_id: str, company: str, fields: list[dict], started) -> None:
    """A run with segments (the key of their review item has the basis) and values with a scope (its key has none)."""
    _store(p.run_store, run_id, {company: fields}, approve=False, started=started)
    for f in fields:
        if (f.get("basis") or "").startswith("segment:"):
            _approve(p.run_store, run_id, company, f)
        else:
            p.run_store.append_decision_row(run_id, {
                "item_key": f"{company}:{f['field_id']}:{f['period_end']}", "decision": "approve", "reason_code": "confirmed", "reviewer": "Ana",
                "user_id": "u_ana", "role": "analyst", "step": "first", "snapshot_id": "s", "decided_at": NOW.isoformat()})


@pytest.fixture
def w1(p):
    return p.release("Renewable share", W1)


@pytest.fixture
def over(p):
    """AC-14's inputs with the calculation's scope `statutory` and Total revenue stated as `proportionate`."""
    calc = p.release("Revenue by industry", S, group=GROUP, scope="statutory")
    _store_scoped(p, "r2", p.b, [_f("Total revenue", 21_460, unit="EUR million", basis="proportionate"), *_segments(OVER)], LATER)
    p.step()
    return calc


def test_two_checks_show_the_first_until_the_case_accepts_it_and_then_the_next(p, over):  # AC-121
    _approved(p, over, p.b, {"parts": PARTS})
    assert (_stored(p, over, p.b)["state"], _stored(p, over, p.b)["reason"]) == ("check", SCOPE)
    _approved(p, over, p.b, {"parts": PARTS, "accepted": [SCOPE]})
    assert (_stored(p, over, p.b)["state"], _stored(p, over, p.b)["reason"]) == ("check", SUM)


def test_a_case_accepts_a_list_and_a_single_text_counts_as_a_list(p, over):  # AC-122, AC-123, AC-131
    parts = {**PARTS, "Trading": "Energy trading"}
    case = _approved(p, over, p.b, {"parts": parts, "accepted": [SCOPE, SUM]})
    row = _stored(p, over, p.b)
    assert row["state"] == "calculated" and row["case_id"] == case["case_id"]
    cases = p.client.get(f"{CALC}/{over['calculation_id']}/cases").json()["cases"]
    assert next(c for c in cases if c["case_id"] == case["case_id"])["body"]["accepted"] == [SCOPE, SUM]
    single = _save(p, over, p.b, {"parts": parts, "accepted": SCOPE})
    assert single["body"]["accepted"] == [SCOPE]
    twice = _save(p, over, p.b, {"parts": parts, "accepted": [SCOPE, SCOPE]})
    assert twice["body"]["accepted"] == [SCOPE]
    _save(p, over, p.b, {"parts": parts, "accepted": [f"text {n}" for n in range(21)]}, expect=422)
    _save(p, over, p.b, {"parts": parts, "accepted": ["x" * 501]}, expect=422)


def test_every_input_of_another_basis_is_a_check_of_its_own(p, w1):  # AC-125
    _store_with_basis(p, "r2", p.b, [_f("Renewable energy", 1_260_860, basis="location-based"), _f("Total energy use", 5_263_457, basis="market-based"),
                                     _f("Total revenue", 100, unit="EUR million", basis="gross")], LATER)
    way = "[Renewable energy] / [Total energy use] * 100 + 0 * [Total revenue] / [Total revenue]"
    first = "Check scope: Renewable energy is location-based, Total energy use is market-based."
    second = "Check scope: Renewable energy is location-based, Total revenue is gross."
    calc = p.release("Emissions change", way)
    p.step()
    assert _stored(p, calc, p.b)["reason"] == first
    _approved(p, calc, p.b, {"accepted": [first]})
    assert (_stored(p, calc, p.b)["state"], _stored(p, calc, p.b)["reason"]) == ("check", second)
    _approved(p, calc, p.b, {"accepted": [first, second]})
    assert _stored(p, calc, p.b)["state"] == "calculated"


def test_a_case_stored_with_a_single_text_is_read_as_a_list(p, w1):  # AC-124
    from arp.domains.argus.calculations import cases

    stored = {"formula": None, "accepted": "An old check."}
    assert cases.own_case(stored, "c1", 2025).accepted == ("An old check.",)
    assert cases.own_case({"accepted": ["a", "b"]}, "c1", 2025).accepted == ("a", "b")
    assert cases.own_case({}, "c1", 2025).accepted == ()


def test_a_changed_input_cannot_be_accepted_and_saving_the_case_again_settles_it(p, w1):  # AC-128, AC-129
    note = "Total energy use changed after the case was approved."
    own = {_fid("Total energy use"): {"own": 6_000_000, "source": "Report"}}
    _approved(p, w1, p.b, {"values": own, "accepted": [note]})
    assert _stored(p, w1, p.b)["state"] == "calculated"
    _store(p.run_store, "r2", {p.b: [_f("Total energy use", 5_300_000)]}, started=LATER)
    p.step()
    assert (_stored(p, w1, p.b)["state"], _stored(p, w1, p.b)["reason"]) == ("check", note)  # accepting its text does not settle it
    _approved(p, w1, p.b, {"values": own})
    assert _stored(p, w1, p.b)["state"] == "calculated"
