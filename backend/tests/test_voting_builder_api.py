"""proxy-desk-rules-builder slice 2: own criteria, entered values, committees, trying a rule, evaluating without storing and the
policy housekeeping, on a database at head. Uses the F-meeting of test_stewardship_voting_api."""

# ruff: noqa: F811  (the fixtures are imported from the other test files and used by name)
from __future__ import annotations

import pytest
from sqlalchemy import text

from arp.config import get_settings
from arp.stewardship import voting_policies, voting_rules
from arp.stewardship.config_store import PolicyStore
from tests.test_stewardship_voting_api import (  # noqa: F401
    ACTIVATE,
    BASE,
    DSN,
    _as,
    activate_starter,
    evaluate,
    head_db,
    items,
    seed_facts,
)
from tests.test_stewardship_voting_api import db as voting_db  # noqa: F401
from tests.test_vote_policies import policies, save

pytestmark = pytest.mark.skipif(not DSN, reason="ARP_TEST_POSTGRES_DSN not set -- opt-in Postgres integration test")
NAMESPACES = "'vote_reviews', 'vote_gaps', 'vote_criteria', 'vote_committees', 'vote_unplaced', 'vote_policies_hidden', 'vote_policy_examples', 'vote_policy_releases', 'vote_comparisons', 'vote_backtests'"
ENV = "own.environmental_controversy"
BERG = "Anna Berg is the chair of the Governance and Nominating Committee."  # a quote of D1 is needed: the fixture text has only the facts


@pytest.fixture
def db(voting_db):
    with voting_db.begin() as conn:
        conn.execute(text(f"DELETE FROM app_documents WHERE namespace IN ({NAMESPACES})"))
        conn.execute(text("UPDATE vote_documents SET text = text || :t WHERE document_id = 'D1'"), {"t": " " + BERG})
    return voting_db


@pytest.fixture
def ruled(db):
    seed_facts()
    activate_starter(db)
    evaluate()
    return db


def criterion(name="Climate expertise", **more):
    return _as("analyst1").post(f"{BASE}/criteria", json={"name": name, "type": "bool", "level": "company", "source": "analyst", **more})


def committee(**more):
    return {"name": "Governance and Nominating Committee", "topics": ["environment"], "chair": "Anna Berg", "quote": BERG, "document_id": "D1", **more}


def put_committees(*committees, user="analyst1"):
    return _as(user).put(f"{BASE}/meetings/M1/committees", json={"committees": list(committees)})


def put_value(key, value, user="analyst1", **more):
    return _as(user).put(f"{BASE}/meetings/M1/values/{key}", json={"value": value, **more})


def facts_of(key):
    return [f for f in _as("viewer1").get(f"{BASE}/meetings/M1").json()["facts"] if f["fact_key"] == key]


def own_policy(rule, name="Env", position=None):
    """Version 1 plus `rule` (and its position) as an own policy."""
    base = PolicyStore(get_settings().postgres_dsn).content("voting_guidelines", 1)
    position = position or {"issue_id": rule["issue_id"], "vote_target": "director_election", "action": "against", "parameters": {}, "required": False, "rationale": "r"}
    content = {**base, "positions": [*base["positions"], position], "rules": [*base["rules"], rule]}
    r = save(name, 1, content=content, generate_tests=True)
    assert r.status_code == 201, r.text
    return r.json()["version"]


ENV_RULE = {"rule_id": ENV, "issue_id": ENV, "level": "house", "kinds": ["director_election"], "fires_if": {"fact": "environmental_severity", "op": ">=", "value": 4},
            "result": "against", "responsible": {"topic": "environment", "members": "chair", "if_unknown": "refer", "if_not_up": "nomination_committee_chair"}, "rationale": "x"}  # fmt: skip


