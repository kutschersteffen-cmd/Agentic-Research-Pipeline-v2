"""voting-rules-engine slice 4: facts the engine computes or reads from the context (no database), and `undisclosed`."""

from __future__ import annotations

from datetime import date

from arp.stewardship import voting_rules as vr

STARTER = vr.starter()
DAY = date(2026, 5, 14)
FIN = vr.MeetingContext(market="US", sector="Financials", meeting_date=DAY)
AUDITOR = "Ratify Deloitte & Touche LLP as Independent Auditors"
SAY_ON_PAY = "Advisory Vote to Approve Named Executive Officer Compensation"
PLAN = "Approve the 2026 Equity Incentive Plan"


def fact(key, value, director=None, period=None, grounded=True):
    field = "value_bool" if isinstance(value, bool) else "value_text" if isinstance(value, str) else "value_num"
    return {
        "fact_id": f"f_{key}", "director_name": director, "fact_key": key, "grounded": grounded, "fiscal_period": period,
        "value_num": None, "value_bool": None, "value_text": None, field: value,
    }  # fmt: skip


def entry(text, facts, rule_id, context=FIN, content=STARTER):
    result = vr.evaluate_item(content, vr.Item(text), facts, context)
    return {t.get("rule_id") or t["issue_id"]: t for t in result.evaluation.trace}[rule_id]


def test_fee_ratio_is_computed_from_two_fees_of_one_period():  # AC-44
    fees = [fact("audit_fees", 10, period="FY2026"), fact("non_audit_fees", 12, period="FY2026")]
    got = entry(AUDITOR, fees, "audit.non_audit_fees")
    assert got["outcome"] == "fired" and got["basis"] == "computed" and got["fact_ids"] == ["f_audit_fees", "f_non_audit_fees"]


def test_fees_of_two_periods_and_a_stored_ratio_give_missing():  # AC-46
    fees = [
        fact("audit_fees", 10, period="FY2026"),
        fact("non_audit_fees", 12, period="FY2025"),
        fact("non_audit_to_audit_fee_ratio", 0.4),
    ]
    assert entry(AUDITOR, fees, "audit.non_audit_fees")["outcome"] == "missing"


def test_plan_dilution_is_computed_and_shown_with_its_formula():  # AC-45
    plan = [fact("plan_new_shares", 8), fact("plan_available_shares", 2), fact("awards_outstanding", 5), fact("shares_outstanding", 120),
            fact("plan_allows_repricing", False)]  # fmt: skip
    got = entry(PLAN, plan, "pay.equity_plans")
    assert (got["outcome"], got["value"], got["limit"]) == ("fired", "12.5", "10")
    assert got["reason"].endswith("((8 + 2 + 5) / 120 × 100 = 12.5)") and got["basis"] == "computed"
    assert entry(PLAN, plan[:3] + [fact("shares_outstanding", 0), plan[4]], "pay.equity_plans")["outcome"] == "missing"


PAY = [fact("tsr_company_value", 80, period="FY2026"), fact("tsr_peer_value", 125, period="FY2026"), fact("ceo_total_pay", 100, period="FY2026"),
       fact("long_term_share_pct", 60), fact("min_vesting_years", 3)]  # fmt: skip
PEERS = (10.0, 20.0, 30.0, 150.0, 200.0)  # the CEO earns more than 3 of 5


def test_pay_against_performance_uses_the_gap_and_the_percentile():  # AC-47
    context = vr.MeetingContext(market="US", sector="Financials", meeting_date=DAY, peer_pay={"FY2026": PEERS})
    got = entry(SAY_ON_PAY, PAY, "pay.performance_alignment", context)
    assert got["outcome"] == "fired" and got["basis"] == "computed"
    assert "tsr_gap_pct -36" in got["reason"] and "(80 - 125) / 125 × 100 = -36" in got["reason"]
    peers = vr.MeetingContext(market="US", sector="Financials", meeting_date=DAY, peer_pay={"FY2026": PEERS[:4]})
    assert entry(SAY_ON_PAY, PAY, "pay.performance_alignment", peers)["outcome"] == "missing"  # AC-48
    other = vr.MeetingContext(market="US", sector="Financials", meeting_date=DAY, peer_pay={"FY2025": PEERS})
    assert entry(SAY_ON_PAY, PAY, "pay.performance_alignment", other)["outcome"] == "missing"


def test_tsr_values_of_different_periods_give_no_gap():
    facts = [
        fact("tsr_company_value", 80, period="FY2026"),
        fact("tsr_peer_value", 125, period="FY2025"),
        fact("long_term_share_pct", 60),
        fact("min_vesting_years", 3),
    ]
    context = vr.MeetingContext(market="US", sector="Financials", meeting_date=DAY, peer_pay={"FY2026": PEERS})
    assert entry(SAY_ON_PAY, facts, "pay.performance_alignment", context)["outcome"] == "missing"


