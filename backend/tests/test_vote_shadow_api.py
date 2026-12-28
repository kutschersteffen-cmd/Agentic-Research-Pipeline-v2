"""stewardiq-stewardos slice 1b (Schattensaison 2026): freeze, reopen, dates, readiness, comparison, disagreement
classes, N-PX row ledger and provider files against a database at Alembic head. Uses the F-meeting, F-facts and F-filed
of test_stewardship_voting_api. Skipped without ARP_TEST_POSTGRES_DSN."""

# ruff: noqa: F811  (the fixtures are imported from test_stewardship_voting_api and used by name)
from __future__ import annotations

import hashlib
import json

import pytest
from sqlalchemy import text

from arp.db.session import transaction
from arp.domains.stewardiq import vote_shadow
from tests.test_stewardship_voting_api import (  # noqa: F401
    BASE,
    DSN,
    _as,
    act,
    db,
    evaluate,
    evaluated,
    head_db,
    items,
    one,
    post_fact,
    seed_facts,
    trace,
)

pytestmark = pytest.mark.skipif(not DSN, reason="ARP_TEST_POSTGRES_DSN not set -- opt-in Postgres integration test")
REASON = "x" * 25
CLASS = {"item_id": "M1-1", "source": "npx", "class": "policy_difference", "reason": REASON}


def freeze(user="analyst1"):
    return _as(user).post(f"{BASE}/meetings/M1/freeze")


def get_freeze(user="viewer1"):
    return _as(user).get(f"{BASE}/meetings/M1/freeze")


def check(source=None):
    return _as("viewer1").get(f"{BASE}/check?meeting_id=M1" + (f"&source={source}" if source else "")).json()


def meeting():
    return _as("viewer1").get(f"{BASE}/meetings/M1").json()


def put_dates(body, user="analyst1"):
    return _as(user).put(f"{BASE}/meetings/M1/dates", json=body)


@pytest.fixture
def frozen(db, evaluated):
    assert freeze().status_code == 201


def fact_id(db, key):
    return one(db, f"SELECT fact_id FROM vote_governance_facts WHERE fact_key = '{key}'")


# --- Freeze ------------------------------------------------------------------------------------------------------


