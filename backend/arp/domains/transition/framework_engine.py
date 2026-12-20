"""The framework assessment engine (spec design-studio-part2, slice 7, decisions 2 to 11). Pure: no I/O. Given a live
framework version, the scores of its components, the barrier matrix and one company's inputs it works out the company's
barriers per action, feasibility, credibility, the scoring rules' trace, grade and conclusion. `framework_companies.py`
reads the data; the router serves what this returns."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from pydantic import BaseModel

from arp.domains.transition.frameworks import CLIMATE_ID, PILLARS

Rating = Literal["supports", "partly", "blocks"]
Tier = Literal["Advanced", "Intermediate", "Basic"]
FeasibilityTier = Literal["High", "Moderate", "Low"]

RANK = {"blocks": 0, "partly": 1, "supports": 2}
RATING_OF_CELL = {"H": "supports", "M": "partly", "L": "blocks"}
POINTS = {"supports": 100.0, "partly": 55.0, "blocks": 20.0}
CATEGORY_PILLAR = {"regulation": "regulation", "technology": "technology", "demand & economics": "demand"}
CONCLUSIONS = {
    ("Advanced", "High"): "Credible and feasible",
    ("Advanced", "Moderate"): "Credible, execution constrained",
    ("Advanced", "Low"): "Credible, structural headwinds",
    ("Intermediate", "High"): "Execution-ready, plan gaps remain",
    ("Intermediate", "Moderate"): "Developing, plan and barrier risk",
    ("Intermediate", "Low"): "High risk, weak plan meets hard barriers",
    ("Basic", "High"): "Laggard in a supportive environment",
    ("Basic", "Moderate"): "Early stage, unbacked ambition",
    ("Basic", "Low"): "Structurally blocked",
}
NOT_PLACED = "Not placed"
_LABEL = {"any_pillar": "Any pillar", "regulation": "Regulation", "technology": "Technology", "demand": "Demand",
          "economics": "Economics", "score": "Feasibility", "blocked_share_pct": "Blocked share"}
_SIGN = {"gt": ">", "gte": "≥", "lt": "<", "lte": "≤", "eq": "="}
_THEN = {"cap": "Cap the score at", "floor": "Floor the score at", "add": "Add", "subtract": "Subtract",
         "set_grade": "Set the grade to"}


class FrameworkPillarRatings(BaseModel):
    regulation: Rating | None
    technology: Rating | None
    demand: Rating | None
    economics: Rating | None
    any_pillar: Rating | None


class FrameworkCompanyRow(BaseModel):
    issuer_ref: str
    company: str
    sector: str | None
    region: str | None
    credibility: float | None
    credibility_tier: Tier | None
    feasibility: float | None
    feasibility_tier: FeasibilityTier | None
    blocked_share_pct: float | None
    pillars: FrameworkPillarRatings
    final_score: float | None
    capped: bool
    grade: str | None
    stewardiq_grade: str | None
    conclusion: str
    provisional: bool


class FrameworkComponentScore(BaseModel):
    id: str
    name: str
    weight: float
    score: float | None


class FrameworkRuleTrace(BaseModel):
    index: int
    text: str
    fired: bool
    score_before: float | None
    score_after: float | None


class FrameworkActionPillar(BaseModel):
    rating: Rating | None
    criterion_code: str | None


class FrameworkActionPillars(BaseModel):
    regulation: FrameworkActionPillar
    technology: FrameworkActionPillar
    demand: FrameworkActionPillar
    economics: FrameworkActionPillar


class FrameworkActionRow(BaseModel):
    name: str | None
    region: str | None
    status: str | None
    promised_abatement_share: float | None
    pillars: FrameworkActionPillars
    environment: float | None
    readiness: float
    feasibility: float | None
    funded: bool


class FrameworkCompanyDetail(FrameworkCompanyRow):
    components: list[FrameworkComponentScore]
    rules: list[FrameworkRuleTrace]
    actions: list[FrameworkActionRow]


# --- rounding -----------------------------------------------------------------------------------------------


def _precise(x: float | None) -> float | None:
    """Drop float noise (55.00000000000001) before a tier, a grade or a rule compares; far finer than the output."""
    return None if x is None else round(x, 9)


def one_decimal(x: float | None) -> float | None:
    """Half away from zero, once, on output."""
    return None if x is None else float(Decimal(repr(round(x, 9))).quantize(Decimal("0.1"), ROUND_HALF_UP))


# --- the matrix of a framework --------------------------------------------------------------------------------


def criterion_pillar(criterion: dict, pillar_map: dict[str, str]) -> str | None:
    """A bundled criterion: the version's `pillar_map`, else its category. A project criterion: its own `pillar` when
    that is one of the four (any case), else its category. None when it has neither."""
    if criterion.get("status") == "bundled" and criterion["code"] in pillar_map:
        return pillar_map[criterion["code"]]
    own = str(criterion.get("pillar") or "").strip().lower()
    if own in PILLARS:
        return own
    return CATEGORY_PILLAR.get(str(criterion.get("category") or "").strip().lower())


def framework_matrix(raw: dict, framework_id: str, pillar_map: dict[str, str], ratified: frozenset[str] | set[str] = frozenset()) -> dict:
    """The project's `barrier_matrix` as the framework reads it: bundled criteria and their cells only for Climate
    transition, every criterion with its derived `pillar` and `counts`. A criterion counts unless it is only a proposal:
    one in `ratified` (a ratified criterion with a pending change) keeps counting with its last ratified version."""
    climate = framework_id == CLIMATE_ID
    criteria = [{**c, "pillar": criterion_pillar(c, pillar_map if climate else {}), "counts": c["status"] != "proposed" or c["code"] in ratified}
                for c in raw["criteria"] if climate or c["status"] != "bundled"]
    codes = {c["code"] for c in criteria}
    return {"regions": raw["regions"], "criteria": criteria,
            "cells": {code: cells for code, cells in raw["cells"].items() if code in codes}}


def _live_by_pillar(matrix: dict) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {p: [] for p in PILLARS}
    for c in matrix["criteria"]:
        if c["counts"] and c["pillar"] in out:
            out[c["pillar"]].append(c)
    return out


def _rating(matrix: dict, code: str, region: str | None) -> Rating | None:
    return RATING_OF_CELL.get(matrix["cells"].get(code, {}).get(region or "", {}).get("rating"))


def _lowest(matrix: dict, criteria: list[dict], sector: str | None, region: str | None) -> dict:
    """The lowest live cell over `criteria` of `sector` in `region`; the first criterion in matrix order on a tie."""
    found = [(rating, c["code"]) for c in criteria if c["sector"] == sector and (rating := _rating(matrix, c["code"], region))]
    if not found:
        return {"rating": None, "criterion_code": None}
    rating, code = min(found, key=lambda f: RANK[f[0]])
    return {"rating": rating, "criterion_code": code}


# --- actions and feasibility ----------------------------------------------------------------------------------


def _funded(lever: dict) -> bool:
    allocated, needed = lever.get("capex_allocated"), lever.get("capex_needed")
    return allocated is not None and needed is not None and needed > 0 and allocated / needed >= 1


def _readiness(status: str | None, funded: bool) -> float:
    status = (status or "").strip().lower()
    if status == "implemented":
        return 1.0
    if status == "piloting":
        return 0.8 if funded else 0.65
    if status == "planned":
        return 0.75 if funded else 0.5
    return 0.4


def _action_pillar(matrix: dict, criteria: list[dict], lever: dict, sector: str | None, region: str | None) -> dict:
    """The lever's own criterion when it belongs to the pillar (no fallback when that cell is unrated), else the lowest cell."""
    code = lever.get("criterion_code")
    if code and any(c["code"] == code for c in criteria):
        return {"rating": _rating(matrix, code, region), "criterion_code": code}
    return _lowest(matrix, criteria, sector, region)


