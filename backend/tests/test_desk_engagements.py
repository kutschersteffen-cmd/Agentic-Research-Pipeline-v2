"""Spec engagement-desk, slice 2: engagements on the desk, their steps, escalation, joint work, promises and results."""

from __future__ import annotations

import io
from datetime import UTC, datetime, timedelta

import pytest
from docx import Document
from sqlalchemy import create_engine, text

from tests.test_company_stewardship import _insert
from tests.test_engagement_list import ANALYST, VIEWER, Y0, _add, _contact, desk, x, y  # noqa: F401
from tests.test_stewardiq_war_room import _engagement, client, db, needs_pg  # noqa: F401

DESK = "/api/engagement/desk/engagements"
GOAL = "Publish a target for 2030"
UNTIL = f"{Y0 + 1}-06-30"
TODAY = datetime.now(UTC).date()


@pytest.fixture
def call(desk, client):  # noqa: F811
    """Calls below `/engagements` as `monitor1` unless another user is named; gives the answer, checked for its status."""

    def run(method: str, path: str = "", status: int = 200, user=None, **body):
        headers = user or {"Authorization": "Bearer t_monitor1"}
        r = client.request(method, f"{DESK}{path}", headers=headers, **({"json": body} if body else {}))
        assert r.status_code == status, r.text
        return r.json()

    return run


@pytest.fixture
def one(call, x):  # noqa: F811
    """A started engagement on Transition; calls on it."""
    started = call("POST", status=201, company_uuid=x, purpose="change", goal=GOAL, theme_id="transition", until=UNTIL, lead="S. Lead")

    def run(method: str = "GET", path: str = "", status: int = 200, **body):
        return call(method, f"/{started['engagement_id']}{path}", status, **body)

    run.id = started["engagement_id"]
    return run


def _stored(dsn: str, engagement_id: str):
    with create_engine(dsn).connect() as conn:
        return conn.execute(text("SELECT * FROM stw_engagements WHERE engagement_id = :e"), {"e": engagement_id}).mappings().one()


def _promise(client, company: str, engagement_id: str, words: str, kind="call", on=TODAY) -> None:  # noqa: F811
    r = client.post(f"/api/engagement/companies/{company}/contacts", headers={"Authorization": "Bearer t_monitor1"}, json={
        "engagement_id": engagement_id, "kind": kind, "date": on.isoformat(), "title": "Talk", "summary": "S", "promise": {"text": words}})
    assert r.status_code == 201, r.text


def _date_of(page: dict, step: str):
    return next(s["date"] for s in page["steps"] if s["name"] == step)


@needs_pg
def test_starting_an_engagement(db, call, one, x):  # noqa: F811  # AC-26, 27
    page = one()
    assert (page["step"], page["goal"], page["theme_id"], page["theme"], page["lead"]) == ("Goal set", GOAL, "transition", "Transition", "S. Lead")
    assert (page["objective"]["target_date"], page["company_uuid"], page["simulated"]) == (UNTIL, x, False)
    assert _date_of(page, "Goal set") == TODAY.isoformat()
    again = call("POST", status=409, company_uuid=x, purpose="change", goal="G", theme_id="transition", until=UNTIL, lead="L")
    assert again == {"detail": "There is already an open engagement on Transition.", "engagement_id": one.id}
    assert [e["engagement_id"] for e in call("GET")["engagements"]] == [one.id]


@needs_pg
@pytest.mark.parametrize("missing", ["goal", "until", "lead"])
def test_a_goal_needs_its_parts(db, call, x, missing):  # noqa: F811
    body = {"company_uuid": x, "purpose": "change", "goal": GOAL, "theme_id": "ai", "until": UNTIL, "lead": "L"}
    call("POST", status=422, **{k: v for k, v in body.items() if k != missing})
    assert call("GET")["engagements"] == []


