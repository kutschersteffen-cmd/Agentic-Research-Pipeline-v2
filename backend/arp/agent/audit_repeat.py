"""Runs the reads of an audit trail again with the same inputs on today's data and says what differs (spec agent-audit-trail).
The stored trail stays as it is; nothing here is stored."""
from __future__ import annotations

from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel

from arp.agent.audit_model import AuditStep, AuditTrail
from arp.agent.audit_trail import read_step
from arp.agent.audit_words import Words
from arp.agent.router import TurnRouting, run_read
from arp.core.auth import Principal
from arp.db.strata_dataset import shown_json
from arp.platform.semantic import working


class FigureAgain(BaseModel):
    label: str
    then: float | None
    now: float | None


class StepAgain(BaseModel):
    step: int  # as numbered in the trail
    title: str
    same: bool
    changed: list[FigureAgain] = []
    rows_then: int
    rows_now: int
    error: str | None = None


class RepeatedTrail(BaseModel):
    at: str
    steps: list[StepAgain]


def _figures(step: AuditStep) -> dict[tuple[int, str], float | None]:
    return {(i, f.label): f.shown for i, t in enumerate(step.tables) for f in t.figures}


def _values(step: AuditStep) -> list[list[list[Any]]]:
    return [t.rows for t in step.tables]


def _again(n: int, step: AuditStep, say: Words, who: Principal) -> StepAgain:
    call = step.call
    with working.recorded() as workings:
        outcome = run_read(TurnRouting(route="read", capability=call.capability, args=call.args, reason="", standalone_question=""), {}, call.args.get("trust_floor") or "accepted", who)
    result = outcome.get("result")
    now = AuditStep.model_validate(shown_json(read_step(
        {"capability": call.capability, "asked": call.args, "used": {}, "result": result.model_dump(mode="json") if isinstance(result, BaseModel) else result, "error": outcome.get("error"), "seconds": None,
         "workings": [asdict(w) for w in workings]}, say).model_dump(mode="json")))
    before, after = _figures(step), _figures(now)
    changed = [FigureAgain(label=key[1], then=before.get(key), now=after.get(key)) for key in dict.fromkeys([*before, *after]) if before.get(key) != after.get(key)]
    return StepAgain(step=n, title=step.title, same=not changed and not outcome.get("error") and _values(step) == _values(now), changed=changed,
                     rows_then=sum(t.total_rows for t in step.tables), rows_now=sum(t.total_rows for t in now.tables), error=outcome.get("error"))


def repeat(trail: AuditTrail, who: Principal) -> RepeatedTrail:
    """Every read that worked, again, with the rights of the person who asks now."""
    say = Words(trail.language == "de")
    return RepeatedTrail(at=datetime.now(UTC).isoformat(timespec="seconds"), steps=[_again(n, s, say, who) for n, s in enumerate(trail.steps, 1) if s.call])
