"""Theme Lab, Search & Results, slice 4: the clear results are approved as groups, and a decision keeps who made it and why.

Spec theme-lab-three-pages, rows AC-85 to AC-97. NEL is sure and in the theme, GHS is flagged and minor, SUN is read and has no link, SAP has no
search word and is not read. Real Postgres; the model is a stand-in."""

from __future__ import annotations

import pytest

from arp.api.auth import Principal, authorize
from arp.api.main import app
from tests.test_theme_builder_api import ANA, BEN, at, env  # noqa: F401 -- `env` is the fixture of that module
from tests.test_theme_lab_three_pages_slice1 import SIX, store_document


@pytest.fixture
def lab(env):  # noqa: F811 -- the fixture of tests/test_theme_builder_api.py, under the name of this file
    return env


VIEWER = Principal(user_id="vee", name="Vee", role="viewer")
THE_RUN = {"NEL": ("pure_play", False), "GHS": ("minor", True), "SUN": ("none", False), "SAP": ("no_search_word", False)}


def the_run(lab) -> dict:
    state = lab.approved_theme()
    lab.finished_run(state, THE_RUN)
    return state


def groups(lab, state: dict) -> dict[str, list[str]]:
    return {g["group"]: [c["company_id"] for c in g["companies"]] for g in lab.call("GET", f"{at(state)}/clear")}


def approve(lab, state: dict, *ids: str, approved: bool = True, status: int = 200):
    return lab.call("PUT", f"{at(state)}/clear", {"company_ids": list(ids), "approved": approved}, status)


def test_the_clear_results_are_in_three_groups_and_the_unclear_one_is_a_point(lab):  # AC-85
    state = the_run(lab)
    assert groups(lab, state) == {"in_theme": ["NEL"], "no_link": ["SUN"], "not_found": ["SAP"]}
    assert all(c["approved_by"] is None and c["approved_at"] is None for g in lab.call("GET", f"{at(state)}/clear") for c in g["companies"])
    ratings = lab.call("GET", at(state))["ratings"]
    assert (ratings["clear_open"], ratings["points_open"]) == (3, 1)
    assert lab.call("GET", at(state))["next_step"] == "review"


def test_a_list_is_submitted_only_after_every_clear_result_is_approved(lab):  # AC-86, AC-87
    state = the_run(lab)
    lab.call("POST", f"{at(state)}/companies/GHS/assignment", {"decision": "belongs"})
    assert (lab.call("GET", at(state))["next_step"], lab.call("GET", at(state))["next_text"]) == ("review", "Approve 3 clear results")
    assert lab.call("POST", f"{at(state)}/ratings-submit", status=409)["detail"] == "3 clear results are not approved yet. Approve them under Review."
    approve(lab, state, "NEL", "SUN")
    assert lab.call("POST", f"{at(state)}/ratings-submit", status=409)["detail"] == "1 clear result is not approved yet. Approve it under Review."
    approve(lab, state, "SAP")
    ratings = lab.call("POST", f"{at(state)}/ratings-submit")["ratings"]
    assert (ratings["state"], ratings["clear_open"], ratings["points_open"]) == ("in_review", 0, 0)


def test_the_approval_shows_who_and_when_and_can_be_taken_back(lab):
    state = the_run(lab)
    shown = {c["company_id"]: c for g in approve(lab, state, "NEL") for c in g["companies"]}
    assert shown["NEL"]["approved_by"] == "Ana" and shown["NEL"]["approved_at"] and shown["SUN"]["approved_by"] is None
    assert lab.call("GET", at(state))["ratings"]["clear_open"] == 2
    approve(lab, state, "NEL", approved=False)
    assert lab.call("GET", at(state))["ratings"]["clear_open"] == 3


def test_an_approval_counts_only_for_the_result_the_person_saw(lab):  # AC-89
    state = the_run(lab)
    approve(lab, state, "NEL", "SUN", "SAP")
    assert lab.call("GET", at(state))["ratings"]["clear_open"] == 0
    lab.finished_run(state, {"NEL": ("significant", False)})  # NEL was read again
    open_now = {c["company_id"] for g in lab.call("GET", f"{at(state)}/clear") for c in g["companies"] if c["approved_by"] is None}
    assert open_now == {"NEL"}