@needs_pg
def test_an_information_talk_becomes_an_engagement(db, call, x):  # noqa: F811  # AC-28, 162
    call("POST", status=422, company_uuid=x, purpose="information", theme_id="ai", lead="L")
    path = "/" + call("POST", status=201, company_uuid=x, purpose="information", theme_id="ai", lead="L", question="Who decides?")["engagement_id"]
    talk = call("GET", path)
    assert (talk["purpose"], talk["goal"], talk["step"], talk["steps"], talk["question"]) == ("information", None, None, [], "Who decides?")
    call("POST", f"{path}/close", 422, result="reached", what_changed="W", evidence="E", our_part="not_known")
    changed = call("PUT", f"{path}/goal", goal=GOAL, until=UNTIL)
    assert (changed["purpose"], changed["goal"], changed["step"]) == ("change", GOAL, "Goal set")
    assert any("Who decides?" in (e["text"] or "") for e in changed["events"])


@needs_pg
def test_older_engagements_are_mapped_to_the_themes(db, call, x):  # noqa: F811  # AC-29, 152, 163
    _engagement(db, "e1", "c1", x, theme="a", fir_theme="climate_mitigation", status="open")
    _engagement(db, "e2", "c1", x, theme="board_governance", status="open")
    _engagement(db, "e3", "c1", x, theme="position_review", status="open")
    _engagement(db, "e4", "unlinked", None, theme="ai", status="open")
    rows = {e["engagement_id"]: e for e in call("GET")["engagements"]}
    assert {k: e["theme_id"] for k, e in rows.items()} == {
        "e1": "transition", "e2": "corporate_governance", "e3": "individual", "e4": "ai"}
    assert (rows["e4"]["company"], rows["e4"]["company_uuid"], rows["e4"]["goal"]) == ("unlinked", None, None)
    call("POST", status=409, company_uuid=x, purpose="change", goal="G", theme_id="transition", until=UNTIL, lead="L")
    call("POST", status=201, company_uuid=x, purpose="change", goal="G", theme_id="individual", until=UNTIL, lead="L")


@needs_pg
def test_changing_the_goal_needs_a_reason(db, one):  # noqa: F811  # AC-30, 31
    later = f"{Y0 + 2}-01-31"
    one("PUT", "/goal", 422, goal=GOAL, until=later)
    one("PUT", "/goal", 422, goal="Another", until=UNTIL, reason=" ")
    page = one("PUT", "/goal", goal=GOAL, until=later, reason="Board asked for more time", measured_by="CDP")
    assert (page["objective"]["target_date"], page["objective"]["measured_by"]) == (later, "CDP")
    told = page["events"][0]
    assert told["kind"] == "goal" and all(part in told["text"] for part in (UNTIL, later, "Board asked for more time"))
    same = one("PUT", "/goal", goal=GOAL, until=later)
    assert (same["objective"]["measured_by"], len(same["events"])) == ("CDP", len(page["events"]))


@needs_pg
@pytest.mark.parametrize(("kind", "answered", "age", "days"), [
    ("letter", False, 61, 61), ("email", False, 60, 60), ("letter", False, 59, None), ("letter", True, 61, None), ("call", False, 61, None)])
def test_no_reply(db, one, kind, answered, age, days):  # noqa: F811  # AC-32, 33
    assert one()["no_reply_days"] is None
    _contact(db, "a1", one.id, kind, (TODAY - timedelta(days=age)).isoformat(), f'{{"answered": {str(answered).lower()}}}')
    _contact(db, "a2", one.id, "other", TODAY.isoformat())
    assert one()["no_reply_days"] == days


@needs_pg
def test_waiting_for_a_reply(db, one):  # noqa: F811  # AC-34
    _contact(db, "a1", one.id, "letter", (TODAY - timedelta(days=61)).isoformat())
    page = one("POST", "/wait", days=30)
    until = (TODAY + timedelta(days=30)).isoformat()
    assert (page["next_step"], page["no_reply_days"]) == ({"text": "Check for a reply", "due": until}, None)


