"""proxy-desk-rules-builder slice 1: the rules engine (derived executive role, switched-off rules, `unless`, comparing two
criteria, a rule for a responsible person, own criteria, tests made from a rule). Pure functions, no database."""

from __future__ import annotations

import copy

from arp.stewardship import voting_rules as vr
from arp.stewardship import voting_rules_tests as vrt
from tests.test_voting_rules import CHAIR_COMPANY, DAY, STARTER, US, entries, fact, facts_of, run, small

ELECT = "Elect Director {}"
TITLE = ("DIRECTOR ELECTIONS",)


def election(name, facts, content=STARTER, context=US):
    return vr.evaluate_item(content, vr.Item(ELECT.format(name), TITLE, "issuer"), facts, context)


# --- Derived executive role, switched-off rules ------------------------------------------------------------------


def over(independent, executive=None, mandates=2):
    return [fact("independent", independent, "Anna Berg"), fact("mandates", mandates, "Anna Berg"), *([fact("is_executive", executive, "Anna Berg")] if executive is not None else [])]


def test_an_independent_director_without_a_stated_role_holds_no_executive_role():  # AC-1
    e = entries(election("Anna Berg", over(True)))
    assert e["board.overboarding.executive"]["outcome"] == "not_applicable"
    assert e["board.overboarding.non_executive"]["outcome"] == "passed"
    assert "is_executive" not in str(e["board.overboarding.non_executive"]["reason"]) or "computed" in str(e["board.overboarding.non_executive"]["basis"])


def test_a_director_who_is_not_independent_derives_nothing():  # AC-2
    assert entries(election("Anna Berg", over(False)))["board.overboarding.executive"]["outcome"] == "missing"


def test_a_stated_executive_role_wins_over_the_derived_one():  # AC-3
    assert entries(election("Anna Berg", over(True, executive=True)))["board.overboarding.executive"]["outcome"] == "fired"


def test_a_rule_that_is_switched_off_is_not_run_and_does_not_open_the_item():  # AC-4
    content = {**STARTER, "rules": [{**r, "enabled": False} if r["rule_id"] == "audit.auditor_tenure" else r for r in STARTER["rules"]]}
    assert vr.check(content).errors == []
    got = run("Ratify Auditor Test LLP", [fact("auditor_tenure_years", 37), fact("non_audit_to_audit_fee_ratio", 0.1)], content=content)
    assert entries(got)["audit.auditor_tenure"]["outcome"] == "switched_off"
    assert entries(got)["audit.auditor_tenure"]["reason"] == "switched off in this policy"
    assert "audit.auditor_tenure" not in str([t for t in got.evaluation.trace if t["outcome"] == "not_checked"])


def test_a_position_with_all_its_rules_switched_off_counts_as_decided():
    only = small([{"rule_id": "r1", "fires_if": {"fact": "mandates", "op": ">", "value": 3}, "enabled": False}])
    only["rules"].append({"rule_id": "d", "issue_id": "p.x", "level": "default", "kinds": ["other"], "result": "for"})
    got = vr.evaluate_item(only, vr.Item("something"), [], US)
    assert got.evaluation.direction == "for"
    assert not [t for t in got.evaluation.trace if t["outcome"] == "not_checked"]


def test_the_tests_of_a_switched_off_rule_are_kept_but_not_required():
    content = small([{"rule_id": "r1", "fires_if": {"fact": "mandates", "op": ">", "value": 3}, "enabled": False}])
    assert vrt.untested(content, vrt.counted(content)) == []
    assert vrt.generated_tests(content, "r1") == []


# --- unless, comparing two criteria ------------------------------------------------------------------------------


def unless_content(**rule):
    return small([{"rule_id": "r1", "fires_if": {"fact": "mandates", "op": ">", "value": 3}, "unless": {"fact": "attendance_pct", "op": ">=", "value": 90}, **rule}])


def outcome(content, facts, rule_id="r1"):
    return vrt.rule_outcome(content, content["rules"][0], vr.Item("x"), facts, US)


def test_unless_turns_a_firing_rule_into_an_exception():  # AC-5
    got = vr.evaluate_item(unless_content(), vr.Item("x"), [fact("mandates", 6), fact("attendance_pct", 95)], US)
    assert entries(got)["r1"]["outcome"] == "excepted"
    assert got.evaluation.direction == "refer"  # no default rule: the direction is that without the rule


def test_unless_with_a_missing_fact_is_missing():  # AC-6
    got = vr.evaluate_item(unless_content(), vr.Item("x"), [fact("mandates", 6)], US)
    assert entries(got)["r1"]["outcome"] == "missing" and "attendance_pct" in entries(got)["r1"]["reason"]
    assert got.evaluation.direction == "refer"


