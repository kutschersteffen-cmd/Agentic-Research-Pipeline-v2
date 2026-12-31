"""StewardIQ's sign-off items, failed runs and proposed actions in the Inbox (spec home-inbox-tasks)."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from arp.api.auth import authorize, current_user
from arp.api.inbox import steward
from arp.api.main import app
from arp.api.routers import stewardship_voting_policies as policies
from arp.config import get_settings
from arp.core.auth import Principal
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.runs import RunStore
from arp.retrieval.registry_factory import get_document_content_store
from arp.schemas.common import JobStatus, RunManifest
from arp.stewardship.drafting import DraftStore
from tests.test_stewardship_review_queue import _stage_draft_and_version, db, head_db, pytestmark  # noqa: F401  (fixtures)

STALE = "This changed in the meantime. Check it again."
USED = "Already used elsewhere. Change it in StewardIQ."
VOTE, VERSION, EXCEPTION = "steward:vote_override:vrec_6", "steward:guideline_version:1", "steward:client_exception:cexc_1"
DRAFT = "steward:outreach_draft:drf_1"


@pytest.fixture(autouse=True)
def users(db, tmp_path, monkeypatch):  # noqa: F811
    known = [{"user_id": u, "name": u, "role": r, "token": f"t_{u}"} for u, r in
             [("analyst1", "analyst"), ("analyst3", "analyst"), ("approver1", "approver"), ("approver2", "approver")]]
    path = tmp_path / "users.json"
    path.write_text(json.dumps({"users": known}))
    monkeypatch.setenv("ARP_USERS_FILE", str(path))
    get_settings.cache_clear()
    with db.begin() as conn:
        conn.exec_driver_sql("TRUNCATE runs, app_documents CASCADE")
    _stage_draft_and_version()
    _draft(text="Dear board", style_flags=[], interaction_type="engagement")
    yield
    get_document_content_store.cache_clear()  # it reads a database that is dropped after this module


def _draft(**changes):
    store = DraftStore(get_settings().postgres_dsn)
    store.save({**store.get("drf_1"), **changes})


def _as(user: str, role: str = "approver", **kw) -> TestClient:
    principal = Principal(user_id=user, name=user, role=role, **kw)
    app.dependency_overrides[current_user] = lambda: principal
    app.dependency_overrides[authorize] = lambda: principal
    return TestClient(app)


def _part(http, task):
    r = http.get("/api/inbox/part", params={"task": task})
    assert r.status_code == 200, r.text
    return r.json()


def _decide(http, task, verb, **body):
    etag = body.pop("etag", None) or _part(http, task)["etag"]
    return http.post("/api/inbox/decisions", json={"task": task, "key": "-", "verb": verb, "etag": etag, **body})


def _reopen(http, task, at=None):
    return http.post("/api/inbox/reopen", json={"task": task, "key": "-", "at": at})


def _tasks(http, side="you"):
    return {t["id"]: t for t in http.get("/api/inbox").json()[side]}


def _vote(db):  # noqa: F811
    with db.connect() as conn:
        return tuple(conn.execute(text("SELECT status, final_direction, override_by FROM vote_recommendations WHERE rec_id = 'vrec_6'")).one())


def _facts(part):
    return {f["label"]: f["value"] for f in part["facts"]}


def test_every_kind_is_a_task_with_a_part():
    http = _as("approver2")
    you = _tasks(http)
    assert {VOTE, VERSION, EXCEPTION, DRAFT} <= set(you) and any(t.startswith("steward:triage_item:") for t in you)
    assert you[DRAFT]["title"] == "Letter to Test Corp"
    labels = {t: [b["label"] for b in _part(http, t)["buttons"]] for t in you}
    assert (labels[VOTE], labels[VERSION], labels[EXCEPTION]) == (["Approve", "Send back"], ["Release", "Send back"], ["Adopt", "Decline"])
    assert _facts(_part(http, VOTE))["Changed to"] == "Against"
    assert http.get("/api/inbox/task", params={"id": VOTE}).json()["parts"][0]["status"] == "open"
    assert http.get("/api/inbox/task", params={"id": "steward:outreach_draft:nope"}).status_code == 404
    assert VOTE in _tasks(_as("analyst1", "analyst"), "waiting")


def test_a_vote_change_is_sent_back_and_opened_again(db):  # AC-20  # noqa: F811
    http = _as("approver1")
    out = _decide(http, VOTE, "send_back", reason="Keep the policy").json()
    assert _vote(db) == ("refer", "refer", None)
    [task] = [t for t in _tasks(_as("analyst1", "analyst")).values() if t["id"].startswith("returned:")]
    assert (task["why"], task["title"].startswith("Sent back: ")) == ("Keep the policy", True)
    http = _as("approver1")
    assert _reopen(http, VOTE, out["at"]).status_code == 204
    assert _vote(db) == ("override_requested", "against", "analyst1")
    assert http.get("/api/stewardship/voting/audit/verify").json()["valid"] is True


def _returned(user):
    return [t for t in _tasks(_as(user, "analyst")) if t.startswith("returned:")]


def test_a_new_vote_change_ends_the_sent_back_one(db):  # noqa: F811
    out = _decide(_as("approver1"), VOTE, "send_back", reason="Keep the policy").json()
    r = _as("analyst1", "analyst").post("/api/stewardship/voting/recommendations/vrec_6/override", json={"direction": "against", "reason": "Pay went up without a target"})
    assert r.status_code == 200, r.text
    assert _returned("analyst1") == []
    assert _reopen(_as("approver1"), VOTE, out["at"]).status_code == 409
    assert _decide(_as("approver1"), VOTE, "approve").status_code == 200
    assert _returned("analyst1") == [] and _vote(db)[0] == "approved"


def test_guidelines_released_again_end_the_sent_back_ones(monkeypatch):
    monkeypatch.setattr(policies.vote_reviews, "researched_years", lambda *a: [2025])
    monkeypatch.setattr(policies.voting_policies, "release", lambda *a: None)
    monkeypatch.setattr(policies, "start_backtest", lambda *a: {"job_id": "j1"})
    http = _as("approver2")
    assert _decide(http, VERSION, "send_back", reason="Explain the limit").status_code == 200
    author = next(u for u in ("analyst1", "analyst3", "approver1") if _returned(u))
    with monkeypatch.context() as patched:
        patched.setattr(policies.PolicyStore, "names", lambda *a: [1])
        r = _as(author).post("/api/stewardship/voting/policies/1/release")
    assert r.status_code == 202, r.text
    assert _returned(author) == []


def test_the_author_withdraws_a_vote_change(db):  # AC-20b  # noqa: F811
    http = _as("analyst1", "analyst")
    assert _tasks(http, "waiting")[VOTE]["withdraw"] is True
    assert http.post("/api/inbox/withdraw", json={"task": VOTE}).status_code == 204
    assert _vote(db) == ("refer", "refer", None) and VOTE not in _tasks(http, "waiting")
    assert _as("approver1").post("/api/inbox/withdraw", json={"task": EXCEPTION}).status_code == 409


def test_an_approved_vote_change_stays(db):  # AC-19b  # noqa: F811
    http = _as("approver1")
    assert _decide(http, VOTE, "approve").json()["reopen"] is False
    r = _reopen(http, VOTE)
    assert (r.status_code, r.json()["detail"], _vote(db)[0]) == (409, USED, "approved")


def test_a_vote_that_changed_before_the_write_is_409(db, monkeypatch):  # AC-28c for a vote  # noqa: F811
    act = steward.vote_store.act

    def meanwhile(s, *args, **kw):
        with db.begin() as conn:
            conn.exec_driver_sql("UPDATE vote_recommendations SET updated_at = now() WHERE rec_id = 'vrec_6'")
        return act(s, *args, **kw)

    monkeypatch.setattr(steward.vote_store, "act", meanwhile)
    r = _decide(_as("approver1"), VOTE, "approve")
    assert (r.status_code, r.json()["detail"], _vote(db)[0]) == (409, STALE, "override_requested")


def test_guidelines_are_released_for_good():  # AC-22
    http = _as("approver2")
    assert _decide(http, VERSION, "approve").json()["label"] == "Released"
    assert _reopen(http, VERSION).json()["detail"] == USED


def test_a_client_exception_is_declined_with_a_reason():
    http = _as("approver2")
    out = _decide(http, EXCEPTION, "reject", reason="Not in the mandate").json()
    assert (out["label"], out["reopen"]) == ("Declined", False)
    assert "Not in the mandate" in [t["why"] for t in _tasks(_as("analyst1", "analyst")).values()]


def test_a_draft_is_approved_and_taken_back():
    http = _as("approver2")
    out = _decide(http, DRAFT, "approve").json()
    assert DRAFT not in _tasks(http)
    assert _reopen(http, DRAFT, out["at"]).status_code == 204
    draft = DraftStore(get_settings().postgres_dsn).get("drf_1")
    assert (draft["status"], "approved_by" in draft, draft["history"][-1]["action"]) == ("draft", False, "reopened")
    assert DRAFT in _tasks(http)


def test_a_draft_approved_by_somebody_else_since_stays_approved():
    assert _decide(_as("approver2"), DRAFT, "approve").status_code == 200
    _draft(status="draft")
    r = _as("approver1").post("/api/stewardship/drafts/drf_1/approve", json={"note": ""})
    assert r.status_code == 200, r.text
    r = _reopen(_as("approver2"), DRAFT)
    assert (r.status_code, r.json()["detail"]) == (409, USED)
    assert DraftStore(get_settings().postgres_dsn).get("drf_1")["approved_by"] == "approver1"


def test_a_draft_edited_before_the_approval_is_stored_is_409(monkeypatch):  # AC-28c for a draft
    approve = steward.stewardship_outreach.approve_draft

    def meanwhile(*args):
        _draft(text="Dear chair")
        return approve(*args)

    monkeypatch.setattr(steward.stewardship_outreach, "approve_draft", meanwhile)
    r = _decide(_as("approver2"), DRAFT, "approve")
    assert (r.status_code, r.json()["detail"]) == (409, STALE)
    assert DraftStore(get_settings().postgres_dsn).get("drf_1")["status"] == "draft"


def test_both_authors_read_a_draft_that_was_sent_back():
    _draft(issue_id="iss_1", company_id="c")
    JsonDocumentRepo(get_settings().postgres_dsn, "stewardship_drafts").delete("drf_2")  # it names no engagement, so the list could not show it
    assert _decide(_as("approver2"), DRAFT, "send_back", reason="Name the vote").status_code == 200
    assert DRAFT not in _tasks(_as("approver1"))
    http = _as("analyst1", "analyst")
    sent_back = lambda: http.get("/api/stewardship/drafts").json()["drafts"][0]["sent_back"]  # noqa: E731  (what the page of the letter shows)
    assert sent_back() == {"reason": "Name the vote", "by": "approver2"}
    [task] = [t for t in _tasks(http) if t.startswith("returned:")]
    assert http.get("/api/inbox/task", params={"id": task}).json()["parts"][0]["status"] == "open"
    assert _decide(http, task, "got_it").json()["label"] == "Read"
    assert task not in _tasks(http) and task in _tasks(_as("analyst3", "analyst"))
    _draft(text="Dear board, about the vote")
    assert sent_back() is None
    assert DRAFT in _tasks(_as("approver1")) and task not in _tasks(_as("analyst3", "analyst"))


def test_the_dev_sign_in_decides_its_own_draft():  # AC-27
    _draft(created_by="dev", history=[{"at": "2026-12-12T09:00:00+00:00", "by": "dev", "action": "created"}])
    http = _as("dev", approves_own=True)
    assert _tasks(http)[DRAFT]["why"] == "You decide this alone." and _tasks(http, "waiting") == {}
    assert _decide(http, DRAFT, "approve").status_code == 200


def test_a_failed_run_is_dismissed_and_opened_again(tmp_path):  # AC-21
    store = RunStore(get_settings().postgres_dsn, tmp_path / "runs")
    store.save_manifest(RunManifest(run_id="r_bad", run_type="extraction", status=JobStatus.FAILED, error="No model"))
    http = _as("analyst1", "analyst")
    assert _tasks(http)["run:r_bad"]["why"] == "The run failed"
    assert {"title": "Why", "lines": ["No model"]} in _part(http, "run:r_bad")["sections"]
    assert http.get("/api/inbox/task", params={"id": "run:r_bad"}).status_code == 200
    out = _decide(http, "run:r_bad", "dismiss").json()
    assert "run:r_bad" not in _tasks(http)
    assert _reopen(http, "run:r_bad", "2026-01-01T00:00:00+00:00").json()["detail"] == STALE
    assert _reopen(http, "run:r_bad", out["at"]).status_code == 204
    assert "run:r_bad" in _tasks(http)


def test_a_viewer_reads_and_an_analyst_cannot_approve():
    http = _as("viewer1", "viewer")
    assert _tasks(http)[DRAFT]["can_decide"] is False
    part = _part(http, DRAFT)
    assert part["buttons"] == [] and part["note"].startswith("You can read this.")
    assert _decide(http, DRAFT, "approve").status_code == 403


def test_a_proposed_correction_is_approved_by_somebody_else():  # AC-20d
    body = {"action_kind": "propose_fact_correction", "target_entity_kind": "Fact", "target_entity_id": "f1", "company_id": "co_1",
            "rationale": "Wrong unit", "payload": {"unit": "tCO2e"}, "evidence_ids": ["e1"], "skill_id": "s"}
    r = _as("approver1").post("/api/semantic/actions/propose", json=body)
    assert r.status_code == 200, r.text
    task = f"action:{r.json()['action_id']}"
    http = _as("approver1")
    assert task in _tasks(http, "waiting") and _part(http, task)["buttons"] == []
    http = _as("approver2")
    assert _tasks(http)[task]["workspace"] == "Data Hub"
    assert http.get("/api/inbox/task", params={"id": task}).status_code == 200
    assert {"title": "What changes", "lines": ["Unit: tCO2e"]} in _part(http, task)["sections"]
    assert _decide(http, task, "reject").json()["label"] == "Rejected"
    assert task not in _tasks(http) and _reopen(http, task).status_code == 409


def test_a_proposed_correction_is_approved_in_the_inbox():  # AC-20d
    body = {"action_kind": "propose_fact_correction", "target_entity_kind": "Fact", "target_entity_id": "f1", "company_id": "co_1",
            "rationale": "Wrong unit", "payload": {"unit": "tCO2e"}, "evidence_ids": ["e1"], "skill_id": "s"}
    action = _as("approver1").post("/api/semantic/actions/propose", json=body).json()["action_id"]
    task = f"action:{action}"
    assert _decide(_as("approver1"), task, "approve").status_code == 403  # nobody approves their own
    http = _as("approver2")
    out = _decide(http, task, "approve").json()
    assert (out["label"], out["reopen"]) == ("Approved", False)
    stored = http.get(f"/api/semantic/actions/{action}").json()
    assert (stored["status"], stored["decided_by"], stored["execution_error"]) == ("EXECUTED", "approver2", None)
    assert task not in _tasks(http)
    assert http.get("/api/inbox/part", params={"task": task}).status_code == 404


def test_an_influence_claim_names_the_level_that_is_confirmed(monkeypatch):
    monkeypatch.setattr(steward, "_triage_text", lambda ctx, ref: "Asked for a dated plan")
    item = {"kind": "triage_item", "ref": "voice:v1", "company": "RWE AG", "staged_by": "analyst1", "title": "VOICE L4 validation: Asked for a dated plan", "category_label": "Influence claim"}
    assert (steward._title(item), steward._kind_label(item)) == ("Asked for a dated plan", "Influence claim, level 4")
    assert [f.value for f in steward._triage(None, item).facts] == ["Influence claim, level 4", "RWE AG", "analyst1"]  # beside Approve
    assert steward._kind_label({**item, "title": "Broken commitment: A plan", "category_label": "Broken commitment"}) == "Broken commitment"


def test_a_long_item_sent_back_before_titles_were_shown_in_full_stays_with_its_author(monkeypatch):
    text = "Asked the board for a dated plan. " * 6
    monkeypatch.setattr(steward, "_triage_text", lambda ctx, ref: text)
    stored = f"Broken commitment: {text[:100]}\n{text}"  # what the older version wrote
    assert steward._content(None, {"kind": "triage_item", "ref": "commitment:c1", "title": f"Broken commitment: {text}"}) == stored


BALLOTS = "ballots:M1"


def test_the_unrated_votes_of_a_meeting_are_one_task(db):  # AC-62  # noqa: F811
    with db.begin() as conn:
        conn.exec_driver_sql("INSERT INTO vote_items (item_id, source, meeting_id, item_number, description) VALUES ('M1-1a', 't', 'M1', '1', 'Elect A')")
        conn.exec_driver_sql("INSERT INTO vote_recommendations (rec_id, item_id, meeting_id, policy_version, item_kind, policy_direction, final_direction, status, "
                             "trace, evaluated_by, created_at, updated_at) VALUES ('vrec_1', 'M1-1a', 'M1', 0, 'other', 'against', 'against', 'evaluated', '[]', 'a', now(), now())")
    http = _as("approver2")
    task = _tasks(http)[BALLOTS]
    assert (task["title"], task["why"], task["open"], task["unit"], task["due"]) == ("Votes at Test Corp", "1 to decide, 1 to confirm", 2, ["vote", "votes"], None)
    assert (task["workspace"], task["can_decide"], task["href"]) == ("StewardIQ", False, "#/proxybeacon/research?meeting=M1")
    part = _part(http, BALLOTS)
    assert (part["buttons"], part["note"], part["title"]) == ([], "Decide these in Proxy Desk, next to the filing.", "Votes at Test Corp")
    assert [(s["title"], s["lines"]) for s in part["sections"]] == [  # the changed vote 6 is a task of its own
        ("The policy leaves these to you", ["7: Other"]), ("Proposed by the policy, to confirm", ["1: Elect A. Against"])]
    assert http.get("/api/inbox/task", params={"id": BALLOTS}).json()["parts"][0]["status"] == "open"
    assert _decide(http, BALLOTS, "approve").status_code == 403
    assert "Analyst" in _part(_as("viewer1", "viewer"), BALLOTS)["note"]


def test_rated_votes_leave_the_inbox(db):  # AC-62b  # noqa: F811
    with db.begin() as conn:
        JsonDocumentRepo(conn, "vote_reviews").put("M1-7", {"meeting_id": "M1", "current": {"direction": "for"}, "history": []})
    http = _as("approver2")
    assert BALLOTS not in _tasks(http)
    assert http.get("/api/inbox/part", params={"task": BALLOTS}).status_code == 404


def _meeting_on(engine, day: str):
    with engine.begin() as conn:
        conn.exec_driver_sql(f"UPDATE vote_meetings SET meeting_date = '{day}' WHERE meeting_id = 'M1'")
    return _as("approver2")


def test_a_meeting_that_is_over_has_no_task(db):  # AC-18, AC-70  # noqa: F811
    http = _meeting_on(db, "2020-05-13")
    assert BALLOTS not in _tasks(http)
    assert http.get("/api/inbox/part", params={"task": BALLOTS}).status_code == 404


def test_a_meeting_ahead_keeps_its_task_and_due_day(db):  # AC-16  # noqa: F811
    http = _meeting_on(db, "2999-05-13")
    assert _tasks(http)[BALLOTS]["due"] == "2999-05-13"
    assert _facts(_part(http, BALLOTS))["Meeting"] == "13 May 2999"
    assert BALLOTS in _tasks(_meeting_on(db, datetime.now(UTC).strftime("%Y-%m-%d")))  # today is not over
