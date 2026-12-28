"""The memory of the calibration agent: the test against luck, the log of tries, and the values set aside for the final check."""

from __future__ import annotations

import pytest
from sqlalchemy import text

from arp.config import Settings
from arp.db.fields import SchemaRegistry
from arp.db.session import transaction
from arp.domains.argus.projects import store, workbench
from arp.domains.argus.projects.gain import chance_of, gain_of
from arp.domains.argus.projects.model import ReviewRules
from arp.domains.argus.projects.yardstick import CheckedFact, Finding
from arp.extraction.reference_cases import add_case
from arp.runtime import job_handlers
from arp.schemas.datapoints import CheckConfig
from tests import test_argus_calibration_checked as checked
from tests.test_argus_workbench import ROLE, _fail, _field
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


# --- what a verdict must not miss ------------------------------------------------------------------------------------


def _finish(env, wid: str, a: dict[str, list[dict]], b: dict[str, list[dict]]) -> None:
    runs = env.runs(wid)
    env.finish(runs["A"], a)
    env.finish(runs["B"], b)


def _not_in_the_report(company: str) -> dict:
    return {**_value(company, 77e6), "right": False}


WRONG = _money(77, canonical=77e6)


def test_a_candidate_whose_wrong_values_lose_their_review_is_worse(env):
    ids = env.project("c1", "c2", "c3", fields=MONEY)
    store.update_project(PROJECT, "u-1", review=ReviewRules(always_review_fields=["f1"]))
    _save(env, [*(_value(i, v) for i in ids for v in AMOUNTS), *map(_not_in_the_report, ids)])
    change = {"settings": {"parser": "hybrid"}, "review": {"sample_pct": 0, "always_review_fields": []}}
    gain = env.get(_dry_run(env, ids, change, [*ROWS[:4], WRONG], [*ROWS, WRONG]))["gain"]
    assert (gain["verdict"], gain["gained"], gain["more_sure_wrong"]) == ("worse", 12, 3)


def test_a_change_of_the_review_rules_alone_gets_no_verdict_and_counts_as_no_try(env):
    ids = env.project("c1", "c2", "c3", fields=MONEY)
    store.update_project(PROJECT, "u-1", review=ReviewRules())
    _save(env, [*(_value(i, v) for i in ids for v in AMOUNTS), *map(_not_in_the_report, ids)])
    rows = [*ROWS[:2], WRONG]
    got = env.get(_dry_run(env, ids, {"review": {"sample_pct": 0, "always_review_fields": ["f1"]}}, rows, rows))
    assert (got["review_only"], got["gain"]) == (True, None)
    assert [got["variants"][n]["measured"]["learning"]["sure_wrong"] for n in "AB"] == [3, 0]  # the three now reach a person
    later = env.get(_dry_run(env, ids, {"settings": {"parser": "hybrid"}}, rows, rows))
    assert (later["review_only"], later["gain"]["nth"]) == (False, 1)
    assert [t["review_only"] for t in _tries(env)] == [False, True]


def test_a_tool_that_is_as_accurate_and_costs_less_is_still_recommended(env):
    ids = env.project("c1", "c2", "c3", fields=MONEY)
    store.update_project(PROJECT, "u-1", review=ReviewRules())
    _save(env, [_value(i, v) for i in ids for v in AMOUNTS])
    wid = _dry_run(env, ids, {"settings": {"parser": "hybrid"}}, ROWS[:7], ROWS[:7])
    for name, cost in (("A", 1.0), ("B", 0.3)):
        manifest = env.store.load_manifest(env.runs(wid)[name])
        manifest.estimated_cost_usd = cost
        env.store.save_manifest(manifest)
    _run(env, {ids[0]: ROWS})
    assert [p["sentence"] for p in _analyse(env)["proposals"]] == ["Use PDF reader hybrid. It is as accurate and costs less."]
    assert _tries(env)[0]["gain"]["verdict"] == "no_better"


def test_a_reference_value_of_a_company_set_aside_is_not_shown(env):
    ids = env.project("c1", "c2", "c3", fields=MONEY)
    _save(env, [_value(ids[0], 1e6), _value(ids[2], 1e6, held_out=True)])
    for i in (ids[0], ids[2]):
        add_case(Settings(postgres_dsn=env.dsn), "esg__sch", company_id=i, field_id="f1", value=1.0, period_end=None, note=None)
    rows = env.get(_dry_run(env, ids, {"settings": {"parser": "hybrid"}}, ROWS[1:2], ROWS[:1]))["rows"]
    assert {r["company_id"] for r in rows if r["reference"]} == {ids[0]}