def test_a_criterion_is_added_once_and_its_key_is_never_given_twice(db):  # AC-30, AC-33e
    first = criterion()
    assert first.status_code == 201 and first.json()["key"].startswith("own_climate_expertise")
    again = criterion(" climate EXPERTISE ")
    assert (again.status_code, again.json()["detail"]) == (422, "This criterion already exists")
    key = first.json()["key"]
    assert put_value(key, True).status_code == 200  # a value stands under the key
    assert _as("analyst1").delete(f"{BASE}/criteria/{key}").status_code == 204
    other = criterion(type="number")
    assert other.status_code == 201 and other.json()["key"] != key
    assert facts_of(other.json()["key"]) == []


def test_values_are_entered_replaced_and_removed(db):  # AC-31
    key = criterion().json()["key"]
    assert put_value(key, True).status_code == 200
    (fact,) = facts_of(key)
    assert (fact["value_bool"], fact["source"], fact["created_by"]) == (True, "analyst", "analyst1")
    assert put_value(key, False).status_code == 200 and [f["value_bool"] for f in facts_of(key)] == [False]
    assert put_value(key, None).status_code == 200 and facts_of(key) == []


def test_the_values_a_person_may_enter(db):  # AC-33, AC-33a, AC-33d, AC-33c
    assert put_value("environmental_severity", 6).json()["detail"] == "Enter a number from 0 to 5"
    assert put_value("environmental_severity", 4).status_code == 200
    assert put_value("controversy_severity", 3).json()["detail"] == "Enter this value with a document and a quote"
    assert put_value("mandates", 3, director_name="Anna Berg").json()["detail"] == "This value comes from a filing"
    alpha = criterion("Alpha", type="number").json()["key"]
    beta = criterion("Beta", type="number", source="calculated", a=alpha, op="+", b="auditor_tenure_years")
    assert beta.status_code == 201
    assert put_value(beta.json()["key"], 3).json()["detail"] == "This value is calculated"
    assert _as("analyst1").delete(f"{BASE}/criteria/{alpha}").json()["detail"] == "Used by the criterion Beta"
    assert put_value("no_such_key", 1).status_code == 404


def test_a_criterion_that_a_rule_reads_cannot_be_deleted(ruled):  # AC-32
    key = criterion("Climate expertise", type="number").json()["key"]
    rule = {**ENV_RULE, "fires_if": {"fact": key, "op": ">", "value": 1}}
    own_policy(rule)
    listed = {c["key"]: c for c in _as("viewer1").get(f"{BASE}/criteria").json()["criteria"]}
    assert listed[key]["used_by"] == 1 and listed[key]["own"] and listed[key]["group"] == "Your criteria"
    assert listed["mandates"]["group"] == "Board" and listed["environmental_severity"]["source_label"] == "Entered by an analyst"
    assert _as("analyst1").delete(f"{BASE}/criteria/{key}").json()["detail"] == "Used in 1 rule"


def test_committees_need_a_quote_of_the_proxy_statement(ruled):  # AC-36, AC-50
    r = put_committees(committee())
    assert r.status_code == 200 and r.json()["committees"][0]["by"] == "analyst1"
    assert _as("viewer1").get(f"{BASE}/meetings/M1/committees").json()["committees"][0]["chair"] == "Anna Berg"
    bad = put_committees(committee(name="Other", quote=BERG.replace("chair", "chairman")))
    assert (bad.status_code, bad.json()["detail"]) == (422, "The quote is not in the proxy statement")
    assert [c["name"] for c in _as("viewer1").get(f"{BASE}/meetings/M1/committees").json()["committees"]] == ["Governance and Nominating Committee"]
    assert put_committees(committee(topics=[])).status_code == 422
    assert _as("analyst1").post(f"{BASE}/meetings/M1/freeze").status_code == 201
    assert (put_value("environmental_severity", 4).status_code, put_value("environmental_severity", 4).json()["detail"]) == (409, "Meeting is frozen")
    assert put_committees(committee()).json()["detail"] == "Meeting is frozen"


def test_a_viewer_changes_nothing(db):  # AC-47
    assert criterion().status_code == 201
    assert _as("viewer1").post(f"{BASE}/criteria", json={"name": "X", "type": "bool", "level": "company", "source": "analyst"}).status_code == 403
    assert put_committees(committee(), user="viewer1").status_code == 403
    assert put_value("environmental_severity", 1, user="viewer1").status_code == 403
    assert _as("viewer1").post(f"{BASE}/policies/examples").status_code == 403
    assert _as("viewer1").post(f"{BASE}/policies/1/rename", json={"name": "Y"}).status_code == 403