def test_one_company_that_needs_a_person_stops_the_whole_approval(lab):  # AC-90
    state = the_run(lab)
    assert approve(lab, state, "NEL", "GHS", status=422)["detail"] == "The results have changed. Look at them again."
    assert lab.call("GET", at(state))["ratings"]["clear_open"] == 3


def test_a_corrected_company_is_in_no_group_and_comes_back_when_the_correction_is_undone(lab):  # AC-91
    state = the_run(lab)
    lab.call("POST", f"{at(state)}/ratings/NEL/correction", {"rating": "Low", "reason": "Smaller"})
    assert groups(lab, state)["in_theme"] == [] and lab.call("GET", at(state))["ratings"]["clear_open"] == 2
    lab.call("POST", f"{at(state)}/ratings/NEL/correction", {"rating": "High", "reason": "Undone"})
    assert groups(lab, state)["in_theme"] == ["NEL"]


def test_nothing_is_approved_while_the_list_waits_for_approval_or_a_viewer_asks(lab):  # AC-92, AC-93
    state = the_run(lab)
    lab.call("POST", f"{at(state)}/companies/GHS/assignment", {"decision": "belongs"})
    app.dependency_overrides.pop(authorize, None)  # the real router-level check, as in test_theme_lab_run_settings.py
    lab.user = VIEWER
    lab.call("PUT", f"{at(state)}/clear", {"company_ids": ["NEL"], "approved": True}, 403)
    assert lab.call("GET", f"{at(state)}/clear")
    lab.user = ANA
    app.dependency_overrides[authorize] = lambda: ANA
    lab.call("POST", f"{at(state)}/ratings-submit", status=409)
    lab.approve_clear(at(state))
    lab.call("POST", f"{at(state)}/ratings-submit")
    assert approve(lab, state, "NEL", status=409)["detail"] == "The ratings wait for approval. Take them back before you change one."
    lab.user = BEN
    lab.judge(state, "ratings-approve")
    assert approve(lab, state, "NEL", status=409)["detail"] == "The ratings are approved. A new run opens them again."
    assert lab.call("GET", at(state))["ratings"]["clear_open"] == 0


def test_a_decision_keeps_who_made_it_and_the_note(lab):  # AC-95
    state = the_run(lab)
    lab.call("POST", f"{at(state)}/companies/GHS/assignment", {"decision": "belongs", "note": "Pilot plant only"})
    row = next(r for r in lab.call("GET", f"{at(state)}/ratings") if r["company_id"] == "GHS")
    assert (row["decision"], row["decided_by"], row["note"]) == ("belongs", "Ana", "Pilot plant only") and row["decided_at"]
    lab.call("POST", f"{at(state)}/companies/GHS/assignment", {"decision": "open"})
    row = next(r for r in lab.call("GET", f"{at(state)}/ratings") if r["company_id"] == "GHS")
    assert (row["decision"], row["decided_by"], row["note"]) == ("open", None, None)
    assert next(r for r in lab.call("GET", f"{at(state)}/ratings") if r["company_id"] == "NEL")["decided_by"] is None


def test_a_level_for_an_open_company_records_that_it_belongs_and_undoing_takes_both_back(lab):  # AC-96
    state = the_run(lab)
    lab.call("POST", f"{at(state)}/ratings/GHS/correction", {"rating": "High", "reason": "Read the report"})
    row = next(r for r in lab.call("GET", f"{at(state)}/ratings") if r["company_id"] == "GHS")
    assert (row["decision"], row["rating"], row["note"], row["correction"]["reason"]) == ("belongs", "High", "Read the report", "Read the report")
    assert lab.call("GET", at(state))["ratings"]["points_open"] == 0
    lab.call("POST", f"{at(state)}/ratings/GHS/correction", {"rating": "Low", "reason": "Undone"})
    row = next(r for r in lab.call("GET", f"{at(state)}/ratings") if r["company_id"] == "GHS")
    assert (row["decision"], row["rating"], row["correction"]) == ("open", "Low", None)
    assert lab.call("GET", at(state))["ratings"]["points_open"] == 1


def test_a_person_who_decided_first_keeps_the_decision_when_a_correction_is_undone(lab):
    state = the_run(lab)
    lab.call("POST", f"{at(state)}/companies/GHS/assignment", {"decision": "belongs"})
    lab.call("POST", f"{at(state)}/ratings/GHS/correction", {"rating": "High", "reason": "Bigger"})
    lab.call("POST", f"{at(state)}/ratings/GHS/correction", {"rating": "Low", "reason": "Undone"})
    row = next(r for r in lab.call("GET", f"{at(state)}/ratings") if r["company_id"] == "GHS")
    assert (row["decision"], row["rating"]) == ("belongs", "Low")


