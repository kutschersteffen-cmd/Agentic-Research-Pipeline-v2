"""Spec voice-influence, slice 1: the facts of a goal and the routes, on Postgres."""

from __future__ import annotations

import csv
import io
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import event, text

from arp.db.engine import get_engine
from arp.domains.stewardiq.reporting import layer_a, layer_b
from arp.domains.stewardiq.semantic import PostgresStewardshipSource
from tests.test_company_stewardship import _insert
from tests.test_engagement_list import MONITOR, VIEWER, desk, x, y  # noqa: F401
from tests.test_stewardiq_war_room import _sql, client, db, needs_pg  # noqa: F401

pytestmark = needs_pg
VOICE = "/api/engagement/desk/voice"
DAY_0 = datetime.now(UTC).date() - timedelta(days=1000)
REASON = {"kind": "reason", "text": "Material risk", "source": "Memo, page 2"}
TARGET = {"kind": "request", "request": "set_target", "terms": ["target"]}
VALUE = {"kind": "added_value", "value": "Benchmark", "source": "Peer comparison"}


def day(n: int) -> str:
    return (DAY_0 + timedelta(days=n)).isoformat()


def change(n: int, **more) -> dict:
    return {"kind": "change", "proven": 1, "total": 1, "document": "Press release", "date": day(n), "source": "https://example.org", **more}


@pytest.fixture
def api(desk, client):  # noqa: F811
    def call(method: str, path: str = "", status: int = 200, user=MONITOR, **body):
        r = client.request(method, f"{VOICE}{path}", headers=user, **({"json": body} if body else {}))
        assert r.status_code == status, r.text
        return r.json()

    return call


class OneGoal:
    def __init__(self, api, client, company: str, theme: str = "transition") -> None:  # noqa: F811
        self.api, self.client, self.company = api, client, company
        self.engagement = self.post("/api/engagement/desk/engagements", company_uuid=company, purpose="change", theme_id=theme, lead="L",
                                    goal="Publish a target for 2030", until="2030-01-31")["engagement_id"]
        self.id = next(g["objective_id"] for g in api("GET")["goals"] if g["engagement_id"] == self.engagement)

    def post(self, path: str, **body):
        r = self.client.post(path, headers=MONITOR, json=body)
        assert r.status_code < 300, r.text
        return r.json()

    def contact(self, n: int, kind: str = "meeting", **more) -> str:
        self.post(f"/api/engagement/companies/{self.company}/contacts", engagement_id=self.engagement, kind=kind, date=day(n), title="T", summary="S",
                  **more)
        return next(r["id"] for r in reversed(self.rows()) if r["kind"] == "contact" and r["day"] == day(n))

    def see(self) -> dict:
        return self.api("GET", f"/{self.id}")

    def rows(self) -> list[dict]:
        return self.see()["linked"] + self.see()["not_linked"]

    def add(self, *records: dict) -> dict:
        for record in records:
            seen = self.act("POST", "/records", **record)
        return seen

    def act(self, method: str, path: str, status: int = 200, **body) -> dict:
        return self.api(method, f"/{self.id}{path}", status, **{"version": self.see()["version"], **body})

    def test(self, test_id: str) -> str:
        return next(t["state"] for t in self.see()["tests"] if t["id"] == test_id)


@pytest.fixture
def goal(db, api, client, x):  # noqa: F811
    return OneGoal(api, client, x)


@pytest.fixture
def g3(goal):
    for n in (0, 10, 20):
        goal.contact(n)
    goal.add(REASON, VALUE, TARGET, change(60))
    return goal


def test_nothing_is_certain_without_a_record(goal):  # AC-1
    seen = goal.see()
    assert (seen["level"], seen["voice_class"], seen["missing"], seen["version"]) == (None, None, "Reason is not recorded", 0)
    assert (goal.test("1.1"), goal.test("1.2")) == ("no_data", "no_data")