def test_unless_is_not_looked_at_when_the_rule_does_not_fire():  # AC-7
    assert entries(vr.evaluate_item(unless_content(), vr.Item("x"), [fact("mandates", 1)], US))["r1"]["outcome"] == "passed"


def test_unless_is_refused_on_an_exception():
    content = small([{"rule_id": "r1", "level": "exception", "result": None, "unless": {"fact": "mandates", "op": ">", "value": 3}}])
    assert any("unless" in e for e in vr.check(content).errors)


def test_a_condition_compares_two_criteria():  # AC-8
    content = small([{"rule_id": "r1", "fires_if": {"fact": "mandates", "op": ">", "value": {"fact": "auditor_tenure_years"}}}])
    assert vr.check(content).errors == []
    assert outcome(content, [fact("mandates", 5), fact("auditor_tenure_years", 3)]) == "fired"
    got = vr.evaluate_item(content, vr.Item("x"), [fact("mandates", 5)], US)
    assert entries(got)["r1"]["outcome"] == "missing"
    assert entries(got)["r1"]["reason"] == "auditor_tenure_years: no grounded fact"


def test_the_other_side_of_a_comparison_must_be_a_number_criterion():
    content = small([{"rule_id": "r1", "fires_if": {"fact": "mandates", "op": ">", "value": {"fact": "controlled_company"}}}])
    assert any("must be a number criterion" in e for e in vr.check(content).errors)


# --- A rule for a responsible person -----------------------------------------------------------------------------

ENV_POSITION = {"issue_id": "own.environmental_controversy", "vote_target": "director_election", "action": "against", "parameters": {}, "required": False,
                "group": "accountability", "rationale": "Severe environmental controversy."}  # fmt: skip
ENV_RULE = {"rule_id": "own.environmental_controversy", "issue_id": "own.environmental_controversy", "level": "house", "kinds": ["director_election"],
            "fires_if": {"fact": "environmental_severity", "op": ">=", "value": 4}, "result": "against",
            "responsible": {"topic": "environment", "members": "chair", "if_unknown": "refer", "if_not_up": "nomination_committee_chair"}}  # fmt: skip
DEFAULT = {"rule_id": "default.director_election", "issue_id": "general.default_management", "level": "default", "kinds": ["director_election"], "result": "for"}
R_ENV = {"positions": [ENV_POSITION, {"issue_id": "general.default_management", "vote_target": "other", "action": "for", "parameters": {}, "required": False}],
         "rules": [ENV_RULE, DEFAULT]}  # fmt: skip
BOARD = ("Anna Berg", "Carl Dahl", "Eva Falk")
COMMITTEE = {"name": "EHS Committee", "topics": ["environment"], "chair": "Eva Falk", "members": ["Eva Falk", "Carl Dahl"], "page": 19, "quote": "EHS Committee"}


def board_facts(roles=True, severity=4):
    out = [fact("roles", "board_chair", "Anna Berg"), fact("roles", "nomination_committee_chair", "Carl Dahl"), fact("roles", "", "Eva Falk")] if roles else []
    return out + ([fact("environmental_severity", severity)] if severity is not None else [])


def ctx(committees=(COMMITTEE,), nominees=BOARD):
    return vr.MeetingContext(market="US", sector="Financials", meeting_date=DAY, nominees=nominees, committees=tuple(committees))


def directions(content=R_ENV, facts=None, context=None):
    facts = board_facts() if facts is None else facts
    context = context or ctx()
    return {n: election(n, facts, content, context) for n in context.nominees}


def dirs(results):
    return {n: r.evaluation.direction for n, r in results.items()}


def env(result):
    return entries(result).get("own.environmental_controversy")


def test_the_rule_runs_on_the_chair_of_the_responsible_committee():  # AC-9
    got = directions()
    assert dirs(got) == {"Anna Berg": "for", "Carl Dahl": "for", "Eva Falk": "against"}
    assert env(got["Eva Falk"])["responsible"] == {"topic": "environment", "committee": "EHS Committee", "persons": ["Eva Falk"], "page": 19, "quote": "EHS Committee", "fallback": None}
    assert env(got["Anna Berg"]) is None


def test_the_rule_runs_on_every_member_of_the_committee():  # AC-10
    content = copy.deepcopy(R_ENV)
    content["rules"][0]["responsible"]["members"] = "all"
    assert dirs(directions(content)) == {"Anna Berg": "for", "Carl Dahl": "against", "Eva Falk": "against"}


