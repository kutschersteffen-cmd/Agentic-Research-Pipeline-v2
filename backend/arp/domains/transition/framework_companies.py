"""What a framework reads and writes in its project (spec design-studio-part2, slice 7): every company of the framework
run through the engine, and the framework's barrier matrix with its criteria."""

from __future__ import annotations

from pydantic import BaseModel

from arp.domains.transition.analysis import _coverage, _kinds, _preset_fields, _walk_talk
from arp.domains.transition.argus_values import project_companies
from arp.domains.transition.audit import lever_rows
from arp.domains.transition.framework_engine import assess, criterion_pillar, framework_matrix
from arp.domains.transition.framework_metrics import component_results, enum_field_ids, indicator_asks, with_metric_values
from arp.domains.transition.frameworks import CLIMATE_ID, PILLARS
from arp.domains.transition.inputs import stored_inputs
from arp.domains.transition.overlays import barrier_matrix, indicators, propose_criterion, ratified_criterion_codes
from arp.domains.transition.store import Invalid
from arp.transition_barrier.dataset import load_criteria

# a pillar's letter in a criterion code, and the category the older Transition Intel screens file it under
PILLAR_LETTER = {"regulation": "R", "technology": "T", "demand": "D", "economics": "E"}
PILLAR_CATEGORY = {"regulation": "Regulation", "technology": "Technology", "demand": "Demand & Economics",
                   "economics": "Demand & Economics"}


def _members(framework: dict, field_ids: list[str]) -> dict[str, dict]:
    """issuer_ref -> inputs of the companies the framework has: all of the project's for Climate transition, only those
    with stored inputs for any other framework. The Argus values of metric fields that are not preset fields come on top."""
    project_id = framework["project_id"]
    scoring = framework["scoring"]
    every = project_companies(project_id, field_ids, enum_field_ids(scoring))
    if framework["framework_id"] != CLIMATE_ID:
        own = stored_inputs(project_id)
        every = {ref: inputs for ref, inputs in every.items() if ref in own or any(a in own for a in inputs.get("aliases", []))}
    with_metric_values(every, scoring, set(field_ids))
    return every


def company_details(framework: dict, only: str | None = None, what_if: dict[str, float] | None = None) -> dict[str, dict]:
    """issuer_ref -> the engine's detail for every company of the framework (or just `only`, whose group scores are still
    those of the whole project), by company name. `framework` is a live version, or one with a draft's scoring on trial;
    `what_if` replaces those components' scores of every company assessed. A component without metrics has no score."""
    project_id, framework_id = framework["project_id"], framework["framework_id"]
    preset_fields = _preset_fields()
    every = _members(framework, [f for fields in preset_fields.values() for f in fields])
    raw = barrier_matrix(project_id)
    matrix = framework_matrix(raw, framework_id, framework["pillar_map"], ratified_criterion_codes(project_id))
    kinds = _kinds(project_id)
    own = component_results(every, framework["scoring"])
    questions = {i["id"]: i.get("question") for i in indicators(project_id)}
    details = {
        ref: {**assess(framework, {**{cid: r[0] for cid, r in own[ref].items()}, **(what_if or {})}, matrix, inputs, _walk_talk(inputs, kinds),
                    _coverage(inputs.get("indicators") or {}, inputs.get("coverage_pct"), preset_fields)["pct"], ref),
              "asks": [*indicator_asks(framework["scoring"], own[ref], questions), *_lever_asks(inputs, raw)]}
        for ref, inputs in every.items() if only in (None, ref)}
    return dict(sorted(details.items(), key=lambda item: item[1]["company"].casefold()))


def _lever_asks(inputs: dict, raw_matrix: dict) -> list[dict]:
    """The levers the audit finds depend on a technology barrier or are unfunded and delayed."""
    return [{"kind": "lever", "lever": lever.get("name"), "verdict": lever["verdict"]}
            for lever in lever_rows(inputs, raw_matrix)[0] if lever["verdict"] in ("tech_barrier_dependent", "unfunded_delayed")]


def company_refs(framework: dict) -> list[str]:
    """The issuer refs `company_details` would return, without assessing anyone: a cheap membership check."""
    return sorted(_members(framework, [f for fields in _preset_fields().values() for f in fields]))


class FrameworkCompanyRefs(BaseModel):
    framework_id: str
    refs: list[str]


class FrameworkCriterion(BaseModel):
    code: str
    sector: str
    criterion: str
    pillar: str | None
    status: str
    proposed: dict | None


class FrameworkBarrierCell(BaseModel):
    rating: str | None
    status: str
    proposed_rating: str | None


class FrameworkBarriers(BaseModel):
    framework_id: str
    project_id: str
    regions: list[str]
    criteria: list[FrameworkCriterion]
    cells: dict[str, dict[str, FrameworkBarrierCell]]


class NewFrameworkCriterion(BaseModel):
    pillar: str
    sector: str
    criterion: str


def barriers_view(framework: dict) -> dict:
    """The framework's matrix (decision 1), each criterion with its derived pillar, in `barrier_matrix` order."""
    matrix = framework_matrix(barrier_matrix(framework["project_id"]), framework["framework_id"], framework["pillar_map"])
    return {
        "framework_id": framework["framework_id"], "project_id": framework["project_id"], "regions": matrix["regions"],
        "criteria": [{k: c.get(k) for k in ("code", "sector", "criterion", "pillar", "status", "proposed")}
                     for c in matrix["criteria"]],
        "cells": {code: {region: {"rating": cell.get("rating"), "status": cell["status"],
                                  "proposed_rating": (cell.get("proposed") or {}).get("rating")}
                         for region, cell in regions.items()} for code, regions in matrix["cells"].items()}}


def offered_sectors(framework: dict) -> list[str]:
    """Climate transition: the sectors of the bundled matrix. Any other framework: its own."""
    if framework["framework_id"] == CLIMATE_ID:
        return sorted({c.sector for c in load_criteria()})
    return framework["sectors"]


def next_code(framework_name: str, pillar: str, taken: set[str]) -> str:
    """`<first three letters of the name, padded with X>-<R|T|D|E><lowest free number>`."""
    prefix = "".join(ch for ch in framework_name.upper() if "A" <= ch <= "Z")[:3].ljust(3, "X")
    number = 1
    while f"{prefix}-{PILLAR_LETTER[pillar]}{number}" in taken:
        number += 1
    return f"{prefix}-{PILLAR_LETTER[pillar]}{number}"


def add_criterion(framework: dict, body: NewFrameworkCriterion, by: str) -> dict:
    """Proposes a criterion in the framework's project under a generated code (the other projects' codes are not looked at)."""
    if body.pillar not in PILLARS:
        raise Invalid(f"Unknown pillar: {body.pillar}.")
    if body.sector not in offered_sectors(framework):
        raise Invalid(f"Unknown sector: {body.sector}.")
    if not body.criterion.strip():
        raise Invalid("The criterion must not be blank.")
    project_id = framework["project_id"]
    taken = {c["code"] for c in barrier_matrix(project_id)["criteria"]}
    value = {"code": next_code(framework["name"], body.pillar, taken), "sector": body.sector, "category": PILLAR_CATEGORY[body.pillar],
             "criterion": body.criterion.strip(), "pillar": body.pillar}
    created = propose_criterion(project_id, value, by)
    return {**{k: created.get(k) for k in ("code", "sector", "criterion", "status", "proposed")},
            "pillar": criterion_pillar(created, {})}