@pytest.mark.parametrize(("asked", "level", "state"), [(None, None, "no_data"), (False, None, "no"), (True, "1", "yes")])
def test_a_letter_counts_when_it_asks_for_an_answer(goal, asked, level, state):  # AC-2 to AC-4
    goal.contact(0, "letter", **({} if asked is None else {"answer_requested": asked}))
    seen = goal.add(REASON)
    assert (seen["level"], goal.test("1.3")) == (level, state)


def test_the_record_leads_to_level_and_class(g3):  # AC-13, AC-24, AC-29, AC-30
    seen = g3.see()
    assert (seen["level"], seen["level_name"], seen["voice_class"], seen["goal_type"]) == ("3", "3 Probable", "Contributory", "Strategic")
    record = next(r for r in seen["records"] if r["kind"] == "change")
    out = g3.act("POST", f"/records/{record['id']}/exclude", reason="Wrong year")
    kept = next(r for r in out["records"] if r["id"] == record["id"])
    assert (out["level"], kept["excluded"]["reason"], kept["excluded"]["by"], kept["proven"]) == ("2", "Wrong year", record["by"], 1)
    g3.act("POST", f"/records/{record['id']}/exclude", 409, reason="Again")
    assert g3.act("POST", f"/records/{record['id']}/restore")["level"] == "3"
    g3.act("POST", f"/records/{record['id']}/restore", 409)
    request = next(r for r in seen["records"] if r["kind"] == "request")
    out = g3.act("POST", f"/records/{request['id']}/exclude", reason="W")
    assert (out["level"], out["voice_class"], out["goal_type"], out["missing"]) == ("3", None, None, "Request of the goal")


def test_one_record_of_a_kind_is_in_use(g3):  # AC-31, AC-73
    first = next(r["id"] for r in g3.see()["records"] if r["kind"] == "change")
    assert g3.act("POST", "/records", 409, **change(61))["detail"] == "Exclude the stored record first."
    g3.act("POST", f"/records/{first}/exclude", reason="W")
    g3.add(change(61))
    assert g3.act("POST", f"/records/{first}/restore", 409)["detail"] == "Exclude the stored record first."


def test_what_is_refused_stores_nothing(goal, api):  # AC-32 to AC-35
    goal.add(REASON)
    assert goal.act("POST", "/records", 409, **{**TARGET, "version": 0})["detail"] == "Someone else changed this. Reload and try again."
    assert goal.act("POST", "/records", 422, **{**TARGET, "terms": ["safety"]})["detail"] == "This term is not in the goal."
    tomorrow = (datetime.now(UTC).date() + timedelta(days=1)).isoformat()
    for wrong in (change(0, date=tomorrow), change(0, proven=2), change(0, proven=0), change(0, source=" "), {**TARGET, "terms": ["the"]},
                  change(0, date=0), change(0, date="1704067200"), change(0, date=f"{day(0)}T00:00:00")):
        goal.act("POST", "/records", 422, **wrong)
    api("POST", f"/{goal.id}/records", 403, VIEWER, version=1, **VALUE)
    assert goal.see()["version"] == 1
    assert goal.act("POST", "/records/vr_none/exclude", 404, reason="W")["detail"] == "Record not found"
    api("GET", "/none", 404)