@needs_pg
def test_escalating_only_goes_up(db, one):  # noqa: F811  # AC-35, 36, 134; company-360 AC-1 to AC-5
    one("POST", "/escalate", 422, step="letter_to_chair", reason="R")
    one("POST", "/escalate", 422, step="written_escalation_to_board", reason=" ")
    page = one("POST", "/escalate", step="vote_against_management", reason="No answer", agreed_with="H. Head", next_step="Tell the desk", next_step_due=UNTIL)
    assert [(s["step"], s["reason"], s["agreed_with"], s["by"]) for s in page["escalation"]] == [("vote_against_management", "No answer", "H. Head", "monitor1")]
    assert page["next_step"] == {"text": "Tell the desk", "due": UNTIL}
    assert _stored(db, one.id)["escalation_stage"] == "vote_against_management"
    for lower in ("private_engagement", "escalation_to_chair", "vote_against_management"):
        assert one("POST", "/escalate", 409, step=lower, reason="R")["detail"] == "This step is not above the current one."
    one("POST", "/escalate", step="public_statement", reason="R")
    assert _stored(db, one.id)["escalation_stage"] == "public_statement"


@needs_pg
def test_a_joint_engagement_starts_with_the_check(db, one):  # noqa: F811  # AC-37, 38, 39, 121
    investor = {"name": "Investor A", "role": "supports"}
    joined = {"investors": [investor], "our_role": "lead", "our_part": "We write"}
    check = {"checked_by": "C. Check", "checked_on": TODAY.isoformat(), "note": "Fine"}

    def stored():
        row = _stored(db, one.id)
        return row["collaboration_mode"], row["coalition_name"], row["coalition_role"]

    alone = ("Individual", None, "N/A (Individual)")
    one("POST", "/joint/check", 409, **check)
    one("POST", "/joint", 422, **{**joined, "our_role": "supports"})
    assert one("POST", "/joint", **joined)["joint"]["state"] == "waiting" and stored() == alone
    for wrong in ({"checked_by": " "}, {"note": ""}, {"checked_on": (TODAY + timedelta(days=1)).isoformat()}):
        one("POST", "/joint/check", 422, **{**check, **wrong})
    assert one("POST", "/joint/check", **check)["joint"] == {**joined, "state": "active", "check": check}
    assert stored() == ("Collaborative", "Investor A", "Lead Engager")
    assert one()["escalation"] == []  # joining investors is no stage of the ladder
    more = one("POST", "/joint", investors=[investor, {"name": "Investor B", "role": "lead"}], our_role="supports")["joint"]
    assert (more["state"], more["check"]) == ("waiting", None) and stored() == alone
    one("POST", "/joint/check", **check)
    assert stored() == ("Collaborative", "Investor A, Investor B", "Active Participant")
    assert one()["escalation"] == []
    one("POST", "/escalate", step="escalation_to_chair", reason="R")


@needs_pg
def test_a_kept_promise_delivers(db, client, one, x):  # noqa: F811  # AC-40, 122, 153
    _promise(client, x, one.id, "P1")
    _promise(client, x, one.id, "P2")
    first, second = (p["commitment_id"] for p in one()["promises"])
    page = one("POST", f"/promises/{first}/check", kept="yes", evidence="Report, p. 3")
    assert (page["step"], [p["status"] for p in page["promises"] if p["commitment_id"] == first]) == ("Promised", ["verified"])
    assert one("POST", f"/promises/{first}/check", 409, kept="no", evidence="E")["detail"] == "This promise is already checked."
    assert one("POST", f"/promises/{second}/check", kept="no", evidence="E")["step"] == "Delivered"
    assert one()["result"] is None  # still open
    one("POST", "/promises/none/check", 404, kept="no", evidence="E")


@needs_pg
def test_a_promise_kept_in_part_leaves_the_rest_open(db, client, one, x):  # noqa: F811  # AC-41
    _promise(client, x, one.id, "40 audits")
    path = f"/promises/{one()['promises'][0]['commitment_id']}/check"
    one("POST", path, 422, kept="partly", evidence="31 are there")
    page = one("POST", path, kept="partly", evidence="31 are there", rest="9 audits", rest_due=UNTIL)
    assert {(p["text"], p["status"], p["partly"], p["due"]) for p in page["promises"]} == {
        ("40 audits", "verified", True, None), ("9 audits", "open", False, UNTIL)}
    assert page["step"] == "Promised"


