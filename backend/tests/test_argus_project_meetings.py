"""Argus project screens, slice 4 (spec argus-project-screens): the meetings of Proxy USA, their missing facts, the reasons for
deviations from the voting provider, and the release. On a database at Alembic head, with the fixture of
test_stewardship_voting_api. Skipped without ARP_TEST_POSTGRES_DSN."""

# ruff: noqa: F811  (the fixtures are imported from test_stewardship_voting_api and used by name)
from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text

from arp.domains.argus.projects import store
from arp.domains.argus.projects.model import ProjectPatch
from arp.domains.stewardiq import project_meetings
from arp.domains.stewardiq.project_meetings import Line
from arp.domains.stewardiq.vote_workflow import VoteRefused
from arp.stewardship import voting_rules
from tests.test_stewardship_voting_api import BASE, CU1, DSN, _as, db, head_db, one  # noqa: F401

pytestmark = pytest.mark.skipif(not DSN, reason="ARP_TEST_POSTGRES_DSN not set -- opt-in Postgres integration test")
P = "/api/argus/projects/proxy-usa"
CU2 = "c1c1c1c1-0000-4000-8000-000000000002"
SOON = datetime.now(UTC).replace(hour=15, minute=0, second=0, microsecond=0) + timedelta(days=20)
AUDITOR, SPLIT = "U1-1", "U1-2"
TENURE_QUOTE = "KPMG LLP has served as our auditor for 25 years"
FILING = f"Proxy statement. {TENURE_QUOTE}. The board has eleven members."


def policy() -> dict:
    """One rule that needs a fact (years with the same auditor), and a default for every kind of item used here."""
    starter = voting_rules.starter()
    rules = [r for r in starter["rules"] if r["rule_id"] == "audit.auditor_tenure"]
    default = next(r for r in starter["rules"] if r["rule_id"] == "default.auditor_ratification")
    other = {**default, "rule_id": "default.other", "kinds": ["other"], "result": "for"}
    return {"positions": [p for p in starter["positions"] if p["issue_id"] in ("audit.auditor_tenure", default["issue_id"])], "rules": [*rules, {**default, "result": "for"}, other], "tests": []}


def add_meeting(conn, meeting_id, *, source="sec", company=CU1, isin="US0000000001", when=SOON, cutoff=None, items=()):
    conn.execute(text("INSERT INTO vote_meetings (meeting_id, source, company_uuid, issuer_name, isin, meeting_date, cutoff_at) VALUES (:m, :s, :c, 'x', :i, :d, :cut)"),
                 {"m": meeting_id, "s": source, "c": company, "i": isin, "d": when, "cut": cutoff})  # fmt: skip
    for n, description in enumerate(items, start=1):
        conn.execute(text("INSERT INTO vote_items (item_id, source, meeting_id, item_number, description, categories, proponent) VALUES (:i, :s, :m, :n, :d, '{}', 'issuer')"),
                     {"i": f"{meeting_id}-{n}", "s": source, "m": meeting_id, "n": str(n), "d": description})  # fmt: skip


@pytest.fixture
def project(db):
    """Proxy USA with company 1: an upcoming meeting with a filing, whose auditor item lacks one fact; its own copy (`vds`) on
    the same day; a meeting of company 2, which is not in the project."""
    with db.begin() as conn:
        conn.execute(text("DELETE FROM app_documents WHERE namespace IN ('vote_deviation_reasons', 'vote_reviews')"))
        conn.execute(text("INSERT INTO companies (id, name) VALUES (:id, 'Outside Corp')"), {"id": CU2})
        conn.execute(text("INSERT INTO stw_policy_versions (policy_id, version, content, note, created_by) VALUES ('voting_guidelines', 1, :c, '', 'a')"), {"c": json.dumps(policy())})
        conn.execute(text("INSERT INTO stw_policy_activations (policy_id, version, approved_by) VALUES ('voting_guidelines', 1, 'b')"))
        add_meeting(conn, "U1", items=("Ratify KPMG LLP as Auditors", "Approve Reverse Stock Split"))
        add_meeting(conn, "V1", source="vds", when=SOON - timedelta(hours=9), items=("Ratify Auditors",))
        add_meeting(conn, "U2", company=CU2, isin="US0000000002")
        conn.execute(text("INSERT INTO vote_documents (document_id, title, form, filed_at, sha256, text) VALUES ('PD', 'Test Corp Proxy', 'DEF 14A', '2026-03-27', 'y', :t)"), {"t": FILING})
        conn.execute(text("INSERT INTO vote_governance_facts (fact_id, meeting_id, fact_key, value_num, document_id, page, quote, grounded, source, created_by) "
                          "VALUES ('F1', 'U1', 'average_tenure_years', 7, 'PD', 2, 'eleven members', true, 'sec', 'arp')"))  # fmt: skip
    store.list_projects()  # creates the four projects
    store.update_project("proxy-usa", "analyst1", patch=ProjectPatch(universe=[CU1]))
    evaluate()
    return db


