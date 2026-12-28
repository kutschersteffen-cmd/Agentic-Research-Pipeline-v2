"""The Inbox over all sources: the two lists, one task, one part, and the decisions with the checks every part shares."""

from __future__ import annotations

from collections.abc import Callable
from contextlib import nullcontext
from dataclasses import dataclass
from datetime import UTC, date, datetime

from fastapi import HTTPException

from arp.api.inbox import assignments, ballots, data_state, others, records, review, rfp_answers, steward
from arp.api.inbox.model import (
    STALE,
    Context,
    DecisionIn,
    DecisionOut,
    DoneRow,
    Inbox,
    OpenTask,
    Part,
    Task,
    TaskDetail,
    not_found,
    single,
    used_elsewhere,
)

DONE_LIMIT = 200


@dataclass(frozen=True)
class Source:
    """The functions of one kind of task. A source without `reopen` keeps its own decisions (review items)."""

    tasks: Callable[[Context], list[OpenTask]]
    detail: Callable[[Context, str], TaskDetail]
    part: Callable[[Context, str, str], Part]
    decide: Callable[[Context, DecisionIn, Part], DecisionOut]
    reopen: Callable[[Context, records.Logged], None] | None = None
    withdraw: Callable[[Context, str], None] | None = None


REVIEW = Source(review.tasks, review.detail, review.part, review.decide, withdraw=review.withdraw)
_RETURNED = "returned"
SOURCES: dict[str, Source] = {
    "values": REVIEW, "theme": REVIEW, "items": REVIEW,
    "run": Source(others.run_tasks, others.run_detail, others.run_part, others.decide_run, reopen=others.reopen_run),
    "action": Source(others.action_tasks, others.action_detail, others.action_part, others.decide_action, reopen=others.reopen_action),
    "assignment": Source(assignments.tasks, assignments.detail, assignments.part, assignments.decide, reopen=assignments.reopen),
    "rfp": Source(rfp_answers.tasks, rfp_answers.detail, rfp_answers.part, rfp_answers.decide, reopen=rfp_answers.reopen),
    "steward": Source(steward.tasks, steward.detail, steward.part, steward.decide, reopen=steward.reopen, withdraw=steward.withdraw),
    "data_state": Source(data_state.tasks, data_state.detail, data_state.part, data_state.decide, reopen=data_state.reopen),
    "ballots": Source(ballots.tasks, ballots.detail, ballots.part, lambda ctx, req, part: _read(ctx, req)),  # no buttons, so nothing to decide
    _RETURNED: Source(lambda ctx: [others.returned_task(r) for r in _returned(ctx)], lambda ctx, task: _returned_detail(ctx, task),
                      lambda ctx, task, key: others.returned_part(_find_returned(ctx, task)), lambda ctx, req, part: _read(ctx, req)),
}  # fmt: skip


def _source(task: str) -> Source:
    source = SOURCES.get(task.partition(":")[0])
    if source is None:
        raise not_found()
    return source


# --- Reading -----------------------------------------------------------------------------------------------------


def _order(task: Task) -> tuple:
    """Earliest `due` first, then newest `since`, then the tasks without one."""
    return (task.due is None, task.due or date.min, task.since is None, -(task.since or datetime.min.replace(tzinfo=UTC)).timestamp() if task.since else 0, task.id)


def inbox(ctx: Context) -> Inbox:
    found = [t for source in dict.fromkeys(SOURCES.values()) for t in source.tasks(ctx)]
    you, waiting = ([row for t in found if (row := t.task(waiting=w))] for w in (False, True))
    return Inbox(you=sorted(you, key=_order), waiting=sorted(waiting, key=_order))


def detail(ctx: Context, task: str) -> TaskDetail:
    return _source(task).detail(ctx, task)


def part(ctx: Context, task: str, key: str) -> Part:
    return _source(task).part(ctx, task, key)


def done(ctx: Context) -> list[DoneRow]:
    rows = [*review.done(ctx, DONE_LIMIT), *records.own_log(ctx)]
    return sorted(rows, key=lambda r: datetime.fromisoformat(r.at), reverse=True)[:DONE_LIMIT]


# --- Deciding ----------------------------------------------------------------------------------------------------


def decide(ctx: Context, req: DecisionIn) -> DecisionOut:
    """The etag check holds until the decision is stored: review items under the lock of their run, the others because the function that
    decides compares what the person read (`Part._seen`) again."""
    source = _source(req.task)
    with review.lock(ctx, req.task) if source is REVIEW else nullcontext():
        return _decide(ctx, source, req)


def _decide(ctx: Context, source: Source, req: DecisionIn) -> DecisionOut:
    shown = source.part(ctx, req.task, req.key)
    if req.etag != shown.etag:
        raise HTTPException(409, STALE)
    button = next((b for b in shown.buttons if b.verb == req.verb), None)
    if button is None:
        raise HTTPException(403, shown.note) if shown.note else HTTPException(422, "Not possible here")
    if button.reason and not req.reason.strip():
        raise HTTPException(422, "Write a reason")
    out = source.decide(ctx, req, shown)
    if source.reopen is not None:
        records.log(ctx, req, shown, shown._seen["workspace"], out)
    return out


def reopen(ctx: Context, task: str, key: str, at: str | None = None) -> None:
    source = _source(task)
    if source is REVIEW:
        review.reopen(ctx, task, key, at)
    elif source.reopen is None:
        raise used_elsewhere(_find_returned(ctx, task).workspace)
    else:
        logged = records.own_decision(ctx, task, key, at)
        source.reopen(ctx, logged)
        records.drop_log(ctx, logged)


def withdraw(ctx: Context, task: str) -> None:
    source = _source(task)
    if source.withdraw is None:
        raise used_elsewhere(source.detail(ctx, task).workspace)
    source.withdraw(ctx, task)


# --- Sent back parts ---------------------------------------------------------------------------------------------


def _returned(ctx: Context) -> list[records.Returned]:
    """The parts that were sent back to the viewer, not read yet and still as they were."""
    stored = records.returned(ctx)
    read = {k for k, r in stored.items() if ctx.principal.user_id in r.read_by}
    states = data_state.still_returned(ctx, read)  # the Data Hub keeps these itself
    mine = {k: r for k, r in stored.items() if ctx.principal.user_id in r.to and k not in read}
    if not mine:
        return states
    answers = rfp_answers.contents(ctx)
    return [*states, *steward.still_returned(ctx, mine), *(r for k, r in mine.items() if k in answers and records.is_out(r, answers[k]))]


def _find_returned(ctx: Context, task: str) -> records.Returned:
    record = next((r for r in _returned(ctx) if r.id == task), None)
    if record is None:
        raise not_found()
    return record


def _returned_detail(ctx: Context, task: str) -> TaskDetail:
    record = _find_returned(ctx, task)
    return single(others.returned_task(record), record.title)


def _read(ctx: Context, req: DecisionIn) -> DecisionOut:
    records.mark_read(ctx, _find_returned(ctx, req.task))
    return DecisionOut(label="Read", reopen=False)
