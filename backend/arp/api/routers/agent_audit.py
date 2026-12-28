"""The audit trail of an agent answer: what ARP did for it, step by step, in the app and as a file, and the same reads again on
today's data (spec agent-audit-trail). Only the person who asked sees a turn, and so its trail."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

from arp.agent import audit_chain, audit_files, audit_records, audit_repeat, audit_trail
from arp.agent.audit_model import AuditStep, AuditTrail, Entry
from arp.agent.audit_words import Words
from arp.agent.explorations import ExplorationStore
from arp.agent.router import TurnStore
from arp.agent.vote_summary import language
from arp.api.auth import Principal, current_user
from arp.api.routers import desk
from arp.api.routers.agent import _settled, turn_store
from arp.orchestration.plan_store import PlanNotFound, PlanStore

router = APIRouter(prefix="/api/agent", tags=["agent"])


class AuditView(BaseModel):
    trail: AuditTrail
    unchanged: bool | None  # as it was stored, by its checksum, its own values and the trail after it; None: built from the turn, not stored
    missing: bool = False  # not stored although ARP stored trails at that time: taken out, or storing it failed
    later: list[Entry] = []  # what people decided about the answer since


def _records(turn: dict, turns: TurnStore, principal: Principal, say: Words) -> list[AuditStep] | None:
    """The steps a Research Desk answer, a plan or a change has in its own records; None for a read or a calculation."""
    if turn.get("desk_turn_id") is not None:
        return audit_records.desk_steps(desk.get_turn(turn["desk_turn_id"], principal), say)
    if turn.get("plan_id") is not None:
        plans = PlanStore(turns.dsn)
        try:
            return audit_records.plan_steps(plans.get(turn["plan_id"]), plans.audited_calls(turn["plan_id"]), say)
        except PlanNotFound:
            return []
    return audit_records.change_steps(turn["proposal"], say) if turn.get("proposal") else None


def _view(turn_id: str, turns: TurnStore, principal: Principal) -> AuditView:
    turn = turns.get(turn_id, principal.user_id)
    if turn is None:
        raise HTTPException(404, "turn not found")
    turn = _settled(turn)
    if turn["status"] == "running":
        raise HTTPException(409, "ARP is still working on this answer")
    say = Words(language(turn["question"]) == "German")
    exploration = ExplorationStore(turns.dsn).get(turn["exploration_id"]) if turn.get("exploration_id") else None
    later = [Entry(label=say("Accepted by", "Angenommen von"), value=f"{exploration['accepted_by']}, {exploration['accepted_at']}")] if exploration and exploration["accepted_at"] else []
    if (work := turn.get("assignment")) and work["decided_at"]:
        label = say("Approved by", "Freigegeben von") if work["state"] == "approved" else say("Sent back by", "Zurückgegeben von")
        later.append(Entry(label=label, value=", ".join(filter(None, (work["decided_by"], work["decided_at"], work["decision_note"])))))
    if (kept := audit_chain.stored(turns.dsn, turn_id)) is not None:
        return AuditView(trail=kept[0], unchanged=kept[1], later=later)
    runs = audit_trail.code_turns(exploration, turns.dsn) if exploration else None
    trail = audit_trail.from_turn(turn, runs, _records(turn, turns, principal, say))
    return AuditView(trail=trail, unchanged=None, missing=not trail.complete and audit_chain.should_be_there(turns.dsn, turn["created_at"]), later=later)


@router.get("/turns/{turn_id}/audit", response_model=AuditView)
def get_audit_trail(turn_id: str, turns: TurnStore = Depends(turn_store), principal: Principal = Depends(current_user)) -> AuditView:
    return _view(turn_id, turns, principal)


@router.get("/turns/{turn_id}/audit/{fmt}")
def download_audit_trail(fmt: Literal["xlsx", "docx", "pdf", "md", "txt", "json"], turn_id: str, turns: TurnStore = Depends(turn_store),
                         principal: Principal = Depends(current_user)) -> Response:
    make, media = audit_files.MAKE[fmt]
    view = _view(turn_id, turns, principal)
    return Response(make(view.trail, audit_files.remark(view.trail, changed=view.unchanged is False, missing=view.missing)), media_type=media, headers={"Content-Disposition": f'attachment; filename="arp-audit-trail.{fmt}"'})


@router.post("/turns/{turn_id}/audit/repeat", response_model=audit_repeat.RepeatedTrail)
def repeat_audit_trail(turn_id: str, turns: TurnStore = Depends(turn_store), principal: Principal = Depends(current_user)) -> audit_repeat.RepeatedTrail:
    """The reads of the answer again, on today's data; the answer and its trail stay as they are."""
    return audit_repeat.repeat(_view(turn_id, turns, principal).trail, principal)