def evaluate():
    assert _as("analyst1").post(f"{BASE}/meetings/U1/evaluate").status_code == 200


def meetings(**params) -> list[dict]:
    r = _as("viewer1").get(f"{P}/meetings", params=params)
    assert r.status_code == 200, r.text
    return r.json()["meetings"]


def page() -> dict:
    r = _as("viewer1").get(f"{P}/meetings/U1")
    assert r.status_code == 200, r.text
    return r.json()


def line(item_id) -> dict:
    return next(x for x in page()["lines"] if x["item"]["item_id"] == item_id)


def add_fact(quote=TENURE_QUOTE, value=25.0, user="analyst1"):
    return _as(user).post(f"{P}/meetings/U1/facts", json={"fact_key": "auditor_tenure_years", "value_num": value, "document_id": "PD", "page": 3, "quote": quote})


def provider(db, **directions):
    with db.begin() as conn:
        conn.execute(text("DELETE FROM vote_provider_recommendations"))
        for n, (item, direction) in enumerate(directions.items()):
            conn.execute(text("INSERT INTO vote_provider_recommendations (provider, file, line, isin, item_id, recommendation, status) VALUES ('Adviser', 'f.csv', :n, 'x', :i, :r, 'accepted')"),
                         {"n": n + 2, "i": item.replace("_", "-"), "r": direction})  # fmt: skip


def override(item_id, direction):
    rec = one_rec(item_id)
    return _as("analyst1").post(f"{BASE}/recommendations/{rec}/override", json={"direction": direction, "reason": "x" * 20})


def one_rec(item_id) -> str:
    return next(i for i in _as("viewer1").get(f"{BASE}/meetings/U1").json()["items"] if i["item_id"] == item_id)["recommendation"]["rec_id"]


def reason(text_, item_id=AUDITOR, user="analyst1"):
    return _as(user).put(f"{P}/meetings/U1/reasons/{item_id}", json={"reason": text_})


def release(user="analyst1"):
    return _as(user).post(f"{P}/meetings/U1/release")


def refused(r) -> tuple[int, str]:
    return r.status_code, r.json()["detail"]


# --- The list ----------------------------------------------------------------------------------------------------


def test_only_the_projects_meetings_and_none_twice(project):  # AC-55
    assert [(m["meeting_id"], m["company"]) for m in meetings()] == [("U1", "Test Corp")]
    assert _as("viewer1").get("/api/argus/projects/esg/meetings").status_code == 404
    assert _as("viewer1").get(f"{P}/meetings/U2").status_code == 404
    assert _as("analyst1").post(f"{P}/meetings/U2/release").status_code == 404


def test_the_period_and_the_order(project):
    with project.begin() as conn:
        add_meeting(conn, "LATE", when=SOON + timedelta(days=5), cutoff=SOON - timedelta(days=5), isin="US3")
        add_meeting(conn, "FAR", when=SOON + timedelta(days=100), isin="US4")
        add_meeting(conn, "OWN", source="vds", when=SOON + timedelta(days=1), isin="US5")
        add_meeting(conn, "PAST", when=SOON - timedelta(days=60), isin="US6")
        add_meeting(conn, "OLD", when=SOON - timedelta(days=500), isin="US7")
    assert [m["meeting_id"] for m in meetings()] == ["LATE", "U1", "OWN"]
    assert [m["meeting_id"] for m in meetings(until=SOON.date().isoformat())] == ["U1"]
    assert [m["meeting_id"] for m in meetings(past=True)] == ["PAST"]