@needs_pg
def test_a_part_alone_is_not_delivered(db, client, one, x):  # noqa: F811  # AC-169
    _promise(client, x, one.id, "40 audits")
    one("POST", f"/promises/{one()['promises'][0]['commitment_id']}/check", kept="partly", evidence="31", rest="9 audits", rest_due=UNTIL)
    rest = next(p["commitment_id"] for p in one()["promises"] if p["status"] == "open")
    assert one("POST", f"/promises/{rest}/check", kept="no", evidence="Nothing published")["step"] == "Acknowledged"


@needs_pg
def test_a_delivered_step_only_goes_back_when_a_promise_is_not_kept(db, client, one, x):  # noqa: F811  # AC-51
    _promise(client, x, one.id, "P1")
    one("POST", f"/promises/{one()['promises'][0]['commitment_id']}/check", kept="yes", evidence="E")
    _promise(client, x, one.id, "P2")
    second = next(p["commitment_id"] for p in one()["promises"] if p["status"] == "open")
    page = one("POST", f"/promises/{second}/check", kept="partly", evidence="E", rest="R", rest_due=UNTIL)
    assert page["step"] == "Delivered"


@needs_pg
def test_a_promise_not_kept_takes_the_step_back(db, client, one, x):  # noqa: F811  # AC-42
    _promise(client, x, one.id, "P", kind="letter")
    assert _date_of(one(), "Promised") == TODAY.isoformat()
    page = one("POST", f"/promises/{one()['promises'][0]['commitment_id']}/check", kept="no", evidence="Nothing published")
    assert (page["promises"][0]["status"], page["step"], _date_of(page, "Promised")) == ("missed", "Acknowledged", None)


@needs_pg
def test_the_steps_keep_their_days_after_a_promise_not_kept(db, client, one, x):  # noqa: F811
    called, promised = TODAY - timedelta(days=40), TODAY - timedelta(days=10)
    _promise(client, x, one.id, "First", on=called)
    page = one("POST", f"/promises/{one()['promises'][0]['commitment_id']}/check", kept="no", evidence="Nothing published")
    assert _date_of(page, "Acknowledged") == called.isoformat()
    _promise(client, x, one.id, "Second", on=promised)
    assert (_date_of(one(), "Acknowledged"), _date_of(one(), "Promised")) == (called.isoformat(), promised.isoformat())


@needs_pg
def test_closing_and_opening_again(db, call, one):  # noqa: F811  # AC-43 to 46
    _insert(db, "stw_objectives", objective_id="o2", engagement_id=one.id, description="Second", status="initiated",
            objective_type="strategic", started_at=f"{Y0 + 1}-01-01T00:00:00+00:00")
    done = {"result": "reached", "what_changed": "Target published", "our_part": "one_of_several"}
    one("POST", "/close", 422, **done)
    one("POST", "/close", 422, **{**done, "result": "finished"})
    closed = one("POST", "/close", **done, evidence="https://example.com/report")
    assert (closed["result"], closed["our_part"], closed["closed_on"], closed["goal"]) == ("reached", "one_of_several", TODAY.isoformat(), GOAL)
    assert [e["engagement_id"] for e in call("GET", "?state=closed")["engagements"]] == [one.id] and not call("GET")["engagements"]

    def objectives():
        with create_engine(db).connect() as conn:
            return conn.execute(text("SELECT status, result, influence_level, outcome, evidence_url FROM stw_objectives")).all()

    assert objectives() == [("closed", "achieved", "3", "Target published", "https://example.com/report")] * 2
    assert one("POST", "/escalate", 409, step="written_escalation_to_board", reason="R")["detail"] == "This engagement is closed."
    one("POST", "/reopen", 422, reason=" ")
    opened = one("POST", "/reopen", reason="The target was withdrawn")
    assert (opened["result"], opened["closed_on"], opened["goal"]) == (None, None, GOAL)
    assert [e["kind"] for e in opened["events"]] == ["reopened", "closed", "started"]
    assert [(o[0], o[1], o[3]) for o in objectives()] == [("in_progress", None, None)] * 2
    one("POST", "/reopen", 409, reason="R")
    assert [(o[2], o[4]) for o in objectives()] == [(None, None)] * 2
    one("POST", "/close", result="not_reached", what_changed="Nothing", our_part="not_known")
    assert objectives() == [("closed", "not_achieved", "2", "Nothing", None)] * 2  # nothing left of the first closing