def test_freeze_stores_a_hashed_snapshot(db, evaluated):  # AC-121, AC-122, AC-123, AC-206
    events = one(db, "SELECT count(*) FROM vote_recommendation_events")
    r = freeze()
    body = r.json()
    assert r.status_code == 201 and (body["frozen_by"], body["policy_version"], body["items"], body["version"]) == ("analyst1", 0, 7, 1)
    assert len(body["sha256"]) == 64 and body["sha256"] == body["sha256"].lower()
    got = get_freeze().json()
    assert got["valid"] is True and [e["item_id"] for e in got["snapshot"]] == [f"M1-{n}" for n in range(1, 8)]
    digest = hashlib.sha256(json.dumps(got["snapshot"], sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()
    assert digest == got["sha256"] == body["sha256"]
    assert one(db, "SELECT count(*) FROM vote_recommendation_events") == events  # no audit events
    assert _as("viewer1").get(f"{BASE}/audit/verify").json()["valid"] is True
    with db.begin() as conn:
        conn.execute(text("UPDATE vote_meeting_freezes SET snapshot = jsonb_set(snapshot, '{0,policy_direction}', '\"for\"')"))
    assert get_freeze().json()["valid"] is False


def test_freeze_refusals(db):  # AC-124, AC-125, AC-127, AC-126
    seed_facts()
    r = freeze()
    assert (r.status_code, r.json()["detail"]) == (409, "Evaluate every item before freezing")
    assert (_as("viewer1").get(f"{BASE}/meetings/M1/freeze").status_code, get_freeze().json()["detail"]) == (404, "Meeting was never frozen")
    evaluate()
    r = freeze("viewer1")
    assert (r.status_code, r.json()["detail"]) == (403, "Requires role 'analyst' or higher")
    assert freeze().status_code == 201
    r = freeze()
    assert (r.status_code, r.json()["detail"]) == (409, "Meeting is already frozen")
    before = meeting()
    r = _as("analyst1").post(f"{BASE}/meetings/M1/evaluate")
    assert (r.status_code, r.json()["detail"]) == (409, "Meeting is frozen")
    assert meeting() == {**before}
    assert _as("analyst1").post(f"{BASE}/meetings/NOPE/freeze").status_code == 404


def test_overrides_and_approvals_leave_the_snapshot_alone(db, frozen):  # AC-126b, AC-126c, AC-130
    snapshot = get_freeze().json()
    assert act("analyst1", 6, "override", direction="against", reason=REASON).status_code == 200
    assert act("approver2", 6, "approve").status_code == 200
    rec = items()["M1-6"]["recommendation"]
    assert (rec["status"], rec["final_direction"]) == ("approved", "against")
    again = get_freeze().json()
    assert again["valid"] is True and again == snapshot
    assert next(e for e in again["snapshot"] if e["item_id"] == "M1-6")["final_direction"] == "refer"
    assert (check()["checked"], check()["agreement_pct"], check()["not_checkable"]) == (3, 66.7, 4)
    with db.begin() as conn:
        conn.execute(text("UPDATE vote_recommendations SET policy_direction = 'for' WHERE item_id = 'M1-2'"))
    got = check()
    assert (got["checked"], got["agreement_pct"], [d["item_id"] for d in got["disagreements"]]) == (3, 66.7, ["M1-1"])  # the snapshot counts


# --- Reopen ------------------------------------------------------------------------------------------------------


def test_reopen_and_refreeze_make_a_new_version(db, frozen):  # AC-200, AC-201, AC-202, AC-208, AC-212
    first = get_freeze().json()
    r = _as("analyst1").post(f"{BASE}/meetings/M1/reopen", json={"reason": "too short"})
    assert (r.status_code, r.json()["detail"]) == (422, "reason needs at least 20 characters")
    reason = "Supplement of 2 May changes item 6 text"
    r = _as("analyst1").post(f"{BASE}/meetings/M1/reopen", json={"reason": reason})
    assert r.status_code == 200 and (r.json()["version"], r.json()["reopened_by"], r.json()["frozen_at"]) == (1, "analyst1", first["frozen_at"])
    assert meeting()["frozen_at"] is None
    assert (check()["frozen_meetings"], check()["checked"]) == (0, 0)
    r = _as("analyst1").post(f"{BASE}/meetings/M1/reopen", json={"reason": reason})
    assert (r.status_code, r.json()["detail"]) == (409, "Meeting is not frozen")
    evaluate()
    assert freeze().json()["version"] == 2
    got = get_freeze().json()
    assert got["version"] == 2 and [v["version"] for v in got["versions"]] == [1, 2]
    assert got["versions"][1]["change_reason"] == reason and got["versions"][0]["reopened_at"] is not None
    assert got["versions"][0]["sha256"] == first["sha256"] and got["change_reason"] == reason
    assert (check()["reopened_meetings"], check()["frozen_meetings"]) == (1, 1)


def test_reopen_of_a_meeting_never_frozen(db, evaluated):  # AC-212
    r = _as("analyst1").post(f"{BASE}/meetings/M1/reopen", json={"reason": REASON})
    assert (r.status_code, r.json()["detail"]) == (409, "Meeting is not frozen")


# --- Comparison and classes --------------------------------------------------------------------------------------


def test_check_counts_only_frozen_meetings(db, evaluated):  # AC-128, AC-129
    got = check()
    assert (got["frozen_meetings"], got["checked"], got["agreement_pct"], got["not_checkable"], got["disagreements"]) == (0, 0, None, 0, [])
    freeze()
    got = check()
    assert (got["source"], got["frozen_meetings"], got["checked"], got["agreement_pct"], got["not_checkable"]) == ("npx", 1, 3, 66.7, 4)
    (d,) = got["disagreements"]
    assert (d["item_id"], d["filed"], d["policy"], d["issue_ids"], d["class_status"], d["version"]) == ("M1-1", "for", "against", ["board.independence"], "open", 1)
    assert (d["proposed_class"], d["class"], d["item_number"], d["company_name"]) == (None, None, "1", "Test Corp")
    assert got["by_class"] == {"factual_error": 0, "policy_difference": 0, "timing": 0, "judgment": 0, "open": 1}


def test_quarantined_and_conflicting_votes_do_not_count(db, frozen):  # AC-131, AC-131b, AC-131c
    with db.begin() as conn:
        conn.execute(text("INSERT INTO vote_npx_rows (file, line, status, reason, decision_id) VALUES ('t.csv', 2, 'quarantined', 'conflicting_votes', 'D1')"))
    got = check()
    assert (got["checked"], got["agreement_pct"], got["disagreements"]) == (2, 100.0, [])
    with db.begin() as conn:
        conn.execute(text("DELETE FROM vote_npx_rows"))
        conn.execute(text("INSERT INTO vote_decisions (decision_id, source, item_id, vote) VALUES ('X1', 'test', 'M1-1', 'withhold')"))
    got = check()
    assert (got["checked"], got["agreement_pct"], got["disagreements"]) == (2, 100.0, [])  # item 1 has for and against
    with db.begin() as conn:
        conn.execute(text("DELETE FROM vote_decisions WHERE decision_id = 'X1'"))
        conn.execute(text("INSERT INTO vote_decisions (decision_id, source, item_id, vote) VALUES ('X2', 'test', 'M1-2', 'withhold')"))
    got = check()
    assert (got["checked"], got["agreement_pct"]) == (3, 66.7)  # withhold is against: item 2 still counts once


def test_disagreement_class_needs_a_second_person(db, frozen):  # AC-155..AC-161, AC-159b, AC-213
    body = {**CLASS, "fact_id": fact_id(db, "board_independence_pct")}
    r = _as("approver1").post(f"{BASE}/disagreements/M1-1/decide", json={"source": "npx", "class": "judgment", "reason": REASON})
    assert (r.status_code, r.json()["detail"]) == (409, "No class proposed for M1-1 against npx")
    for change, message in (({"fact_id": None}, "Evidence needs a fact or a document page"), ({"class": "other"}, "class must be factual_error, policy_difference, timing or judgment"),
                            ({"reason": "short"}, "reason needs at least 20 characters"), ({"item_id": "M1-2"}, "Item M1-2 is not a disagreement against npx")):  # fmt: skip
        r = _as("analyst1").post(f"{BASE}/disagreements", json={**body, **change})
        assert (r.status_code, r.json()["detail"]) == (422 if "M1-2" not in message else 409, message)
    assert _as("analyst1").post(f"{BASE}/disagreements", json={**body, "item_id": "NOPE"}).status_code == 404
    r = _as("analyst1").post(f"{BASE}/disagreements", json=body)
    assert r.status_code == 201 and (r.json()["proposed_by"], r.json()["version"], r.json()["decided_class"]) == ("analyst1", 1, None)
    (d,) = check()["disagreements"]
    assert (d["class_status"], d["proposed_class"], d["class"]) == ("proposed", "policy_difference", None)
    decide = {"source": "npx", "class": "factual_error", "reason": REASON}
    r = _as("analyst1").post(f"{BASE}/disagreements/M1-1/decide", json=decide)
    assert (r.status_code, r.json()["detail"]) == (403, "Requires role 'approver' for decide disagreement class")
    assert _as("approver1").post(f"{BASE}/disagreements/M1-1/decide", json={**decide, "class": "nope"}).status_code == 422
    assert _as("approver1").post(f"{BASE}/disagreements/M1-1/decide", json=decide).status_code == 200
    got = check()
    (d,) = got["disagreements"]
    assert (d["class"], d["proposed_class"], d["class_status"]) == ("factual_error", "policy_difference", "decided")
    assert got["by_class"] == {"factual_error": 1, "policy_difference": 0, "timing": 0, "judgment": 0, "open": 0}
    r = _as("approver2").post(f"{BASE}/disagreements/M1-1/decide", json=decide)
    assert (r.status_code, r.json()["detail"]) == (409, "Disagreement class already decided")
    r = _as("analyst1").post(f"{BASE}/disagreements", json=body)
    assert (r.status_code, r.json()["detail"]) == (409, "Class already proposed")
    # a class decided under version 1 does not carry over to version 2
    _as("analyst1").post(f"{BASE}/meetings/M1/reopen", json={"reason": REASON})
    evaluate()
    freeze()
    got = check()
    assert (got["disagreements"][0]["version"], got["disagreements"][0]["class_status"], got["disagreements"][0]["class"]) == (2, "open", None)
    assert got["reopened_meetings"] == 1


def test_proposer_cannot_decide_their_own_class(db, frozen):  # AC-159b
    body = {**CLASS, "document_id": "D1", "page": 3}
    assert _as("approver1").post(f"{BASE}/disagreements", json=body).status_code == 201
    r = _as("approver1").post(f"{BASE}/disagreements/M1-1/decide", json={"source": "npx", "class": "judgment", "reason": REASON})
    assert (r.status_code, r.json()["detail"]) == (403, "Four-eyes rule: decide disagreement class needs an approver who is not an author")
    assert one(db, "SELECT document_id FROM vote_shadow_disagreements") == "D1"


def test_the_dev_sign_in_decides_its_own_class(db, frozen):
    assert _as("dev").post(f"{BASE}/disagreements", json={**CLASS, "document_id": "D1", "page": 3}).status_code == 201
    assert _as("dev").post(f"{BASE}/disagreements/M1-1/decide", json={"source": "npx", "class": "judgment", "reason": REASON}).status_code == 200


# --- Dates and readiness -----------------------------------------------------------------------------------------


def set_default_dates():
    r = put_dates({"record_date": "2025-03-17", "cutoff_at": "2025-05-12T16:00:00Z"})
    assert r.status_code == 200, r.text


def test_dates_are_replaced_validated_and_locked(db):  # AC-143, AC-144, AC-145, AC-189, AC-204, AC-205, AC-207
    set_default_dates()
    got = meeting()
    assert (got["record_date"], got["cutoff_at"], got["ready_by"], got["frozen_at"], got["market_tz"]) == ("2025-03-17", "2025-05-12T16:00:00Z", "2025-05-08T16:00:00Z", None, None)
    r = put_dates({"cutoff_at": "2025-05-13T16:00:00Z"})
    assert (r.status_code, r.json()["detail"]) == (409, "Dates are locked once ready_by has passed")
    assert meeting()["cutoff_at"] == "2025-05-12T16:00:00Z"
    assert put_dates({}, "viewer1").status_code == 403
    with db.begin() as conn:
        conn.execute(text("UPDATE vote_meetings SET record_date = NULL, cutoff_at = NULL"))
    r = put_dates({"cutoff_at": "2025-05-14T09:00:00Z"})
    assert (r.status_code, r.json()["detail"]) == (422, "cutoff_at must be before the meeting date")
    r = put_dates({"record_date": "2025-05-20"})
    assert (r.status_code, r.json()["detail"]) == (422, "record_date must be before the meeting date")
    r = put_dates({"cutoff_at": "2025-05-12T16:00:00Z", "market_tz": "Mars/Olympus"})
    assert (r.status_code, r.json()["detail"]) == (422, "Unknown time zone 'Mars/Olympus'")
    r = put_dates({"cutoff_at": "2025-05-12T03:00:00Z", "market_tz": "America/New_York"})
    assert (r.status_code, r.json()["ready_by"]) == (200, "2025-05-09T03:00:00Z")  # Sunday 11 May 23:00 in New York, back to Thursday 8 May
    with db.begin() as conn:  # the 2025 dates are in the past, so they are locked: start again
        conn.execute(text("UPDATE vote_meetings SET cutoff_at = NULL"))
    assert put_dates({"cutoff_at": "2025-05-14T04:00:00Z", "market_tz": "America/New_York"}).status_code == 422  # midnight of 14 May there
    assert put_dates({"cutoff_at": "2025-05-14T03:59:00Z", "market_tz": "America/New_York"}).status_code == 200  # still 13 May there


def test_a_missing_date_key_clears_the_date(db):  # AC-190
    with db.begin() as conn:
        conn.execute(text("UPDATE vote_meetings SET meeting_date = '2099-06-01T00:00:00+00' WHERE meeting_id = 'M1'"))
    assert put_dates({"record_date": "2099-03-01", "cutoff_at": "2099-05-20T16:00:00Z"}).status_code == 200
    r = put_dates({"cutoff_at": "2099-05-21T16:00:00Z"})
    assert (r.status_code, r.json()["record_date"], r.json()["cutoff_at"]) == (200, None, "2099-05-21T16:00:00Z")
    got = _as("viewer1").get(f"{BASE}/meetings?status=all").json()[0]
    assert (got["cutoff_at"], got["ready_by"], got["frozen_at"]) == ("2099-05-21T16:00:00Z", "2099-05-19T16:00:00Z", None)


def test_readiness_counts_approvals_by_ready_by(db, evaluated):  # AC-147, AC-148, AC-148b, AC-149
    def readiness():
        return _as("viewer1").get(f"{BASE}/readiness").json()

    assert readiness() == {"meetings": 0, "items": 0, "ready": 0, "ready_pct": None, "late": 0, "automatic": {"items": 0, "ready": 0},
                           "specialist": {"items": 0, "ready": 0}, "target_pct": 95}  # fmt: skip
    set_default_dates()
    assert (readiness()["meetings"], readiness()["items"], readiness()["ready_pct"], readiness()["late"]) == (1, 0, None, 7)  # evaluated now: late
    with db.begin() as conn:
        conn.execute(text("UPDATE vote_recommendations SET created_at = '2025-05-01T00:00:00+00'"))
    assert act("approver1", 4, "approve").status_code == 200
    assert readiness() == {"meetings": 1, "items": 7, "ready": 0, "ready_pct": 0.0, "late": 0, "automatic": {"items": 3, "ready": 0},
                           "specialist": {"items": 4, "ready": 0}, "target_pct": 95}  # fmt: skip
    with db.begin() as conn:
        conn.execute(text("UPDATE vote_recommendations SET approved_at = '2025-05-08T16:00:00+00' WHERE item_id = 'M1-4'"))
    got = readiness()
    assert (got["ready"], got["ready_pct"], got["automatic"]) == (1, 14.3, {"items": 3, "ready": 1})


# --- Facts with a fiscal period ----------------------------------------------------------------------------------


def fee(key, value, period="FY2025"):
    body = {"fact_key": key, "value_num": value, "fiscal_period": period, "document_id": "D1", "page": 1, "quote": "Test Corp board_independence_pct: 45."}
    return _as("analyst1").post(f"{BASE}/meetings/M1/facts", json=body)


def test_fee_facts_need_a_fiscal_period(db):  # AC-138, AC-139
    r = _as("analyst1").post(f"{BASE}/meetings/M1/facts", json={"fact_key": "audit_fees", "value_num": 10})
    assert (r.status_code, r.json()["detail"]) == (422, "fiscal_period is required for audit_fees")
    r = _as("analyst1").post(f"{BASE}/meetings/M1/facts", json={"fact_key": "board_independence_pct", "value_num": 45, "fiscal_period": "2025"})
    assert (r.status_code, r.json()["detail"]) == (422, "fiscal_period must look like FY2025")
    assert fee("audit_fees", 10).json()["fiscal_period"] == "FY2025"


@pytest.mark.parametrize(("period", "outcome"), [("FY2025", "passed"), ("FY2024", "missing")])
def test_fee_ratio_in_the_meeting_trace(db, period, outcome):  # AC-140, AC-141
    seed_facts()
    ids = [fee("audit_fees", 10).json()["fact_id"], fee("non_audit_fees", 2, period).json()["fact_id"]]
    evaluate()
    entry = trace("M1-4")["audit.non_audit_fees"]
    assert (entry["outcome"], sorted(entry["fact_ids"])) == (outcome, sorted(ids))
    rec = items()["M1-4"]["recommendation"]
    if outcome == "passed":
        assert rec["final_direction"] == "for" and "0.2" in entry["reason"] and "FY2025" in entry["reason"]
    else:
        assert rec["status"] == "refer" and entry["reason"] == "Fee periods differ: audit_fees FY2025, non_audit_fees FY2024"
    facts = {f["fact_key"]: f["fiscal_period"] for f in meeting()["facts"]}
    assert facts["audit_fees"] == "FY2025" and facts["board_independence_pct"] is None


# --- N-PX ledger and coverage ------------------------------------------------------------------------------------

NPX_HEAD = "period,accession,issuer_name,cusip,isin,figi,meeting_date,vote_description,other_vote_description,vote_categories,other_vote_category,vote_source,shares_voted,shares_on_loan,how_voted,record_shares_voted,management_recommendation,for_against_management,vote_manager,vote_series\n"


def npx_row(description, vote, shares="1000"):
    return f"2024-06-30,0001,Test AG,C1,DE0000000001,,05/23/2024,{description},,CORPORATE GOVERNANCE,,ISSUER,{shares},0,{vote},{shares},FOR,FOR,,S1\n"


def test_every_npx_row_is_recorded_with_its_reason(db, tmp_path, capsys):  # AC-132, AC-134, AC-210, AC-133
    from arp.stewardship.npx_load import load_npx

    rows = [npx_row("Plan A", "FOR"), npx_row("Plan B", "SPLIT"), npx_row("Plan C", ""), npx_row("Plan D", "FOR"), npx_row("Plan D", "FOR"),
            npx_row("Plan E", "FOR"), npx_row("Plan E", "AGAINST"), npx_row("Plan F", "AGAINST")]  # fmt: skip
    (tmp_path / "t.csv").write_text(NPX_HEAD + "".join(rows), encoding="utf-8")
    dsn = db.url.render_as_string(hide_password=False)
    counts = load_npx(tmp_path, dsn)
    assert counts["meetings"] == 1
    with transaction(dsn) as s:
        got = vote_shadow.npx_coverage(s)
    assert got == {"rows": 8, "accepted": 3, "quarantined": 5, "by_reason": {"no_vote": 1, "unknown_vote": 1, "duplicate_row": 1, "conflicting_votes": 2},
                   "files": [{"file": "t.csv", "rows": 8, "accepted": 3, "quarantined": 5}]}  # fmt: skip
    status = dict(db.connect().execute(text("SELECT line, coalesce(reason, 'accepted') FROM vote_npx_rows")).all())
    assert [status[n] for n in range(2, 10)] == ["accepted", "unknown_vote", "no_vote", "accepted", "duplicate_row", "conflicting_votes", "conflicting_votes", "accepted"]
    assert one(db, "SELECT count(*) FROM vote_npx_rows r LEFT JOIN vote_decisions d ON d.decision_id = r.decision_id WHERE r.status = 'accepted' AND d.decision_id IS NULL") == 0
    load_npx(tmp_path, dsn)
    assert one(db, "SELECT count(*) FROM vote_npx_rows") == 8  # a re-run adds none
    (tmp_path / "t.csv").write_text(NPX_HEAD + "".join(rows[:3]), encoding="utf-8")
    load_npx(tmp_path, dsn)
    assert one(db, "SELECT count(*) FROM vote_npx_rows") == 3  # a shorter file leaves no old tail


def test_coverage_line_of_the_cli(db, monkeypatch):  # AC-133
    from typer.testing import CliRunner

    from arp.cli import app

    with db.begin() as conn:
        conn.execute(text("INSERT INTO vote_npx_rows (file, line, status, reason) VALUES ('a.csv', 2, 'accepted', NULL), ('a.csv', 3, 'quarantined', 'no_vote'), ('a.csv', 4, 'quarantined', 'duplicate_row')"))
    out = CliRunner().invoke(app, ["stewardship", "npx-coverage"])
    assert (out.exit_code, out.output.strip()) == (0, "rows 3: accepted 1, quarantined 2 (no_vote 1, duplicate_row 1)")
    with db.begin() as conn:
        conn.execute(text("DELETE FROM vote_npx_rows WHERE status = 'quarantined'"))
    assert CliRunner().invoke(app, ["stewardship", "npx-coverage"]).output.strip() == "rows 1: accepted 1, quarantined 0"


# --- Provider files ----------------------------------------------------------------------------------------------

PROVIDER_HEAD = "provider,isin,meeting_date,proposal_text,recommendation\n"
ISIN = "US0000000T01"


def provider_file(tmp_path, rows, name="provider_test.csv"):
    path = tmp_path / name
    path.write_text(PROVIDER_HEAD + "".join(f"{r}\n" for r in rows), encoding="utf-8")
    return path


def run_provider(path):
    from typer.testing import CliRunner

    from arp.cli import app

    return CliRunner().invoke(app, ["voting", "load-provider", str(path)])


@pytest.fixture
def provider(db, frozen, tmp_path):
    with db.begin() as conn:
        conn.execute(text("UPDATE vote_meetings SET isin = :i WHERE meeting_id = 'M1'"), {"i": ISIN})
    rows = [f"ISS,{ISIN},2025-05-14,Elect Director Anna Berg,for", f"ISS,{ISIN},2025-05-14,Elect Director Carl Dahl,AGAINST",
            f"ISS,{ISIN},2025-05-14,Ratify KPMG LLP as Auditors,for", f"ISS,{ISIN},2025-05-14,approve reverse stock split,for",
            f"ISS,{ISIN},2025-05-14,Ratify KPMG LLP as Auditors,maybe", "ISS,US0000000T99,2025-05-14,Elect Director Anna Berg,for",
            f"ISS,{ISIN},2025-05-14,Not on the agenda,for"]  # fmt: skip
    return provider_file(tmp_path, rows)


def test_provider_file_is_loaded_and_replaced(db, provider):  # AC-150, AC-151
    line = "provider ISS: rows 7: accepted 4, quarantined 3 (unknown_recommendation 1, no_meeting 1, no_item 1)"
    for _ in range(2):
        out = run_provider(provider)
        assert (out.exit_code, out.output.strip()) == (0, line)
        assert one(db, "SELECT count(*) FROM vote_provider_recommendations WHERE file = 'ISS/provider_test.csv'") == 7
    assert one(db, "SELECT item_id FROM vote_provider_recommendations WHERE proposal_text = 'approve reverse stock split'") == "M1-6"


def test_provider_comparison_is_blind_until_the_freeze(db, provider):  # AC-152, AC-153, AC-203
    run_provider(provider)
    got = check("ISS")
    assert (got["source"], got["checked"], got["agreement_pct"], got["not_checkable"]) == ("ISS", 3, 66.7, 1)
    assert [(d["item_id"], d["filed"]) for d in got["disagreements"]] == [("M1-1", "for")]
    r = _as("viewer1").get(f"{BASE}/check?source=XYZ")
    assert (r.status_code, r.json()["detail"]) == (404, "No provider recommendations for 'XYZ'")
    _as("analyst1").post(f"{BASE}/meetings/M1/reopen", json={"reason": REASON})
    got = check("ISS")
    assert (got["frozen_meetings"], got["checked"], got["disagreements"]) == (0, 0, [])


def test_provider_file_with_two_providers_stores_nothing(db, provider, tmp_path):  # AC-154
    path = provider_file(tmp_path, [f"ISS,{ISIN},2025-05-14,Elect Director Anna Berg,for", f"GL,{ISIN},2025-05-14,Elect Director Anna Berg,for"], "two.csv")
    out = run_provider(path)
    assert out.exit_code == 1 and "One provider per file" in out.output
    assert one(db, "SELECT count(*) FROM vote_provider_recommendations") == 0


def test_provider_rows_with_several_meetings_or_items(db, tmp_path):  # AC-211
    with db.begin() as conn:
        conn.execute(text("UPDATE vote_meetings SET isin = 'US0000000T02' WHERE meeting_id = 'M1'"))
        conn.execute(text("INSERT INTO vote_meetings (meeting_id, source, isin, meeting_date) VALUES ('M2', 't', 'US0000000T02', '2025-05-14T00:00:00+00')"))
        conn.execute(text("INSERT INTO vote_meetings (meeting_id, source, isin, meeting_date) VALUES ('M3', 't', 'US0000000T03', '2025-05-14T00:00:00+00')"))
        for n, description in ((1, "Approve Plan"), (2, "approve  plan")):
            conn.execute(text("INSERT INTO vote_items (item_id, source, meeting_id, description) VALUES (:i, 't', 'M3', :d)"), {"i": f"M3-{n}", "d": description})
    path = provider_file(tmp_path, ["ISS,US0000000T02,2025-05-14,Anything,for", "ISS,US0000000T03,2025-05-14,APPROVE PLAN,for"])
    out = run_provider(path)
    assert (out.exit_code, out.output.strip()) == (0, "provider ISS: rows 2: accepted 0, quarantined 2 (several_meetings 1, several_items 1)")
    assert [r[0] for r in db.connect().execute(text("SELECT reason FROM vote_provider_recommendations ORDER BY line")).all()] == ["several_meetings", "several_items"]


def test_a_provider_row_goes_to_our_own_meeting(db, tmp_path):
    """Our own votes are stored as a meeting of their own (source vds) with the same ISIN and day: it does not make the row ambiguous."""
    with db.begin() as conn:
        conn.execute(text("UPDATE vote_meetings SET isin = 'US0000000T05' WHERE meeting_id = 'M1'"))
        conn.execute(text("INSERT INTO vote_meetings (meeting_id, source, isin, meeting_date) VALUES ('M1own', 'vds', 'US0000000T05', '2025-05-14T00:00:00+00')"))
        conn.execute(text("INSERT INTO vote_items (item_id, source, meeting_id, description) VALUES ('M1own-1', 'vds', 'M1own', 'Elect Director Anna Berg')"))
        conn.execute(text("INSERT INTO vote_meetings (meeting_id, source, isin, meeting_date) VALUES ('Mown', 'vds', 'US0000000T06', '2025-05-14T00:00:00+00')"))
        conn.execute(text("INSERT INTO vote_items (item_id, source, meeting_id, description) VALUES ('Mown-1', 'vds', 'Mown', 'Elect Director Anna Berg')"))
    rows = ["ISS,US0000000T05,2025-05-14,Elect Director Anna Berg,for", "ISS,US0000000T06,2025-05-14,Elect Director Anna Berg,against"]
    out = run_provider(provider_file(tmp_path, rows))
    assert (out.exit_code, out.output.strip()) == (0, "provider ISS: rows 2: accepted 2, quarantined 0")
    got = db.connect().execute(text("SELECT item_id FROM vote_provider_recommendations ORDER BY line")).all()
    assert [r[0] for r in got] == ["M1own-1", "Mown-1"]


# --- Demo loader -------------------------------------------------------------------------------------------------


def test_load_demo_sets_the_record_date_and_refuses_a_conflict(db, tmp_path):  # AC-195
    from arp.core.errors import ClientInputError
    from arp.domains.stewardiq.vote_demo import load_demo

    with db.begin() as conn:
        conn.execute(text("UPDATE vote_meetings SET isin = 'US0000000T01' WHERE meeting_id = 'M1'"))
    (tmp_path / "documents").mkdir()
    (tmp_path / "documents" / "p.htm").write_text("<p>Board independence is 45%.</p>")
    (tmp_path / "documents.json").write_text(json.dumps([{"file": "p.htm", "isin": "US0000000T01", "title": "Proxy"}]))
    fact = {"isin": "US0000000T01", "meeting_date": "2025-05-14", "file": "p.htm", "fact_key": "board_independence_pct", "value_num": 45, "page": 1, "quote": "Board independence is 45%."}
    (tmp_path / "facts.json").write_text(json.dumps([{**fact, "record_date": "2026-03-16"}, {**fact, "fact_key": "women_on_board_pct", "value_num": 30, "record_date": "2026-03-16"}]))
    dsn = db.url.render_as_string(hide_password=False)
    load_demo(tmp_path, dsn)
    assert meeting()["record_date"] == "2026-03-16"
    (tmp_path / "facts.json").write_text(json.dumps([{**fact, "record_date": "2026-03-16"}, {**fact, "fact_key": "women_on_board_pct", "value_num": 30, "record_date": "2026-03-17"}]))
    with pytest.raises(ClientInputError, match="Conflicting record_date for US0000000T01 2025-05-14"):
        load_demo(tmp_path, dsn)
