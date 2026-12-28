"""The stored audit trails (spec agent-audit-trail): written once, each with a number and the checksum of the one before, so that a
trail that was changed or taken out later shows."""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from arp.agent.audit_model import AuditTrail
from arp.agent.audit_trail import build, checksum, sealed, work_out
from arp.db.engine import get_engine
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.models import AppDocument

_log = logging.getLogger(__name__)
NAMESPACE = "agent_audit"
_ENDS = "agent_audit_chain"  # one document, `last`: the number and checksum of the newest trail, and since when trails are stored


def keep(dsn: str, turn: dict[str, Any], log: list[dict[str, Any]], **asked: Any) -> None:
    """Builds the turn's trail and stores it once; a second one for the same turn changes nothing. The answer stands when
    this fails: the trail is then built from the turn when somebody opens it."""
    try:
        _append(dsn, build(turn, log, **asked))
    except Exception:  # noqa: BLE001 - whatever went wrong, the person gets the answer
        _log.exception("The audit trail of turn %s was not stored", turn["turn_id"])


def _append(dsn: str, trail: AuditTrail) -> None:
    trails, ends = JsonDocumentRepo(dsn, NAMESPACE), JsonDocumentRepo(dsn, _ENDS)
    with Session(get_engine(dsn)) as s, s.begin():
        end = ends.update("last", lambda last: last or {"number": 0, "checksum": None, "since": trail.asked_at}, session=s)  # locks the chain
        linked = sealed(trail.model_copy(update={"number": end["number"] + 1, "previous": end["checksum"]}))
        kept = trails.update(trail.turn_id, lambda there: there or linked.model_dump(mode="json"), session=s)
        if kept["checksum"] == linked.checksum:
            ends.update("last", lambda last: (last or {}) | {"number": linked.number, "checksum": linked.checksum}, session=s)


def _was_changed(trail: AuditTrail) -> bool:
    """Its checksum no longer fits, or its figures are not what its own values give."""
    return trail.checksum != checksum(trail) or work_out(trail) != trail


def broken_links(dsn: str) -> tuple[int, list[str]]:
    """How many trails are stored, and what is wrong with them: one changed after it was stored, or one missing."""
    trails = sorted((AuditTrail.model_validate(body) for _, body in JsonDocumentRepo(dsn, NAMESPACE).list_items()), key=lambda t: t.number or 0)
    wrong, number, last = [], 0, None
    for trail in trails:
        if _was_changed(trail):
            wrong.append(f"{trail.turn_id} was changed after it was stored")
        if trail.number != number + 1 or trail.previous != last:
            wrong.append(f"the trail before {trail.turn_id} (number {trail.number}) is missing or was changed")
        number, last = trail.number or 0, trail.checksum
    end = JsonDocumentRepo(dsn, _ENDS).get("last")
    if end and end["checksum"] != last:
        wrong.append(f"the newest trail (number {end['number']}) is missing or was changed")
    return len(trails), wrong


def _checksum_kept_beside(dsn: str, trail: AuditTrail) -> str | None:
    """The checksum of this trail as the next one names it, or the end of the chain; None when neither is there."""
    end = JsonDocumentRepo(dsn, _ENDS).get("last") or {}
    if end.get("number") == trail.number:
        return end["checksum"]
    with Session(get_engine(dsn)) as s:
        return s.scalar(select(AppDocument.payload["previous"].astext).where(AppDocument.namespace == NAMESPACE, AppDocument.payload["number"].astext == str((trail.number or 0) + 1)))


def stored(dsn: str, turn_id: str) -> tuple[AuditTrail, bool] | None:
    """The stored trail of a turn, and whether it is unchanged: by its own checksum, its own values, and the trail after it."""
    body = JsonDocumentRepo(dsn, NAMESPACE).get(turn_id)
    if body is None:
        return None
    trail = AuditTrail.model_validate(body)
    return trail, not _was_changed(trail) and _checksum_kept_beside(dsn, trail) in (None, trail.checksum)


def should_be_there(dsn: str, asked_at: str) -> bool:
    """Whether ARP already stored trails at this time: a turn without one lost it."""
    end = JsonDocumentRepo(dsn, _ENDS).get("last") or {}
    return bool(end.get("since")) and asked_at[:19] >= end["since"][:19]
