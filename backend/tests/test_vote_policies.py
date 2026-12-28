"""proxy-desk slice 3: own policies, their release, corrections that become a draft, comparisons and the provider file, on a
database at head. Uses the F-meeting of test_stewardship_voting_api."""

# ruff: noqa: F811  (the fixtures are imported from the other test files and used by name)
from __future__ import annotations

import contextlib
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from arp.config import get_settings
from arp.domains.stewardiq import vote_compare, vote_effects, vote_reviews
from arp.job_runtime import jobs
from arp.stewardship import voting_backtest, voting_policies, voting_rules, voting_rules_tests
from arp.stewardship.config_store import PolicyStore
from tests.test_stewardship_voting_api import (  # noqa: F401
    ACTIVATE,
    BASE,
    DSN,
    VERSIONS,
    _as,
    activate_starter,
    evaluate,
    head_db,
    items,
    seed_facts,
)
from tests.test_stewardship_voting_api import db as voting_db  # noqa: F401
from tests.test_vote_reviews import REASON, _one_rule_policy, rate

pytestmark = pytest.mark.skipif(not DSN, reason="ARP_TEST_POSTGRES_DSN not set -- opt-in Postgres integration test")
NAMESPACES = "'vote_reviews', 'vote_policy_releases', 'vote_comparisons', 'vote_backtests'"
QUEUE = "/api/stewardship/review-queue"


@pytest.fixture
def db(voting_db):
    with voting_db.begin() as conn:
        conn.execute(text(f"DELETE FROM app_documents WHERE namespace IN ({NAMESPACES})"))
    return voting_db


@pytest.fixture
def ruled(db):
    """F-meeting with its facts, evaluated under the active starter rules (version 1)."""
    seed_facts()
    activate_starter(db)
    evaluate()
    return db


def save(name, source=1, user="analyst1", **more):
    r = _as(user).post(f"{BASE}/policies", json={"name": name, "from_version": source, **more})
    jobs.join_in_process_jobs()
    return r


def policies() -> list[dict]:
    r = _as("viewer1").get(f"{BASE}/policies")
    assert r.status_code == 200, r.text
    return r.json()["policies"]


def compare(user="analyst1", **body) -> dict:
    r = _as(user).post(f"{BASE}/comparisons", json=body)
    assert r.status_code == 202, r.text
    jobs.join_in_process_jobs()
    [latest] = _as("viewer1").get(f"{BASE}/comparisons?latest=true").json()["comparisons"]
    assert latest["comparison_id"] == r.json()["comparison_id"]
    return latest


def queued_versions() -> list[str]:
    return [i["title"] for i in _as("approver1").get(QUEUE).json()["items"] if i["kind"] == "guideline_version"]


def content(version) -> dict:
    return PolicyStore(get_settings().postgres_dsn).content("voting_guidelines", version)


# --- Saving ------------------------------------------------------------------------------------------------------


def test_an_own_policy_stands_after_the_house_policy_with_its_numbers(ruled):  # AC-40, AC-42
    r = save("Strict board", limits={"board.overboarding": {"max_mandates_non_executive": 3}})
    assert (r.status_code, r.json()) == (201, {"version": 2})
    save("a second one")
    house, second, strict = policies()
    assert (house["name"], house["status"], house["version"], house["changed_limits"]) == ("House policy", "active", 1, [])
    assert (strict["name"], strict["status"], strict["author"]) == ("Strict board", "own", "analyst1")
    assert strict["changed_limits"] == [{"issue_id": "board.overboarding", "parameter": "max_mandates_non_executive", "house": 5, "value": 3}]
    assert second["name"] == "a second one" and strict["numbers"]["version"] == 2 and strict["numbers"]["compared_with"] == "own"
    assert save("strict BOARD").json() == {"version": 4}
    assert [(p["name"], p["version"]) for p in policies()] == [("House policy", 1), ("a second one", 3), ("strict BOARD", 4)]