def test_an_open_company_cannot_be_corrected_to_none(lab):  # AC-97
    state = the_run(lab)
    assert lab.call("POST", f"{at(state)}/ratings/GHS/correction", {"rating": "None", "reason": "No"}, 422)["detail"] == "Reject the company instead."
    row = next(r for r in lab.call("GET", f"{at(state)}/ratings") if r["company_id"] == "GHS")
    assert (row["decision"], row["correction"]) == ("open", None)


def test_an_approval_does_not_come_back_when_a_correction_is_undone(lab):  # AC-91
    state = the_run(lab)
    approve(lab, state, "NEL")
    lab.call("POST", f"{at(state)}/ratings/NEL/correction", {"rating": "Low", "reason": "Smaller", "non_public": False})
    lab.call("POST", f"{at(state)}/ratings/NEL/correction", {"rating": "High", "reason": "Undone", "non_public": False})
    assert groups(lab, state)["in_theme"] == ["NEL"]
    assert all(c["approved_by"] is None for g in lab.call("GET", f"{at(state)}/clear") for c in g["companies"] if c["company_id"] == "NEL")


def test_an_approval_does_not_come_back_when_a_decision_is_undone(lab):
    state = the_run(lab)
    approve(lab, state, "NEL")
    lab.call("POST", f"{at(state)}/companies/NEL/assignment", {"decision": "left_out"}, status=409)  # the run was sure: nothing to decide
    approve(lab, state, "NEL", approved=False)
    lab.call("POST", f"{at(state)}/ratings/NEL/correction", {"rating": "Low", "reason": "Smaller", "non_public": False})
    approve(lab, state, "SUN")
    lab.call("POST", f"{at(state)}/ratings/SUN/correction", {"rating": "Low", "reason": "A link", "non_public": False})
    lab.call("POST", f"{at(state)}/ratings/SUN/correction", {"rating": "None", "reason": "Undone", "non_public": False})
    assert next(c for g in lab.call("GET", f"{at(state)}/clear") for c in g["companies"] if c["company_id"] == "SUN")["approved_by"] is None


def test_a_group_shows_the_name_of_who_approved(lab):  # AC-105
    state = the_run(lab)
    approve(lab, state, "NEL")
    assert next(c for g in lab.call("GET", f"{at(state)}/clear") for c in g["companies"] if c["company_id"] == "NEL")["approved_by"] == ANA.name


def test_a_company_without_a_report_that_was_left_out_stands_under_the_filters(lab, monkeypatch):  # AC-111
    from tests import test_theme_builder_api as api

    monkeypatch.setattr(api, "REFS", SIX[:3])
    for ref in SIX[:2]:
        store_document(lab.dsn, ref.company_id, "Annual report 2025")  # C has none
    state = lab.approved_theme()
    lab.call("PUT", f"{at(state)}/companies", {"source_id": "index:H2", "without_report": "leave_out"})
    lab.call("POST", f"{at(state)}/companies/apply")
    lab.finished_run(state, {"A": ("pure_play", False), "B": ("none", False)})
    stopped = {c["company_id"]: (c["stopped_at"], c["reason"]) for c in lab.call("GET", f"{at(state)}/stages")["companies"] if c["stopped_at"] == "filters"}
    assert stopped == {"C": ("filters", "no_report")}


def test_a_company_a_person_left_out_keeps_the_level_ARP_proposed(lab):  # AC-101
    state = the_run(lab)
    open_row = next(r for r in lab.call("GET", f"{at(state)}/ratings") if r["company_id"] == "GHS")
    assert (open_row["decision"], open_row["rating"], open_row["proposed"]) == ("open", "Low", "Low")  # nobody decided yet: the proposal is the level
    lab.call("POST", f"{at(state)}/companies/GHS/assignment", {"decision": "left_out"})
    row = next(r for r in lab.call("GET", f"{at(state)}/ratings") if r["company_id"] == "GHS")
    assert (row["decision"], row["rating"], row["proposed"]) == ("left_out", "None", "Low")
    assert next(r for r in lab.call("GET", f"{at(state)}/ratings") if r["company_id"] == "NEL")["proposed"] is None
