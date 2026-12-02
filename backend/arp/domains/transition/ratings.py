"""Ratings: named, versioned scorecards over Argus fields, outside any Transition project (spec rating-builder).

A rating version is a `scorecards` row with project_id `RATINGS`; storage, versions and ratification are the
scorecard store's. This module owns what is specific to ratings: which Argus fields can be metrics, the extra
definition rules, the values fed to the engine, and the result and CSV formats.
"""

from __future__ import annotations

import csv
import io
import math
from typing import Any

from sqlalchemy import func, select

from arp.db import models as m
from arp.domains.transition.argus_values import COUNTED, argus_companies, citations
from arp.domains.transition.inputs import COMPANY_FIELDS
from arp.domains.transition.scorecard.definition import IndicatorSpec, ScorecardDefinition, scale_of
from arp.domains.transition.scorecard.engine import evaluate_scorecard, rule_output, top_points
from arp.domains.transition.scorecards import (
    create_scorecard,
    get_scorecard,
    list_scorecards,
    parse_definition,
    ratify_version,
)
from arp.domains.transition.scorecards import new_version as new_scorecard_version
from arp.domains.transition.scorecards import update_version as update_scorecard_version
from arp.domains.transition.store import Invalid, NotFound, csv_text, tx

RATINGS = "ratings"  # project_id of the rows kept in `scorecards`: not a Transition project, so no project check
_METRIC_TYPES = ("number", "currency_amount", "percentage", "boolean", "enum")
_CITATION_KEYS = ("quote", "page", "title", "doc_id")


def _suggested_rule(data_type: str, allowed_values: list[str] | None) -> dict:
    """The rule a field's data type implies; numeric fields get no thresholds, those are the analyst's."""
    if data_type == "boolean":
        return {"type": "yes_no"}
    if data_type == "enum":
        return {"type": "enum", "map": {value: 0 for value in allowed_values or []}}
    return {"type": "scale", "bands": []}


def _usable(d: m.FieldDefinition) -> bool:
    """A metric data type; an enum needs allowed values, else there is no rule to suggest."""
    if d.data_type == "enum":
        return bool((d.definition or {}).get("allowed_values"))
    return d.data_type in _METRIC_TYPES


def _entry(field_id: str, d: m.FieldDefinition, companies: int) -> dict:
    allowed = (d.definition or {}).get("allowed_values") if d.data_type == "enum" else None
    return {"field_id": field_id, "name": d.name, "data_type": d.data_type, "unit": d.unit, "allowed_values": allowed,
            "companies_with_value": companies, "suggested_rule": _suggested_rule(d.data_type, allowed)}


def fields() -> list[dict]:
    """Every live Argus field of a metric data type that has a counted current fact, with how many companies have one."""
    fact, definition = m.CompanyFact, m.FieldDefinition
    with tx() as s:
        counts = dict(s.execute(
            select(fact.field_id, func.count(func.distinct(fact.company_id)))
            .where(fact.valid_to.is_(None), fact.status.in_(COUNTED)).group_by(fact.field_id)).all())
        live = select(m.Field.field_id).where(m.Field.retired_at.is_(None), m.Field.field_id.in_(counts))
        # a released definition wins over a draft one; later rows overwrite earlier ones
        latest = {d.field_id: d for d in s.scalars(
            select(definition).where(definition.field_id.in_(live))
            .order_by(definition.field_id, definition.released_at.is_not(None), definition.version))}
        entries = [_entry(fid, d, counts[fid]) for fid, d in latest.items() if _usable(d)]
    return sorted(entries, key=lambda e: (e["name"].lower(), e["field_id"]))


def _specs(definition: ScorecardDefinition) -> list[IndicatorSpec]:
    return [spec for group in definition.groups for spec in group.indicators]