def test_a_grounded_fact_beats_the_computed_value():
    facts = [fact("tsr_gap_pct", -5), *PAY]
    context = vr.MeetingContext(market="US", sector="Financials", meeting_date=DAY, peer_pay={"FY2026": PEERS})
    assert entry(SAY_ON_PAY, facts, "pay.performance_alignment", context)["outcome"] == "passed"


def test_board_independence_counts_the_nominees_and_the_tenure_limit():
    names = ("Anna", "Bo", "Cy", "Di")
    flags = [fact("independent", True, n) for n in names[:3]] + [fact("independent", False, "Di")]
    context = vr.MeetingContext(market="US", sector="Financials", meeting_date=DAY, nominees=names)
    item = vr.Item("Elect Director Anna")
    values = vr._Values("director_election", "Anna", item, flags, context)
    assert values.get("board_independence_pct").value == 75 and values.get("board_independence_pct").formula.endswith("= 75")
    since = [*flags, fact("director_since_year", 2010, "Cy")]  # 16 years: past a limit of 10
    assert vr._Values("director_election", "Anna", item, since, context, 10).get("board_independence_pct").value == 50
    assert vr._Values("director_election", "Anna", item, since, context).get("board_independence_pct").value == 75
    assert (
        vr._Values("director_election", "Anna", item, flags[:3], context).get("board_independence_pct").value is None
    )  # one nominee without a flag
    assert vr.tenure_limit({"board.independence": {"parameters": {"max_tenure_for_independence_years": 10}}}) == 10
    assert vr.tenure_limit({"board.independence": {"parameters": {"max_tenure_for_independence_years": None}}}) is None


def test_engagement_and_esg_facts_come_from_the_context():  # AC-51b, AC-43a (unit part)
    chair = [fact("roles", "board_chair", "Anna Berg"), fact("independent", True, "Anna Berg")]
    utilities = vr.MeetingContext(
        market="US", sector="Utilities", meeting_date=DAY, missed_commitments=0, months_without_progress=0
    )
    assert entry("Elect Director Anna Berg", chair, "climate.laggard_accountability", utilities)["outcome"] == "passed"
    unknown = vr.MeetingContext(market="US", sector="Utilities", meeting_date=DAY)
    assert entry("Elect Director Anna Berg", chair, "climate.laggard_accountability", unknown)["outcome"] == "missing"
    stalled = vr.MeetingContext(market="US", sector="Utilities", meeting_date=DAY, months_without_progress=14)
    assert entry("Elect Director Anna Berg", chair, "climate.laggard_accountability", stalled)["outcome"] == "fired"
    esg = vr.MeetingContext(
        market="US", sector="Utilities", meeting_date=DAY, esg={"net_zero_target": False, "interim_target": True}
    )
    got = entry("Elect Director Anna Berg", chair, "climate.targets", esg)
    assert got["outcome"] == "fired" and got["basis"] == "context"
    assert entry("Elect Director Anna Berg", chair, "climate.targets", unknown)["outcome"] == "missing"


def test_a_fact_a_search_did_not_find_counts_by_on_missing():  # AC-51
    context = vr.MeetingContext(
        market="US",
        sector="Financials",
        meeting_date=DAY,
        not_found=frozenset({("targets_disclosed", None), ("undisclosed_discretion", None)}),
    )
    got = entry(SAY_ON_PAY, [], "pay.disclosure", context)
    assert (got["outcome"], got["result"], got["basis"]) == ("undisclosed", "against", "not disclosed")
    assert got["reason"] == "not disclosed: targets_disclosed, undisclosed_discretion"
    result = vr.evaluate_item(STARTER, vr.Item(SAY_ON_PAY), [], context)
    assert result.evaluation.direction == "against"


def test_undisclosed_needs_every_missing_fact_found_nowhere_and_an_on_missing_other_than_refer():
    part = vr.MeetingContext(
        market="US", sector="Financials", meeting_date=DAY, not_found=frozenset({("targets_disclosed", None)})
    )
    assert entry(SAY_ON_PAY, [], "pay.disclosure", part)["outcome"] == "missing"  # the second fact was not searched
    both = frozenset({("targets_disclosed", None), ("undisclosed_discretion", None)})
    passing = {
        **STARTER,
        "rules": [{**r, "on_missing": "pass"} if r["rule_id"] == "pay.disclosure" else r for r in STARTER["rules"]],
    }
    got = entry(
        SAY_ON_PAY,
        [],
        "pay.disclosure",
        vr.MeetingContext(market="US", sector="Financials", meeting_date=DAY, not_found=both),
        content=passing,
    )
    assert got["outcome"] == "passed" and got["basis"] == "not disclosed"
    refer = {
        **STARTER,
        "rules": [{**r, "on_missing": "refer"} if r["rule_id"] == "pay.disclosure" else r for r in STARTER["rules"]],
    }
    assert (
        entry(
            SAY_ON_PAY,
            [],
            "pay.disclosure",
            vr.MeetingContext(market="US", sector="Financials", meeting_date=DAY, not_found=both),
            content=refer,
        )["outcome"]
        == "missing"
    )