def test_a_contact_of_two_goals_is_linked_by_a_person(db, goal, api):  # noqa: F811  # AC-25, AC-26, AC-77
    link = goal.contact(0)
    assert goal.act("PUT", f"/links/{link}", 422, linked=False)["detail"] == "Exclude it instead."
    _insert(db, "stw_objectives", objective_id="second", engagement_id=goal.engagement, description="Second", status="in_progress")
    assert [r["id"] for r in goal.see()["not_linked"]] == [link]
    assert goal.test("1.2") == "no_data"
    goal.act("POST", f"/links/{link}/exclude", 422, reason="W")
    seen = goal.act("PUT", f"/links/{link}", linked=True, level="Board / Chair", about_obstacle=True)
    assert [(r["id"], r["level"], r["about_obstacle"], r["by_itself"]) for r in seen["linked"]] == [(link, "Board / Chair", True, False)]
    assert (goal.test("1.2"), next(t["state"] for t in api("GET", "/second")["tests"] if t["id"] == "1.2")) == ("yes", "no_data")
    assert goal.act("PUT", f"/links/{link}", linked=True, started_by="us")["linked"][0]["level"] == "Board / Chair"
    goal.act("POST", f"/links/{link}/exclude", reason="W")
    goal.act("PUT", f"/links/{link}", 409, linked=False)  # the exclusion stays
    goal.act("POST", f"/links/{link}/restore")
    assert goal.act("PUT", f"/links/{link}", linked=False)["linked"] == []
    goal.act("PUT", f"/links/{link}", 422, linked=False)


def test_a_row_of_another_goal_stays_there(db, goal):  # noqa: F811
    _insert(db, "stw_objectives", objective_id="second", engagement_id=goal.engagement, description="Second", status="in_progress")
    _insert(db, "stw_activities", activity_id="a1", engagement_id=goal.engagement, objective_id="second", type="meeting", occurred_at=f"{day(0)}T00:00:00Z")
    assert goal.rows() == []
    assert goal.act("PUT", "/links/contact:a1", 422, linked=True)["detail"] == "This belongs to another goal."
    goal.act("PUT", "/links/contact:none", 404, linked=True)


def test_an_excluded_contact_counts_again_once_restored(goal):
    link = goal.contact(0)
    assert goal.add(REASON)["level"] == "1"
    seen = goal.act("POST", f"/links/{link}/exclude", reason="Another company")
    assert (seen["level"], seen["linked"][0]["excluded"]["reason"]) == (None, "Another company")
    goal.act("POST", f"/links/{link}/exclude", 409, reason="W")
    assert goal.act("POST", f"/links/{link}/restore")["level"] == "1"
    goal.act("POST", f"/links/{link}/restore", 409)


@pytest.mark.parametrize("row", [
    {"type": "call", "channel": "PM Voice Capture"}, {"type": "call", "channel": "Other"},
    {"type": "other", "channel": "Formal Letter", "workflow_status": "draft"}])
def test_a_note_or_an_unsent_draft_is_never_a_contact(db, goal, row):  # noqa: F811  # AC-27, AC-28
    _insert(db, "stw_activities", activity_id="a1", engagement_id=goal.engagement, occurred_at=f"{day(0)}T00:00:00Z", **row)
    found = goal.see()["not_linked"][0]
    assert goal.act("PUT", "/links/contact:a1", 422, linked=True)["detail"] == found["why_not"]
    assert goal.test("1.2") == "no_data"


def test_a_contact_without_a_kind_gets_one(db, goal):  # noqa: F811
    _insert(db, "stw_activities", activity_id="a1", engagement_id=goal.engagement, occurred_at=f"{day(0)}T00:00:00Z", type="other")
    assert (goal.test("1.2"), goal.see()["linked"][0]["type"]) == ("no_data", None)
    assert goal.act("PUT", "/links/contact:a1", 422, linked=True)["detail"] == "Choose the kind of contact."
    goal.act("PUT", "/links/contact:a1", linked=True, type="Board Call")
    assert goal.act("PUT", "/links/contact:a1", linked=True, type=None, level="Other")["linked"][0]["type"] == "Board Call"
    assert goal.test("1.2") == "yes"
    logged = goal.contact(1)
    goal.act("PUT", f"/links/{logged}", 422, linked=True, type="Board Call")