def test_a_company_the_candidate_could_not_read_is_a_loss(env):
    ids = env.project("c1", "c2", "c3", fields=MONEY)
    _save(env, [_value(i, v) for i in ids for v in AMOUNTS])
    wid = env.start(ids, settings={"parser": "hybrid"})["workbench_id"]
    _finish(env, wid, {ids[0]: ROWS[:4], ids[1]: ROWS[:4], ids[2]: ROWS}, {i: ROWS for i in ids[:2]})
    gain = env.get(wid)["gain"]
    assert (gain["verdict"], gain["gained"], gain["lost"], gain["values"]) == ("no_better", 8, 8, 24)


def test_wrong_values_are_compared_in_the_companies_both_setups_read(env):
    ids = env.project("c1", "c2", "c3", fields=MONEY)
    store.update_project(PROJECT, "u-1", review=ReviewRules())
    _save(env, [*(_value(i, v) for i in ids for v in AMOUNTS), _not_in_the_report(ids[2])])
    wid = env.start(ids, settings={"parser": "hybrid"})["workbench_id"]
    _finish(env, wid, {i: ROWS[:4] for i in ids[:2]}, {ids[0]: ROWS, ids[1]: ROWS, ids[2]: [*ROWS, WRONG]})
    gain = env.get(wid)["gain"]
    assert (gain["verdict"], gain["more_sure_wrong"]) == ("better", 0)


def test_dry_runs_that_finish_in_another_order_still_count_one_by_one(env):
    ids = env.project("c1", "c2", "c3", fields=MONEY)
    _save(env, [_value(i, v) for i in ids for v in AMOUNTS])
    started = [env.start(ids, settings={"batch_size": n})["workbench_id"] for n in (4, 5, 6)]
    for wid in reversed(started):
        _finish(env, wid, dict.fromkeys(ids, ROWS[:4]), dict.fromkeys(ids, ROWS[:4]))
        env.get(wid)
    assert [t["gain"]["nth"] for t in _tries(env)] == [1, 2, 3]  # newest first: the last one finished first


def test_tries_count_without_a_saved_checked_value(env):
    ids = env.project("c1", "c2", "c3", fields=MONEY)
    for n in (4, 5, 6):
        _dry_run(env, ids, {"settings": {"batch_size": n}}, ROWS[:4], ROWS)
    settings, project = Settings(postgres_dsn=env.dsn), store.get_project(PROJECT)
    schema = env.registry.get(project.schema_ref.schema_id, project.schema_ref.version)
    facts = [CheckedFact(**_value(i, v)) for i in ids for v in AMOUNTS]  # as the review decisions of a run give them
    assert [t.gain.nth for t in workbench.tried_tools(project, schema, facts, settings, env.store)] == [1, 2, 3]


def test_an_adoption_that_was_cut_short_is_logged_the_next_time(env, monkeypatch):
    ids = env.project("c1", "c2", "c3", fields=MONEY)
    wid = _dry_run(env, ids, {"settings": {"parser": "hybrid"}}, ROWS, ROWS)
    keep = workbench._keep
    monkeypatch.setattr(workbench, "_keep", lambda *a, **kw: None)  # the project is changed, the log is not
    url = f"{BASE}/workbench/{wid}/adopt"
    assert env.client.post(url, json={"variant": "B"}).status_code == 200 and _tries(env)[0]["adopted_by"] is None
    monkeypatch.setattr(workbench, "_keep", keep)
    rev = store.get_project(PROJECT).rev
    assert env.client.post(url, json={"variant": "B"}).status_code == 200
    assert _tries(env)[0]["adopted_by"] == "u-1" and store.get_project(PROJECT).rev == rev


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


# --- who would have looked at a wrong value --------------------------------------------------------------------------


ALWAYS, SAMPLED = {"sample_pct": 0, "always_review_fields": ["f1"]}, {"sample_pct": 100, "always_review_fields": []}


@pytest.mark.parametrize(("review", "row", "without_review"), [
    (None, {"route": "auto_accept", "route_reasons": []}, 1), (None, {"route_reasons": ["first_audit_pending"]}, 1),
    (ALWAYS, {"route_reasons": ["project_always_review"]}, 0), (SAMPLED, {"route_reasons": ["project_sample"]}, 0),
    (ALWAYS, {"route_reasons": ["first_audit_pending"]}, 0),  # the open audit hides the rule
    (None, {"checks": [_fail()], "route_reasons": ["check:range.max"]}, 0)])
def test_a_wrong_value_that_went_to_a_person_is_not_without_review(env, review, row, without_review):
    a, b, c = env.project("c1", "c2", "c3", fields=MONEY)
    _save(env, [_not_in_the_report(a), {**_not_in_the_report(c), "held_out": True}])
    _run(env, {i: [{**WRONG, **row}] for i in (a, c)}, project_rev=store.get_project(PROJECT).rev, **({"project_review": review} if review else {}))
    result = env.client.post(f"{BASE}/final-check").json()["openings"][0]["result"]
    assert (result["wrong"], result["sure_wrong"]) == (1, without_review)
    assert _analyse(env)["measured"]["learning"]["sure_wrong"] == without_review


