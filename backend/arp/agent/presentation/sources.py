"""The thread a Present deck is seeded from: an ask thread, an accepted exploration or a plan, read before anything is
stored, so an unknown or unaccepted source is refused up front (spec presentation-agent, slice 1)."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from arp.agent.explorations import ExplorationStore
from arp.agent_board.store import BoardStore
from arp.orchestration.ask_store import AskStore
from arp.orchestration.plan_store import PlanNotFound, PlanStore

SourceKind = Literal["ask", "exploration", "plan", "turn", "thread", "board"]
NOT_FOUND = "Source thread not found"
NOT_ACCEPTED = "Only an accepted exploration can seed a deck"


class SourceNotFound(LookupError):
    pass


class SourceNotAccepted(ValueError):
    pass


@dataclass
class Source:
    kind: SourceKind
    id: str
    answer: str | None = None  # ask/turn/thread: the narrative answer text
    result: Any = None  # exploration/turn: structured result payload
    run_ids: list[str] = field(default_factory=list)  # plan: each step's `run:<id>` result_ref
    blocks: list[dict] = field(default_factory=list)  # the board blocks, in position order


def _ask(dsn: str, thread_id: str, owner: str | None) -> Source:
    store = AskStore(dsn)
    answered = [a for a in store.thread(thread_id) if a["error"] is None and a["response"]] \
        if store.is_thread(thread_id, owner) else []  # someone else's thread reads as unknown
    if not answered:  # oldest first, so the last one is the newest
        raise SourceNotFound(thread_id)
    return Source("ask", thread_id, answer=str(answered[-1]["response"].get("answer_text") or ""))


def _turn(dsn: str, turn_id: str, owner: str | None) -> Source:
    from sqlalchemy.orm import Session

    from arp.db.agent_models import AgentTurnModel
    from arp.db.engine import get_engine

    with Session(get_engine(dsn)) as s:
        row = s.get(AgentTurnModel, turn_id)
        if row is None or (owner is not None and row.asked_by != owner):
            raise SourceNotFound(turn_id)
        body = dict(row.body or {})
        thread_id = row.thread_id
    return Source(
        "turn", turn_id,
        answer=str(body.get("narrative") or ""),
        result=body.get("result"),
        blocks=BoardStore(dsn).blocks("chat", thread_id),
    )


def _thread(dsn: str, thread_id: str, owner: str | None) -> Source:
    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from arp.db.agent_models import AgentThreadModel, AgentTurnModel
    from arp.db.engine import get_engine

    with Session(get_engine(dsn)) as s:
        thr = s.get(AgentThreadModel, thread_id)
        if thr is None or (owner is not None and thr.asked_by != owner):
            raise SourceNotFound(thread_id)
        rows = s.scalars(select(AgentTurnModel).where(AgentTurnModel.thread_id == thread_id)
                         .order_by(AgentTurnModel.seq)).all()
        bodies = [dict(r.body or {}) for r in rows]
    if not bodies:
        raise SourceNotFound(thread_id)
    narrative = "\n\n".join(str(b.get("narrative") or "") for b in bodies if b.get("narrative"))
    return Source("thread", thread_id, answer=narrative, result=bodies[-1].get("result"),
                  blocks=BoardStore(dsn).blocks("chat", thread_id))


def _board(dsn: str, board_ref: str, owner: str | None) -> Source:
    kind, sep, bid = board_ref.partition(":")
    if not sep or kind not in ("chat", "plan", "exploration"):
        kind, bid = "chat", board_ref
    store = BoardStore(dsn)
    if not store.thread_exists(kind, bid, owner=owner):
        raise SourceNotFound(board_ref)
    return Source("board", board_ref, blocks=store.blocks(kind, bid))


def _exploration(dsn: str, exploration_id: str, owner: str | None) -> Source:
    e = ExplorationStore(dsn).get(exploration_id)  # a non-UUID id reads as unknown
    if e is None:
        raise SourceNotFound(exploration_id)
    if e["accepted_at"] is None:
        raise SourceNotAccepted(exploration_id)
    return Source("exploration", exploration_id, result=e["result"], blocks=BoardStore(dsn).blocks("exploration", exploration_id))


def _plan(dsn: str, plan_id: str, owner: str | None) -> Source:
    store = PlanStore(dsn)
    try:
        store.get(plan_id)
    except PlanNotFound:
        raise SourceNotFound(plan_id) from None
    refs = [c["result_ref"] for c in store.calls(plan_id)]
    return Source("plan", plan_id, run_ids=[r[len("run:"):] for r in refs if isinstance(r, str) and r.startswith("run:")],
                  blocks=BoardStore(dsn).blocks("plan", plan_id))


def load_source(kind: SourceKind, source_id: str, dsn: str, owner: str | None = None) -> Source:
    """Raises SourceNotFound or SourceNotAccepted. `owner` is the user building the report."""
    loaders = {"ask": _ask, "exploration": _exploration, "plan": _plan, "turn": _turn, "thread": _thread, "board": _board}
    return loaders[kind](dsn, source_id, owner)