def _check_rules(definition: ScorecardDefinition) -> None:
    """422 on what ratings do not support: conditional rules, caps, one field twice, fractional band minimums."""
    seen: set[str] = set(COMPANY_FIELDS)  # the engine reads these names from the company, never from a metric
    for group in definition.groups:
        if group.cap is not None:
            raise Invalid("group caps are not available for ratings")
        for spec in group.indicators:
            if spec.rule.type == "conditional":
                raise Invalid("conditional rules are not available for ratings")
            if spec.id in COMPANY_FIELDS:
                raise Invalid(f"field {spec.id} cannot be a rating metric")
            if spec.id in seen:
                raise Invalid(f"field {spec.id} is used more than once")
            seen.add(spec.id)
    if any(b.min is not None and not float(b.min).is_integer() for b in scale_of(definition).bands):
        raise Invalid("band minimums must be whole numbers")


def _normalise(definition: ScorecardDefinition) -> None:
    """Defaults and gates ratings fix: a missing metric is reweighted, and the transition-only gates are off."""
    for spec in _specs(definition):
        if "missing_policy" not in spec.model_fields_set:
            spec.missing_policy = "reweight"
    gates = definition.gates
    gates.redline_cap = gates.flag_penalty = gates.divergence_tag = False


def _checked(body: dict, *, for_save: bool) -> ScorecardDefinition:
    """The body's `definition`, validated against the scorecard format and the rating rules, normalised."""
    if "scorecard" in body or not isinstance(body.get("definition"), dict):
        raise Invalid("body must be {name, definition}")
    definition = parse_definition(body["definition"], for_save=for_save)
    _check_rules(definition)
    _normalise(definition)
    return definition


def _sourced(values: dict, specs: list[IndicatorSpec]) -> int:
    """How many metrics the engine can score from this company's values."""
    return sum(rule_output(spec, values) is not None for spec in specs)


def _coverage(sourced: int, total: int) -> int:
    return 100 * sourced // total


def _letter(definition: ScorecardDefinition, score: int) -> str:
    """The first band, best first, whose minimum the whole-number score reaches; so score and letter agree."""
    bands = sorted(scale_of(definition).bands, key=lambda b: float("-inf") if b.min is None else b.min, reverse=True)
    return next((b.letter for b in bands if b.min is None or score >= b.min), bands[-1].letter)


def _metric(spec: IndicatorSpec, company: dict, points: float | None, cites: dict[int, dict]) -> dict:
    if points is None:  # no value, or one the rule cannot score
        return {"value": None, "points": None, "max_points": top_points(spec), "missing": True, "status": None,
                "citation": None}
    fact = company["argus"][spec.id]
    cite = cites.get(fact["observation_id"])
    return {"value": company["indicators"][spec.id], "points": points, "max_points": top_points(spec), "missing": False, "status": fact["status"],
            "citation": {k: cite[k] for k in _CITATION_KEYS} if cite else None}


def _row(ref: str, company: dict, result: dict, definition: ScorecardDefinition, cites: dict[int, dict],
         sourced: int) -> dict:
    specs = _specs(definition)
    points = {sid: out["output"] for g in result["groups"].values() for sid, out in g["indicators"].items()}
    composite = result["composite"]
    score = None if composite is None else math.floor(composite)
    return {
        "issuer_ref": ref, "company": company["company"], "score": score,
        "letter": None if score is None else _letter(definition, score),
        "coverage_pct": _coverage(sourced, len(specs)), "sourced": sourced, "indicators_total": len(specs),
        "provisional": result["provisional"],
        "groups": {gid: None if g["score"] is None else math.floor(g["score"]) for gid, g in result["groups"].items()},
        "indicators": {spec.id: _metric(spec, company, points[spec.id], cites) for spec in specs},
    }


