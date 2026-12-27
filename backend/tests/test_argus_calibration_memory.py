"""The memory of the calibration agent: the test against luck, the log of tries, and the values set aside for the final check."""

from __future__ import annotations

import pytest
from sqlalchemy import text

from arp.db.session import transaction
from arp.domains.argus.projects import store
from arp.domains.argus.projects.gain import chance_of, gain_of
from arp.domains.argus.projects.yardstick import CheckedFact, Finding
from arp.runtime import job_handlers
from tests import test_argus_calibration_checked as checked
from tests.test_argus_workbench import ROLE
from tests.test_argus_yardstick import _advice, _Model

env, _project_errors = checked.env, checked._project_errors
MONEY, PROJECT = checked.MONEY, checked.PROJECT
_analyse, _dry_run, _money, _run, _save, _value = checked._analyse, checked._dry_run, checked._money, checked._run, checked._save, checked._value
BASE = f"/api/argus/projects/{PROJECT}"
AMOUNTS = [n * 1e6 for n in range(1, 9)]
ROWS = [_money(v / 1e6, canonical=v) for v in AMOUNTS]


# --- luck ------------------------------------------------------------------------------------------------------------


def _facts(companies: str) -> list[CheckedFact]:
    return [CheckedFact(fact_id=str(n), company_id=c, field_id="f", value=1.0, checked_by="u") for n, c in enumerate(companies)]


def _wrong(*ids: int, cause="value_missed") -> list[Finding]:
    return [Finding(cause=cause, company_id="x", field_id="f", fact_id=str(i), expected="1") for i in ids]


def test_the_chance_of_a_lead_is_that_of_a_coin():
    assert chance_of(5, 0) == 1 / 32 and chance_of(3, 1) == 5 / 16 and chance_of(0, 0) == 1


@pytest.mark.parametrize(("companies", "current", "candidate", "nth", "sure_wrong", "verdict"), [
    ("aabbb", range(5), (), 1, 0, "better"),
    ("aabb", range(4), (), 1, 0, "maybe_chance"),  # four of four happens once in 16
    ("aabbb", range(5), (), 2, 0, "maybe_chance"),  # the second try has to show more
    ("aaaaa", range(5), (), 1, 0, "maybe_chance"),  # one company
    ("aabb", (0, 1), (2, 3), 1, 0, "no_better"), ("aabb", (0,), (2, 3), 1, 0, "worse"), ("aabbb", range(5), (), 1, 1, "worse")])
def test_a_candidate_is_better_only_when_luck_does_not_explain_it(companies, current, candidate, nth, sure_wrong, verdict):
    got = gain_of(_facts(companies), _wrong(*current), _wrong(*candidate), more_sure_wrong=sure_wrong, nth=nth)
    assert got.verdict == verdict


def test_a_right_value_that_waits_for_a_person_is_no_loss():
    got = gain_of(_facts("ab"), _wrong(0), _wrong(0, 1, cause="unsure"), more_sure_wrong=0, nth=1)
    assert (got.gained, got.lost) == (1, 0)


# --- the log ---------------------------------------------------------------------------------------------------------


def _tries(env) -> list[dict]:
    return env.client.get(f"{BASE}/tries").json()["tries"]


def test_every_dry_run_is_logged_with_its_result_and_the_next_one_has_to_show_more(env):
    ids = env.project("c1", "c2", "c3", fields=MONEY)
    _save(env, [_value(i, v) for i in ids for v in AMOUNTS])
    first = _dry_run(env, ids, {"settings": {"parser": "hybrid"}}, ROWS[:4], ROWS)
    running = env.start(ids, settings={"search": "words"})["workbench_id"]
    assert [(t["workbench_id"], t["status"], t["gain"]) for t in _tries(env)][0] == (running, "running", None)
    second = _dry_run(env, ids, {"settings": {"batch_size": 5}}, ROWS[:4], ROWS[:4])
    log = {t["workbench_id"]: t for t in _tries(env)}
    assert log[first]["change"] == {"settings": {"parser": "hybrid"}} and log[first]["started_by"] == "u-1"
    assert (log[first]["gain"]["verdict"], log[first]["gain"]["gained"], log[first]["gain"]["nth"]) == ("better", 12, 1)
    assert (log[second]["gain"]["verdict"], log[second]["gain"]["nth"]) == ("no_better", 2)
    assert env.get(second)["gain"] == log[second]["gain"]
    assert env.client.post(f"{BASE}/workbench/{first}/adopt", json={"variant": "B"}).status_code == 200
    third = _dry_run(env, ids, {"settings": {"batch_size": 6}}, ROWS, ROWS)
    log = {t["workbench_id"]: t for t in _tries(env)}
    assert log[first]["adopted_by"] == "u-1" and log[second]["adopted_at"] is None
    assert log[third]["gain"]["nth"] == 1  # counted anew since the change was adopted