def test_a_director_fact_found_nowhere_is_per_director():
    rule = {"rule_id": "r", "issue_id": "p.x", "level": "house", "kinds": ["director_election"], "result": "against", "on_missing": "against",
            "fires_if": {"fact": "attendance_pct", "op": "<", "value": 75}}  # fmt: skip
    content = {
        "positions": [{"issue_id": "p.x", "action": "for", "vote_target": "director_election", "parameters": {}}],
        "rules": [rule],
    }
    context = vr.MeetingContext(market="US", meeting_date=DAY, not_found=frozenset({("attendance_pct", "anna berg")}))
    mine = vr.evaluate_item(content, vr.Item("Elect Director Anna Berg"), [], context)
    other = vr.evaluate_item(content, vr.Item("Elect Director Bo Lund"), [], context)
    assert {t["rule_id"]: t["outcome"] for t in mine.evaluation.trace if t["rule_id"]} == {"r": "undisclosed"}
    assert {t["rule_id"]: t["outcome"] for t in other.evaluation.trace if t["rule_id"]} == {"r": "missing"}


# --- Review of slice 4a ------------------------------------------------------------------------------------------

NAMES = ("Anna", "Bo", "Cy", "Di")
FLAGS = [fact("independent", True, n) for n in NAMES]
CTX = vr.MeetingContext(market="US", sector="Financials", meeting_date=DAY, nominees=NAMES)
ITEM = vr.Item("Elect Director Anna")
SHARE_RULE = {"rule_id": "share", "issue_id": "board.independence", "level": "house", "kinds": ["director_election"], "result": "against",
              "fires_if": {"fact": "board_independence_pct", "op": "<", "value": 60}}  # fmt: skip


def share(facts, limit=None, context=CTX):
    return vr._Values("director_election", "Anna", ITEM, facts, context, limit).get("board_independence_pct")


def test_with_a_tenure_limit_the_computed_share_beats_a_stored_one():
    since = [*FLAGS, fact("director_since_year", 2008, "Bo"), fact("director_since_year", 2010, "Cy"), fact("board_independence_pct", 100)]
    assert share(since).value == 100 and share(since).basis == "proxy statement"  # no limit: the grounded fact comes first
    got = share(since, 10)
    assert got.value == 50 and got.basis == "computed" and "2 of 4 nominees independent" in got.formula
    staggered = [*FLAGS[:3], fact("independent", False, "Di"), fact("board_independence_pct", 44)]
    assert share(staggered, 10).value == 44 and share(staggered, 10).basis == "proxy statement"  # the stated share of the whole board is the lower one
    assert share(staggered).value == 44
    assert share([*FLAGS[:3], fact("board_independence_pct", 100)], 10).value == 100  # one nominee without a flag: nothing to compute, the stored share stays


def test_the_tenure_limit_reaches_the_rules_from_either_position():
    since = [*FLAGS, fact("director_since_year", 2008, "Bo"), fact("director_since_year", 2010, "Cy"), fact("board_independence_pct", 100)]
    for issue_id in ("board.independence", "board.tenure_refreshment"):
        positions = [{"issue_id": "board.independence", "action": "against", "vote_target": "director_election", "parameters": {}}]
        positions += [{"issue_id": "board.tenure_refreshment", "action": "against", "vote_target": "director_election", "parameters": {}}] if issue_id != positions[0]["issue_id"] else []
        next(p for p in positions if p["issue_id"] == issue_id)["parameters"] = {"max_tenure_for_independence_years": 10}
        got = {t["rule_id"]: t for t in vr.evaluate_item({"positions": positions, "rules": [SHARE_RULE]}, ITEM, since, CTX).evaluation.trace}["share"]
        assert (got["outcome"], got["value"]) == ("fired", "50"), issue_id
    plain = {"positions": positions[:1], "rules": [SHARE_RULE]}
    assert {t["rule_id"]: t for t in vr.evaluate_item(plain, ITEM, since, CTX).evaluation.trace}["share"]["outcome"] == "passed"
    assert vr.tenure_limit({"board.tenure_refreshment": {"parameters": {"max_tenure_for_independence_years": 12}}}) == 12