def test_a_promise_and_an_escalation_are_linked_without_details(db, goal):  # noqa: F811
    goal.contact(0, promise={"text": "P"})
    goal.post(f"/api/engagement/desk/engagements/{goal.engagement}/escalate", step="escalation_to_chair", reason="R")
    promise, stage = (next(r for r in goal.see()["linked"] if r["kind"] == kind) for kind in ("promise", "escalation"))
    assert (promise["title"], stage["id"], stage["title"]) == ("P", "escalation:escalation_to_chair", "Escalation to Chair")
    goal.act("PUT", f"/links/{promise['id']}", 422, linked=True, started_by="us")
    _sql(db, "UPDATE stw_commitments SET status = 'verified'")
    assert (goal.test("3.1"), goal.test("3.2")) == ("yes", "no_data")
    goal.act("POST", f"/links/{promise['id']}/exclude", reason="W")
    assert goal.test("3.1") == "no"


def test_the_details_of_log_contact_and_a_promise_make_4a(g3):  # AC-14, AC-16
    g3.contact(5, level="Board / Chair", started_by="company", promise={"text": "P"})
    seen = g3.see()
    assert (seen["level"], seen["voice_class"], [c["state"] for c in seen["clues"]]) == ("4A", "Transformation", ["yes", "yes", "no", "yes", "yes"])
    value = next(r["id"] for r in seen["records"] if r["kind"] == "added_value")
    out = g3.act("POST", f"/records/{value}/exclude", reason="W")
    assert (out["level"], out["missing"]) == ("3", "Our added value is not recorded")


def test_not_recorded_stands_over_the_contact_log(g3):
    contact = g3.contact(5, level="Board / Chair", started_by="company")

    def put(**details):
        seen = g3.act("PUT", f"/links/{contact}", linked=True, **details)
        row = next(r for r in seen["linked"] if r["id"] == contact)
        return row["level"], row["started_by"], [c["state"] == "yes" for c in seen["clues"][1:4:2]]

    assert put(level=None) == (None, "company", [False, True])
    assert put(started_by=None) == (None, None, [False, False])
    assert put(level="Other") == ("Other", None, [False, False])


def test_a_wrong_kind_is_chosen_anew_after_unlinking(db, goal):  # noqa: F811
    OneGoal.contact(goal, 0)
    _insert(db, "stw_activities", activity_id="a1", engagement_id=goal.engagement, occurred_at=f"{day(3)}T00:00:00Z", type="other")
    _insert(db, "stw_objectives", objective_id="o2", engagement_id=goal.engagement, description="Second")
    goal.act("PUT", "/links/contact:a1", linked=True, type="AGM Question", level="Other")
    seen = goal.act("PUT", "/links/contact:a1", linked=False)
    row = next(r for r in seen["not_linked"] if r["id"] == "contact:a1")
    assert (row["type"], row["level"]) == (None, "Other")


def _joint(dsn: str, role: str) -> None:
    _sql(dsn, "UPDATE stw_engagements SET collaboration_mode = 'Collaborative', coalition_name = 'Clean Steel', coalition_role = :r", r=role)


def test_in_a_joint_engagement_our_people_make_the_role(db, g3):  # noqa: F811  # AC-21, AC-22
    _joint(db, "Active Participant")
    seen = g3.see()
    assert (seen["role"], seen["level"], seen["voice_class"], g3.test("4.1")) == ("passive", "3", "Signal", "no")
    for n in (1, 2, 3):
        g3.contact(n, our_side="A. Person", level="Board / Chair", promise={"text": "P"})
    seen = g3.see()
    assert (seen["role"], seen["level"], seen["voice_class"]) == ("active", "4A", "Contributory")


def test_the_lead_needs_a_document(db, goal):  # noqa: F811
    _joint(db, "Lead Engager")
    assert goal.see()["role"] == "passive"
    assert goal.add({"kind": "role", "document": "Coalition list", "date": day(0), "source": "S"})["role"] == "lead"


