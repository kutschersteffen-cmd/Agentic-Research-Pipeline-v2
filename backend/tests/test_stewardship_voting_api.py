"""stewardiq-stewardos slice 1: the voting recommendation routes against a database at Alembic head.

One database per module (created on ARP_TEST_POSTGRES_DSN's server, upgraded to head, dropped afterwards); every test
re-seeds the spec's F-meeting, F-facts and F-filed. Skipped without ARP_TEST_POSTGRES_DSN."""

from __future__ import annotations

import os
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, make_url, pool, text

from arp.api.deps import get_stream_store
from arp.config import get_settings
from arp.core.auth import Principal

DSN = os.environ.get("ARP_TEST_POSTGRES_DSN")
pytestmark = pytest.mark.skipif(not DSN, reason="ARP_TEST_POSTGRES_DSN not set -- opt-in Postgres integration test")

CU1 = "c1c1c1c1-0000-4000-8000-000000000001"
ROLES = {"analyst1": "analyst", "approver1": "approver", "approver2": "approver", "viewer1": "viewer", "dev": "approver"}
BASE = "/api/stewardship/voting"
ITEMS = [  # (n, description, categories, proponent, management)
    (1, "Elect Director Anna Berg", ["DIRECTOR ELECTIONS"], "issuer", "for"),
    (2, "Elect Director Carl Dahl", ["DIRECTOR ELECTIONS"], "issuer", "for"),
    (3, "Advisory Vote to Ratify Named Executive Officers' Compensation", ["SECTION 14A SAY-ON-PAY VOTES"], "issuer", "for"),
    (4, "Ratify KPMG LLP as Auditors", [], "issuer", "for"),
    (5, "Report on Climate Lobbying", ["ENVIRONMENT OR CLIMATE"], "shareholder", "against"),
    (6, "Approve Reverse Stock Split", [], "issuer", "for"),
    (7, "Report on Workforce Pay Gaps", ["HUMAN RIGHTS OR HUMAN CAPITAL/WORKFORCE"], "shareholder", "against"),
]
FILED = {1: "for", 2: "against", 3: "against", 4: "for", 5: "abstain", 6: "for", 7: "for"}
FACTS = [  # (key, director, value)
    ("board_independence_pct", None, 45), ("controlled_company", None, False), ("women_on_board_pct", None, 36),
    ("ceo_pay_peer_percentile", None, 95), ("auditor_tenure_years", None, 12), ("non_audit_to_audit_fee_ratio", None, 0.4),
    ("roles", "Anna Berg", "nomination_committee_chair"), ("independent", "Anna Berg", True), ("is_executive", "Anna Berg", False),
    ("mandates", "Anna Berg", 3), ("attendance_pct", "Anna Berg", 96),
    ("roles", "Carl Dahl", "board_chair"), ("independent", "Carl Dahl", True), ("is_executive", "Carl Dahl", False),
    ("mandates", "Carl Dahl", 6), ("attendance_pct", "Carl Dahl", 70),
]  # fmt: skip
CLEAR = (
    "DELETE FROM vote_shadow_disagreements; DELETE FROM vote_meeting_freezes; DELETE FROM vote_npx_rows; "
    "DELETE FROM vote_provider_recommendations; DELETE FROM vote_recommendation_events; DELETE FROM vote_recommendations; DELETE FROM vote_governance_facts; "
    "DELETE FROM vote_documents; DELETE FROM vote_decisions; DELETE FROM vote_items; DELETE FROM vote_meetings; "
    "DELETE FROM stw_engagements; DELETE FROM stw_companies; DELETE FROM companies; DELETE FROM stw_policy_activations; DELETE FROM stw_policy_versions; "
    "DELETE FROM app_documents WHERE namespace = 'vote_backtests';"
)


def quote(key, director, value):
    return f"Test Corp {key}{' for ' + director if director else ''}: {value}."


def field(key):
    return "value_bool" if key in ("controlled_company", "independent", "is_executive") else "value_text" if key == "roles" else "value_num"


