"""stewardiq-stewardos slice 4: numeric rule check, preview of a guideline change, audit events, CSV and significant
votes, provider list. Uses the F-meeting, F-facts and F-filed of test_stewardship_voting_api."""

# ruff: noqa: F811  (the fixtures are imported from test_stewardship_voting_api and used by name)
from __future__ import annotations

import csv
import io

import pytest
from sqlalchemy import text

from tests.test_stewardship_voting_api import (  # noqa: F401
    BASE,
    DSN,
    _as,
    act,
    db,
    evaluated,
    head_db,
    one,
)

pytestmark = pytest.mark.skipif(not DSN, reason="ARP_TEST_POSTGRES_DSN not set -- opt-in Postgres integration test")


def get(path, user="viewer1"):
    return _as(user).get(f"{BASE}/{path}")


def draft(**limits):
    """The bundled draft with these parameters changed."""
    content = _as("viewer1").get("/api/stewardship/policies/voting_guidelines").json()["active"]
    for p in content["positions"]:
        p["parameters"].update({k: v for k, v in limits.items() if k in p["parameters"]})
    return content


def test_rule_check(db):  # AC-63a, AC-63b
    r = get("rule-check?issue_id=board.independence&value=45").json()
    assert r == {"issue_id": "board.independence", "parameter": "min_independent_pct", "limit": 50, "fires": True}
    assert get("rule-check?issue_id=board.independence&value=55").json()["fires"] is False
    r = get("rule-check?issue_id=pay.say_on_pay&value=1")
    assert (r.status_code, r.json()["detail"]) == (422, "No numeric check for 'pay.say_on_pay'")
    dissent = get("rule-check?issue_id=board.responsiveness&value=90").json()  # fires when 100 - value > limit
    assert dissent["fires"] is (dissent["limit"] < 100 - 90)


def test_preview_lists_flipped_items(db, evaluated):  # AC-44a, AC-44b
    post = lambda content, user="analyst1": _as(user).post(f"{BASE}/preview", json={"content": content})  # noqa: E731
    same = post(draft(min_attendance_pct=65)).json()
    assert all(c["item_id"] != "M1-2" for c in same["changed"])
    flipped = post(draft(min_attendance_pct=65, max_mandates_non_executive=6)).json()
    assert {"item_id": "M1-2", "from": "against", "to": "for", "description": "Elect Director Carl Dahl",
            "issue_ids": ["board.overboarding", "board.attendance"], "company_name": "Test Corp", "item_number": "2"} in flipped["changed"]  # fmt: skip
    assert len(flipped["changed"]) + flipped["unchanged"] == 7
    assert post({"positions": "x"}).status_code == 422
    assert post(draft(), "viewer1").status_code == 403


def test_audit_events_and_providers(db, evaluated):  # AC-64
    assert act("analyst1", 6, "override", direction="against", reason="x" * 25).status_code == 200
    assert act("approver2", 6, "approve").status_code == 200
    events = get("audit/events?limit=50").json()
    assert (events[0]["action"], events[0]["actor"]) == ("approve", "approver2")
    assert len(events) == one(db, "SELECT count(*) FROM vote_recommendation_events")
    assert [e["event_id"] for e in events] == sorted((e["event_id"] for e in events), reverse=True)
    assert get("audit/events?limit=2").json() == events[:2]
    assert get("providers").json() == []
    with db.begin() as conn:
        conn.execute(text("INSERT INTO vote_provider_recommendations (provider, item_id, recommendation, status, file, line) "
                          "VALUES ('ISS', 'M1-1', 'for', 'accepted', 't.csv', 2)"))  # fmt: skip
    assert get("providers").json() == ["ISS"]


def test_export_csv(db, evaluated):  # AC-49
    assert act("analyst1", 4, "approve").status_code in (200, 403)
    r = get("export.csv?meeting_id=M1")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    rows = list(csv.reader(io.StringIO(r.text)))
    assert rows[0] == ["company", "meeting_date", "item_number", "text", "management_recommendation", "policy_direction",
                       "final_direction", "status", "positions", "approved_by"]  # fmt: skip
    assert len(rows) == 8 and rows[1][:3] == ["Test Corp", "2025-05-14", "1"]
    by_number = {r[2]: r for r in rows[1:]}
    assert by_number["2"][8] == "board.overboarding;board.attendance"
    assert get("export.csv?meeting_id=NOPE").status_code == 404


def test_significant_votes(db, evaluated):  # AC-171, AC-172
    ids = lambda year="": {e["item_id"] for e in get(f"significant-votes.json{year}").json()}  # noqa: E731
    assert ids("?year=2025") == ids() and ids("?year=2024") == set()
    entry = get("significant-votes.json").json()[0]
    assert set(entry) == {"item_id", "company_name", "meeting_date", "item_number", "final_direction", "management_recommendation", "reason"}
    assert {"M1-1", "M1-2"} <= ids()
    assert act("analyst1", 6, "override", direction="against", reason="x" * 25).status_code == 200
    reasons = {e["item_id"]: e["reason"] for e in get("significant-votes.json").json()}
    assert reasons["M1-1"] == "against_management" and reasons["M1-6"] == "against_management"


def test_key_figures_inputs_after_a_freeze(db, evaluated):  # AC-169
    assert _as("analyst1").post(f"{BASE}/meetings/M1/freeze").status_code == 201
    assert {e["item_id"] for e in get("significant-votes.json").json()} == {"M1-1", "M1-2"}
    meetings = get("meetings").json()
    assert [(m["meeting_id"], m["open_items"]) for m in meetings] == [("M1", 7)]
    assert get("readiness").json()["meetings"] == 0


def test_preview_tenure_flips_the_auditor_item(db, evaluated):  # AC-177
    content = draft(max_auditor_tenure_years=10)
    resp = _as("analyst1").post(f"{BASE}/preview", json={"content": content})
    assert resp.status_code == 200, resp.text
    r = resp.json()
    assert [(c["item_id"], c["from"], c["to"], c["issue_ids"]) for c in r["changed"]] == [("M1-4", "for", "against", ["audit.auditor_tenure"])]


def test_csv_cells_that_look_like_formulas_are_quoted_and_no_management_view_is_not_significant(db, evaluated):
    with db.begin() as conn:
        conn.execute(text("UPDATE vote_items SET description = '=HYPERLINK(1)' WHERE item_id = 'M1-4'"))
        conn.execute(text("UPDATE vote_items SET management_recommendation = NULL WHERE item_id = 'M1-1'"))
    rows = {r[2]: r for r in csv.reader(io.StringIO(get("export.csv?meeting_id=M1").text))}
    assert rows["4"][3] == "'=HYPERLINK(1)"
    assert "M1-1" not in {e["item_id"] for e in get("significant-votes.json").json()}
    assert [m["open_recommendations"] for m in get("meetings").json()] == [7]


def test_preview_runs_a_version_with_rules(db, evaluated):  # voting-rules-engine slice 1: preview compares rules by rule_id
    from arp.stewardship import voting_rules

    resp = _as("analyst1").post(f"{BASE}/preview", json={"content": voting_rules.starter()})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert len(body["changed"]) + body["unchanged"] == 7
    assert all("engine.decision" not in c["issue_ids"] for c in body["changed"])