def test_a_result_stays_as_it_was_measured(env):
    ids = env.project("c1", "c2", "c3", fields=MONEY)
    _save(env, [_value(i, v) for i in ids for v in AMOUNTS])
    _dry_run(env, ids, {"settings": {"parser": "hybrid"}}, ROWS[:4], ROWS)
    before = _tries(env)
    _save(env, [_value(ids[0], 1e6)])
    assert _tries(env) == before


def test_wording_that_brought_nothing_is_told_to_the_model_and_not_proposed_again(env, monkeypatch):
    ids = env.project("c1", "c2", "c3", fields=MONEY)
    _save(env, [_value(i, v) for i in ids for v in AMOUNTS])
    _run(env, {ids[0]: ROWS[:4]})
    model = _Model(_advice("Every row counts."))
    model.advice.fields[0].field_id = "f1"
    monkeypatch.setattr(job_handlers, "build_verifier_llm_client", lambda settings: model)
    [idea] = _analyse(env, wording=True)["proposals"]
    assert "Tried before" not in model.prompts[-1]
    wid = env.client.post(f"{BASE}/workbench", json={"companies": ids, "from_proposal": idea["proposal_id"]}).json()["workbench_id"]
    for run_id in env.runs(wid).values():
        env.finish(run_id, dict.fromkeys(ids, ROWS[:4]))
    [t] = _tries(env)
    assert (t["kind"], t["field_id"], t["expected"], t["gain"]["verdict"]) == ("instruction", "f1", idea["sentence"], "no_better")
    with transaction(env.dsn) as session:  # the two runs were finished by hand
        session.execute(text("DELETE FROM jobs WHERE kind = 'run'"))
    assert _analyse(env, wording=True)["proposals"] == []
    assert "Tried before" in model.prompts[-1] and "0 more right, 0 fewer, no better" in model.prompts[-1]
    model.advice.fields[0].extraction_instructions = "Read all rows of the table."
    [again] = _analyse(env, wording=True)["proposals"]
    assert again["evidence"][-1].endswith("0 more right, 0 fewer, no better")


# --- the values set aside --------------------------------------------------------------------------------------------


def test_the_final_check_shows_its_result_only_after_it_is_opened_and_counts_each_run_once(env):
    a, b, c = env.project("c1", "c2", "c3", fields=MONEY)
    _save(env, [_value(a, 5e6), _value(c, 9e6, held_out=True), _value(c, 8e6, held_out=True)])
    url, rev = f"{BASE}/final-check", store.get_project(PROJECT).rev
    closed = env.client.get(url).json()
    assert (closed["values"], closed["companies"], closed["openings"]) == (2, 1, []) and closed["waits_for"].startswith("Run the companies")
    assert env.client.post(url).status_code == 409
    _run(env, {c: [_money(9, canonical=9e6)]}, project_rev=rev - 1)  # an older setup does not count
    assert env.client.post(url).status_code == 409
    run_id = _run(env, {a: [], c: [_money(9, canonical=9e6)]}, project_rev=rev)
    assert env.client.get(url).json()["waits_for"] is None
    [opening] = env.client.post(url).json()["openings"]
    assert (opening["run_id"], opening["opened_by"], opening["project_rev"], opening["values"]) == (run_id, "u-1", rev, 2)
    assert (opening["result"]["found"], opening["result"]["missed"]) == (1, 1)
    assert len(env.client.post(url).json()["openings"]) == 1
    second = _run(env, {c: []}, project_rev=rev)
    assert [o["run_id"] for o in env.client.post(url).json()["openings"]] == [second, run_id]
    ROLE["role"] = "viewer"
    assert env.client.post(url).status_code == 403


def test_nothing_is_learned_from_a_company_set_aside(env):
    ids = env.project("c1", "c2", "c3", fields=MONEY)
    _save(env, [*(_value(i, v) for i in ids[:2] for v in AMOUNTS), _value(ids[2], 1e6, held_out=True)])
    wid = _dry_run(env, ids, {"settings": {"parser": "hybrid"}}, ROWS[:4], ROWS)
    got = env.get(wid)
    assert got["gain"]["values"] == 16 and got["variants"]["A"]["measured"]["companies"] == 2
    run_id = _run(env, {ids[2]: [{**_money(8, canonical=8e6), "period_end": "2023-12-31"}]})
    env.store.append_decision_row(run_id, {"item_key": "own0:f1:2023-12-31", "decision": "reject", "decided_at": "2026-12-01T00:00:00+00:00", "user_id": "x"})
    assert _analyse(env)["measured"] is None  # the only finished run read the company set aside, and its review teaches nothing