def test_what_a_missing_fact_holds_up(project):  # AC-56
    [m] = meetings()
    assert (m["items"], m["for"], m["open"], m["facts_missing"], m["provider_received"], m["released_at"]) == (2, 1, 1, 1, False, None)
    assert m["steps"] == {"filing": "done", "facts": "needs_you", "recommendation": "waiting", "compared": "waiting", "released": "waiting"}
    assert line(AUDITOR)["missing"] == [{"fact_key": "auditor_tenure_years", "director_name": None}]
    assert page()["document"]["document_id"] == "PD"


def test_a_meeting_whose_filing_is_not_read_waits(project):
    with project.begin() as conn:
        conn.execute(text("DELETE FROM vote_governance_facts"))
    [m] = meetings()
    assert m["facts_missing"] == 0 and set(m["steps"].values()) == {"waiting"}


# --- Facts -------------------------------------------------------------------------------------------------------


def test_a_fact_needs_its_passage_in_the_filing(project):  # AC-58
    assert refused(add_fact(quote="KPMG LLP was appointed only last year by the board")) == (422, "This passage is not in the filing.")
    assert one(project, "SELECT count(*) FROM vote_governance_facts") == 1
    assert add_fact(user="viewer1").status_code == 403
    assert add_fact().status_code == 201
    [m] = meetings()
    assert (m["facts_missing"], m["open"], m["steps"]["released"]) == (0, 0, "needs_you")
    assert line(AUDITOR)["direction"] == "against"


# --- Provider and reasons ----------------------------------------------------------------------------------------


def test_withhold_is_against_and_an_uncovered_item_asks_nothing(project):  # AC-94
    add_fact()
    provider(project, U1_1="withhold")
    assert (line(AUDITOR)["differs"], line(AUDITOR)["providers"]) == (False, {"Adviser": "withhold"})
    assert (line(SPLIT)["differs"], line(SPLIT)["providers"]) == (False, {})
    assert meetings()[0]["steps"]["compared"] == "done"


def test_a_release_needs_every_decision_and_every_reason(project):  # AC-59, AC-61, AC-95
    assert refused(release()) == (409, "Decide every item first.")
    add_fact()
    provider(project, U1_1="for")
    [m] = meetings()
    assert (m["differs"], m["reasons_missing"], m["steps"]["compared"], m["steps"]["released"]) == (1, 1, "needs_you", "waiting")
    assert refused(release()) == (409, "Give a reason for every deviation.")
    assert (reason("1234567890", user="viewer1").status_code, release("viewer1").status_code) == (403, 403)
    assert refused(reason(" 123456789 ")) == (422, "Write a reason of at least 10 characters")
    assert refused(reason("1234567890", item_id=SPLIT)) == (409, "ARP and the provider do not differ on this item.")
    assert reason("1234567890").status_code == 200
    assert (line(AUDITOR)["reason"]["text"], line(AUDITOR)["reason"]["by"]) == ("1234567890", "analyst1")
    r = release()
    assert (r.status_code, r.json()["version"]) == (200, 1)
    [m] = meetings()
    assert set(m["steps"].values()) == {"done"} and m["released_at"]
    assert refused(release()) == (409, "Meeting is already frozen")
    assert refused(reason("another reason")) == (409, "Meeting is frozen")
    assert refused(add_fact(value=12)) == (409, "Meeting is frozen")
    assert one(project, "SELECT count(*) FROM vote_governance_facts") == 2


def test_a_reason_counts_only_for_the_directions_it_was_written_for(project):  # AC-60
    add_fact()
    provider(project, U1_1="for")
    reason("1234567890")
    assert override(AUDITOR, "abstain").status_code == 200
    assert (meetings()[0]["reasons_missing"], line(AUDITOR)["reason"]) == (1, None)
    override(AUDITOR, "against")
    assert meetings()[0]["reasons_missing"] == 0
    provider(project, U1_1="abstain")
    assert meetings()[0]["reasons_missing"] == 1


def test_a_direction_by_hand_closes_an_item_without_a_second_person(project):  # AC-93
    assert override(AUDITOR, "for").status_code == 200
    [m] = meetings()
    assert (m["open"], m["facts_missing"], m["for"]) == (0, 0, 2)
    assert release().status_code == 200


# --- Release -----------------------------------------------------------------------------------------------------