def _action(lever: dict, company: dict, matrix: dict, by_pillar: dict[str, list[dict]]) -> dict:
    region = lever.get("region") or company.get("region")
    pillars = {p: _action_pillar(matrix, by_pillar[p], lever, company.get("sector"), region) for p in PILLARS}
    points = [POINTS[a["rating"]] for a in pillars.values() if a["rating"]]
    funded = _funded(lever)
    readiness = _readiness(lever.get("status"), funded)
    environment = _precise(0.65 * sum(points) / len(points) + 0.35 * min(points)) if points else None
    return {"name": lever.get("name"), "region": region, "status": lever.get("status"),
            "promised_abatement_share": lever.get("promised_abatement_share"), "pillars": pillars,
            "environment": environment, "readiness": readiness, "funded": funded,
            "feasibility": None if environment is None else _precise(environment * readiness)}


def _company_feasibility(actions: list[dict]) -> float | None:
    """The mean of the actions' feasibility weighted by promised abatement; the plain mean when no weight is above 0."""
    scored = [(a["promised_abatement_share"] or 0.0, a["feasibility"]) for a in actions if a["feasibility"] is not None]
    if not scored:
        return None
    weight = sum(w for w, _ in scored)
    if weight <= 0:
        return _precise(sum(f for _, f in scored) / len(scored))
    return _precise(sum(w * f for w, f in scored) / weight)