@pytest.fixture(scope="module")
def head_db():
    from arp.db.migrations import upgrade_head

    name = f"arp_vote_{uuid.uuid4().hex[:10]}"
    admin = create_engine(DSN, poolclass=pool.NullPool, isolation_level="AUTOCOMMIT")
    dsn = make_url(DSN).set(database=name).render_as_string(hide_password=False)
    with admin.connect() as conn:
        conn.execute(text(f"CREATE DATABASE {name}"))
    try:
        upgrade_head(dsn)
        yield dsn
    finally:
        with admin.connect() as conn:
            conn.execute(text(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"))
        admin.dispose()


@pytest.fixture
def db(head_db, monkeypatch, tmp_path):
    engine = create_engine(head_db, poolclass=pool.NullPool)
    with engine.begin() as conn:
        conn.exec_driver_sql(CLEAR)
        conn.execute(text("INSERT INTO companies (id, name) VALUES (:id, 'Test Corp')"), {"id": CU1})
        conn.execute(text("INSERT INTO stw_companies (company_id, source, name, sector, company_uuid) VALUES ('TC1', 't', 'Test Corp', 'Utilities', :id)"), {"id": CU1})
        conn.execute(text("INSERT INTO vote_meetings (meeting_id, source, company_id, company_uuid, issuer_name, meeting_date) "
                          "VALUES ('M1', 't', 'TC1', :id, 'Test Corp', '2025-05-14T00:00:00+00')"), {"id": CU1})  # fmt: skip
        for n, description, categories, proponent, management in ITEMS:
            conn.execute(text("INSERT INTO vote_items (item_id, source, meeting_id, item_number, description, categories, proponent, management_recommendation) "
                              "VALUES (:i, 't', 'M1', :n, :d, :c, :p, :m)"), {"i": f"M1-{n}", "n": str(n), "d": description, "c": categories, "p": proponent, "m": management})  # fmt: skip
            conn.execute(text("INSERT INTO vote_decisions (decision_id, source, item_id, vote) VALUES (:d, 'test', :i, :v)"), {"d": f"D{n}", "i": f"M1-{n}", "v": FILED[n]})
        body = " ".join(quote(*f) for f in FACTS)
        conn.execute(text("INSERT INTO vote_documents (document_id, company_id, title, form, sha256, text) VALUES ('D1', 'TC1', 'Test Corp 2025 Proxy Statement', 'DEF 14A', 'x', :t)"), {"t": body})  # fmt: skip
    monkeypatch.setenv("ARP_POSTGRES_DSN", head_db)
    monkeypatch.setenv("ARP_JOBS_IN_PROCESS", "1")
    monkeypatch.setenv("ARP_STEWARDSHIP_STREAMS_DIR", str(tmp_path / "streams"))
    get_settings.cache_clear()
    get_stream_store.cache_clear()  # the policy files live under the streams dir of this test
    yield engine
    get_settings.cache_clear()
    get_stream_store.cache_clear()
    engine.dispose()


def meeting_on(db, day: str) -> None:
    """The date of M1; the fixture's 2025 date makes it a meeting that is over, which waits for nobody."""
    with db.begin() as conn:
        conn.execute(text("UPDATE vote_meetings SET meeting_date = :d WHERE meeting_id = 'M1'"), {"d": day})


def _as(user: str) -> TestClient:
    from arp.api.auth import authorize, current_user
    from arp.api.main import app

    principal = Principal(user_id=user, name=user, role=ROLES[user], approves_own=user == "dev")
    app.dependency_overrides[current_user] = lambda: principal
    app.dependency_overrides[authorize] = lambda: principal
    return TestClient(app)


def post_fact(key, director, value, user="analyst1", *, quote_text=None, document="D1"):
    body = {"fact_key": key, "director_name": director, field(key): value, "document_id": document, "page": 12, "quote": quote_text or quote(key, director, value)}
    return _as(user).post(f"{BASE}/meetings/M1/facts", json=body)


def seed_facts(skip=(), **replace):
    for key, director, value in FACTS:
        if (key, director) not in skip:
            assert post_fact(key, director, replace.get((key, director), value)).status_code == 201


def evaluate(user="analyst1"):
    r = _as(user).post(f"{BASE}/meetings/M1/evaluate")
    assert r.status_code == 200, r.text
    return r.json()


def items(user="analyst1") -> dict:
    return {i["item_id"]: i for i in _as(user).get(f"{BASE}/meetings/M1").json()["items"]}


def trace(item_id) -> dict:
    return {t["issue_id"]: t for t in items()[item_id]["recommendation"]["trace"]}


@pytest.fixture
def evaluated(db):
    seed_facts()
    return evaluate()


def one(db, sql):
    with db.connect() as conn:
        return conn.execute(text(sql)).scalar()


# --- Guidelines --------------------------------------------------------------------------------------------------


def test_guidelines_default_validation_and_activation(db):  # AC-2, AC-3, AC-4a, AC-4b, AC-4c
    body = _as("analyst1").get("/api/stewardship/policies/voting_guidelines").json()
    positions = body["active"]["positions"]
    assert body["active_version"] == 0 and len(positions) == 46 and len({p["issue_id"] for p in positions}) == 46
    bad = {"content": {"positions": [{**positions[0], "rationale": ""}, *positions[1:]]}}
    assert _as("analyst1").post("/api/stewardship/policies/voting_guidelines/versions", json=bad).status_code == 422
    assert [v["version"] for v in _as("analyst1").get("/api/stewardship/policies/voting_guidelines").json()["versions"]] == [0]
    assert _as("approver1").post("/api/stewardship/policies/voting_guidelines/versions", json={"content": body["active"]}).json() == {"version": 1}
    activate = "/api/stewardship/policies/voting_guidelines/activate"
    assert _as("approver1").post(activate, json={"version": 1}).json()["detail"] == "Four-eyes rule: a version must be activated by someone other than the person who saved it"
    r = _as("analyst1").post(activate, json={"version": 1})
    assert (r.status_code, r.json()["detail"]) == (403, "Requires role 'approver' for activate voting guidelines")
    assert _as("approver2").post(activate, json={"version": 1}).status_code == 200
    assert _as("analyst1").get("/api/stewardship/policies/voting_guidelines").json()["active_version"] == 1


def test_other_policies_keep_their_activation_rule(db):  # AC-51a, AC-51b
    for policy in ("priority_weights", "phrase_blocklist", "monitoring_rules"):
        assert _as("analyst1").get(f"/api/stewardship/policies/{policy}").json()["active_version"] == 0
    content = _as("analyst1").get("/api/stewardship/policies/priority_weights").json()["active"]
    assert _as("approver1").post("/api/stewardship/policies/priority_weights/versions", json={"content": content}).json() == {"version": 1}
    assert _as("analyst1").post("/api/stewardship/policies/priority_weights/activate", json={"version": 1}).status_code == 200


# --- Meetings, facts, evaluation ---------------------------------------------------------------------------------


def test_item_kinds_and_filed_votes(db):  # AC-5, AC-53
    got = items()
    assert [got[f"M1-{n}"]["kind"] for n in range(1, 8)] == [
        "director_election", "director_election", "say_on_pay", "auditor_ratification",
        "shareholder_proposal_environmental", "other", "shareholder_proposal_social",
    ]  # fmt: skip
    assert got["M1-1"]["director_name"] == "Anna Berg" and got["M1-1"]["recommendation"] is None
    assert [v["vote"] for v in got["M1-2"]["filed_votes"]] == ["against"]
    assert list(got) == [f"M1-{n}" for n in range(1, 8)]


def test_evaluation_trace_and_directions(db):  # AC-6, AC-7, AC-7b, AC-8a, AC-8b, AC-110, AC-111, AC-112, AC-113
    seed_facts()
    assert evaluate() == {"evaluated": 7, "unchanged": 0, "skipped_approved": 0, "skipped_override": 0, "policy_version": 0}
    got = items()
    final = {k: (v["recommendation"]["final_direction"], v["recommendation"]["status"]) for k, v in got.items()}
    assert final == {
        "M1-1": ("against", "evaluated"), "M1-2": ("against", "evaluated"), "M1-3": ("refer", "refer"),
        "M1-4": ("for", "evaluated"), "M1-5": ("refer", "refer"), "M1-6": ("refer", "refer"), "M1-7": ("refer", "refer"),
    }  # fmt: skip
    assert all(v["recommendation"]["policy_direction"] == v["recommendation"]["final_direction"] for v in got.values())
    t = trace("M1-1")
    assert t["board.independence"]["outcome"] == "fired" and "45" in t["board.independence"]["reason"] and "50" in t["board.independence"]["reason"]
    assert t["board.tenure_refreshment"]["outcome"] == t["board.election_practices"]["outcome"] == "not_checked"
    assert trace("M1-2")["board.overboarding"]["outcome"] == trace("M1-2")["board.attendance"]["outcome"] == "fired"
    assert trace("M1-3")["pay.quantum"]["outcome"] == "fired"
    assert trace("M1-4")["audit.non_audit_fees"]["outcome"] == trace("M1-4")["audit.auditor_tenure"]["outcome"] == "passed"
    assert trace("M1-5")["climate.shareholder_proposals"]["outcome"] == "not_checked"
    assert trace("M1-6")["general.default_management"]["outcome"] == "passed"
    assert trace("M1-7")["social.shareholder_proposals"]["outcome"] == "not_checked"
    for n in (3, 5, 6, 7):  # outside the pilot: the checks stay in the trace, which ends with the scope entry
        last = items()[f"M1-{n}"]["recommendation"]["trace"][-1]
        assert last == {"issue_id": "pilot.scope", "outcome": "out_of_scope", "fact_ids": [],
                        "reason": "Only director elections and auditor ratification get an automatic direction"}  # fmt: skip
    assert all("pilot.scope" not in trace(f"M1-{n}") for n in (1, 2, 4))


def test_missing_fact_refers(db):  # AC-11
    seed_facts(skip={("ceo_pay_peer_percentile", None)})
    evaluate()
    rec = items()["M1-3"]["recommendation"]
    assert rec["status"] == "refer"
    assert trace("M1-3")["pay.quantum"]["outcome"] == "missing" and "ceo_pay_peer_percentile" in trace("M1-3")["pay.quantum"]["reason"]


def test_ungrounded_fact_never_decides(db):  # AC-12, AC-23b
    seed_facts(skip={("attendance_pct", "Carl Dahl")})
    r = post_fact("attendance_pct", "Carl Dahl", 70, quote_text="Carl Dahl attended every meeting.")
    assert r.status_code == 201 and r.json()["grounded"] is False
    evaluate()
    assert trace("M1-2")["board.attendance"]["outcome"] == "missing"
    assert items()["M1-2"]["recommendation"]["final_direction"] == "against"  # overboarding still fires


def test_engagement_escalation(db):  # AC-13
    with db.begin() as conn:
        conn.execute(text("INSERT INTO stw_engagements (engagement_id, source, company_id, status, escalation_stage) VALUES ('E1', 't', 'TC1', 'stalled', 'vote_against_management')"))
    seed_facts()
    evaluate()
    assert trace("M1-2")["stewardship.engagement_escalation"]["outcome"] == "fired"


def test_active_version_one_skips_a_check(db):  # AC-14
    base = _as("analyst1").get("/api/stewardship/policies/voting_guidelines").json()["active"]
    for p in base["positions"]:
        if p["issue_id"] == "board.attendance":
            p["parameters"]["min_attendance_pct"] = None
    assert _as("approver1").post("/api/stewardship/policies/voting_guidelines/versions", json={"content": base}).json() == {"version": 1}
    assert _as("approver2").post("/api/stewardship/policies/voting_guidelines/activate", json={"version": 1}).status_code == 200
    seed_facts()
    assert evaluate()["policy_version"] == 1
    assert trace("M1-2")["board.attendance"]["outcome"] == "skipped"
    assert items()["M1-2"]["recommendation"]["policy_version"] == 1


def test_evaluating_again_changes_nothing(db, evaluated):  # AC-15
    events = one(db, "SELECT count(*) FROM vote_recommendation_events")
    assert evaluate() == {"evaluated": 0, "unchanged": 7, "skipped_approved": 0, "skipped_override": 0, "policy_version": 0}
    assert one(db, "SELECT count(*) FROM vote_recommendations WHERE meeting_id = 'M1'") == 7
    assert one(db, "SELECT count(*) FROM vote_recommendation_events") == events == 7


def test_fact_validation_and_documents(db):  # AC-20 (was AC-142), AC-23a, AC-23c
    r = post_fact("ceo_tweets", None, 1)  # AC-20 replaces the exact list of AC-142
    detail = r.json()["detail"]
    assert r.status_code == 422 and detail.startswith("Unknown fact key 'ceo_tweets'; allowed: ")
    assert "plan_new_shares" in detail and "plan_dilution_pct" not in detail
    r = post_fact("attendance_pct", "Anna Berg", 96)
    assert r.status_code == 201 and r.json()["grounded"] is True and r.json()["source"] == "manual" and r.json()["created_by"] == "analyst1"
    assert post_fact("attendance_pct", None, 96).status_code == 422  # a director fact names its director
    assert _as("analyst1").post(f"{BASE}/meetings/M1/facts", json={"fact_key": "mandates", "director_name": "A"}).status_code == 422  # no value
    assert post_fact("mandates", "A", 3, document="nope").status_code == 422
    assert _as("analyst1").post(f"{BASE}/meetings/NOPE/facts", json={"fact_key": "mandates"}).status_code == 404
    assert post_fact("women_on_board_pct", "Anna Berg", 36).json()["director_name"] is None  # a company fact has no director
    doc = _as("viewer1").get(f"{BASE}/documents/D1").json()
    assert doc["title"] == "Test Corp 2025 Proxy Statement" and doc["form"] == "DEF 14A" and doc["text"].startswith("Test Corp board_independence_pct: 45.")
    assert _as("viewer1").get(f"{BASE}/documents/NOPE").status_code == 404


def test_viewer_cannot_write(db):  # AC-19k
    for call in (lambda c: c.post(f"{BASE}/meetings/M1/evaluate"), lambda c: c.post(f"{BASE}/recommendations/x/approve"), lambda c: c.post(f"{BASE}/recommendations/x/override", json={"direction": "for", "reason": "x"})):
        r = call(_as("viewer1"))
        assert (r.status_code, r.json()["detail"]) == (403, "Requires role 'analyst' or higher")
    assert _as("viewer1").get(f"{BASE}/meetings/M1").status_code == 200


# --- Sign-off ----------------------------------------------------------------------------------------------------


def rec_id(n):
    return items()[f"M1-{n}"]["recommendation"]["rec_id"]


def act(user, n, action, **body):
    rid = rec_id(n)  # looked up first: it signs in as analyst1
    return _as(user).post(f"{BASE}/recommendations/{rid}/{action}", json=body or None)


def test_approve_rules(db, evaluated):  # AC-16, AC-17a, AC-17b, AC-19e, AC-19h, AC-19i
    r = act("analyst1", 4, "approve")
    assert (r.status_code, r.json()["detail"]) == (403, "Requires role 'approver' for approve vote recommendation")
    r = act("approver1", 4, "approve")
    assert r.status_code == 200, r.text
    assert (r.json()["status"], r.json()["approved_by"]) == ("approved", "approver1")
    approved_at = r.json()["approved_at"]
    assert evaluate()["skipped_approved"] == 1 and items()["M1-4"]["recommendation"]["approved_at"] == approved_at
    for r in (act("approver2", 4, "override", direction="against", reason="x" * 25), act("approver2", 4, "approve")):
        assert (r.status_code, r.json()["detail"]) == (409, "Approved recommendations are final")
    r = act("approver1", 7, "approve")
    assert (r.status_code, r.json()["detail"]) == (409, "A refer recommendation needs an override first")
    assert act("approver1", 1, "nope").status_code == 404


def test_override_flow_and_four_eyes(db, evaluated):  # AC-18a, AC-118, AC-19a, AC-119, AC-19j
    assert act("analyst1", 6, "override", direction="against", reason="too short").status_code == 422
    r = act("analyst1", 6, "override", direction="against", reason="x" * 25)
    assert r.status_code == 200
    assert (r.json()["status"], r.json()["final_direction"], r.json()["policy_direction"], r.json()["override_by"]) == ("override_requested", "against", "refer", "analyst1")
    assert evaluate()["skipped_override"] == 1
    assert act("approver1", 6, "reject-override").json()["status"] == "refer"
    again = act("approver1", 6, "override", direction="against", reason="y" * 25)
    assert again.status_code == 200
    for action, message in (("approve", "approve vote recommendation"), ("reject-override", "reject override")):
        r = act("approver1", 6, action)
        assert (r.status_code, r.json()["detail"]) == (403, f"Four-eyes rule: {message} needs an approver who is not an author")
    done = act("approver2", 6, "approve").json()
    assert (done["status"], done["final_direction"]) == ("approved", "against")
    back = act("approver2", 6, "reject-override")
    assert back.status_code == 409


def test_the_dev_sign_in_approves_its_own_votes_and_policies(db, evaluated):
    for action, status in (("reject-override", "evaluated"), ("approve", "approved")):
        assert act("dev", 1, "override", direction="for", reason="x" * 25).status_code == 200
        assert act("dev", 1, action).json()["status"] == status
    content = _as("dev").get("/api/stewardship/policies/priority_weights").json()["active"]
    assert _as("dev").post("/api/stewardship/policies/priority_weights/versions", json={"content": content}).json() == {"version": 1}
    assert _as("dev").post("/api/stewardship/policies/priority_weights/activate", json={"version": 1}).status_code == 200


def test_reject_override_restores_the_policy_direction(db, evaluated):  # AC-119
    act("analyst1", 6, "override", direction="against", reason="x" * 25)
    r = act("approver1", 6, "reject-override")
    assert (r.status_code, r.json()["status"], r.json()["final_direction"], r.json()["override_by"]) == (200, "refer", "refer", None)
    act("analyst1", 1, "override", direction="for", reason="x" * 25)  # an evaluated item goes back to `evaluated`
    r = act("approver1", 1, "reject-override")
    assert (r.json()["status"], r.json()["final_direction"]) == ("evaluated", "against")


def test_evaluator_cannot_approve_after_a_noop_reevaluation(db, evaluated):  # AC-19b, AC-19c, AC-19g
    assert act("approver1", 4, "approve").json()["evaluated_by"] == "analyst1"
    seed_facts(skip=set(f[:2] for f in FACTS))  # nothing new
    with db.begin() as conn:
        conn.execute(text("UPDATE vote_recommendations SET evaluated_by = 'approver1'"))
    r = act("approver1", 1, "approve")
    assert (r.status_code, r.json()["detail"]) == (403, "Four-eyes rule: approve vote recommendation needs an approver who is not an author")
    assert act("approver2", 1, "approve").status_code == 200


# --- Audit, lists, waiting ---------------------------------------------------------------------------------------


def test_audit_chain_detects_tampering(db, evaluated):  # AC-20, AC-21
    act("approver1", 4, "approve")
    assert _as("viewer1").get(f"{BASE}/audit/verify").json() == {"valid": True, "events": 8, "broken_event_ids": []}
    event = one(db, "SELECT event_id FROM vote_recommendation_events WHERE action = 'approve'")
    original = db.connect().execute(text(f"SELECT before::text, actor_role FROM vote_recommendation_events WHERE event_id = {event}")).one()
    tampered = {  # column: (SQL that changes it, its parameters, SQL that restores it, its parameters)
        "before": ("before = CAST(:v AS jsonb)", {"v": '{"x": 1}'}, "before = CAST(:v AS jsonb)", {"v": original[0]}),
        "actor_role": ("actor_role = :v", {"v": "viewer"}, "actor_role = :v", {"v": original[1]}),
        "at": ("at = at + interval '1 second'", {}, "at = at - interval '1 second'", {}),
    }
    for column, (change, bad, restore, good) in tampered.items():
        with db.begin() as conn:
            conn.execute(text(f"UPDATE vote_recommendation_events SET {change} WHERE event_id = {event}"), bad)
        verdict = _as("viewer1").get(f"{BASE}/audit/verify").json()
        assert verdict["valid"] is False and verdict["broken_event_ids"] == [event], column
        with db.begin() as conn:
            conn.execute(text(f"UPDATE vote_recommendation_events SET {restore} WHERE event_id = {event}"), good)
    assert _as("viewer1").get(f"{BASE}/audit/verify").json()["valid"] is True


def test_events_record_actor_and_role(db, evaluated):
    row = db.connect().execute(text("SELECT actor, actor_role, action, prev_hash FROM vote_recommendation_events ORDER BY event_id LIMIT 1")).one()
    assert tuple(row) == ("analyst1", "analyst", "evaluate", "GENESIS")


def test_meeting_list_and_waiting_count(db):  # AC-24, AC-24b
    meeting_on(db, "2099-05-14")
    assert _as("analyst1").get(f"{BASE}/meetings").json() == []  # no facts or recommendations yet
    all_meetings = _as("analyst1").get(f"{BASE}/meetings?status=all").json()
    assert [(m["meeting_id"], m["company_name"], m["items"], m["open_items"], m["against_items"]) for m in all_meetings] == [("M1", "Test Corp", 7, 7, 0)]
    seed_facts()
    evaluate()
    got = _as("analyst1").get(f"{BASE}/meetings").json()
    assert [(m["meeting_id"], m["items"], m["open_items"], m["against_items"]) for m in got] == [("M1", 7, 7, 2)]  # AC-120
    waiting = _as("analyst1").get("/api/waiting").json()
    assert waiting["ballots"] == 7 and waiting["total"] == waiting["review"] + waiting["decisions"] + 7
    act("approver1", 4, "approve")
    assert _as("analyst1").get("/api/waiting").json()["ballots"] == 6
    assert _as("analyst1").get(f"{BASE}/meetings?status=bogus").status_code == 422


def test_meeting_list_counts_directions_and_filters_by_date(db, evaluated):
    [row] = _as("analyst1").get(f"{BASE}/meetings").json()
    assert row["for_items"] + row["against_items"] + row["abstain_items"] <= row["items"]
    assert row["against_items"] == 2 and row["for_items"] > 0
    listed = lambda since: [m["meeting_id"] for m in _as("analyst1").get(f"{BASE}/meetings?status=all&since={since}").json()]  # noqa: E731
    assert listed("2025-01-01") == ["M1"] and listed("2025-05-14") == ["M1"] and listed("2025-05-15") == []


def test_meetings_filter_by_company_uuid(db):  # AC-60
    listed = lambda cu: [m["meeting_id"] for m in _as("analyst1").get(f"{BASE}/meetings?status=all&company_uuid={cu}").json()]  # noqa: E731
    assert listed(CU1) == ["M1"]
    assert listed("c1c1c1c1-0000-4000-8000-000000000002") == []


def test_benchmark_needs_five_peers(db, evaluated):
    def peer(n, value):
        with db.begin() as conn:
            conn.execute(text("INSERT INTO stw_companies (company_id, source, name, sector) VALUES (:c, 't', :c, 'Utilities')"), {"c": f"P{n}"})
            conn.execute(text("INSERT INTO vote_meetings (meeting_id, source, company_id) VALUES (:m, 't', :c)"), {"m": f"PM{n}", "c": f"P{n}"})
            conn.execute(text("INSERT INTO vote_governance_facts (fact_id, meeting_id, fact_key, value_num, grounded, source, created_by) "
                              "VALUES (:f, :m, 'ceo_pay_peer_percentile', :v, true, 't', 't')"), {"f": f"PF{n}", "m": f"PM{n}", "v": value})  # fmt: skip

    def bench():
        facts = _as("analyst1").get(f"{BASE}/meetings/M1").json()["facts"]
        return next(f for f in facts if f["fact_key"] == "ceo_pay_peer_percentile")["benchmark"]

    for n, v in enumerate([10, 20, 30, 40], 1):
        peer(n, v)
    assert bench() is None
    peer(5, 99)
    assert bench() == {"value": 95.0, "median": 30.0, "peers": 5, "percentile": 80}


# --- Demo loader -------------------------------------------------------------------------------------------------


def demo_dir(tmp_path, *, date="2025-05-14", quote_text="Nucor attendance_pct for Anna Berg: 96."):
    import json

    (tmp_path / "documents").mkdir()
    html = f"<html><style>p {{}}</style><body><p>Proxy   statement</p><p>{quote_text}</p><script>x()</script></body></html>"
    (tmp_path / "documents" / "def14a.htm").write_text(html)
    (tmp_path / "documents.json").write_text(json.dumps([{"file": "def14a.htm", "isin": "US0000000001", "title": "Test Corp DEF 14A", "form": "DEF 14A", "filed_at": "2025-03-30", "source_url": "https://example.test/def14a"}]))
    fact = {"isin": "US0000000001", "meeting_date": date, "file": "def14a.htm", "director_name": "Anna Berg", "fact_key": "attendance_pct", "value_num": 96, "page": 3, "quote": "Nucor attendance_pct for Anna Berg: 96."}
    (tmp_path / "facts.json").write_text(json.dumps([fact, {**fact, "fact_key": "mandates", "value_num": 3, "quote": "Anna Berg sits on a board of a different company."}]))
    return tmp_path


def test_load_demo_is_idempotent_and_grounds_quotes(db, tmp_path):
    from arp.db.session import transaction
    from arp.domains.stewardiq.vote_demo import html_text, load_demo

    assert html_text("<p>a</p> <script>b</script><p>c   d</p>") == "a c d"
    with db.begin() as conn:
        conn.execute(text("UPDATE vote_meetings SET isin = 'US0000000001' WHERE meeting_id = 'M1'"))
        conn.execute(text("INSERT INTO vote_meetings (meeting_id, source, isin, meeting_date) VALUES ('OWN', 'vds', 'US0000000001', '2025-05-14T00:00:00+00')"))
    folder = demo_dir(tmp_path)
    dsn = db.url.render_as_string(hide_password=False)
    assert load_demo(folder, dsn) == {"documents": 1, "facts": 2}  # on our own meeting, not on the other source's
    assert load_demo(folder, dsn) == {"documents": 0, "facts": 0}
    facts = {f["fact_key"]: f for f in _as("viewer1").get(f"{BASE}/meetings/OWN").json()["facts"]}
    assert _as("viewer1").get(f"{BASE}/meetings/M1").json()["facts"] == []
    assert (facts["attendance_pct"]["grounded"], facts["mandates"]["grounded"]) == (True, False)
    assert (facts["attendance_pct"]["source"], facts["attendance_pct"]["created_by"], facts["attendance_pct"]["page"]) == ("demo", "system", 3)
    doc = _as("viewer1").get(f"{BASE}/documents/{facts['attendance_pct']['document_id']}").json()
    assert doc["text"] == "Proxy statement Nucor attendance_pct for Anna Berg: 96." and str(doc["filed_at"]) == "2025-03-30" and doc["form"] == "DEF 14A"
    with transaction(dsn) as s:
        assert s.execute(text("SELECT company_id FROM vote_documents WHERE title = 'Test Corp DEF 14A'")).scalar() is None  # no stw_companies row for this ISIN
    with db.begin() as conn:
        conn.execute(text("INSERT INTO stw_companies (company_id, source, name) VALUES ('isin_US0000000001', 't', 'Test Corp')"))
        conn.execute(text("DELETE FROM vote_governance_facts WHERE source = 'demo'; DELETE FROM vote_documents WHERE title = 'Test Corp DEF 14A'"))
    load_demo(folder, dsn)
    with transaction(dsn) as s:
        assert s.execute(text("SELECT company_id FROM vote_documents WHERE title = 'Test Corp DEF 14A'")).scalar() == "isin_US0000000001"


def test_load_demo_names_the_meeting_it_cannot_find(db, tmp_path):
    from typer.testing import CliRunner

    from arp import cli

    folder = demo_dir(tmp_path)
    runner = CliRunner()
    r = runner.invoke(cli.app, ["voting", "load-demo", str(folder)])
    assert (r.exit_code, "No meeting for US0000000001 2025-05-14" in r.output) == (1, True)
    with db.begin() as conn:
        conn.execute(text("UPDATE vote_meetings SET isin = 'US0000000001'"))
        conn.execute(text("INSERT INTO vote_meetings (meeting_id, source, isin, meeting_date) VALUES ('M2', 't', 'US0000000001', '2025-05-14T00:00:00+00')"))
    r = runner.invoke(cli.app, ["voting", "load-demo", str(folder)])
    assert (r.exit_code, "Several meetings for US0000000001 2025-05-14" in r.output) == (1, True)
    with db.begin() as conn:
        conn.execute(text("DELETE FROM vote_meetings WHERE meeting_id = 'M2'"))
    r = runner.invoke(cli.app, ["voting", "load-demo", str(folder)])
    assert (r.exit_code, r.output.strip()) == (0, "documents 1, facts 2 created\nExample policies skipped: the active guidelines have no rules")  # AC-39a: load-demo also adds the examples


def test_load_demo_reports_a_bad_fact_and_a_missing_field(db, tmp_path):
    import json

    from typer.testing import CliRunner

    from arp import cli

    with db.begin() as conn:
        conn.execute(text("UPDATE vote_meetings SET isin = 'US0000000001' WHERE meeting_id = 'M1'"))
    folder = demo_dir(tmp_path)
    facts = json.loads((folder / "facts.json").read_text())
    (folder / "facts.json").write_text(json.dumps([{**facts[0], "fact_key": "ceo_tweets"}]))
    r = CliRunner().invoke(cli.app, ["voting", "load-demo", str(folder)])
    assert r.exit_code == 1 and "Unknown fact key 'ceo_tweets'" in r.output
    (folder / "facts.json").write_text(json.dumps([{k: v for k, v in facts[0].items() if k != "isin"}]))
    r = CliRunner().invoke(cli.app, ["voting", "load-demo", str(folder)])
    assert r.exit_code == 1 and "no 'isin'" in r.output


# --- Guidelines with rules (voting-rules-engine slice 1) -----------------------------------------------------------


VERSIONS, ACTIVATE = "/api/stewardship/policies/voting_guidelines/versions", "/api/stewardship/policies/voting_guidelines/activate"


def backtest(body=None, user="analyst1") -> dict:
    """Start a backtest and wait for the in-process job to end it; the finished document."""
    from arp.job_runtime.jobs import join_in_process_jobs

    r = _as(user).post(f"{BASE}/backtests", json=body or {"version": 1, "baseline_version": 0, "seasons": [2025]})
    assert r.status_code == 202, r.text
    join_in_process_jobs()
    return _as(user).get(f"{BASE}/backtests/{r.json()['backtest_id']}").json()


def activate_starter(db):
    from arp.stewardship import voting_rules

    assert _as("approver1").post(VERSIONS, json={"content": voting_rules.starter()}).json() == {"version": 1}
    assert backtest()["status"] == "done"
    assert _as("approver2").post(ACTIVATE, json={"version": 1}).status_code == 200


def test_saving_rules_refuses_an_unknown_fact(db):  # AC-21
    from arp.stewardship import voting_rules

    bad = voting_rules.starter()
    bad["rules"][0]["fires_if"] = {"fact": "ceo_tweets", "op": ">", "value": 1}
    r = _as("analyst1").post("/api/stewardship/policies/voting_guidelines/versions", json={"content": bad})
    assert r.status_code == 422 and "ceo_tweets" in r.json()["detail"]
    assert [v["version"] for v in _as("analyst1").get("/api/stewardship/policies/voting_guidelines").json()["versions"]] == [0]


def test_a_shareholder_proponent_makes_the_election_contested(db):  # AC-22, meeting_context
    seed_facts()
    activate_starter(db)
    with db.begin() as conn:
        conn.execute(text("UPDATE vote_items SET proponent = 'shareholder' WHERE meeting_id = 'M1' AND item_id = 'M1-2'"))
    evaluate()
    directors = [v for v in items().values() if v["kind"] == "director_election"]
    assert directors and all(d["recommendation"]["policy_direction"] == "refer" for d in directors)
    assert all(d["recommendation"]["trace"][-1]["reason"] == "constraint: board.contested" for d in directors)


def test_rules_decide_the_meeting_and_the_csv_names_the_deciding_positions(db):  # AC-24, AC-24a
    seed_facts()
    activate_starter(db)
    assert evaluate()["policy_version"] == 1
    got = items()
    assert {k: v["recommendation"]["policy_direction"] for k, v in got.items() if k in ("M1-3", "M1-4", "M1-5", "M1-6")} == {
        "M1-3": "against", "M1-4": "for", "M1-5": "for", "M1-6": "refer",
    }  # fmt: skip
    last = got["M1-3"]["recommendation"]["trace"][-1]
    assert last["issue_id"] == "engine.decision" and last["reason"] == "house rule: pay.quantum" and last["rule_id"] is None
    assert got["M1-3"]["recommendation"]["trace"][0].get("rule_id") and got["M1-3"]["kind"] == "say_on_pay"
    rows = _as("analyst1").get(f"{BASE}/export.csv?meeting_id=M1").text.splitlines()
    by_item = {line.split(",")[2]: line.split(",") for line in rows[1:]}
    assert by_item["3"][8] == "pay.quantum" and by_item["4"][8] == ""


def starter_without(test_filter=None, **change):
    from arp.stewardship import voting_rules

    content = voting_rules.starter()
    if test_filter:
        content["tests"] = [t for t in content["tests"] if test_filter(t)]
    return {**content, **change}


def test_rules_check_endpoint_runs_the_tests(db):  # AC-25, AC-26, AC-26a
    from arp.stewardship import voting_rules

    body = _as("analyst1").post(f"{BASE}/rules/check", json={"content": voting_rules.starter()}).json()
    assert body["errors"] == [] and body["untested"] == [] and body["tests"] and all(t["ok"] for t in body["tests"])
    content = starter_without(lambda t: not (t["rule_id"] == "board.attendance" and t["expect"] == "missing"))
    assert _as("analyst1").post(f"{BASE}/rules/check", json={"content": content}).json()["untested"] == [{"rule_id": "board.attendance", "needs": ["missing"]}]
    bad = _as("analyst1").post(f"{BASE}/rules/check", json={"content": {**voting_rules.starter(), "rules": "x"}})
    assert bad.status_code == 200 and bad.json()["errors"] and bad.json()["tests"] == []
    assert _as("viewer1").post(f"{BASE}/rules/check", json={"content": {}}).status_code == 403


def test_malformed_tests_are_errors_not_a_crash(db):
    from arp.stewardship import voting_rules

    good = voting_rules.starter()["tests"][0]
    for broken in ({"facts": 5}, {"facts": ["a"]}, {"rule_id": ["a"]}, {"name": 3}, {"sector": 5}, {"market": ["EU"]}, {"roles": 5}, {"roles": [1]}):
        content = {**voting_rules.starter(), "tests": [{**good, **broken}]}
        body = _as("analyst1").post(f"{BASE}/rules/check", json={"content": content})
        assert body.status_code == 200 and body.json()["errors"] and body.json()["tests"] == [], broken
        assert _as("analyst1").post("/api/stewardship/policies/voting_guidelines/versions", json={"content": content, "note": ""}).status_code == 422, broken
    for tests in (5, "x", {"a": 1}):
        body = _as("analyst1").post(f"{BASE}/rules/check", json={"content": {**voting_rules.starter(), "tests": tests}}).json()
        assert body["errors"] == ["tests must be a list of tests"]


def test_starter_and_fact_catalogue_endpoints(db):
    starter = _as("viewer1").get(f"{BASE}/rules/starter").json()
    assert len(starter["positions"]) == 46 and starter["rules"] and starter["tests"]
    facts = {f["key"]: f for f in _as("viewer1").get(f"{BASE}/rules/facts").json()}
    assert facts["plan_new_shares"]["sources"] == ["DEF 14A"] and "prompt" not in facts["plan_new_shares"]


def test_activation_needs_tested_rules(db):  # AC-27, AC-28
    failing = starter_without()
    next(t for t in failing["tests"] if t["rule_id"] == "board.attendance" and t["expect"] == "passed")["facts"] = {"attendance_pct": 10}
    assert _as("approver1").post(VERSIONS, json={"content": failing}).json() == {"version": 1}
    r = _as("approver2").post(ACTIVATE, json={"version": 1})
    assert (r.status_code, r.json()["detail"]) == (422, "Rules are not tested: 0 tests missing, 1 failing")
    assert _as("analyst1").get("/api/stewardship/policies/voting_guidelines").json()["active_version"] == 0
    plain = _as("approver1").get("/api/stewardship/policies/voting_guidelines").json()["active"]
    assert _as("approver1").post(VERSIONS, json={"content": plain}).json() == {"version": 2}
    assert _as("approver2").post(ACTIVATE, json={"version": 2}).status_code == 200


# --- Backtests (voting-rules-engine slice 3) ---------------------------------------------------------------------


def test_a_backtest_counts_the_season_and_changes_nothing(db):  # AC-33, AC-34
    from arp.stewardship import voting_rules

    seed_facts()
    assert _as("approver1").post(VERSIONS, json={"content": voting_rules.starter()}).status_code == 200
    recs, events = one(db, "SELECT count(*) FROM vote_recommendations"), one(db, "SELECT count(*) FROM vote_recommendation_events")
    done = backtest()
    assert done["status"] == "done" and done["version"] == 1 and done["baseline_version"] == 0 and done["years"] == [2025]
    season = done["seasons"]["2025"]
    assert season["items"] == one(db, "SELECT count(*) FROM vote_items i JOIN vote_meetings m USING (meeting_id) WHERE extract(year from m.meeting_date) = 2025")
    assert season["conflicts"] == [] and done["total"]["items"] == season["items"] and season["baseline"]["items"] == season["items"]
    change = next(c for c in done["changes"] if c["item_id"] == "M1-3")
    assert (change["from"], change["to"], change["company"], change["season"], change["kind"]) == ("refer", "against", "Test Corp", 2025, "say_on_pay")
    assert change["rule_ids"] == ["pay.quantum"] and done["changes_total"] == len(done["changes"])
    assert (one(db, "SELECT count(*) FROM vote_recommendations"), one(db, "SELECT count(*) FROM vote_recommendation_events")) == (recs, events)
    assert [b["backtest_id"] for b in _as("viewer1").get(f"{BASE}/backtests?version=1").json()] == [done["backtest_id"]]
    assert _as("viewer1").get(f"{BASE}/backtests?version=1").json()[0]["changes"] == []
    assert _as("viewer1").get(f"{BASE}/backtests?version=2").json() == []


def test_a_backtest_needs_seasons_and_a_known_version(db):  # AC-38
    r = _as("analyst1").post(f"{BASE}/backtests", json={"version": 0, "seasons": []})
    assert r.status_code == 422 and r.json()["detail"] == "seasons must name at least one year"
    r = _as("analyst1").post(f"{BASE}/backtests", json={"version": 7, "seasons": [2025]})
    assert (r.status_code, r.json()["detail"]) == (404, "Unknown version 7")
    r = _as("analyst1").post(f"{BASE}/backtests", json={"version": 0, "baseline_version": 9, "seasons": [2025]})
    assert (r.status_code, r.json()["detail"]) == (404, "Unknown version 9")
    r = _as("analyst1").post(f"{BASE}/backtests", json={"version": 0, "seasons": [2025], "vote_source": "provider"})
    assert r.status_code == 422
    assert _as("viewer1").post(f"{BASE}/backtests", json={"version": 0, "seasons": [2025]}).status_code == 403
    assert _as("viewer1").get(f"{BASE}/backtests/vbt_nope").status_code == 404


def test_rules_need_a_finished_backtest_to_be_activated(db):  # AC-37
    from arp.stewardship import voting_backtest, voting_rules

    assert _as("approver1").post(VERSIONS, json={"content": voting_rules.starter()}).json() == {"version": 1}
    refused = _as("approver2").post(ACTIVATE, json={"version": 1})
    assert (refused.status_code, refused.json()["detail"]) == (422, "Rules need a finished backtest without conflicts")
    dsn = os.environ["ARP_POSTGRES_DSN"]
    waiting = voting_backtest.create(dsn, {"version": 1}, "approver1")
    refused = _as("approver2").post(ACTIVATE, json={"version": 1})
    assert (refused.status_code, refused.json()["detail"]) == (422, voting_backtest.STILL_RUNNING)
    voting_backtest.fail(dsn, waiting, "stopped")
    assert _as("approver2").post(ACTIVATE, json={"version": 1}).json()["detail"] == voting_backtest.NOT_FINISHED
    assert backtest({"version": 1, "baseline_version": None, "seasons": [2031]})["total"]["items"] == 0  # no item: not enough
    assert _as("approver2").post(ACTIVATE, json={"version": 1}).status_code == 422
    done = backtest()
    assert voting_backtest.gate_message(os.environ["ARP_POSTGRES_DSN"], 1) is None and done["status"] == "done"
    assert _as("approver2").post(ACTIVATE, json={"version": 1}).status_code == 200


def test_a_conflict_in_the_backtest_blocks_the_activation(db):
    from arp.stewardship import voting_rules

    content = voting_rules.starter()
    for rule_id, result in (("c.a", "for"), ("c.b", "against")):
        content["rules"].append({"rule_id": rule_id, "issue_id": "board.responsiveness", "level": "constraint", "kinds": ["director_election"],
                                 "fires_if": None, "result": result, "rationale": "x"})  # fmt: skip
        content["tests"].append({"rule_id": rule_id, "name": "fires", "facts": {}, "expect": "fired"})
    for rule_id in ("c.d", "c.e"):  # two rules that agree are no conflict
        content["rules"].append({"rule_id": rule_id, "issue_id": "audit.auditor_tenure", "level": "constraint", "kinds": ["auditor_ratification"],
                                 "fires_if": None, "result": "against", "rationale": "x"})  # fmt: skip
        content["tests"].append({"rule_id": rule_id, "name": "fires", "facts": {}, "expect": "fired"})
    assert _as("approver1").post(VERSIONS, json={"content": content}).status_code == 200
    done = backtest()
    assert done["status"] == "done" and {c["item_id"] for c in done["total"]["conflicts"]} == {"M1-1", "M1-2"}  # the two elections, no other item
    assert all(c["rule_ids"] == ["c.a", "c.b"] for c in done["total"]["conflicts"])
    assert _as("approver2").post(ACTIVATE, json={"version": 1}).status_code == 422


def test_a_backtest_can_compare_with_a_provider(db):
    with db.begin() as conn:
        conn.execute(text("INSERT INTO vote_provider_recommendations (file, line, item_id, provider, recommendation, status) VALUES ('f', 1, 'M1-1', 'ISS', 'for', 'accepted')"))
    seed_facts()
    done = backtest({"version": 0, "seasons": [2025], "provider": "ISS"})
    assert done["baseline_version"] is None and done["seasons"]["2025"]["baseline"] is None
    # the filed votes (N-PX) stay the first source; the one provider row is the only one compared with the provider
    assert done["total"]["vs_provider"]["checked"] == 1 and done["total"]["vs_votes"]["checked"] > 1
    by_provider = backtest({"version": 0, "seasons": [2025], "provider": "ISS", "vote_source": "provider"})
    assert by_provider["total"]["vs_votes"] == by_provider["total"]["vs_provider"] and by_provider["total"]["vs_votes"]["checked"] == 1


def test_a_job_given_up_ends_the_backtest_after_two_attempts(db):
    from arp.job_runtime import jobs
    from arp.runtime import job_handlers, job_kinds
    from arp.stewardship import voting_backtest

    job_kinds.register_job_kinds()
    assert jobs._KINDS["vote_backtest"].max_attempts == 2 and jobs._KINDS["vote_backtest"].on_fail is job_handlers.vote_backtest_gave_up
    dsn = os.environ["ARP_POSTGRES_DSN"]
    queued = voting_backtest.create(dsn, {"version": 0, "baseline_version": None, "seasons": [2025], "vote_source": "npx", "provider": None}, "analyst1")
    job_handlers.vote_backtest_gave_up({"backtest_id": queued, "settings": jobs.settings_patch(get_settings())}, "interrupted")
    assert voting_backtest.get(dsn, queued)["status"] == "failed" and voting_backtest.get(dsn, queued)["error"] == "interrupted"


def test_a_withhold_of_the_policy_counts_as_against_in_both_versions(db):
    from arp.stewardship import voting_rules

    content = voting_rules.starter()
    content["rules"].append({"rule_id": "w.rule", "issue_id": "board.responsiveness", "level": "constraint", "kinds": ["auditor_ratification"],
                             "fires_if": None, "result": "withhold", "rationale": "x"})  # fmt: skip
    content["tests"].append({"rule_id": "w.rule", "name": "fires", "facts": {}, "expect": "fired"})
    assert _as("approver1").post(VERSIONS, json={"content": content}).status_code == 200
    assert _as("approver1").post(VERSIONS, json={"content": content}).status_code == 200
    seed_facts()
    done = backtest({"version": 1, "baseline_version": 2, "seasons": [2025]})
    allowed = {"for", "against", "refer", "abstain"}
    assert set(done["total"]["directions"]) <= allowed and set(done["total"]["baseline"]["directions"]) <= allowed
    assert done["total"]["directions"] == done["total"]["baseline"]["directions"] and done["changes"] == []


def test_a_backtest_that_raises_ends_as_failed(db, monkeypatch):
    from arp.domains.stewardiq import vote_backtest

    def boom(*_args):
        raise RuntimeError("database lost")

    monkeypatch.setattr(vote_backtest, "evaluate_rows", boom)
    done = backtest({"version": 0, "seasons": [2025]})
    assert done["status"] == "failed" and done["error"] == "RuntimeError: database lost"


def test_a_backtest_counts_the_season_in_utc_and_ignores_the_engagement_state(db):
    """No look-ahead: the engagement escalation of today does not change a past season. Meetings count in UTC."""
    from arp.db.session import engine
    from arp.stewardship import voting_rules

    with db.begin() as conn:
        name = conn.execute(text("SELECT current_database()")).scalar()
        conn.execute(text("UPDATE vote_meetings SET meeting_date = '2025-12-31T22:00:00-05'"))  # 1 January 2026, 03:00 UTC
        conn.execute(text("INSERT INTO stw_engagements (engagement_id, source, company_id, status, escalation_stage) VALUES ('E1', 't', 'TC1', 'open', 'public_statement')"))
    plain, with_rule = voting_rules.starter(), voting_rules.starter()
    with_rule["rules"].append({"rule_id": "esc.rule", "issue_id": "board.responsiveness", "level": "constraint", "kinds": ["auditor_ratification"],
                               "fires_if": {"fact": "engagement_escalating", "op": "==", "value": True}, "result": "against", "rationale": "x"})  # fmt: skip
    with_rule["tests"].append({"rule_id": "esc.rule", "name": "fires", "facts": {"engagement_escalating": True}, "expect": "fired"})
    assert [_as("approver1").post(VERSIONS, json={"content": c}).json() for c in (plain, with_rule)] == [{"version": 1}, {"version": 2}]
    seed_facts()
    with db.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:  # a session in another time zone must not move the season
        conn.execute(text(f"ALTER DATABASE {name} SET timezone TO 'America/New_York'"))
    engine().dispose()  # the pooled connections keep the old setting
    try:
        assert backtest({"version": 1, "seasons": [2025]})["total"]["items"] == 0
        one_year, other = backtest({"version": 1, "seasons": [2026]}), backtest({"version": 2, "seasons": [2026]})
    finally:
        with db.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            conn.execute(text(f"ALTER DATABASE {name} RESET timezone"))
        engine().dispose()
    assert one_year["total"]["items"] == len(ITEMS) and one_year["seasons"].keys() == {"2026"}
    assert one_year["total"]["directions"] == other["total"]["directions"]  # the escalation of today is not applied to the past
    assert one_year["total"]["directions"]["for"] >= 1


def test_backtests_are_listed_newest_first_and_years_are_bounded(db):
    first, second = backtest({"version": 0, "seasons": [2025]}), backtest({"version": 0, "seasons": [2024]})
    assert [b["backtest_id"] for b in _as("viewer1").get(f"{BASE}/backtests?version=0").json()] == [second["backtest_id"], first["backtest_id"]]
    assert _as("analyst1").post(f"{BASE}/backtests", json={"version": 0, "seasons": [1000000000000]}).status_code == 422