def test_a_start_year_that_is_no_year_is_not_a_tenure_and_the_limit_is_exclusive():
    wrong = [*FLAGS, *(fact("director_since_year", 8, n) for n in NAMES)]  # "8" read as a year
    got = share(wrong, 10)
    assert got.value == 100 and "4 without a usable start year, not tested against the tenure limit" in got.formula
    assert share([*FLAGS, fact("director_since_year", 2016, "Bo")], 10).value == 100  # 10 years in office is not more than 10
    assert share([*FLAGS, fact("director_since_year", 2015, "Bo")], 10).value == 75
    assert share(FLAGS, None).formula == "4 of 4 nominees independent × 100 = 100"
    assert share([*FLAGS, fact("director_since_year", 2030, "Bo")], 10).value == 100  # a year after the meeting is no year either


def test_ungrounded_facts_do_not_count_for_the_share_or_the_peers():
    assert share([*FLAGS[:3], fact("independent", True, "Di", grounded=False)]).value is None
    since = [*FLAGS, fact("director_since_year", 2000, "Bo", grounded=False)]
    assert share(since, 10).value == 100
    pay = vr._Values("say_on_pay", None, vr.Item(SAY_ON_PAY), [fact("ceo_total_pay", 100, period="FY2026", grounded=False)],
                     vr.MeetingContext(meeting_date=DAY, peer_pay={"FY2026": PEERS}))  # fmt: skip
    assert pay.get("ceo_pay_peer_percentile").value is None


def test_the_fee_ratio_shows_its_formula_and_a_peer_with_equal_pay_is_not_below():
    fees = [fact("audit_fees", 10, period="FY2026"), fact("non_audit_fees", 12, period="FY2026")]
    got = entry(AUDITOR, fees, "audit.non_audit_fees")
    assert got["reason"].endswith("(12 / 10 = 1.2)")
    context = vr.MeetingContext(meeting_date=DAY, peer_pay={"FY2026": (100.0,) * 5})
    equal = vr._Values("say_on_pay", None, vr.Item(SAY_ON_PAY), [fact("ceo_total_pay", 100, period="FY2026")], context)
    assert equal.get("ceo_pay_peer_percentile").value == 0


def test_a_peer_tsr_of_zero_gives_no_gap_and_an_unknown_scope_is_never_undisclosed():
    zero = [fact("tsr_company_value", 80, period="FY2026"), fact("tsr_peer_value", 0, period="FY2026")]
    assert vr._Values("say_on_pay", None, vr.Item(SAY_ON_PAY), zero, FIN).get("tsr_gap_pct").value is None
    rule = {"rule_id": "r", "issue_id": "p.x", "level": "house", "kinds": ["director_election"], "markets": ["US"], "result": "against", "on_missing": "against",
            "fires_if": {"fact": "attendance_pct", "op": "<", "value": 75}}  # fmt: skip
    content = {"positions": [{"issue_id": "p.x", "action": "for", "vote_target": "director_election", "parameters": {}}], "rules": [rule]}
    found = frozenset({("attendance_pct", "anna"), ("market", None)})
    unknown_market = vr.MeetingContext(meeting_date=DAY, not_found=found)
    known_market = vr.MeetingContext(market="US", meeting_date=DAY, not_found=found)
    outcome = lambda c: {t["rule_id"]: t["outcome"] for t in vr.evaluate_item(content, ITEM, [], c).evaluation.trace if t["rule_id"]}  # noqa: E731
    assert outcome(unknown_market) == {"r": "missing"} and outcome(known_market) == {"r": "undisclosed"}


def test_missing_facts_lists_what_the_rules_of_an_item_lack_even_after_a_search():
    ask = vr.missing_facts(STARTER, vr.Item(SAY_ON_PAY), [], FIN)
    assert ("targets_disclosed", None) in ask and ("undisclosed_discretion", None) in ask
    searched = vr.MeetingContext(
        market="US",
        sector="Financials",
        meeting_date=DAY,
        not_found=frozenset({("targets_disclosed", None), ("undisclosed_discretion", None)}),
    )
    assert ("targets_disclosed", None) in vr.missing_facts(STARTER, vr.Item(SAY_ON_PAY), [], searched)
    chair = vr.missing_facts(STARTER, vr.Item("Elect Director Anna Berg", ["DIRECTOR ELECTIONS"], "issuer"), [], FIN)
    assert ("roles", "Anna Berg") in chair and not any(k in ("market", "sector") for k, _ in chair)
    assert vr.missing_facts({"positions": []}, vr.Item(SAY_ON_PAY), [], FIN) == []