def test_what_saving_refuses(ruled):  # AC-41
    assert (save(" house POLICY ").status_code, save(" house POLICY ").json()["detail"]) == (422, "This name is reserved")
    assert save("  ").status_code == 422 and save("x" * 81).status_code == 422
    assert save("Strict", source=9).json()["detail"] == "Unknown version 9"
    assert save("Strict", limits={"board.attendance": {"nope": 1}}).json()["detail"] == "Unknown limit board.attendance nope"
    assert save("Strict", limits={"nope": {"x": 1}}).json()["detail"] == "Unknown limit nope x"
    assert save("Strict", limits={"board.attendance": {"min_attendance_pct": "high"}}).status_code == 422
    assert save("Strict", content={"positions": []}, limits={"board.attendance": {"min_attendance_pct": 1}}).status_code == 422
    assert save("Strict", content={"rules": []}).json()["detail"].startswith("A voting_guidelines version lists positions")
    assert save("Strict", user="viewer1").status_code == 403
    for name in (None, "House Policy ", "x" * 81):  # the general route takes no name that could not be released
        assert _as("approver1").post(VERSIONS, json={"content": {**voting_rules.starter(), "name": name}}).status_code == 422
    assert len(policies()) == 1


def test_a_save_from_an_outdated_version_is_refused(ruled):  # AC-41a
    attendance, seats = ({"limits": {"board.attendance": {"min_attendance_pct": 90}}}, {"limits": {"board.overboarding": {"max_mandates_non_executive": 3}}})
    assert save("Strict").json() == {"version": 2}
    assert save("Strict", source=2, user="approver1", **seats).json() == {"version": 3}
    r = save("strict", source=2, **attendance)
    assert r.status_code == 409 and r.json()["detail"].startswith("Version 3 of this policy was saved after you opened version 2")
    assert save("Strict", source=3, **attendance).json() == {"version": 4}
    assert {c["value"] for c in policies()[1]["changed_limits"]} == {3, 90}
    assert save("Another", source=2).status_code == 201  # a copy may start from any version


def test_of_two_saves_at_once_one_is_refused(ruled):  # AC-41a
    save("Strict")
    with ThreadPoolExecutor(2) as pool:
        codes = [f.result().status_code for f in [pool.submit(save, "Strict", 2, user) for user in ("analyst1", "approver1")]]
    assert sorted(codes) == [201, 409]


def test_the_tests_of_a_rule_move_with_its_limit(ruled):
    save("Strict", limits={"board.attendance": {"min_attendance_pct": 90}, "board.gender_diversity": {"markets_with_higher_threshold.EU": 45}})
    before, after = content(1), content(2)
    def given(c, rule):
        return [t["facts"].get("attendance_pct") for t in c["tests"] if t["rule_id"] == rule]

    assert given(after, "board.attendance") == [v if v is None else v + 15 for v in given(before, "board.attendance")]
    assert voting_rules_tests.gate_message(after) is None
    assert {(c["issue_id"], c["parameter"], c["value"]) for c in voting_policies.changed_limits(after, before)} == {
        ("board.attendance", "min_attendance_pct", 90), ("board.gender_diversity", "markets_with_higher_threshold.EU", 45)}  # fmt: skip
    assert content(1) == before  # nothing is changed in place


# --- Release -----------------------------------------------------------------------------------------------------


def test_an_own_policy_waits_for_a_second_person_only_after_its_release(ruled):  # AC-43, AC-44, AC-44a
    save("Strict board")
    assert queued_versions() == []
    early = _as("approver1").post(ACTIVATE, json={"version": 2})
    assert (early.status_code, early.json()["detail"]) == (422, "Send the policy for release first")
    r = _as("analyst1").post(f"{BASE}/policies/2/release")
    assert r.status_code == 202, r.text
    assert queued_versions() == ["Voting guidelines version 2: Strict board"] and policies()[1]["status"] == "waiting"
    again = _as("analyst1").post(f"{BASE}/policies/2/release")
    assert (again.status_code, again.json()["detail"]) == (409, "Already sent for release")
    jobs.join_in_process_jobs()
    [tested] = voting_backtest.listed(get_settings().postgres_dsn, 2)
    assert (tested["status"], tested["baseline_version"], tested["seasons"]) == ("done", 1, [2025])
    denied = _as("analyst1").post(ACTIVATE, json={"version": 2})
    assert (denied.status_code, denied.json()["detail"]) == (403, "Requires role 'approver' for activate voting guidelines")
    assert _as("approver1").post(ACTIVATE, json={"version": 2}).status_code == 200
    assert [(p["name"], p["version"], p["status"]) for p in policies()] == [("House policy", 2, "active")]
    assert queued_versions() == []