def _blocked_share(actions: list[dict]) -> float | None:
    shares = [(a["promised_abatement_share"], any(p["rating"] == "blocks" for p in a["pillars"].values()))
              for a in actions if a["promised_abatement_share"] is not None]
    total = sum(share for share, _ in shares)
    return _precise(100 * sum(share for share, blocked in shares if blocked) / total) if total > 0 else None


def _lowest_of(ratings: list[Rating | None]) -> Rating | None:
    known = [r for r in ratings if r]
    return min(known, key=lambda r: RANK[r]) if known else None


def _company_pillars(actions: list[dict], company: dict, matrix: dict, by_pillar: dict[str, list[dict]]) -> dict[str, Rating | None]:
    """Per pillar the lowest rating over the actions; with no actions the lowest live cell of the company's sector and region."""
    if actions:
        out = {p: _lowest_of([a["pillars"][p]["rating"] for a in actions]) for p in PILLARS}
    else:
        out = {p: _lowest(matrix, by_pillar[p], company.get("sector"), company.get("region"))["rating"] for p in PILLARS}
    return {**out, "any_pillar": _lowest_of(list(out.values()))}


# --- credibility, rules, grade ----------------------------------------------------------------------------------


def _credibility(components: list[dict], group_scores: dict[str, float | None], walk_talk: dict) -> tuple[float | None, bool]:
    """(credibility, fallback used): the weighted mean of the components that have points, else walk and talk."""
    scored = [(c["weight"], group_scores[c["id"]]) for c in components if group_scores.get(c["id"]) is not None]
    weight = sum(w for w, _ in scored)
    if weight > 0:
        return _precise(sum(w * s for w, s in scored) / weight), False
    walk, talk = walk_talk.get("walk_pct"), walk_talk.get("talk_pct")
    if walk is not None and talk is not None:
        return _precise((2 * walk + talk) / 3), True
    known = walk if walk is not None else talk
    return known, True


def _tier(score: float | None, cuts: tuple[float, float], names: tuple[str, str, str]) -> str | None:
    if score is None:
        return None
    return names[0] if score >= cuts[0] else names[1] if score >= cuts[1] else names[2]


def _number(x: object) -> float | None:
    if isinstance(x, bool):
        return None
    try:
        return float(x)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def _unknown(x: object) -> bool:
    return x is None or (isinstance(x, str) and x.strip().upper() in ("", "N/A"))


def _compare(comparator: str, actual: object, value: object) -> bool:
    a, b = _number(actual), _number(value)
    if a is not None and b is not None:
        return {"gt": a > b, "gte": a >= b, "lt": a < b, "lte": a <= b, "eq": a == b}[comparator]
    if comparator == "eq":
        return str(actual).strip().lower() == str(value).strip().lower()
    return False


def _fires(rule: dict, actual: object) -> bool:
    comparator = rule["comparator"]
    if comparator == "missing":
        return _unknown(actual)
    if comparator == "present":
        return not _unknown(actual)
    if _unknown(actual):
        return False
    if rule["reads"] == "barrier":
        if rule["value"] not in RANK:
            return False
        return _compare(comparator, RANK[str(actual)], RANK[rule["value"]])
    return _compare(comparator, actual, rule["value"])


def _figure(x: float) -> str:
    return str(int(x)) if float(x).is_integer() else str(x)


def rule_text(rule: dict) -> str:
    """`<When> → <Then>`, as the builder writes a rule (a barrier value capitalised: `Any pillar = Blocks`)."""
    label = _LABEL.get(rule["field"], rule["field"]) if rule["reads"] in ("barrier", "feasibility") else rule["field"]
    comparator = rule["comparator"]
    if comparator in ("missing", "present"):
        when = f"{label} is {comparator}"
    else:
        value = rule["value"]
        value = value.capitalize() if rule["reads"] == "barrier" else _figure(value) if _number(value) is not None else value
        when = f"{label} {_SIGN[comparator]} {value}"
    amount = rule["amount"]
    return f"{when} → {_THEN[rule['action']]} {amount if isinstance(amount, str) else _figure(amount)}"


