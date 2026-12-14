"""The framework assessment engine (spec design-studio-part2, slice 7: AC-229, AC-232 to AC-234, AC-239). Pure, no database."""

from __future__ import annotations

from arp.domains.transition.framework_engine import assess, framework_matrix, rule_text
from arp.domains.transition.frameworks import CLIMATE_ID, default_scoring
from arp.transition_barrier.dataset import current_scores, load_criteria

EU = "European Union"


def _matrix(framework_id: str = "fw_x", pillar_map: dict | None = None, *, extra: list[dict] | None = None, cells: dict | None = None) -> dict:
    """A matrix as `barrier_matrix` returns it: criteria with `status`, cells by code and region."""
    rows = [{"code": c.code, "sector": c.sector, "category": c.category.value, "criterion": c.criterion, "pillar": c.category.value,
             "status": "bundled", "proposed": None} for c in load_criteria()]
    grid: dict = {}
    for s in current_scores():
        grid.setdefault(s.code, {})[s.region.value] = {"rating": s.rating.value}
    return framework_matrix({"regions": [EU], "criteria": rows + (extra or []), "cells": {**grid, **(cells or {})}}, framework_id, pillar_map or {})


def _own(code: str, pillar: str, rating: str | None, status: str = "ratified") -> tuple[dict, dict]:
    criterion = {"code": code, "sector": "Steel", "category": pillar, "criterion": code, "pillar": pillar, "status": status, "proposed": None}
    return criterion, {code: {EU: {"rating": rating}}}


def _framework(rules: list[dict] | None = None, components: list[dict] | None = None) -> dict:
    scoring = default_scoring()
    return {"scoring": {**scoring, "rules": scoring["rules"] if rules is None else rules,
                        "components": scoring["components"] if components is None else components}}


def _steel(**more) -> dict:
    return {"company": "S", "sector": "Steel", "region": EU, "levers": [], **more}


def _run(framework: dict, matrix: dict, inputs: dict, walk_talk: dict | None = None, scores: dict | None = None, coverage: float | None = 80) -> dict:
    return assess(framework, scores or {}, matrix, inputs, walk_talk or {"walk_pct": 60, "talk_pct": 60}, coverage, "s")


def test_a_bundled_criterion_follows_the_pillar_map_in_climate_transition_only():
    bundled = {"STL-D1": "economics"}
    plain = _matrix(CLIMATE_ID)
    mapped = _matrix(CLIMATE_ID, bundled)
    pillar_of = lambda m: {c["code"]: c["pillar"] for c in m["criteria"]}["STL-D1"]  # noqa: E731
    assert (pillar_of(plain), pillar_of(mapped)) == ("demand", "economics")
    assert _matrix("fw_x", bundled)["criteria"] == []  # AC-229 side: other frameworks never read bundled criteria
    company = _steel()
    rated = _run(_framework(), mapped, company)["pillars"]
    unmapped = _run(_framework(), plain, company)["pillars"]
    assert (unmapped["demand"], rated["demand"], rated["economics"]) == ("supports", None, "supports")  # AC-229


def test_piloting_is_ready_by_funding():
    criterion, cells = _own("TST-T1", "technology", "H")
    matrix = _matrix(extra=[criterion], cells=cells)

    def readiness(allocated):
        lever = {"name": "a", "status": "Piloting", "capex_allocated": allocated, "capex_needed": 100}
        return _run(_framework(), matrix, _steel(levers=[lever]))["actions"][0]["readiness"]

    assert (readiness(100), readiness(10)) == (0.8, 0.65)  # AC-232


def test_walk_only_gives_credibility_and_a_provisional_company():
    done = _run(_framework(), _matrix(), _steel(), walk_talk={"walk_pct": 60, "talk_pct": None})
    assert (done["credibility"], done["provisional"]) == (60.0, True)  # AC-233
    none = _run(_framework(), _matrix(), _steel(), walk_talk={"walk_pct": None, "talk_pct": None})
    assert (none["credibility"], none["final_score"], none["grade"], none["conclusion"]) == (None, None, None, "Not placed")


def test_rules_run_in_order_and_stay_between_0_and_100():
    rules = [{"reads": "indicator", "field": "x", "comparator": "missing", "value": None, "action": "add", "amount": 50},
             {"reads": "indicator", "field": "x", "comparator": "missing", "value": None, "action": "cap", "amount": 80}]
    result = _run(_framework(rules), _matrix(), _steel(), walk_talk={"walk_pct": 70, "talk_pct": 70})
    assert result["final_score"] == 80.0  # AC-234
    assert [(r["score_before"], r["score_after"]) for r in result["rules"]] == [(70.0, 100.0), (100.0, 80.0)]
    swapped = _run(_framework(rules[::-1]), _matrix(), _steel(), walk_talk={"walk_pct": 70, "talk_pct": 70})
    assert [(r["score_before"], r["score_after"]) for r in swapped["rules"]] == [(70.0, 70.0), (70.0, 100.0)]  # the list order decides