def test_a_version_without_a_name_is_listed_as_before(ruled):  # AC-45
    assert _as("approver1").post(VERSIONS, json={"content": voting_rules.starter()}).json() == {"version": 2}
    assert queued_versions() == ["Voting guidelines version 2"]
    assert _as("analyst1").post(f"{BASE}/policies/2/release").status_code == 404
    assert _as("analyst1").post(f"{BASE}/policies/77/release").status_code == 404


def test_a_release_that_cannot_be_tested_is_none(ruled, monkeypatch):
    save("Strict board")
    monkeypatch.setattr("arp.api.routers.stewardship_voting.enqueue", _broken)
    with pytest.raises(RuntimeError):
        _as("analyst1").post(f"{BASE}/policies/2/release")
    assert policies()[1]["status"] == "own"
    with ruled.begin() as conn:
        conn.execute(text("DELETE FROM vote_governance_facts"))
    assert _as("analyst1").post(f"{BASE}/policies/2/release").status_code == 422


def _broken(*_args, **_kwargs):
    raise RuntimeError("no queue")


# --- A correction becomes a draft --------------------------------------------------------------------------------


def draft(n, user="analyst1"):
    r = _as(user).post(f"{BASE}/corrections/M1-{n}/draft")
    jobs.join_in_process_jobs()
    return r


def test_a_rule_that_does_not_fit_raises_its_limit_in_the_draft(ruled):  # AC-46
    fired = {n: t for n in range(1, 8) for t in items().get(f"M1-{n}", {"recommendation": {"trace": []}})["recommendation"]["trace"] if t["outcome"] == "fired" and t["rule_id"] == "pay.quantum"}
    [n] = fired
    rate(n, "for", cause="rule_misfit", rule_id="pay.quantum", reason=REASON)
    r = draft(n)
    assert (r.status_code, r.json()["status"]) == (200, "in_draft")
    drafted = policies()[1]
    assert (drafted["name"], drafted["status"]) == ("House policy, draft", "own")
    assert [(c["parameter"], c["value"]) for c in drafted["changed_limits"]] == [("max_peer_percentile", float(fired[n]["value"]))]
    assert voting_rules_tests.gate_message(content(drafted["version"])) is None and policies()[0]["version"] == 1
    again = draft(n)
    assert (again.status_code, again.json()["detail"]) == (409, "Already used")


def test_the_next_correction_goes_into_the_same_draft(ruled):
    rate(3, "for", cause="rule_misfit", rule_id="pay.quantum", reason=REASON)
    draft(3)
    rate(1, "for", cause="rule_missing", reason=REASON)
    assert draft(1).status_code == 200
    [_, drafted] = policies()
    assert (drafted["version"], [c["parameter"] for c in drafted["changed_limits"]]) == (3, ["max_peer_percentile"])


def test_a_rule_without_a_condition_leaves_the_draft_as_it_is(ruled):  # AC-46a
    changed = voting_rules.starter()
    next(r for r in changed["rules"] if r["rule_id"] == "pay.quantum").pop("fires_if")
    assert vote_effects.fitting_limits({"item_id": "M1-3", "rule_id": "pay.quantum"}, changed, _cases(ruled)) == {}
    assert vote_effects.fitting_limits({"item_id": "M1-3", "rule_id": "gone"}, changed, _cases(ruled)) == {}


def _cases(engine) -> list[vote_effects.Case]:
    with Session(engine) as s:
        return vote_effects.researched_cases(s)