def test_a_company_document_that_names_us(db, g3, client):  # noqa: F811  # AC-19, AC-20, AC-75
    _sql(db, "UPDATE stw_engagements SET coalition_name = 'Example House'")  # the desk keeps the other investors there
    quote = {"kind": "recognition", "document": "Press release", "date": day(70), "source": "S"}
    seen = g3.add({**quote, "quote": "We thank Example\nHouse for its work on our target."})
    assert (seen["level"], g3.test("5.2")) == ("3", "no_data")
    settings = client.get("/api/engagement/desk/settings", headers=MONITOR).json()
    assert settings["our_names"] == []
    for names, status in ((["ab"], 422), (["Name"] * 11, 422), (["Example House"], 200)):
        assert client.put("/api/engagement/desk/settings", headers=MONITOR, json={**settings, "our_names": names}).status_code == status
    assert (g3.see()["level"], g3.see()["level_name"]) == ("5", "5 Recognised")
    without = {"version": 1, **{k: v for k, v in settings.items() if k not in ("version", "our_names")}}
    assert client.put("/api/engagement/desk/settings", headers=MONITOR, json=without).json()["our_names"] == ["Example House"]


@pytest.mark.parametrize(("result", "state", "missing"), [
    ("reached", "no_data", "Proof of the result is not recorded"), ("not_reached", "no", None)])
def test_a_closed_goal_without_proof(goal, result, state, missing):  # AC-37 to AC-39
    goal.contact(0)
    goal.contact(10)
    before = goal.add(REASON)
    goal.post(f"/api/engagement/desk/engagements/{goal.engagement}/close", result=result, what_changed="W", evidence="E", our_part="not_known")
    seen = goal.see()
    assert (before["reportable"], before["open"], seen["reportable"], seen["open"]) == (False, True, True, False)
    assert (before["level"], seen["level"], goal.test("3.1"), seen["missing"]) == ("2", "2", state, missing)


def test_the_list_and_the_file_show_every_goal(db, g3, api, client, y):  # noqa: F811  # AC-40, AC-41
    other = OneGoal(api, client, y, "ai")
    _sql(db, "UPDATE stw_objectives SET description = '=1+1' WHERE objective_id = :o", o=other.id)
    out = api("GET")
    assert [g["objective_id"] for g in out["goals"]] == [g3.id, other.id]
    assert out["goals"][0] == {k: v for k, v in g3.see().items() if k in out["goals"][0]}
    assert (out["rule"], len(out["requests"])) == ({"clues_needed": 3, "company_clues_needed": 1, "min_days": 30, "max_days": 730}, 15)
    file = client.get(f"{VOICE}/file", headers=VIEWER)
    assert file.headers["content-type"].startswith("text/csv")
    rows = list(csv.reader(io.StringIO(file.text)))
    assert ",".join(rows[0]) == "Company,Goal,Theme,Goal type,Role,Level,Class,Request,Follow-up,Outcome,Clues,Obstacle,Recognised,Missing,Open"
    assert rows[1][3:12] == ["Strategic", "Bilateral", "3 Probable", "Contributory", "yes", "yes", "yes", "no", "no"]
    assert (rows[2][1], rows[2][5], rows[2][-1]) == ("'=1+1", "", "yes")


def test_a_long_list_takes_few_statements(db, goal, api):  # noqa: F811  # AC-42
    _sql(db, """INSERT INTO stw_engagements (source, engagement_id, company_id) SELECT 'test', 'e' || n, company_id
                FROM generate_series(1, 1000) n, (SELECT company_id FROM stw_companies LIMIT 1) c""")
    _sql(db, "INSERT INTO stw_objectives (source, objective_id, engagement_id, description) SELECT 'test', 'o' || n, 'e' || n, 'G' FROM generate_series(1, 1000) n")
    _sql(db, """INSERT INTO stw_activities (source, activity_id, engagement_id, type, occurred_at)
                SELECT 'test', 'a' || n || '_' || k, 'e' || n, 'meeting', now() FROM generate_series(1, 1000) n, generate_series(1, 3) k""")
    seen: list[str] = []
    engine = get_engine(db)

    def listener(conn, cursor, statement, *_):
        seen.append(statement)

    event.listen(engine, "before_cursor_execute", listener)
    try:
        assert len(api("GET")["goals"]) == 1001
    finally:
        event.remove(engine, "before_cursor_execute", listener)
    assert 0 < len(seen) <= 15


