"""Layer A: the FIR VOICE ledger, read straight from slice 1's views (spec D2, D3)."""

from __future__ import annotations

import csv
import io
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from sqlalchemy import text
from sqlalchemy.orm import Session

from arp.core.csv_safe import csv_row
from arp.db.session import transaction
from arp.domains.stewardiq.reporting.render import render_pdf
from arp.domains.stewardiq.voice.views import VoiceGoal, voice_goals
from arp.domains.stewardiq.voice.words import ROLE_NAMES

Audience = Literal["external", "internal_audit"]
VIEWS: dict[str, str] = {"external": "v_voice_layer_a_external", "internal_audit": "v_voice_layer_a_internal_audit"}
UNSCORED = "IN PROGRESS - UNSCORED"  # no level: no stored assessment, or a closed goal the rule gives none
GOAL_OPEN = "IN PROGRESS - GOAL OPEN"  # a stored assessment for a goal that is still open
OPEN_RATIONALE = "The goal is still open. Its level goes into the file once it is closed."
RULE_RATIONALE = "Worked out by the VOICE rule"
HELD_GATES = frozenset({"HELD - PENDING VALIDATION", "HELD - ROLE CAP EXCEEDED", "REVISION REQUESTED"})


def _cell(value: object) -> object:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (list, tuple)):
        return [str(v) for v in value]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def is_held(row: dict[str, Any]) -> bool:
    return row.get("reporting_gate_status") in HELD_GATES


def complete_from_rule(session: Session, rows: list[dict[str, Any]]) -> None:
    """Brings every row that is not held to what the VOICE rule says (spec `six-severe-ux-findings`, slice 2, on top of
    `voice-influence`, decision 18): a closed goal gets the level of the rule, whatever was stored for it; a goal that is
    still open has no level in the file. A stored assessment stays in the database either way."""
    open_to_rule = [r for r in rows if not is_held(r)]
    if not open_to_rule:
        return
    goals = {g.objective_id: g for g in voice_goals(session)}
    for row in open_to_rule:
        goal = goals.get(row["objective_id"])
        if goal is None:
            continue
        if goal.open:
            if row["reporting_gate_status"] != UNSCORED:
                row.update(_in_progress_cells(row, GOAL_OPEN, OPEN_RATIONALE))
        elif goal.level:
            row.update(_rule_cells(goal))
        elif row["reporting_gate_status"] != UNSCORED:
            row.update(_in_progress_cells(row, UNSCORED, None))


def level_from_rule(row: dict[str, Any]) -> bool:
    """Is the level of this row the one the rule worked out, not one a person stored?"""
    return str(row.get("influence_rationale") or "").startswith(RULE_RATIONALE)


def _in_progress_cells(row: dict[str, Any], gate: str, rationale: str | None) -> dict[str, Any]:
    """A row without a level: what the views give a row without an assessment, the other columns stay."""
    dialogue = row.get("derived_voice_category") == "N/A (Dialogue)"
    return {
        "reportable_influence_level": None,
        "derived_voice_category": "N/A (Dialogue)" if dialogue else "Pending Assessment",
        "reporting_gate_status": gate,
        "validation_status": "Unscored",
        "role_cap_check_pass": True,
        "influence_rationale": rationale,
        "voice_derivation_formula": None,
    }


def _rule_cells(goal: VoiceGoal) -> dict[str, Any]:
    assert goal.level
    category = "N/A (No influence)" if goal.level == "1" else goal.voice_class or "Pending Assessment"
    return {
        "reportable_influence_level": int(goal.level[0]),  # the ledger has no 4A and 4B
        "derived_voice_category": category,
        "ambition_level": goal.goal_type,
        "reporting_gate_status": "REPORTABLE",
        "validation_status": "Not Required",
        "max_allowed_influence_cap": 3 if goal.role == "passive" else 5,
        "role_cap_check_pass": True,
        "influence_rationale": f"{RULE_RATIONALE}: level {goal.level_name}.",
        "voice_derivation_formula": f"VOICE rule: {goal.level_name}, {goal.goal_type or 'no goal type'}, {ROLE_NAMES[goal.role]}",
    }


def ledger(dsn: str, audience: Audience = "external") -> dict[str, Any]:
    view = VIEWS[audience]
    with transaction(dsn) as s:
        result = s.execute(text(f"SELECT * FROM {view} ORDER BY case_id, objective_id"))  # view name from VIEWS only
        columns = list(result.keys())
        rows = [{c: _cell(v) for c, v in zip(columns, r, strict=True)} for r in result.fetchall()]
        complete_from_rule(s, rows)
        dialogues = int(s.execute(text("SELECT count(*) FROM stw_engagements WHERE NOT voice_eligible")).scalar() or 0)
    return {
        "audience": audience,
        "view": view,
        "columns": columns,
        "column_count": len(columns),
        "row_count": len(rows),
        "masked_l3_count": sum(1 for r in rows if is_held(r)),
        "excluded_dialogues_count": dialogues,
        "rows": rows,
    }


def to_csv(data: dict[str, Any]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(data["columns"])
    for r in data["rows"]:
        writer.writerow(csv_row(
            ";".join(v) if isinstance(v, list) else ("" if v is None else v) for v in (r[c] for c in data["columns"])
        ))
    return buf.getvalue()


def to_pdf(data: dict[str, Any]) -> bytes:
    lines = [
        f"FIR VOICE Layer A ledger ({data['audience']})",
        f"Rows: {data['row_count']} | Columns: {data['column_count']} | Held: {data['masked_l3_count']}",
    ]
    for r in data["rows"]:
        level = r.get("reportable_influence_level")
        shown = "MASKED" if is_held(r) else ("n/a" if level is None else level)
        lines.append(
            f"{r.get('issuer_name')} | {r.get('objective_id')} | level {shown} | "
            f"{r.get('derived_voice_category')} | {r.get('reporting_gate_status')}"
        )
    return render_pdf(lines)