@pytest.mark.parametrize(("review", "without_review"), [(None, 1), (ALWAYS, 0)])
def test_a_computed_value_of_a_new_version_counts_as_reviewed_only_when_an_input_is(env, review, without_review):
    kinds = [_field(i, data_type="currency_amount", unit="EUR") for i in ("f1", "f2")]
    a, b, c = env.project("c1", "c2", "c3", fields=[*kinds, _field("f3", data_type="currency_amount", unit="EUR",
                                                                 computed_from={"formula": "sum", "inputs": ["f1", "f2"]})])
    _save(env, [{**_not_in_the_report(c), "field_id": "f3", "held_out": True}])
    inputs = [{**_money(v, canonical=v * 1e6), "field_id": i, "field_name": i} for i, v in (("f1", 70), ("f2", 7))]
    used = [{"field_id": r["field_id"], "period_end": r["period_end"], "value": r["value"]} for r in inputs]
    made = {**WRONG, "field_id": "f3", "field_name": "f3", "computed_used": used, "route_reasons": ["unreleased_version", "input_not_accepted"]}
    _run(env, {c: [*inputs, made]}, project_rev=store.get_project(PROJECT).rev, **({"project_review": review} if review else {}))
    result = env.client.post(f"{BASE}/final-check").json()["openings"][0]["result"]
    assert (result["wrong"], result["sure_wrong"]) == (1, without_review)


def test_a_right_value_picked_by_a_review_rule_is_not_called_unsure(env, monkeypatch):
    ids = env.project("c1", "c2", "c3", fields=MONEY)
    _save(env, [_value(i, v) for i in ids for v in AMOUNTS])
    model = _Model(_advice("Every row counts."))
    monkeypatch.setattr(job_handlers, "build_verifier_llm_client", lambda settings: model)
    _run(env, dict.fromkeys(ids, ROWS), project_review=SAMPLED)
    assert _analyse(env, wording=True)["measured"]["causes"] == {} and model.prompts == []


def test_the_workbench_counts_wrong_values_without_review_while_the_first_audit_is_open(env, monkeypatch):
    monkeypatch.setattr(SchemaRegistry, "record_first_audit", lambda *a, **k: None)
    ids = env.project("c1", "c2", "c3", fields=MONEY)
    store.update_project(PROJECT, "u-1", review=ReviewRules(always_review_fields=["f1"]))
    _save(env, [*(_value(i, v) for i in ids for v in AMOUNTS), *map(_not_in_the_report, ids)])
    change = {"settings": {"parser": "hybrid"}, "review": {"sample_pct": 0, "always_review_fields": []}}
    gain = env.get(_dry_run(env, ids, change, [*ROWS[:4], WRONG], [*ROWS, WRONG]))["gain"]
    assert (gain["verdict"], gain["more_sure_wrong"]) == ("worse", 3)


def test_a_refused_value_of_a_company_the_candidate_could_not_read_is_no_gain(env):
    ids = env.project("c1", "c2", "c3", fields=MONEY)
    _save(env, [*(_value(i, v) for i in ids for v in AMOUNTS[:2]), *map(_not_in_the_report, ids[1:])])
    wid = env.start(ids, settings={"parser": "hybrid"})["workbench_id"]
    _finish(env, wid, {ids[0]: ROWS[:2], ids[1]: [*ROWS[:2], WRONG], ids[2]: [*ROWS[:2], WRONG]}, {ids[0]: ROWS[:2]})
    gain = env.get(wid)["gain"]
    assert (gain["verdict"], gain["gained"], gain["lost"]) == ("worse", 0, 4)


@pytest.mark.parametrize(("config", "review_only"), [({"max_value": 9e6}, True), ({"max_value": 9e6, "unit_texts": {"m": "million"}}, False)])
def test_a_wider_check_alone_gets_no_verdict(env, config, review_only):
    ids = env.project("c1", "c2", "c3", fields=MONEY)
    _save(env, [_value(i, v) for i in ids for v in AMOUNTS])
    got = env.get(_dry_run(env, ids, {"rules": {"fields": {"f1": {"check_config": config}}}}, ROWS, ROWS))
    assert (got["review_only"], got["gain"] is None) == (review_only, review_only)


def test_a_limit_that_applies_during_extraction_changes_what_is_read(env):
    limited = _field("f1", data_type="currency_amount", unit="EUR", check_config=CheckConfig(min_value=0, max_value=5e6), during_extraction=["range"])
    ids = env.project("c1", "c2", "c3", fields=[limited, _field("f2")])
    _save(env, [_value(i, v) for i in ids for v in AMOUNTS])
    got = env.get(_dry_run(env, ids, {"rules": {"fields": {"f1": {"check_config": {"max_value": 9e6}}}}}, ROWS[:4], ROWS))
    assert (got["review_only"], got["gain"]["verdict"]) == (False, "better")