@pytest.fixture
def ledger(desk, client):  # noqa: F811
    def row(objective_id: str, audience: str = "external") -> dict:
        rows = client.get(f"/api/stewardship/reporting/layer-a?audience={audience}", headers=MONITOR).json()["rows"]
        return next(r for r in rows if r["objective_id"] == objective_id)

    return row


def _end(dsn: str, goal: OneGoal, result: str | None = None) -> None:
    _sql(dsn, "UPDATE stw_objectives SET status = 'closed', closed_at = now(), result = :r WHERE objective_id = :o", r=result, o=goal.id)


def _score(dsn: str, goal: OneGoal, level: int, goal_type: str, role: str = "N/A (Individual)") -> None:
    """A stored assessment, validated by a second person from level 3 on."""
    mode = "Individual" if role == "N/A (Individual)" else "Collaborative"
    _sql(dsn, "UPDATE stw_engagements SET collaboration_mode = :m, coalition_role = :r", m=mode, r=role)
    _sql(dsn, "UPDATE stw_objectives SET ambition_level = :t", t=goal_type)
    status, validator = ("Approved", "B") if level >= 3 else ("Not Required", None)
    _sql(dsn, "INSERT INTO stw_evidence_assessments (assessment_id, engagement_id, objective_id, assessment_date, influence_level, influence_rationale, "
              "assessed_by, validation_status, validator_name, investor_described_outputs, verifiable_outcomes, external_confounders, "
              "supporting_artifact_ref) VALUES ('as1', :e, :o, :d, :l, 'Stored', 'A', :s, :v, 'O', 'V', 'C', 'R')",
         e=goal.engagement, o=goal.id, d=day(70), l=level, s=status, v=validator)


@pytest.mark.parametrize(("level", "goal_type", "role", "voice_class"), [
    (1, "Strategic", "N/A (Individual)", "N/A (No influence)"), (2, "Strategic", "N/A (Individual)", "Signal"),
    (2, "Strategic", "Passive Signatory", "Signal"), (3, "Transparency", "N/A (Individual)", "Signal"),
    (3, "Operational", "N/A (Individual)", "Contributory"), (4, "Transparency", "N/A (Individual)", "Contributory"),
    (4, "Strategic", "Active Participant", "Contributory"), (4, "Strategic", "N/A (Individual)", "Transformation")])
def test_a_stored_level_reads_by_the_fir_grid(db, goal, level, goal_type, role, voice_class):  # noqa: F811  # AC-51, AC-52
    """The views do not change; the ledger no longer shows a stored level of a goal that is open or has no level by the rule."""
    _score(db, goal, level, goal_type, role)
    with get_engine(db).connect() as conn:
        row = conn.execute(text("SELECT derived_voice_category, reportable_influence_level, voice_derivation_formula "
                                "FROM v_voice_layer_a_external WHERE objective_id = :o"), {"o": goal.id}).mappings().one()
    assert (row["derived_voice_category"], row["reportable_influence_level"]) == (voice_class, level)
    assert row["voice_derivation_formula"].endswith(f"-> {voice_class}")


@pytest.mark.parametrize(("result", "status"), [
    ("achieved", "Closed - Achieved"), ("partially_achieved", "Closed - Partially Achieved"), ("not_achieved", "Closed - Unachieved"),
    (None, "Closed - Achieved")])
def test_a_closed_goal_reads_by_its_result(db, goal, ledger, result, status):  # noqa: F811  # AC-53
    _end(db, goal, result)
    assert ledger(goal.id)["objective_status"] == status


