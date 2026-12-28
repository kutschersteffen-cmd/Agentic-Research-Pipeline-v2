"""Finished assignments of Agent ARP (spec analyst-assignment) as Inbox tasks: an approver reads the analysis and approves it or sends it
back. Sent back, ARP writes a new version in the asker's chat, with the remark."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from arp.agent.answer_export import plain_lines
from arp.agent.router import TurnStore, failed
from arp.api.inbox.model import (
    Button,
    Context,
    DecisionIn,
    DecisionOut,
    OpenTask,
    Part,
    PartFact,
    Section,
    TaskDetail,
    for_viewer,
    not_found,
    place_for,
    seal,
    single,
    used_elsewhere,
)
from arp.api.inbox.records import Logged
from arp.job_runtime.jobs import enqueue

WORKSPACE = "Agent ARP"


def _task(ctx: Context, turn: dict) -> OpenTask:
    work = turn["assignment"]
    return OpenTask(id=f"assignment:{turn['turn_id']}", title=f"Company analysis: {work['company']}", why="ARP wrote it, a person approves it", workspace=WORKSPACE,
                    href=f"#/agent/chat/{turn['thread_id']}" if turn["asked_by"] == ctx.principal.user_id else "#/inbox",
                    since=datetime.fromisoformat(turn["created_at"]), places=[place_for(ctx.principal, authors=[turn["asked_by"]])])  # fmt: skip


def tasks(ctx: Context) -> list[OpenTask]:
    return [_task(ctx, t) for t in TurnStore(ctx.dsn).assignments_to_approve()]


def _turn(ctx: Context, task: str) -> dict:
    found = next((t for t in TurnStore(ctx.dsn).assignments_to_approve() if task == f"assignment:{t['turn_id']}"), None)
    if found is None:
        raise not_found()
    return found


def detail(ctx: Context, task: str) -> TaskDetail:
    row = _task(ctx, _turn(ctx, task))
    return single(row, row.title)


def _sections(narrative: str) -> list[Section]:
    parts = [p.partition("\n") for p in narrative.removeprefix("## ").split("\n\n## ")]
    return [Section(title=title, lines=[line.removeprefix("• ") for line in plain_lines(body)]) for title, _, body in parts]


def part(ctx: Context, task: str, key: str) -> Part:
    turn = _turn(ctx, task)
    row = _task(ctx, turn)
    left_out = turn.get("narrative_unverified") or []
    facts = [PartFact(label="Asked by", value=turn["asked_by"])]
    facts += [PartFact(label="Left out, not in the named sources", value=", ".join(f"{n:g}" for n in left_out))] if left_out else []
    shown = Part(title=row.title, facts=facts, sections=_sections(turn["narrative"]), href=row.href,
                 buttons=[Button(verb="approve", label="Approve"), Button(verb="send_back", label="Send back", reason=True)])  # fmt: skip
    return seal(for_viewer(shown, row.places[0]), workspace=WORKSPACE, asked_by=turn["asked_by"])


def decide(ctx: Context, req: DecisionIn, part: Part) -> DecisionOut:
    store, asker, approved = TurnStore(ctx.dsn), part._seen["asked_by"], req.verb == "approve"
    with store.locked(req.task.removeprefix("assignment:"), asker) as turn:
        if turn is None or turn["assignment"]["state"] != "to_approve":  # somebody else was faster
            raise not_found()
        turn["assignment"] = {**turn["assignment"], "state": "approved" if approved else "sent_back", "decided_by": ctx.principal.user_id,
                              "decided_at": datetime.now(UTC).isoformat(), "decision_note": req.reason.strip() or None}
    if not approved:
        _write_again(ctx, store, turn, req.reason.strip())
    return DecisionOut(label="Approved" if approved else "Sent back", reopen=False)


def _write_again(ctx: Context, store: TurnStore, turn: dict, remark: str) -> None:
    """The next version: a new turn of the same chat, run with the asker's rights and settings as the first one."""
    turn_id = str(uuid.uuid4())
    job = {**turn["job"], "turn_id": turn_id, "assignment": {**turn["job"]["assignment"], "remark": remark}}
    again = "Unternehmensanalyse {}, neue Fassung. Anmerkung: {}" if turn["assignment"].get("language") == "German" else "Company analysis of {}, new version. Remark: {}"
    kept = {k: turn[k] for k in ("thread_id", "route", "capability", "standalone_question", "skill")}
    store.add({**kept, "turn_id": turn_id, "question": again.format(turn["assignment"]["company"], remark), "reason": "The analysis was sent back.", "status": "running", "job": job},
              turn["asked_by"], turn["context"])  # fmt: skip
    try:
        enqueue(ctx.dsn, "agent_turn", job)
    except Exception as exc:  # nothing would ever end the turn, so it ends here
        store.finish(turn_id, failed(f"the turn could not be queued: {exc}"))
        raise


def reopen(ctx: Context, logged: Logged) -> None:
    raise used_elsewhere(logged.row.workspace)  # a decision on an analysis is final