def test_a_rule_for_a_responsible_person_follows_the_committee_and_nothing_is_stored(ruled):  # AC-37, AC-37b
    version = own_policy(ENV_RULE)
    assert put_committees(committee()).status_code == 200 and put_value("environmental_severity", 4).status_code == 200
    stored = items()
    r = _as("viewer1").post(f"{BASE}/evaluations", json={"version": version, "baseline_version": 1, "meeting_ids": ["M1"]})
    assert r.status_code == 200, r.text
    meeting = r.json()["meetings"][0]
    entry = next(t for t in {i["item_id"]: i for i in meeting["items"]}["M1-1"]["trace"] if t["rule_id"] == ENV)
    assert (entry["outcome"], entry["result"], entry["responsible"]["persons"]) == ("fired", "against", ["Anna Berg"])
    assert r.json()["changed"] == 0 and items() == stored  # stored in the meeting: nothing changed


def test_without_meeting_ids_there_is_no_trace(ruled):
    r = _as("viewer1").post(f"{BASE}/evaluations", json={"version": 1}).json()
    assert r["changed"] == 0 and all("trace" not in i and "unplaced" not in m for m in r["meetings"] for i in m["items"])
    assert _as("viewer1").post(f"{BASE}/evaluations", json={"content": {"positions": [], "rules": "x"}}).status_code == 422
    assert _as("viewer1").post(f"{BASE}/evaluations", json={"version": 1, "content": {}}).status_code == 422


def test_saving_values_evaluates_the_meeting_again(ruled):  # AC-37a
    version = own_policy(ENV_RULE)
    assert _as("approver1").post(f"{BASE}/policies/{version}/release").status_code == 202
    activate_policy(version)
    evaluate()
    assert put_committees(committee()).status_code == 200 and put_value("environmental_severity", 4).status_code == 200
    trace = {t["rule_id"]: t for t in items()["M1-1"]["recommendation"]["trace"] if t["rule_id"]}
    assert trace[ENV]["outcome"] == "fired"


def activate_policy(version):
    import time

    from arp.job_runtime import jobs

    jobs.join_in_process_jobs()
    for _ in range(20):
        r = _as("approver2").post("/api/stewardship/policies/voting_guidelines/activate", json={"version": version})
        if r.status_code == 200:
            return
        time.sleep(0.2)
    raise AssertionError(r.text)


def test_trying_a_rule_with_an_unknown_committee(ruled):  # AC-38
    positions = PolicyStore(get_settings().postgres_dsn).content("voting_guidelines", 1)["positions"]
    position = {"issue_id": ENV, "vote_target": "director_election", "action": "against", "parameters": {}, "required": False, "rationale": "r"}
    body = {"rule": ENV_RULE, "positions": [*positions, position], "meeting_ids": ["M1"], "assume": {"values": {"environmental_severity": 4}, "committee": "unknown"}}
    before = items()
    r = _as("viewer1").post(f"{BASE}/rules/try", json=body)
    assert r.status_code == 200, r.text
    (m,) = r.json()["meetings"]
    assert m["finding"] is True and m["responsible"]["persons"] == [] and m["items"] == [{"item_id": "M1-2", "direction": "refer"}]
    assert items() == before and facts_of("environmental_severity") == []