def test_without_a_committee_the_board_chair_decides_case_by_case():  # AC-11
    got = directions(context=ctx(committees=()))
    assert dirs(got) == {"Anna Berg": "refer", "Carl Dahl": "for", "Eva Falk": "for"}
    assert env(got["Anna Berg"])["reason"] == "no committee is named for environment"
    assert env(got["Anna Berg"])["responsible"]["fallback"] == "board_chair"


def test_a_responsible_person_who_is_not_up_hands_the_rule_to_the_fallback_role():  # AC-12
    got = directions(context=ctx(nominees=("Anna Berg", "Carl Dahl")))
    assert dirs(got) == {"Anna Berg": "for", "Carl Dahl": "against"}
    assert env(got["Carl Dahl"])["responsible"]["fallback"] == "nomination_committee_chair"


def test_a_fallback_holder_who_is_not_up_hands_the_rule_to_the_board_chair():  # AC-13
    committee = {**COMMITTEE, "chair": "Carl Dahl", "members": ["Carl Dahl"]}
    got = directions(context=ctx(committees=(committee,), nominees=("Anna Berg", "Eva Falk")))
    assert dirs(got) == {"Anna Berg": "against", "Eva Falk": "for"}
    assert env(got["Anna Berg"])["responsible"]["fallback"] == "board_chair"


def test_next_election_keeps_the_finding_for_later():  # AC-14
    content = copy.deepcopy(R_ENV)
    content["rules"][0]["responsible"]["if_not_up"] = "next_election"
    context = ctx(nominees=("Anna Berg", "Carl Dahl"))
    assert set(dirs(directions(content, context=context)).values()) == {"for"}
    assert vr.unplaced(content, board_facts(), context) == [
        {"rule_id": "own.environmental_controversy", "kind": "next_election", "missing": [], "reason": "Kept for the next election of Eva Falk", "persons": ["Eva Falk"]}
    ]


def test_a_finding_that_no_item_carries_is_unplaced():  # AC-15
    got = vr.unplaced(R_ENV, board_facts(roles=False), ctx(committees=()))
    assert [(f["kind"], f["reason"], f["persons"]) for f in got] == [("no_item", "No ballot item carries this finding", [])]


def test_a_placed_rule_leaves_no_unplaced_finding():
    assert vr.unplaced(R_ENV, board_facts(), ctx()) == []
    assert vr.unplaced(R_ENV, board_facts(severity=1), ctx(committees=(), nominees=())) == []  # conditions false: nothing to keep


def test_a_missing_severity_sends_the_responsible_item_to_an_analyst():  # AC-16
    got = directions(facts=board_facts(severity=None))
    assert env(got["Eva Falk"])["outcome"] == "missing" and env(got["Eva Falk"])["reason"].startswith("environmental_severity")
    assert got["Eva Falk"].evaluation.direction == "refer"


def test_roles_and_responsible_do_not_go_together():  # AC-17
    content = copy.deepcopy(R_ENV)
    content["rules"][0]["roles"] = ["board_chair"]
    assert any("use either roles or responsible" in e for e in vr.check(content).errors)


def test_a_rule_for_a_responsible_person_cannot_recommend_for():  # AC-24
    content = copy.deepcopy(R_ENV)
    content["rules"][0]["result"] = "for"
    assert any("a rule for a responsible person cannot recommend for" in e for e in vr.check(content).errors)


def test_a_position_with_a_responsible_rule_is_checked_on_every_item():  # AC-23
    content = copy.deepcopy(STARTER)
    rule = next(r for r in content["rules"] if r["rule_id"] == "gov.controversy_accountability")
    del rule["roles"]
    rule["responsible"] = {"topic": "environment"}
    assert vr.check(content).errors == []
    got = directions(content=content, facts=[*board_facts(severity=None), *facts_of(CHAIR_COMPANY)])
    assert entries(got["Eva Falk"])["gov.controversy_accountability"]["outcome"] != "not_checked"
    assert not [t for t in got["Anna Berg"].evaluation.trace if t["issue_id"] == "gov.controversy_accountability"]


def test_the_shape_of_responsible_is_checked():
    content = copy.deepcopy(R_ENV)
    content["rules"][0]["responsible"] = {"topic": "weather", "members": "some", "if_unknown": "next_election", "if_not_up": "nobody", "extra": 1}
    assert len(vr.check(content).errors) >= 5


# --- name, own criteria -------------------------------------------------------------------------------------------