def _companies(definition: ScorecardDefinition, with_citations: bool) -> list[dict]:
    """One row per company with a counted value for any metric, best score first, unscored last."""
    specs = _specs(definition)
    enums = frozenset(spec.id for spec in specs if spec.rule.type == "enum")  # "yes" must reach the map as "yes"
    argus = argus_companies([spec.id for spec in specs], enums)
    sourced = {ref: _sourced(c["indicators"], specs) for ref, c in argus.items()}
    engine_in = {ref: {**c["indicators"], "coverage_pct": _coverage(sourced[ref], len(specs))}
                 for ref, c in argus.items()}
    results = evaluate_scorecard(definition, engine_in)
    ids = [a["observation_id"] for c in argus.values() for a in c["argus"].values()]
    cites = citations(ids) if with_citations else {}
    rows = [_row(ref, argus[ref], results[ref], definition, cites, sourced[ref]) for ref in argus]
    return sorted(rows, key=lambda r: (r["score"] is None, -(r["score"] or 0), r["company"] or ""))


def _envelope(definition: ScorecardDefinition, rating_id: str | None = None, version: int | None = None,
              status: str | None = None, with_citations: bool = True) -> dict:
    return {"rating_id": rating_id, "version": version, "status": status,
            "companies": _companies(definition, with_citations)}


def preview(body: dict) -> dict:
    """Results of an unsaved definition over today's values; weights need not sum to 100."""
    return _envelope(_checked(body, for_save=False))


def _stored(rating_id: str, version: int) -> tuple[ScorecardDefinition, dict]:
    summary = get_scorecard(RATINGS, rating_id)
    row = next((v for v in summary["versions"] if v["version"] == version), None)
    if row is None:
        raise NotFound(f"rating {rating_id} has no version {version}")
    return ScorecardDefinition.model_validate(row["definition"]), row


def _payload(body: dict, *, name_required: bool = False) -> dict:
    """The body as the scorecard store takes it: its name and the checked, normalised definition."""
    name = body.get("name")
    if name is None and not name_required:
        stored = None
    elif isinstance(name, str) and name.strip():
        stored = name.strip()
    else:
        raise Invalid("name is required")
    return {"name": stored, "scorecard": _checked(body, for_save=True).model_dump(mode="json")}


def create(body: dict, by: str) -> dict:
    return create_scorecard(RATINGS, _payload(body, name_required=True), by, id_prefix="rt")


def list_ratings() -> list[dict]:
    """Newest first."""
    return list_scorecards(RATINGS)[::-1]


def get(rating_id: str) -> dict:
    return get_scorecard(RATINGS, rating_id)


def new_version(rating_id: str, body: dict | None, by: str) -> dict:
    """A new draft: the body's definition, else a copy of the latest version's."""
    has_definition = bool(body) and bool(body.keys() - {"name"})
    return new_scorecard_version(RATINGS, rating_id, _payload(body) if has_definition else None, by)


def update_version(rating_id: str, version: int, body: dict, by: str) -> dict:
    return update_scorecard_version(RATINGS, rating_id, version, _payload(body), by)


def ratify(rating_id: str, version: int, by: str) -> dict:
    return ratify_version(RATINGS, rating_id, version, by)


def results(rating_id: str, version: int) -> dict:
    """A saved version over today's values."""
    definition, row = _stored(rating_id, version)
    return _envelope(definition, rating_id, version, row["status"])


def _cell(value: Any) -> str:
    """Empty for null, `true`/`false` for booleans, a whole number without a decimal point, else repr of the float;
    text is defused against spreadsheet formulas."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else repr(value)
    return csv_text(value)


def results_csv(rating_id: str, version: int) -> str:
    definition, row = _stored(rating_id, version)
    result = _envelope(definition, rating_id, version, row["status"], with_citations=False)
    ids = [spec.id for spec in _specs(definition)]
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["company", "issuer_ref", "score", "letter", "coverage_pct", "provisional", "rating_version",
                     "rating_status", *(c for sid in ids for c in (sid, f"{sid}_points"))])
    for row in result["companies"]:
        head = [row["company"], row["issuer_ref"], row["score"], row["letter"], row["coverage_pct"], row["provisional"],
                result["version"], result["status"]]
        metrics = [row["indicators"][sid][key] for sid in ids for key in ("value", "points")]
        writer.writerow([_cell(v) for v in (*head, *metrics)])
    return out.getvalue()
