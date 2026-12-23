"""one-verdict-engine slice 4: a warning, no DDL.

Spec: docs/superpowers/specs/2026-12-22-one-verdict-engine.md. This release removes the scorecard path. The upgrade never
stops and changes nothing: the app always starts. It logs one warning that lists what still leans on the old scorecard,
that is a live framework with a component without metrics whose id is a convertible group of its project's latest
ratified scorecard, or a rating whose latest ratified version is still in the old format and can be converted. Stored
grades (handoffs, saved assessments) stay as they are, read only; an old-format rating answers 410 until it is converted
on the previous release (`arp db verdict-migrate --apply`, a second person ratifies the drafts). What `verdict-migrate`
cannot convert is not listed: the same rules are read here. `overlays.indicators`, `ratings.field_types` and
`ratings._checked2` (imported inside the functions) are load-bearing for this revision: they read through their own session on the settings
DSN, so a change to one of them changes this warning. The downgrade does nothing.

Revision ID: 0042_one_verdict_guard
Revises: 0041_argus_default_kinds
Create Date: 2026-12-22
"""

from __future__ import annotations

import logging
from collections.abc import Sequence

from alembic import context, op
from sqlalchemy import text

revision: str = "0042_one_verdict_guard"
down_revision: str | Sequence[str] | None = "0041_argus_default_kinds"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CLIMATE = ("fw_climate_transition", "climate_transition")  # the flagship framework and its project
_METRIC_RULES = ("yes_no", "scale", "enum")


def _latest_ratified(conn, project_id: str) -> list:
    """The highest ratified version of the project's most recently created ratified scorecard, as `(groups, rules, format)`."""
    rows = conn.execute(text(
        "SELECT scorecard_id, version, groups_jsonb, indicator_rules_jsonb, conditional_functions_jsonb FROM scorecards "
        "WHERE project_id = :p AND status = 'ratified' ORDER BY created_at, version"), {"p": project_id}).all()
    if not rows:
        return []
    newest = rows[-1].scorecard_id
    best = max((r for r in rows if r.scorecard_id == newest), key=lambda r: r.version)
    return [best.groups_jsonb or [], best.indicator_rules_jsonb or {}, (best.conditional_functions_jsonb or {}).get("format")]


def _metrics(indicators: list[dict], known: dict[str, str] | None, taken: set[str]) -> list[dict]:
    """The metrics `arp db verdict-migrate` carries over from a group's indicators: a rule that is yes/no, scale or enum, on
    a known field (`known` is None for a rating, whose fields are checked on the draft's save), not carried before."""
    metrics = []
    for spec in indicators:
        if (spec.get("rule") or {}).get("type") not in _METRIC_RULES or spec["id"] in taken or (known is not None and spec["id"] not in known):
            continue
        taken.add(spec["id"])
        metrics.append({"field_id": spec["id"], "weight": spec.get("weight", 1), "missing_policy": spec.get("missing_policy", "reweight"),
                        "rule": spec["rule"]})
    return metrics


def _data_types(project_id: str) -> dict[str, str]:
    """field id -> data type of every field a metric could read: a live field of the field registry, or a bundled or
    ratified indicator of the project (an id in both is one field, the registry's type wins)."""
    from arp.domains.transition.overlays import indicators
    from arp.domains.transition.ratings import field_types

    known = {i["id"]: i.get("data_type") or "boolean" for i in indicators(project_id) if i["status"] in ("bundled", "ratified")}
    return {**known, **field_types()}


def _convertible_groups(conn, project_id: str, taken: set[str]) -> set[str]:
    """Ids of the groups of the project's latest ratified scorecard that migrate turns into at least one metric."""
    found = _latest_ratified(conn, project_id)
    if not found or found[2] == 2:
        return set()
    groups, rules, _ = found
    known = _data_types(project_id)
    return {g["id"] for g in groups
            if g.get("normalisation", "pct_of_max") == "pct_of_max" and _metrics(rules.get(g["id"], []), known, taken)}


def _frameworks(conn) -> set[str]:
    blocked = set()
    rows = conn.execute(text("SELECT payload FROM app_documents WHERE namespace = 'design_studio_frameworks'")).all()
    for (doc,) in rows:
        if doc.get("status") != "live":
            continue
        project_id = doc.get("project_id") or (CLIMATE[1] if doc.get("framework_id") == CLIMATE[0] else None)
        if project_id is None:
            continue
        components = doc["scoring"]["components"]
        taken = {m["field_id"] for c in components for m in c.get("metrics") or []}
        bare = {c["id"] for c in components if not c.get("metrics")}
        if bare & _convertible_groups(conn, project_id, taken):
            blocked.add(doc["framework_id"])
    return blocked


def _format2_possible(row) -> bool:
    """True when migrate can write a format-2 draft: every group pct_of_max, whole weights, and a draft that saves."""
    from arp.domains.transition import ratings
    from arp.domains.transition.store import Invalid

    groups = row.groups_jsonb or []
    rules = row.indicator_rules_jsonb or {}
    if not groups or any(g.get("normalisation", "pct_of_max") != "pct_of_max" or not float(g.get("weight", 1)).is_integer() for g in groups):
        return False
    taken: set[str] = set()
    pillars = [{"id": g["id"], "name": g["id"], "weight": g.get("weight", 1),
                "themes": [{"id": g["id"], "name": g["id"], "weight": 100, "metrics": _metrics(rules.get(g["id"], []), None, taken)}]}
               for g in groups]
    try:
        ratings._checked2({"pillars": pillars, "rating_scale": row.rating_scale_jsonb}, for_save=True)  # noqa: SLF001
    except Invalid:
        return False
    return True


def _ratings(conn) -> set[str]:
    blocked = set()
    ids = [r[0] for r in conn.execute(text("SELECT DISTINCT scorecard_id FROM scorecards WHERE project_id = 'ratings'")).all()]
    for rating_id in ids:
        row = conn.execute(text(
            "SELECT groups_jsonb, indicator_rules_jsonb, conditional_functions_jsonb, rating_scale_jsonb FROM scorecards "
            "WHERE project_id = 'ratings' AND scorecard_id = :r AND status = 'ratified' ORDER BY version DESC LIMIT 1"), {"r": rating_id}).first()
        if row is None or (row.conditional_functions_jsonb or {}).get("format") == 2:
            continue
        if _format2_possible(row):
            blocked.add(rating_id)
    return blocked


def upgrade() -> None:
    if context.is_offline_mode():  # a script of SQL has no rows to read
        return
    conn = op.get_bind()
    leaning = sorted(_frameworks(conn) | _ratings(conn))
    if leaning:
        logging.getLogger("alembic.runtime.migration").warning(
            'These still use the old scorecard and show no new grade until converted (on the previous release run '
            '"arp db verdict-migrate --apply" and ratify the drafts): %s. Stored grades are unchanged.', ", ".join(leaning))


def downgrade() -> None:
    pass