def test_two_corrections_at_the_same_moment_both_reach_the_draft(ruled, monkeypatch):  # AC-46b
    """Each correction raises a limit of its own; the first one waits before it saves."""
    issue = next(r["issue_id"] for r in voting_rules.starter()["rules"] if r["rule_id"] == "pay.quantum")
    limits = {"M1-1": {"board.attendance": {"min_attendance_pct": 60}}, "M1-3": {issue: {"max_peer_percentile": 99}}}
    both = threading.Barrier(2)

    def fitting(correction, _content, _cases):
        with contextlib.suppress(threading.BrokenBarrierError):  # with the lock the second one never arrives here in time
            both.wait(timeout=1)
        return limits[correction["item_id"]]

    monkeypatch.setattr(vote_effects, "fitting_limits", fitting)
    for n in (1, 3):
        assert rate(n, "for", cause="rule_missing", reason=REASON).status_code == 200
    with ThreadPoolExecutor(2) as pool:
        client = _as("analyst1")
        done = list(pool.map(lambda n: client.post(f"{BASE}/corrections/M1-{n}/draft").status_code, (1, 3)))
    jobs.join_in_process_jobs()
    assert done == [200, 200]
    assert {c["parameter"]: c["value"] for c in policies()[1]["changed_limits"]} == {"min_attendance_pct": 60, "max_peer_percentile": 99}


def test_only_a_rule_goes_into_a_draft(ruled):
    rate(1, "for", cause="judgement", reason=REASON)
    r = draft(1)
    assert (r.status_code, r.json()["detail"], len(policies())) == (422, "Only a rule can go into a draft", 1)
    assert draft(1, user="viewer1").status_code == 403


def test_only_a_single_comparison_with_a_limit_of_its_position_moves():  # AC-46, AC-46a
    house = voting_rules.starter()
    facts = [{"fact_id": f"f{i}", "fact_key": k, "director_name": "Test Director", "grounded": True, "fiscal_period": None, "document_form": None,
              "value_num": num, "value_bool": flag, "value_text": None} for i, (k, num, flag) in enumerate([("mandates", 2.0, None), ("is_executive", None, True)])]  # fmt: skip
    case = vote_effects.Case("I", "M", "Elect Test Director", "Co", voting_rules.Item("Elect Test Director"), facts, voting_rules.MeetingContext())
    wrong = {"item_id": "I", "rule_id": "board.overboarding.executive"}
    assert case.direction(house) == "against"
    limits = vote_effects.fitting_limits(wrong, house, [case])
    assert limits == {"board.overboarding": {"max_mandates_executive": 2}}
    drafted = voting_policies.with_limits(house, limits)
    rule = next(r for r in drafted["rules"] if r["rule_id"] == wrong["rule_id"])
    assert voting_rules.rule_outcome(drafted, rule, case.item, facts, case.context) == "passed" and voting_rules_tests.gate_message(drafted) is None
    looser = voting_policies.with_limits(house, {"board.overboarding": {"max_mandates_executive": 3}})
    assert vote_effects.fitting_limits(wrong, looser, [case]) == {}  # AC-46b: another correction raised the limit further
    for change in ({"op": ">="}, {"value": 1}):  # another comparison, a number written into the rule
        other = voting_rules.starter()
        next(r for r in other["rules"] if r["rule_id"] == wrong["rule_id"])["fires_if"].update(change)
        assert vote_effects.fitting_limits(wrong, other, [case]) == {}
    assert vote_effects.fitting_limits({**wrong, "item_id": "gone"}, house, [case]) == {}
    assert vote_effects.fitting_limits(wrong, house, [vote_effects.replace(case, facts=[])]) == {}


# --- Comparisons -------------------------------------------------------------------------------------------------