def test_missing_fires_only_on_an_unknown_value_and_present_on_a_known_one():
    rule = {"reads": "indicator", "field": "x", "comparator": "missing", "value": None, "action": "subtract", "amount": 10}
    known = _run(_framework([rule]), _matrix(), _steel(indicators={"x": 0}))
    unknown = _run(_framework([rule]), _matrix(), _steel(indicators={"x": "N/A"}))
    assert (known["rules"][0]["fired"], unknown["rules"][0]["fired"]) == (False, True)
    present = _run(_framework([{**rule, "comparator": "present"}]), _matrix(), _steel(indicators={"x": 0}))
    assert present["rules"][0]["fired"] is True and present["final_score"] == 50.0


def test_a_cap_never_raises_a_lower_score_and_a_floor_never_lowers_a_higher_one():
    cap = {"reads": "indicator", "field": "x", "comparator": "missing", "value": None, "action": "cap", "amount": 90}
    floor = {**cap, "action": "floor", "amount": 20}
    result = _run(_framework([cap, floor]), _matrix(), _steel(), walk_talk={"walk_pct": 60, "talk_pct": 60})
    assert result["final_score"] == 60.0 and result["capped"] is False


def test_comparing_an_unknown_value_never_fires():
    rule = {"reads": "indicator", "field": "x", "comparator": "lt", "value": 5, "action": "cap", "amount": 10}
    assert _run(_framework([rule]), _matrix(), _steel())["rules"][0]["fired"] is False
    assert _run(_framework([rule]), _matrix(), _steel(indicators={"x": 3}))["rules"][0]["fired"] is True


def test_rule_text_reads_like_the_builder():
    barrier = {"reads": "barrier", "field": "any_pillar", "comparator": "eq", "value": "blocks", "action": "cap", "amount": 55.0}
    assert rule_text(barrier) == "Any pillar = Blocks → Cap the score at 55"
    feasibility = {"reads": "feasibility", "field": "blocked_share_pct", "comparator": "gte", "value": 50, "action": "subtract", "amount": 2.5}
    assert rule_text(feasibility) == "Blocked share ≥ 50 → Subtract 2.5"
    grade = {"reads": "indicator", "field": "tp_a_1", "comparator": "present", "value": None, "action": "set_grade", "amount": "A"}
    assert rule_text(grade) == "tp_a_1 is present → Set the grade to A"


def test_a_levers_own_criterion_decides_its_pillar_and_an_unrated_one_has_no_fallback():
    first, first_cells = _own("TST-T1", "technology", "L")
    second, second_cells = _own("TST-T2", "technology", None)
    matrix = _matrix(extra=[first, second], cells=first_cells | second_cells)
    pillar = lambda lever: _run(_framework(), matrix, _steel(levers=[lever]))["actions"][0]["pillars"]["technology"]  # noqa: E731
    assert pillar({"name": "a"}) == {"rating": "blocks", "criterion_code": "TST-T1"}
    assert pillar({"name": "a", "criterion_code": "TST-T2"}) == {"rating": None, "criterion_code": "TST-T2"}
    assert pillar({"name": "a", "criterion_code": "TST-T1"}) == {"rating": "blocks", "criterion_code": "TST-T1"}


def test_a_proposed_criterion_and_a_proposed_cell_do_not_count():
    live, live_cells = _own("TST-R1", "regulation", "M")
    proposed, proposed_cells = _own("TST-R2", "regulation", "L", status="proposed")
    unrated, unrated_cells = _own("TST-R3", "regulation", None)
    matrix = _matrix(extra=[live, proposed, unrated], cells=live_cells | proposed_cells | unrated_cells)
    assert _run(_framework(), matrix, _steel())["pillars"]["regulation"] == "partly"


def test_a_ratified_criterion_with_a_pending_change_keeps_counting():
    """Owner decision 2026-12-13: until the change is ratified, the last ratified version of the criterion counts."""
    pending, cells = _own("TST-R1", "regulation", "L", status="proposed")
    new_only, new_cells = _own("TST-R2", "regulation", "M", status="proposed")
    matrix = framework_matrix({"regions": [EU], "criteria": [pending, new_only], "cells": cells | new_cells}, "fw_x", {}, ratified={"TST-R1"})
    assert _run(_framework(), matrix, _steel())["pillars"]["regulation"] == "blocks"