def _apply(rule: dict, score: float) -> float:
    amount = float(rule["amount"]) if rule["action"] != "set_grade" else 0.0
    moved = {"cap": min(score, amount), "floor": max(score, amount), "add": score + amount,
             "subtract": score - amount, "set_grade": score}[rule["action"]]
    return min(100.0, max(0.0, moved))


def _run_rules(rules: list[dict], start: float | None, read) -> tuple[float | None, str | None, list[dict]]:
    """Rules in list order on the score. With no starting score nothing fires."""
    score, set_grade, trace = start, None, []
    for index, rule in enumerate(rules):
        before = score
        fired = score is not None and _fires(rule, read(rule))
        if fired:
            score = _apply(rule, score)
            set_grade = rule["amount"] if rule["action"] == "set_grade" else set_grade
        trace.append({"index": index, "text": rule_text(rule), "fired": fired, "score_before": one_decimal(before),
                      "score_after": one_decimal(score)})
    return score, set_grade, trace


def _grade(grades: list[dict], score: float | None, set_grade: str | None) -> str | None:
    if set_grade or score is None:
        return set_grade
    return next((g["grade"] for g in grades if score >= g["min"]), None)


def _coverage_low(coverage_pct: float | None) -> bool:
    return coverage_pct is None or coverage_pct < 50


# --- one company --------------------------------------------------------------------------------------------------


def assess(framework: dict, group_scores: dict[str, float | None], matrix: dict, inputs: dict, walk_talk: dict,
           coverage_pct: float | None, issuer_ref: str = "") -> dict:
    """The company's detail (`FrameworkCompanyDetail`). `group_scores`: component id -> the scorecard group score or None;
    `matrix`: `framework_matrix`; `walk_talk`: `walk_pct` and `talk_pct`; `framework`: the live version (or a draft's
    scoring on trial)."""
    scoring = framework["scoring"]
    by_pillar = _live_by_pillar(matrix)
    actions = [_action(lever, inputs, matrix, by_pillar) for lever in inputs.get("levers") or []]
    feasibility, blocked = _company_feasibility(actions), _blocked_share(actions)
    pillars = _company_pillars(actions, inputs, matrix, by_pillar)
    credibility, fallback = _credibility(scoring["components"], group_scores, walk_talk)
    readings = {"barrier": lambda r: pillars[r["field"]], "indicator": lambda r: (inputs.get("indicators") or {}).get(r["field"]),
                "metric": lambda r: None, "feasibility": lambda r: feasibility if r["field"] == "score" else blocked}
    final, set_grade, trace = _run_rules(scoring["rules"], credibility, lambda r: readings[r["reads"]](r))
    grade = _grade(scoring["grades"], final, set_grade)
    credibility_tier = _tier(credibility, (75, 45), ("Advanced", "Intermediate", "Basic"))
    feasibility_tier = _tier(feasibility, (70, 45), ("High", "Moderate", "Low"))
    return {
        "issuer_ref": issuer_ref, "company": inputs.get("company") or issuer_ref, "sector": inputs.get("sector"),
        "region": inputs.get("region"), "credibility": one_decimal(credibility), "credibility_tier": credibility_tier,
        "feasibility": one_decimal(feasibility), "feasibility_tier": feasibility_tier,
        "blocked_share_pct": one_decimal(blocked), "pillars": pillars, "final_score": one_decimal(final),
        "capped": final is not None and credibility is not None and final < credibility, "grade": grade,
        "stewardiq_grade": grade if grade in tuple("ABCDEF") else None,
        "conclusion": CONCLUSIONS.get((credibility_tier, feasibility_tier), NOT_PLACED),
        "provisional": _coverage_low(coverage_pct) or fallback,
        "components": [{"id": c["id"], "name": c["name"], "weight": c["weight"], "score": one_decimal(group_scores.get(c["id"]))}
                       for c in scoring["components"]],
        "rules": trace,
        "actions": [{**a, "environment": one_decimal(a["environment"]), "feasibility": one_decimal(a["feasibility"])} for a in actions],
    }
