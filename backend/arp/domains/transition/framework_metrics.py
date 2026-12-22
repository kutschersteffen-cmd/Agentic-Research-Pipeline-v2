"""The metrics of framework components (spec one-verdict-engine, slice 1): which field a metric may read, the refusals on
save and on `try`, and the values a company is scored on. The maths is `ratings_engine.metric_scores`."""

from __future__ import annotations

from arp.db.strata_dataset import shown_ids
from arp.domains.transition.argus_values import argus_companies
from arp.domains.transition.overlays import indicators
from arp.domains.transition.ratings import field_types
from arp.domains.transition.ratings_engine import Metric, metric_scores
from arp.domains.transition.store import Invalid

NUMBER_TYPES = ("number", "currency_amount", "percentage")


def metrics_of(scoring: dict) -> list[dict]:
    return [metric for component in scoring["components"] for metric in component.get("metrics") or []]


def data_types(project_id: str | None) -> dict[str, str]:
    """field id -> data type of every field a metric may read: a live field of the field registry, or a bundled or
    ratified indicator of the project (an id in both is one field, the registry's type wins)."""
    known = {i["id"]: i.get("data_type") or "boolean" for i in indicators(project_id)
             if i["status"] in ("bundled", "ratified")} if project_id else {}
    return {**known, **field_types()}


def check_metrics(scoring: dict, project_id: str | None) -> None:
    """422 on a metric that reads no known field, a field used twice in the framework, or `rank` on a field that is not a number."""
    metrics = metrics_of(scoring)
    if not metrics:
        return
    types, seen = data_types(project_id), set()
    for metric in metrics:
        field_id = metric["field_id"]
        if field_id not in types:
            raise Invalid(f"Unknown field: {shown_ids(field_id)}.")
        if field_id in seen:
            raise Invalid(f"field {shown_ids(field_id)} is used more than once")
        seen.add(field_id)
        if metric["rule"]["type"] == "rank" and types[field_id] not in NUMBER_TYPES:
            raise Invalid(f"field {shown_ids(field_id)}: rank needs a number field")


def enum_field_ids(scoring: dict) -> frozenset[str]:
    """The fields an enum rule reads: Argus must hand their text over as it is (an enum value "yes" must stay "yes")."""
    return frozenset(m["field_id"] for m in metrics_of(scoring) if m["rule"]["type"] == "enum")


def with_metric_values(companies: dict[str, dict], scoring: dict, preset_fields: set[str]) -> None:
    """Adds, in place, the Argus values of the metric fields that are not preset fields to the companies' indicators.
    Which companies exist is not decided here: a company with only such a fact stays out. Analyst input wins."""
    extra = [f for f in dict.fromkeys(m["field_id"] for m in metrics_of(scoring)) if f not in preset_fields]
    if not extra:
        return
    found = argus_companies(extra, enum_field_ids(scoring))
    for ref, company in companies.items():
        if ref in found:
            company["indicators"] = {**found[ref]["indicators"], **company.get("indicators", {})}


def component_results(companies: dict[str, dict], scoring: dict) -> dict[str, dict[str, tuple[float | None, dict[str, float | None]]]]:
    """company ref -> component id -> (score, points per metric), for the components that have metrics (the others are not in the result)."""
    values = {ref: c.get("indicators") or {} for ref, c in companies.items()}
    per_component = {c["id"]: metric_scores([Metric.model_validate(m) for m in c["metrics"]], values)
                     for c in scoring["components"] if c.get("metrics")}
    return {ref: {cid: results[ref] for cid, results in per_component.items()} for ref in companies}


def indicator_asks(scoring: dict, results: dict[str, tuple[float | None, dict[str, float | None]]], questions: dict[str, str | None]) -> list[dict]:
    """What a company is asked for: each metric with 0 points, or no value under `score_0`, with the indicator's question."""
    asks = []
    for component in scoring["components"]:
        points = results.get(component["id"], (None, {}))[1]
        for metric in component.get("metrics") or []:
            got = points.get(metric["field_id"])
            if got == 0 or (got is None and metric["missing_policy"] == "score_0"):
                asks.append({"kind": "indicator", "indicator_id": metric["field_id"], "text": questions.get(metric["field_id"]) or metric["field_id"]})
    return asks
