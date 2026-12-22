"""one-verdict-engine slice 4: a guard, no DDL.

Spec: docs/superpowers/specs/2026-12-22-one-verdict-engine.md. This release removes the scorecard path. The upgrade stops,
and changes nothing, while a live framework still leans on a scorecard group (a component without metrics whose id is a
convertible group of its project's latest ratified scorecard) or a rating's latest ratified version is still in the old
format and can be converted. The owner then runs `arp db verdict-migrate --apply` of the previous release and a second
person ratifies the drafts. What cannot be converted does not block. Imports nothing from `arp`; the downgrade does nothing.

Revision ID: 0041_one_verdict_guard
Revises: 0040_vote_meeting_country
Create Date: 2026-12-22
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import context, op
from sqlalchemy import text

revision: str = "0041_one_verdict_guard"
down_revision: str | Sequence[str] | None = "0040_vote_meeting_country"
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


def _convertible_groups(conn, project_id: str) -> set[str]:
    found = _latest_ratified(conn, project_id)
    if not found or found[2] == 2:
        return set()
    groups, rules, _ = found
    return {g["id"] for g in groups
            if g.get("normalisation", "pct_of_max") == "pct_of_max"
            and any(((i.get("rule") or {}).get("type") in _METRIC_RULES) for i in rules.get(g["id"], []))}


def _frameworks(conn) -> set[str]:
    blocked = set()
    rows = conn.execute(text("SELECT payload FROM app_documents WHERE namespace = 'design_studio_frameworks'")).all()
    for (doc,) in rows:
        if doc.get("status") != "live":
            continue
        project_id = doc.get("project_id") or (CLIMATE[1] if doc.get("framework_id") == CLIMATE[0] else None)
        if project_id is None:
            continue
        bare = {c["id"] for c in doc["scoring"]["components"] if not c.get("metrics")}
        if bare & _convertible_groups(conn, project_id):
            blocked.add(doc["framework_id"])
    return blocked


def _ratings(conn) -> set[str]:
    blocked = set()
    ids = [r[0] for r in conn.execute(text("SELECT DISTINCT scorecard_id FROM scorecards WHERE project_id = 'ratings'")).all()]
    for rating_id in ids:
        row = conn.execute(text(
            "SELECT groups_jsonb, conditional_functions_jsonb FROM scorecards WHERE project_id = 'ratings' "
            "AND scorecard_id = :r AND status = 'ratified' ORDER BY version DESC LIMIT 1"), {"r": rating_id}).first()
        if row is None or (row.conditional_functions_jsonb or {}).get("format") == 2:
            continue
        groups = row.groups_jsonb or []
        if groups and all(g.get("normalisation", "pct_of_max") == "pct_of_max" and float(g.get("weight", 1)).is_integer() for g in groups):
            blocked.add(rating_id)
    return blocked


def upgrade() -> None:
    if context.is_offline_mode():  # a script of SQL has no rows to read
        return
    conn = op.get_bind()
    blocked = sorted(_frameworks(conn) | _ratings(conn))
    if blocked:
        raise RuntimeError(f'On the previous release run "arp db verdict-migrate --apply" and ratify first: {", ".join(blocked)}.')


def downgrade() -> None:
    pass