def test_a_comparison_counts_every_researched_item_once(ruled):  # AC-47
    with ruled.begin() as conn:  # our own meeting of that day, with one item of the same text
        conn.execute(text("UPDATE vote_meetings SET isin = 'US0000000001' WHERE meeting_id = 'M1'"))
        conn.execute(text("INSERT INTO vote_meetings (meeting_id, source, isin, meeting_date) VALUES ('OWN', 'vds', 'US0000000001', '2025-05-14')"))
        conn.execute(text("INSERT INTO vote_items (item_id, source, meeting_id, description) SELECT 'OWN-1', 'vds', 'OWN', description FROM vote_items WHERE item_id = 'M1-1'"))
        conn.execute(text("INSERT INTO vote_decisions (decision_id, source, item_id, vote) VALUES ('OWN-D', 'vds', 'OWN-1', 'withhold')"))
    save("Strict board", limits={"board.attendance": {"min_attendance_pct": 99}})
    done = compare(versions=[1, 2, 1])
    assert (done["status"], done["requested"], done["against"], done["error"]) == ("done", [1, 2], "own", None)
    assert [v["version"] for v in done["versions"]] == [1, 2] and done["items_total"] == len(done["items"]) == len(items())
    for row in done["versions"]:
        assert row["for"] + row["against"] + row["abstain"] + row["refer"] == done["items_total"]
        assert row["agree"] <= row["compared"] <= row["decided"] == done["items_total"] - row["refer"]
    first = next(i for i in done["items"] if i["item_id"] == "M1-1")
    assert (first["vote"], first["directions"]["1"], first["company_name"], first["meeting_date"]) == ("against", "against", "Test Corp", "2025-05-14")
    assert (done["versions"][0]["compared"], done["versions"][0]["agree"]) == (1, 1)
    assert done["years"] == [{"year": 2025, "own_items": 1, "researched_items": done["items_total"]}]
    listed = _as("viewer1").get(f"{BASE}/comparisons").json()["comparisons"]
    assert listed[0]["comparison_id"] == done["comparison_id"] and listed[0]["items"] == [] and len(listed) == 2
    [latest] = _as("viewer1").get(f"{BASE}/comparisons?latest=true").json()["comparisons"]
    assert latest == done


def test_what_a_comparison_refuses(ruled):
    def post(**body):
        return _as("analyst1").post(f"{BASE}/comparisons", json=body)

    assert post(versions=[]).status_code == 422 and post(versions=[1] * 6).status_code == 422
    assert (post(versions=[8]).status_code, post(versions=[8]).json()["detail"]) == (404, "Unknown version 8")
    assert post(versions=[1], against="provider").json()["detail"] == "No provider file is loaded"
    with ruled.begin() as conn:
        conn.execute(text("INSERT INTO vote_provider_recommendations (file, line, item_id, provider, recommendation, status) VALUES "
                          "('a', 1, 'M1-1', 'A', 'for', 'accepted'), ('b', 1, 'M1-1', 'B', 'against', 'accepted')"))  # fmt: skip
    assert post(versions=[1], against="provider").json()["detail"] == "Name the provider"
    assert post(versions=[1], against="provider", provider="C").status_code == 404
    done = compare(versions=[1], against="provider", provider="B")
    assert (done["provider"], done["versions"][0]["compared"], done["versions"][0]["agree"]) == ("B", 1, 1)
    assert compare(versions=[1], against="fund")["versions"][0]["compared"] > 1  # the filed votes on the items themselves
    assert _as("viewer1").post(f"{BASE}/comparisons", json={"versions": [1]}).status_code == 403


def test_corrected_facts_count_when_they_are_asked_for(db):  # AC-48
    seed_facts()
    assert _as("approver1").post(VERSIONS, json={"content": _one_rule_policy()}).status_code == 200
    dsn = get_settings().postgres_dsn
    with db.begin() as conn:  # the rule has no backtest: activate it behind the gates
        conn.execute(text("INSERT INTO stw_policy_activations (policy_id, version, approved_by) VALUES ('voting_guidelines', 1, 'approver2')"))
    evaluate()
    rate(2, "for", cause="fact_missing", fact_key="lead_independent_director", reason=REASON)
    [found] = _as("viewer1").get(f"{BASE}/corrections").json()["corrections"]
    plain, corrected = compare(versions=[1]), compare(versions=[1], with_corrections=True)
    assert plain["versions"][0]["refer"] - corrected["versions"][0]["refer"] == found["would_change"] == 2
    rate(1, "against", cause="fact_missing", fact_key="lead_independent_director", reason=REASON)  # says the opposite
    both = compare(versions=[1], with_corrections=True)
    assert (both["left_out"], both["versions"]) == (2, plain["versions"]) and len(vote_reviews.corrections(dsn)) == 2


def test_a_wrong_fact_is_turned_around_in_a_comparison():
    fact = {"fact_id": "F", "fact_key": "independent", "director_name": "A", "value_bool": False, "grounded": False}
    case = vote_effects.Case("I", "M", "x", None, voting_rules.Item("x"), [fact], voting_rules.MeetingContext())
    wrong = {"item_id": "I", "cause": "fact_wrong", "fact_key": "independent", "fact_id": "F", "direction": "for"}
    number, elsewhere = {**wrong, "fact_key": "mandates"}, {**wrong, "item_id": "gone", "fact_id": "G"}
    [corrected], left_out = vote_effects.with_corrected_facts([wrong, wrong, number, elsewhere], {"positions": []}, [case])
    assert (corrected.facts, left_out) == ([{**fact, "value_bool": True, "grounded": True}], 0)