def test_a_released_meeting_keeps_its_directions_until_it_is_reopened(project):  # AC-97
    add_fact()
    release()
    assert override(AUDITOR, "for").status_code == 200
    assert (line(AUDITOR)["direction"], meetings()[0]["against"]) == ("against", 1)
    assert (page()["release"]["version"], page()["release"]["released_by"]) == (1, "analyst1")
    assert _as("analyst1").post(f"{BASE}/meetings/U1/reopen", json={"reason": "x" * 20}).status_code == 200
    assert (line(AUDITOR)["direction"], page()["release"], meetings()[0]["steps"]["released"]) == ("for", None, "needs_you")


@pytest.mark.parametrize("direction", [None, "refer", "for", "against", "withhold", "abstain"])
@pytest.mark.parametrize("said", [None, "for", "withhold"])
@pytest.mark.parametrize("written", ["none", "current", "stale"])
def test_m1_a_release_holds_no_open_item_and_no_deviation_without_a_reason(direction, said, written):  # AC-97
    providers = {"Adviser": said} if said else {}
    stored = {"none": None, "current": {"directions": {"arp": direction, "providers": providers}}, "stale": {"directions": {"arp": "refer", "providers": {}}}}[written]
    checked = Line(None, {"final_direction": direction} if direction else None, providers, stored)
    sides = {"withhold": "against"}
    is_open = direction in (None, "refer")
    differs = not is_open and said is not None and sides.get(said, said) != sides.get(direction, direction)
    if not is_open and (not differs or written == "current"):
        project_meetings.refuse_release([checked])
        return
    with pytest.raises(VoteRefused) as refusal:
        project_meetings.refuse_release([checked])
    assert refusal.value.message == ("Decide every item first." if is_open else "Give a reason for every deviation.")


# --- Corrections -------------------------------------------------------------------------------------------------


def test_only_corrections_at_the_projects_meetings(project):  # AC-64
    add_fact()
    with project.begin() as conn:
        add_meeting(conn, "U3", company=CU2, isin="US8", items=("Approve Reverse Stock Split",))
    assert _as("analyst1").post(f"{BASE}/meetings/U3/evaluate").status_code == 200
    for item in (AUDITOR, "U3-1"):
        body = {"direction": "abstain", "cause": "judgement", "reason": "The tenure is explained."}
        assert _as("analyst1").put(f"{BASE}/items/{item}/rating", json=body).status_code == 200
    found = _as("viewer1").get(f"{P}/corrections").json()["corrections"]
    assert [(c["item_id"], c["policy_direction"], c["direction"], c["reason"]) for c in found] == [(AUDITOR, "against", "abstain", "The tenure is explained.")]


# --- After a new version of the guidelines ------------------------------------------------------------------------


def activate_stricter(db):
    """Version 2: a stock split is Against."""
    content = policy()
    content["rules"] = [{**r, "result": "against"} if r["rule_id"] == "default.other" else r for r in content["rules"]]
    with db.begin() as conn:
        conn.execute(text("INSERT INTO stw_policy_versions (policy_id, version, content, note, created_by) VALUES ('voting_guidelines', 2, :c, '', 'a')"), {"c": json.dumps(content)})
        conn.execute(text("INSERT INTO stw_policy_activations (policy_id, version, approved_by) VALUES ('voting_guidelines', 2, 'b')"))


def test_recommendations_of_an_older_policy_are_not_released(project):
    add_fact()
    assert meetings()[0]["open"] == 0
    activate_stricter(project)
    [m] = meetings()
    assert (m["open"], m["not_evaluated"], m["steps"]["recommendation"]) == (2, 2, "needs_you")
    assert refused(release()) == (409, "Decide every item first.")
    evaluate()
    assert (line(SPLIT)["direction"], meetings()[0]["not_evaluated"]) == ("against", 0)
    assert release().status_code == 200


def test_a_decision_by_hand_outlives_a_new_policy(project):
    override(AUDITOR, "for")
    activate_stricter(project)
    assert (line(AUDITOR)["direction"], line(SPLIT)["direction"]) == ("for", None)


def test_a_released_meeting_does_not_follow_a_new_policy(project):
    add_fact()
    assert release().status_code == 200
    activate_stricter(project)
    assert (line(SPLIT)["direction"], meetings()[0]["not_evaluated"]) == ("for", 0)


def test_the_last_possible_day(project):
    assert [m["meeting_id"] for m in meetings(until="9999-12-31")] == ["U1"]