def test_the_example_policies(ruled):  # AC-39, AC-40, AC-41, AC-41a, AC-42, AC-43
    first = _as("analyst1").post(f"{BASE}/policies/examples")
    assert first.status_code == 201 and first.json()["added"] == list(voting_policies.EXAMPLE_NAMES)
    assert _as("analyst1").post(f"{BASE}/policies/examples").json() == {"added": []}
    listed = policies()
    assert [p["name"] for p in listed][0] == voting_policies.HOUSE and sorted(p["name"] for p in listed[1:]) == sorted(voting_policies.EXAMPLE_NAMES)
    by = {p["name"]: p for p in listed}
    assert all(by[n]["example"] for n in voting_policies.EXAMPLE_NAMES) and not by[voting_policies.HOUSE]["example"]
    assert by["Custom Policy"]["rules_total"] == by[voting_policies.HOUSE]["rules_total"] + 1
    strict = PolicyStore(get_settings().postgres_dsn).content("voting_guidelines", by["Strict Board"]["version"])
    limits = {p["issue_id"]: p["parameters"] for p in strict["positions"]}
    assert 3 in limits["board.overboarding"].values() and 66 in limits["board.independence"].values()
    for p in listed[1:]:
        checked = _as("analyst1").post(f"{BASE}/rules/check", json={"content": PolicyStore(get_settings().postgres_dsn).content("voting_guidelines", p["version"])}).json()
        assert checked["errors"] == [] and checked["untested"] == []
    version = by["Strict Board"]["version"]
    clash = _as("analyst1").post(f"{BASE}/policies/{version}/rename", json={"name": "custom policy"})
    assert (clash.status_code, clash.json()["detail"]) == (422, "Another policy already has this name")
    renamed = _as("analyst1").post(f"{BASE}/policies/{version}/rename", json={"name": "Tight Board"})
    assert renamed.status_code == 201
    names = [p["name"] for p in policies()]
    assert "Tight Board" in names and "Strict Board" not in names
    new = renamed.json()["version"]
    assert _as("analyst1").delete(f"{BASE}/policies/{new}").status_code == 204
    assert "Tight Board" not in [p["name"] for p in policies()]
    assert _as("approver1").post(f"{BASE}/policies/{new}/release").json()["detail"] == "Restore the policy first"
    assert _as("analyst1").post(f"{BASE}/policies/{new}/restore").status_code == 204
    assert "Tight Board" in [p["name"] for p in policies()]
    assert _as("analyst1").post(f"{BASE}/policies/{new}/release").status_code == 202
    assert _as("analyst1").delete(f"{BASE}/policies/{new}").json()["detail"] == "The policy waits for release"
    for call in (_as("analyst1").delete(f"{BASE}/policies/1"), _as("analyst1").post(f"{BASE}/policies/1/rename", json={"name": "Z"})):
        assert (call.status_code, call.json()["detail"]) == (409, "The house policy cannot be renamed or deleted")


def test_the_examples_need_rules(db):
    r = _as("analyst1").post(f"{BASE}/policies/examples")
    assert (r.status_code, r.json()["detail"]) == (409, "The active guidelines have no rules")
    assert [p["name"] for p in policies()] == [voting_policies.HOUSE]


def test_an_empty_policy_sends_every_item_to_an_analyst(ruled):  # AC-44
    r = save("Blank", 1, empty=True, description="Nothing yet")
    assert r.status_code == 201, r.text
    row = next(p for p in policies() if p["name"] == "Blank")
    assert (row["rules_total"], row["rules_on"], row["description"]) == (0, 0, "Nothing yet")
    out = _as("viewer1").post(f"{BASE}/evaluations", json={"version": r.json()["version"], "meeting_ids": ["M1"]}).json()
    assert {i["direction"] for i in out["meetings"][0]["items"]} == {"refer"}