def test_a_rule_name_is_one_to_eighty_characters():
    good = small([{"rule_id": "r1", "name": "Too many boards", "fires_if": {"fact": "mandates", "op": ">", "value": 3}}])
    assert vr.check(good).errors == []
    assert any("name" in e for e in vr.check(small([{"rule_id": "r1", "name": "x" * 81}])).errors)
    assert any("name" in e for e in vr.check(small([{"rule_id": "r1", "name": ""}])).errors)


OWN = {"key": "own_climate_expertise", "name": "Climate expertise", "type": "bool", "unit": None, "level": "company", "source": "analyst"}


def test_a_rule_reads_an_own_criterion_of_its_version():
    content = {**small([{"rule_id": "r1", "fires_if": {"fact": "own_climate_expertise", "op": "==", "value": False}}]), "criteria": [OWN]}
    assert vr.check(content).errors == []
    assert any("unknown fact key 'own_climate_expertise'" in e for e in vr.check({k: v for k, v in content.items() if k != "criteria"}).errors)
    mine = {**fact("own_climate_expertise", False), "source": "analyst"}
    got = vr.evaluate_item(content, vr.Item("x"), [mine], US)
    assert entries(got)["r1"]["outcome"] == "fired" and entries(got)["r1"]["basis"] == "analyst"


def test_a_calculated_criterion_is_missing_when_a_part_is_missing_or_the_divisor_is_zero():  # AC-34
    calc = {"key": "own_ratio", "name": "Ratio", "type": "number", "unit": None, "level": "company", "source": "calculated", "a": "auditor_tenure_years", "op": "/", "b": "controversy_severity"}
    content = {**small([{"rule_id": "r1", "fires_if": {"fact": "own_ratio", "op": ">", "value": 4}}]), "criteria": [calc]}
    assert [outcome(content, f) for f in ([fact("auditor_tenure_years", 10), fact("controversy_severity", 2)], [fact("auditor_tenure_years", 10), fact("controversy_severity", 0)], [fact("auditor_tenure_years", 10)])] == ["fired", "missing", "missing"]


def test_a_rule_on_a_calculated_criterion_gets_all_its_tests():  # review of PR 1121: a test value must stand in for the calculation
    calc = {"key": "own_ratio", "name": "Ratio", "type": "number", "unit": None, "level": "company", "source": "calculated", "a": "auditor_tenure_years", "op": "/", "b": "controversy_severity"}
    content = {**small([{"rule_id": "r1", "fires_if": {"fact": "own_ratio", "op": ">", "value": 4}}]), "criteria": [calc]}
    content["tests"] = vrt.generated_tests(content, "r1")
    assert {t["expect"] for t in content["tests"]} == {"fired", "passed", "missing"}
    assert vr.check(content).errors == [] and vrt.untested(content, vrt.counted(content)) == []
    assert all(t["ok"] for t in vrt.run_tests(content))


def test_new_criteria_are_in_the_catalogue():
    from arp.stewardship import voting

    for key in ("environmental_severity", "social_severity", "ceo_pay_ratio", "pay_tsr_gap_pts", "repeat_years_against"):
        assert key in voting.CATALOGUE
    content = small([{"rule_id": "r1", "fires_if": {"fact": "repeat_years_against", "op": ">=", "value": 2}}])
    context = vr.MeetingContext(meeting_date=DAY, years_against=2)
    assert vrt.rule_outcome(content, content["rules"][0], vr.Item("x"), [], context) == "fired"


def test_the_analyst_basis_has_a_rank():  # AC-19b
    assert vr._basis(("analyst", "computed")) == "computed" and vr._basis(("proxy statement", "analyst")) == "analyst"


# --- Tests made from a rule ---------------------------------------------------------------------------------------


def director_rule(rule):
    return small([{"kinds": ["director_election"], **rule}])


def made(content, rule_id="r1"):
    cases = vrt.generated_tests(content, rule_id)
    return {c["expect"]: c for c in cases}


def test_tests_are_made_on_the_limit_and_one_step_past_it():  # AC-19
    content = director_rule({"rule_id": "r1", "fires_if": {"fact": "attendance_pct", "op": "<", "value": 75}})
    cases = made(content)
    assert cases["fired"]["facts"] == {"attendance_pct": 74} and cases["passed"]["facts"] == {"attendance_pct": 75} and cases["missing"]["facts"] == {}
    assert all(c["generated"] for c in cases.values())
    saved = {**content, "tests": list(cases.values())}
    assert vr.check(saved).errors == [] and vrt.untested(saved, vrt.counted(saved)) == []