def test_a_finished_comparison_never_changes(db):  # AC-50, C1
    dsn = get_settings().postgres_dsn
    body = {"versions": [0], "against": "own", "provider": None, "with_corrections": False}
    for end in ("done", "failed"):
        comparison = vote_compare.create(dsn, body, "analyst1")
        voting_backtest.start(dsn, comparison, vote_compare.NAMESPACE)
        if end == "done":
            vote_compare.run_job(dsn, comparison)
        else:
            vote_compare.fail(dsn, comparison, "boom")
        before = vote_compare.get(dsn, comparison)
        vote_compare.fail(dsn, comparison, "late")
        vote_compare.run_job(dsn, comparison)
        assert before["status"] == end and vote_compare.get(dsn, comparison) == before
    assert voting_backtest.listed(dsn, None) == []  # comparisons are no backtests


def test_a_job_that_breaks_ends_the_comparison(db, monkeypatch):
    from arp.runtime import job_handlers, job_kinds

    job_kinds.register_job_kinds()
    assert jobs._KINDS["vote_comparison"].on_fail is job_handlers.vote_comparison_gave_up
    monkeypatch.setattr(vote_compare, "summarise", _broken)
    failed = compare(versions=[0])
    assert (failed["status"], failed["error"], failed["versions"]) == ("failed", "RuntimeError: no queue", [])
    monkeypatch.setattr("arp.api.routers.stewardship_voting_policies.enqueue", _broken)
    with pytest.raises(RuntimeError):
        _as("analyst1").post(f"{BASE}/comparisons", json={"versions": [0]})
    assert _as("viewer1").get(f"{BASE}/comparisons?latest=true").json()["comparisons"][0]["error"] == "The comparison could not be started"


# --- The provider's file -----------------------------------------------------------------------------------------


def upload(data: bytes, user="analyst1", name="recs.csv"):
    return _as(user).post(f"{BASE}/provider-file", files={"file": (name, data, "text/csv")})


def test_a_provider_file_is_loaded_and_compared(ruled, monkeypatch):  # AC-49
    with ruled.begin() as conn:
        conn.execute(text("UPDATE vote_meetings SET isin = 'US0000000001', source = 'vds' WHERE meeting_id = 'M1'"))
        conn.execute(text("INSERT INTO vote_meetings (meeting_id, source, isin, meeting_date) VALUES ('FILED', 'npx_urth_demo', 'US0000000001', '2025-05-14')"))  # the fund's filing of it
    described = items()["M1-1"]["description"]
    r = upload(f'provider,isin,meeting_date,proposal_text,recommendation\nISS,US0000000001,2025-05-14,"{described}",withhold\nISS,US0000000001,2025-05-14,nothing,for\n'.encode())
    assert r.status_code == 200 and r.json()["message"].startswith("provider ISS: "), r.text
    done = compare(versions=[1], against="provider")
    assert (done["provider"], next(i["vote"] for i in done["items"] if i["item_id"] == "M1-1")) == ("ISS", "against")
    assert upload(b"a,b\n1,2\n").json()["detail"] == "The header must be provider,isin,meeting_date,proposal_text,recommendation"
    header = b"provider,isin,meeting_date,proposal_text,recommendation\n"
    assert upload(header + b"ISS,US0000000001,2025-05-14,x,for\nISS,US00").json()["detail"] == "Row 3 has too few columns"
    assert "could not be read after line 1" in upload(header + b"ISS," + b"x" * 200_000).json()["detail"]
    for odd in ("..", "x" * 300 + ".csv"):
        assert upload(b"a,b\n1,2\n", name=odd).status_code == 422
    assert upload(b"\xff\xfe\x00").json()["detail"] == "The file is not a UTF-8 CSV file"
    assert upload(b"x", user="viewer1").status_code == 403
    monkeypatch.setattr("arp.api.routers.stewardship_voting_policies.MAX_PROVIDER_FILE", 3)
    assert upload(b"1234").status_code == 413