def test_generated_tests_satisfy_the_gate(ruled):  # AC-45, AC-46a
    base = PolicyStore(get_settings().postgres_dsn).content("voting_guidelines", 1)
    rule = {"rule_id": "own.attendance_80", "issue_id": "own.attendance_80", "level": "house", "kinds": ["director_election"], "fires_if": {"fact": "attendance_pct", "op": "<", "value": 80}, "result": "against", "rationale": "x"}  # fmt: skip
    position = {"issue_id": "own.attendance_80", "vote_target": "director_election", "action": "against", "parameters": {}, "required": False, "rationale": "x"}
    content = {**base, "positions": [*base["positions"], position], "rules": [*base["rules"], rule]}
    version = save("Attendance", 1, content=content, generate_tests=True).json()["version"]
    saved = PolicyStore(get_settings().postgres_dsn).content("voting_guidelines", version)
    assert _as("analyst1").post(f"{BASE}/rules/check", json={"content": saved}).json()["untested"] == []
    assert _as("analyst1").post(f"{BASE}/policies/{version}/release").status_code == 202
    activate_policy(version)
    off = {**base, "rules": [{**r, "enabled": False} if r["rule_id"] == "gov.tax_transparency" else r for r in base["rules"]]}
    again = save("Toggle", 1, content=off, generate_tests=True).json()["version"]
    assert PolicyStore(get_settings().postgres_dsn).content("voting_guidelines", again)["tests"] == base["tests"]
    on = save("Toggle", again, content=base, generate_tests=True).json()["version"]  # switched on again
    last = PolicyStore(get_settings().postgres_dsn).content("voting_guidelines", on)
    assert last["tests"] == base["tests"] and _as("analyst1").post(f"{BASE}/rules/check", json={"content": last}).json()["untested"] == []


def test_a_newer_house_draft_blocks_a_second_one(ruled):  # AC-49
    assert save(voting_policies.DRAFT, 1).status_code == 201
    r = save(voting_policies.DRAFT, 1)
    assert (r.status_code, r.json()["detail"]) == (409, "A newer draft of the house policy exists")


def test_a_version_carries_the_definitions_of_the_criteria_it_reads(ruled):  # AC-46
    key = criterion("Climate expertise", type="number").json()["key"]
    version = own_policy({**ENV_RULE, "fires_if": {"fact": key, "op": ">", "value": 1}})
    stored = PolicyStore(get_settings().postgres_dsn).content("voting_guidelines", version)
    assert [c["key"] for c in stored["criteria"]] == [key]
    with ruled.begin() as conn:
        conn.execute(text("DELETE FROM app_documents WHERE namespace = 'vote_criteria'"))
    out = _as("viewer1").post(f"{BASE}/evaluations", json={"version": version, "meeting_ids": ["M1"]})
    assert out.status_code == 200 and voting_rules.check(stored).errors == []


# --- A rating that calls an entered value wrong; the search for an own criterion of a filing ---------------------


def test_a_wrong_rating_on_an_analyst_fact_sets_grounded_and_withdrawing_restores_it(ruled):  # AC-33b
    from tests.test_vote_reviews import REASON

    assert put_value("environmental_severity", 4).status_code == 200
    (fact,) = facts_of("environmental_severity")
    assert fact["grounded"] is True
    body = {"direction": "for", "cause": "fact_wrong", "fact_id": fact["fact_id"], "reason": REASON}
    assert _as("analyst1").put(f"{BASE}/items/M1-1/rating", json=body).status_code == 200
    assert facts_of("environmental_severity")[0]["grounded"] is False
    assert _as("analyst1").delete(f"{BASE}/items/M1-1/rating").status_code == 204
    assert facts_of("environmental_severity")[0]["grounded"] is True
    assert _as("analyst1").put(f"{BASE}/items/M1-1/rating", json=body).status_code == 200
    other = {"direction": "for", "cause": "judgement", "reason": REASON}  # a new rating replaces the first
    assert _as("analyst1").put(f"{BASE}/items/M1-1/rating", json=other).status_code == 200
    assert facts_of("environmental_severity")[0]["grounded"] is True


def test_a_committee_quote_must_come_from_a_proxy_statement_of_the_meetings_company(ruled):
    with ruled.begin() as conn:
        conn.execute(text("INSERT INTO vote_documents (document_id, company_id, title, form, sha256, text) VALUES ('D9', 'TC1', 'Test Corp 10-K', '10-K', 'y', :t)"), {"t": BERG})
        conn.execute(text("INSERT INTO vote_documents (document_id, company_id, title, form, sha256, text) VALUES ('D8', NULL, 'Other DEF 14A', 'DEF 14A', 'z', :t)"), {"t": BERG})
    for other in ("D9", "D8"):
        r = put_committees(committee(document_id=other))
        assert (r.status_code, r.json()["detail"]) == (422, "The quote is not in the proxy statement")
    assert put_committees(committee()).status_code == 200