def test_the_export_takes_an_ended_goal_from_the_rule(db, g3, ledger):  # noqa: F811  # AC-54, AC-55, AC-72
    seen = ledger(g3.id)
    assert (seen["reporting_gate_status"], seen["reportable_influence_level"]) == ("IN PROGRESS - UNSCORED", None)
    _end(db, g3, "achieved")
    row = ledger(g3.id)
    expected = {
        "reportable_influence_level": 3, "derived_voice_category": "Contributory", "ambition_level": "Strategic", "reporting_gate_status": "REPORTABLE",
        "validation_status": "Not Required", "max_allowed_influence_cap": 5, "role_cap_check_pass": True,
        "influence_rationale": "Worked out by the VOICE rule: level 3 Probable.", "voice_derivation_formula": "VOICE rule: 3 Probable, Strategic, Bilateral"}
    assert {k: row[k] for k in expected} == expected
    semantic = PostgresStewardshipSource(db).voice_ledger(None)["rows"]
    assert [(r["reportable_influence_level"], r["derived_voice_category"]) for r in semantic] == [(3, "Contributory")]


def test_the_draft_gives_the_reason_of_the_rule(db, g3):  # noqa: F811  # AC-54
    def draft() -> str:
        return layer_b.build_markdown(layer_a.ledger(db)["rows"], "fir_voice", layer_b.DEFAULT_TOGGLES)

    assert "outputs: Not yet assessed;" in draft()
    _end(db, g3, "achieved")
    assert ("outputs: Not recorded; outcomes: Not recorded; confounders: Not recorded; "
            "rationale: Worked out by the VOICE rule: level 3 Probable.") in draft()


def test_the_draft_leaves_out_what_was_stored_for_an_open_goal(db, g3):  # noqa: F811  # AC-19, AC-23
    _score(db, g3, 4, "Strategic")
    draft = layer_b.build_markdown(layer_a.ledger(db)["rows"], "fir_voice", layer_b.DEFAULT_TOGGLES)
    assert "outputs: Not yet assessed;" in draft and "Stored" not in draft
    _end(db, g3, "achieved")
    draft = layer_b.build_markdown(layer_a.ledger(db)["rows"], "fir_voice", layer_b.DEFAULT_TOGGLES)
    assert "outputs: O; outcomes: V; confounders: C; rationale: Worked out by the VOICE rule: level 3 Probable." in draft
    assert "Stored" not in draft  # the evidence of the stored assessment stays, its level and rationale do not


def test_the_export_waits_for_the_goal_type(db, g3, ledger):  # noqa: F811  # AC-71
    request = next(r["id"] for r in g3.see()["records"] if r["kind"] == "request")
    g3.act("POST", f"/records/{request}/exclude", reason="W")
    _end(db, g3)
    row = ledger(g3.id)
    assert (row["reportable_influence_level"], row["derived_voice_category"], row["ambition_level"]) == (3, "Pending Assessment", None)


def _stored(dsn: str) -> list[tuple]:
    with get_engine(dsn).connect() as conn:
        return [tuple(r) for r in conn.execute(text(
            "SELECT assessment_id, influence_level, validation_status, validator_name, influence_rationale "
            "FROM stw_evidence_assessments ORDER BY assessment_id"))]


NO_LEVEL = {"reportable_influence_level": None, "derived_voice_category": "Pending Assessment", "validation_status": "Unscored",
            "role_cap_check_pass": True, "voice_derivation_formula": None}


def test_a_closed_goal_takes_the_level_of_the_rule_not_the_stored_one(db, g3, ledger):  # noqa: F811  # AC-18, AC-25
    _score(db, g3, 2, "Strategic")
    _end(db, g3, "achieved")
    before = _stored(db)
    row = ledger(g3.id)
    assert (row["reportable_influence_level"], row["reporting_gate_status"]) == (3, "REPORTABLE")
    assert row["influence_rationale"] == "Worked out by the VOICE rule: level 3 Probable."
    assert _stored(db) == before == [("as1", 2, "Not Required", None, "Stored")]