def test_a_limit_with_decimals_steps_by_a_hundredth():
    cases = made(director_rule({"rule_id": "r1", "fires_if": {"fact": "attendance_pct", "op": "<=", "value": 0.5}}))
    assert cases["fired"]["facts"] == {"attendance_pct": 0.5} and cases["passed"]["facts"] == {"attendance_pct": 0.51}


def test_tests_of_a_rule_with_unless_a_role_when_and_a_fact_limit():  # AC-19a
    rule = {"rule_id": "r1", "roles": ["board_chair"], "when": {"fact": "controlled_company", "op": "is_not_true"},
            "fires_if": {"all": [{"fact": "mandates", "op": ">", "value": {"fact": "auditor_tenure_years"}}, {"fact": "high_emitter", "op": "==", "value": True}]},
            "unless": {"fact": "attendance_pct", "op": ">=", "value": 90}}  # fmt: skip
    content = director_rule(rule)
    cases = made(content)
    assert set(cases) == {"fired", "passed", "missing"}
    assert cases["fired"]["roles"] == ["board_chair"] and cases["fired"]["facts"]["auditor_tenure_years"] == 10 and cases["fired"]["facts"]["mandates"] == 11
    assert cases["fired"]["facts"]["attendance_pct"] == 89 and cases["fired"]["facts"]["controlled_company"] is False
    assert "mandates" not in cases["missing"]["facts"]


def test_a_rule_with_a_condition_on_a_text_gets_no_tests():
    assert vrt.generated_tests(small([{"rule_id": "r1", "fires_if": {"fact": "item_text", "op": "contains_any", "value": ["pay"]}}]), "r1") == []


def test_tests_of_a_rule_for_a_responsible_person():
    cases = made({**R_ENV, "tests": []}, "own.environmental_controversy")
    assert set(cases) == {"fired", "passed", "missing"} and all(c["responsible"] for c in cases.values())
    assert cases["fired"]["facts"] == {"environmental_severity": 4} and cases["passed"]["facts"] == {"environmental_severity": 3}


def test_every_rule_of_the_starter_gets_tests_that_pass_or_none():
    for rule in STARTER["rules"]:
        for case in vrt.generated_tests(STARTER, rule["rule_id"]):
            assert vrt._got(STARTER, rule, case) == case["expect"]


def template(name, fires_if, **scope):
    rule_id = "own." + name
    return {"rule_id": rule_id, "issue_id": rule_id, "level": "house", "kinds": ["director_election"], "fires_if": fires_if, "result": "against", **scope}


def resp(topic="environment", members="chair"):
    return {"responsible": {"topic": topic, "members": members, "if_unknown": "refer", "if_not_up": "nomination_committee_chair"}}


TEMPLATES = [  # the eight templates of the spec, as the editor writes them
    template("env", {"fact": "environmental_severity", "op": ">=", "value": 4}, **resp()),
    template("social", {"fact": "social_severity", "op": ">=", "value": 4}, **resp("social")),
    template("missed", {"fact": "missed_commitments", "op": ">=", "value": 1}, **resp()),
    template("escalating", {"fact": "engagement_escalating", "op": "==", "value": True}, **resp()),
    template("repeat", {"fact": "repeat_years_against", "op": ">=", "value": 2}, roles=["nomination_committee_chair"]),
    template("weak_controls", {"fact": "material_weakness", "op": "==", "value": True}, **resp("audit")),
    template("no_target", {"all": [{"fact": "high_emitter", "op": "==", "value": True}, {"fact": "net_zero_target", "op": "==", "value": False}]}, **resp()),
    template("pay", {"all": [{"fact": "prior_say_on_pay_dissent_pct", "op": ">", "value": 20}, {"fact": "dissent_addressed", "op": "==", "value": False}]}, roles=["compensation_committee_chair"]),
]


def test_every_template_gets_a_test_for_each_outcome_it_needs():  # AC-19a
    positions = [{"issue_id": r["issue_id"], "vote_target": "director_election", "action": "against", "parameters": {}, "required": False} for r in TEMPLATES]
    content = {"positions": positions, "rules": TEMPLATES}
    extra = {**small([{"rule_id": "u", "fires_if": {"fact": "mandates", "op": ">", "value": {"fact": "auditor_tenure_years"}}, "unless": {"fact": "attendance_pct", "op": ">=", "value": 90}, "kinds": ["director_election"]}])}
    content["positions"] += extra["positions"]
    content["rules"] = [*TEMPLATES, *extra["rules"]]
    content["tests"] = [case for r in content["rules"] for case in vrt.generated_tests(content, r["rule_id"])]
    assert vr.check(content).errors == []
    assert vrt.untested(content, vrt.counted(content)) == []
    assert all(t["ok"] for t in vrt.run_tests(content))