def test_a_rating_that_goes_leaves_an_entered_value_wrong_while_another_rating_still_calls_it_wrong(ruled):
    from tests.test_vote_reviews import REASON

    assert put_value("environmental_severity", 4).status_code == 200
    (fact,) = facts_of("environmental_severity")
    body = {"direction": "for", "cause": "fact_wrong", "fact_id": fact["fact_id"], "reason": REASON}
    for item in ("M1-1", "M1-2"):
        assert _as("analyst1").put(f"{BASE}/items/{item}/rating", json=body).status_code == 200
    assert _as("analyst1").delete(f"{BASE}/items/M1-1/rating").status_code == 204
    assert facts_of("environmental_severity")[0]["grounded"] is False
    assert _as("analyst1").delete(f"{BASE}/items/M1-2/rating").status_code == 204
    assert facts_of("environmental_severity")[0]["grounded"] is True


# --- The policy workflow as a whole --------------------------------------------------------------------------


@pytest.mark.parametrize("seed", [3, 5, 11, 17])
def test_any_sequence_of_save_rename_delete_restore_release_and_activate_keeps_every_policy(ruled, seed):  # AC-48
    import random

    from arp.job_runtime import jobs

    rng, dsn = random.Random(seed), get_settings().postgres_dsn
    names, saved = ["Alpha", "Beta", "Gamma"], 0
    for _ in range(14):
        rows = _as("viewer1").get(f"{BASE}/policies").json()["policies"]
        own = [r for r in rows if r["status"] != "active"]
        pick = rng.choice(own) if own else None
        op = rng.choice(["save", "save", "rename", "delete", "restore", "release", "release", "activate"])
        if op == "save":
            r = save(rng.choice(names), pick["version"] if pick and rng.random() < 0.5 else 1)
            saved += r.status_code == 201
        elif pick and op == "rename":
            r = _as("analyst1").post(f"{BASE}/policies/{pick['version']}/rename", json={"name": rng.choice(names)})
            saved += r.status_code == 201
        elif pick and op in ("delete", "restore", "release"):
            r = _as("analyst1").request("DELETE" if op == "delete" else "POST", f"{BASE}/policies/{pick['version']}" + ("" if op == "delete" else f"/{op}"))
            jobs.join_in_process_jobs()
        elif pick:
            r = _as("approver1").post(ACTIVATE, json={"version": pick["version"]})
        else:
            continue
        assert r.status_code < 500, (op, r.text)
        store = PolicyStore(dsn)
        rows = _as("viewer1").get(f"{BASE}/policies").json()["policies"]
        activated = {a["version"] for a in store.activations("voting_guidelines")}
        assert [r["status"] for r in rows].count("active") == 1 and any(r["version"] == store.active_version("voting_guidelines") for r in rows if r["status"] == "active")  # VP4
        waiting = {v for v in voting_policies.released(dsn) if v not in activated and v in store.names("voting_guidelines")}
        assert waiting <= {r["version"] for r in rows if r["status"] == "waiting"}  # VP4: no waiting policy is hidden
        assert len(store.versions("voting_guidelines")) == 2 + saved  # VP5: version 0, the starter and every save


def test_a_policy_whose_rules_are_not_objects_is_refused_not_a_server_error(ruled):
    r = _as("analyst1").post(f"{BASE}/policies", json={"name": "Odd", "from_version": 1, "content": {"positions": [], "rules": ["x"]}})
    assert (r.status_code, r.json()["detail"]) == (422, "Rules must be a list of objects")


def test_the_examples_added_by_several_clicks_at_once_are_saved_once(ruled):
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(3) as pool:
        results = list(pool.map(lambda _: _as("analyst1").post(f"{BASE}/policies/examples"), range(3)))
    assert all(r.status_code == 201 for r in results)
    names = PolicyStore(get_settings().postgres_dsn).names("voting_guidelines")
    assert sorted(names.values()) == sorted(voting_policies.EXAMPLE_NAMES)