@pytest.mark.parametrize("audience", ["external", "internal_audit"])
def test_a_goal_that_is_still_open_has_no_level_in_the_file(db, g3, ledger, audience):  # noqa: F811  # AC-19, AC-20, AC-25
    _score(db, g3, 4, "Strategic")
    before = _stored(db)
    row = ledger(g3.id, audience)
    assert row["reporting_gate_status"] == "IN PROGRESS - GOAL OPEN"
    assert {k: row[k] for k in NO_LEVEL} == NO_LEVEL
    assert row["influence_rationale"] == "The goal is still open. Its level goes into the file once it is closed."
    assert (row["assessed_by"], row["validator_name"]) == ("A", "B")  # the other columns stay
    if audience == "internal_audit":
        assert row["proposed_influence_level"] == 4
    assert _stored(db) == before


def test_a_closed_goal_without_a_level_by_the_rule_is_unscored(db, goal, ledger):  # noqa: F811  # AC-21
    _score(db, goal, 3, "Strategic")
    _end(db, goal, "achieved")
    row = ledger(goal.id)
    assert row["reporting_gate_status"] == "IN PROGRESS - UNSCORED"
    assert {k: row[k] for k in NO_LEVEL} == NO_LEVEL and row["influence_rationale"] is None


def test_an_assessment_that_waits_for_a_second_person_stays_held(db, g3, ledger):  # noqa: F811  # AC-22
    _score(db, g3, 3, "Strategic")
    _sql(db, "UPDATE stw_evidence_assessments SET validation_status = 'Pending Review', validator_name = NULL")
    row = ledger(g3.id)
    assert row["reporting_gate_status"] == "HELD - PENDING VALIDATION"
    assert row["influence_rationale"] == "Held pending four-eyes validation"


def test_the_file_and_the_semantic_api_say_the_same(db, client, g3):  # noqa: F811  # AC-23
    _score(db, g3, 4, "Strategic")
    csv_rows = list(csv.DictReader(io.StringIO(client.get("/api/stewardship/reporting/layer-a.csv", headers=MONITOR).text)))
    assert [(r["reporting_gate_status"], r["reportable_influence_level"]) for r in csv_rows] == [("IN PROGRESS - GOAL OPEN", "")]
    open_row = PostgresStewardshipSource(db).voice_ledger(None)["rows"][0]
    assert open_row["reporting_gate_status"] == "IN PROGRESS - GOAL OPEN"
    assert open_row["latest_assessment"]["influence_level"] is None  # clients get no level for an open goal
    _end(db, g3, "achieved")
    from_rule = PostgresStewardshipSource(db).voice_ledger(None)["rows"][0]
    assert (from_rule["reportable_influence_level"], from_rule["latest_assessment"]) == (3, None)
    internal = PostgresStewardshipSource(db).voice_ledger(None, audience="internal_audit")["rows"][0]
    assert internal["latest_assessment"]["influence_level"] == 4


def test_a_case_study_shows_the_level_of_the_rule(db, g3, client):  # noqa: F811
    company = _sql(db, "SELECT company_id FROM stw_engagements WHERE engagement_id = :e", e=g3.engagement)
    url = f"/api/stewardship/case-studies/{company}/{g3.engagement}"

    def result() -> str:
        r = client.get(url, headers=MONITOR)
        assert r.status_code == 200, r.text
        return r.json()["named"]["content"]["result"]

    _score(db, g3, 2, "Strategic")
    assert "Influence level" not in result()  # the goal is open
    _end(db, g3, "achieved")
    assert g3.see()["level"] == "3" and "Influence level 3." in result()
    record = next(r for r in g3.see()["records"] if r["kind"] == "reason")
    g3.act("POST", f"/records/{record['id']}/exclude", reason="Wrong")
    assert g3.see()["level"] is None and "Influence level" not in result()
    kept = client.get(f"/api/engagement/desk/case-studies/{g3.engagement}/versions", headers=MONITOR).json()
    assert kept[-1]["cause"] == "Influence level changed" != kept[-2]["cause"]