@needs_pg
def test_no_second_engagement_on_a_theme_by_opening_again(db, call, one, x):  # noqa: F811
    one("POST", "/close", result="not_reached", what_changed="Nothing", our_part="not_known")
    call("POST", status=201, company_uuid=x, purpose="change", goal="G", theme_id="transition", until=UNTIL, lead="L")
    one("POST", "/reopen", 409, reason="R")


@needs_pg
def test_a_partly_reached_talk_counts_so_in_the_list(db, desk, call, x):  # noqa: F811
    """An engagement without an objective has only the result the desk stored."""
    _add(desk, x, year=Y0 - 1)
    _engagement(db, "e1", "c1", x, theme="ai", status="open", started_at=f"{Y0 - 1}-02-01T00:00:00+00:00")
    call("POST", "/e1/close", result="partly", what_changed="W", evidence="E", our_part="not_known")
    with create_engine(db).begin() as conn:
        conn.execute(text("UPDATE stw_events SET at = :d WHERE event_type = 'issue_status_changed'"), {"d": f"{Y0 - 1}-11-01"})
    assert desk("GET", f"/{Y0 - 1}").json()["companies"][0]["result"] == "partly"


@needs_pg
def test_handing_over_changes_the_list(db, desk, one, x, y):  # noqa: F811  # AC-47
    _add(desk, x, lead="S. Lead")
    page = one("POST", "/hand-over", lead="M. Test", note="Write first")
    told = page["events"][0]
    assert page["lead"] == "M. Test" and "M. Test" in told["title"] and "S. Lead" in told["text"]
    listed = desk("GET", f"/{Y0}").json()
    assert (listed["companies"][0]["lead"], listed["history"][0]["reason"]) == ("M. Test", "Handed over")
    _add(desk, y, lead="O. Other", version=listed["version"])
    one("POST", "/hand-over", lead="N. Next")
    assert {c["company_uuid"]: c["lead"] for c in desk("GET", f"/{Y0}").json()["companies"]} == {x: "N. Next", y: "O. Other"}


@needs_pg
def test_asking_the_investment_team(db, one):  # noqa: F811  # AC-144
    one("PUT", "/investment-view", 409, answer="watching")
    one("POST", "/investment-view", to="P. Manager", question="Does it matter?")
    view = one("PUT", "/investment-view", answer="watching", text="Yes")["investment_view"]
    assert (view["question"], view["answer"], view["text"], view["answered_by"]) == ("Does it matter?", "watching", "Yes", "monitor1")


@needs_pg
def test_the_brief(db, client, one, x):  # noqa: F811  # AC-50
    client.post(f"/api/engagement/companies/{x}/contacts", headers={"Authorization": "Bearer t_monitor1"}, json={
        "engagement_id": one.id, "kind": "call", "date": TODAY.isoformat(), "title": "Talk", "summary": "They listened",
        "points": [{"question": "When?", "answer": "Soon"}, {"question": "How much?"}], "promise": {"text": "A date"}})
    assert [q["question"] for q in one()["open_questions"]] == ["How much?"]
    r = client.get(f"{DESK}/{one.id}/brief?format=docx", headers=VIEWER)
    assert r.status_code == 200, r.text
    words = "\n".join(p.text for p in Document(io.BytesIO(r.content)).paragraphs)
    assert all(w in words for w in (GOAL, "Internal", "They listened", "How much?", "A date")) and "When?" not in words


@needs_pg
def test_who_may_do_what(db, call, one, x):  # noqa: F811  # AC-135
    call("POST", status=403, user=VIEWER, company_uuid=x, purpose="information", theme_id="ai", lead="L", question="Q")
    assert call("GET", f"/{one.id}", user=VIEWER)["held_eur"] is None
    assert call("POST", f"/{one.id}/wait", user=ANALYST, days=5)["held_eur"] is None
    assert one()["held_eur"] == 0
    call("GET", "/nothing", 404)
    call("POST", "/nothing/wait", 404, days=5)
