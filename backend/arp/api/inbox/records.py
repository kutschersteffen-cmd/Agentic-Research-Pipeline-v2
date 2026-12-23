"""What the Inbox stores itself, all in `app_documents`: parts sent back to their author, failed runs somebody dismissed, and the decisions
that no other table keeps by person. Review items are not in here: `review_decisions` has them."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime

from fastapi import HTTPException
from pydantic import BaseModel

from arp.api.auth import load_users
from arp.api.inbox.model import SINGLE, STALE, Context, DecisionIn, DecisionOut, DoneRow, Part, Workspace, used_elsewhere
from arp.core.errors import NotConfigured
from arp.db.json_document_repo import JsonDocumentRepo
from arp.review.decide import NOT_YOURS


def record_key(task: str, key: str) -> str:
    return f"{task}|{key}"


def _repo(ctx: Context, name: str) -> JsonDocumentRepo:
    return JsonDocumentRepo(ctx.dsn, name)


# --- Sent back ---------------------------------------------------------------------------------------------------


class Returned(BaseModel):
    """A part somebody sent back. `content` is what it said then: the part stays out of the lists while it still says that."""

    task: str
    key: str
    title: str
    workspace: Workspace
    href: str
    reason: str
    by: str
    to: list[str]
    at: datetime
    content: str
    left_queue: bool  # its source gave it up (a rejected override): the record outlives the item
    read_by: list[str] = []

    @property
    def id(self) -> str:
        """The id of the task its authors get."""
        return "returned:" + hashlib.sha256(record_key(self.task, self.key).encode()).hexdigest()[:16]


def returned(ctx: Context) -> dict[str, Returned]:
    return {k: Returned.model_validate(v) for k, v in _repo(ctx, "inbox_returned").list_items()}


def drafts_sent_back(dsn: str, drafts: list[dict]) -> dict[str, dict]:
    """Draft id -> who sent the letter back in the Inbox and why, while it waits for its author with the same words."""
    keys = {record_key(f"steward:outreach_draft:{d['draft_id']}", SINGLE): d for d in drafts if d["status"] == "draft"}
    records = {k: Returned.model_validate(v) for k, v in JsonDocumentRepo(dsn, "inbox_returned").get_many(list(keys)).items()}
    return {keys[k]["draft_id"]: {"reason": r.reason, "by": r.by} for k, r in records.items() if is_out(r, keys[k]["text"])}


def is_out(record: Returned | None, content: str) -> bool:
    """Whether a part that waits is with its author: it was sent back and says the same as then."""
    return record is not None and not record.left_queue and record.content == content


def send_back(ctx: Context, req: DecisionIn, part: Part, *, workspace: Workspace, authors: list[str | None], content: str, left_queue: bool = False) -> None:
    record = Returned(
        task=req.task, key=req.key, title=part.title, workspace=workspace, href=part.href, reason=req.reason.strip(), by=ctx.principal.user_id,
        to=_known(ctx, authors) or [ctx.principal.user_id], at=datetime.now(UTC), content=content, left_queue=left_queue,
    )
    _repo(ctx, "inbox_returned").put(record_key(req.task, req.key), record.model_dump(mode="json"))


def _known(ctx: Context, authors: list[str | None]) -> list[str]:
    """The authors who can sign in: an imported name or the engine would never read the task."""
    try:
        users = {u.user_id for u in load_users(ctx.settings.users_file).values()}
    except NotConfigured:
        users = set()
    return sorted({a for a in authors if a and a in users | {ctx.principal.user_id}})


def mark_read(ctx: Context, record: Returned) -> None:
    def read(body: dict | None) -> dict:
        now = Returned.model_validate(body or record)
        return now.model_copy(update={"read_by": [*now.read_by, ctx.principal.user_id]}).model_dump(mode="json")

    _repo(ctx, "inbox_returned").update(record_key(record.task, record.key), read)


def sent_back_by_viewer(ctx: Context, logged: Logged) -> Returned:
    """The record of the viewer's own send back; 409 when it ended or somebody sent the part back again since."""
    record = returned(ctx).get(record_key(logged.row.task, logged.row.key))
    if record is None or record.by != ctx.principal.user_id:
        raise used_elsewhere(logged.row.workspace)
    return record


def end_send_back(dsn: str, task: str, key: str = SINGLE) -> None:
    """The part goes on (a new override or release, or the send back was taken back): its authors have nothing to read any more."""
    JsonDocumentRepo(dsn, "inbox_returned").delete(record_key(task, key))


# --- Dismissed runs ----------------------------------------------------------------------------------------------


def dismissed(ctx: Context) -> dict[str, dict]:
    return dict(_repo(ctx, "inbox_dismissed").list_items())


def dismiss(ctx: Context, run_id: str, start: str) -> None:
    """`start` names the attempt that failed: a run that was started again and failed again is listed again."""
    _repo(ctx, "inbox_dismissed").put(run_id, {"by": ctx.principal.user_id, "at": datetime.now(UTC).isoformat(), "start": start})


def undismiss(ctx: Context, run_id: str) -> None:
    _repo(ctx, "inbox_dismissed").delete(run_id)


# --- Decisions ---------------------------------------------------------------------------------------------------


class Logged(BaseModel):
    """The last decision taken in the Inbox on one part. `before`: what a reopen needs to put it back."""

    row: DoneRow
    by: str
    before: dict = {}


def log(ctx: Context, req: DecisionIn, part: Part, workspace: Workspace, out: DecisionOut) -> None:
    out.at = datetime.now(UTC).isoformat()
    note = None if out.reopen else used_elsewhere(workspace).detail
    row = DoneRow(task=req.task, key=req.key, title=part.title, workspace=workspace, label=out.label, reason=req.reason.strip(),
                  at=out.at, reopen=out.reopen, note=note)  # fmt: skip
    _repo(ctx, "inbox_decisions").put(record_key(req.task, req.key), Logged(row=row, by=ctx.principal.user_id, before=out._before).model_dump(mode="json"))


def own_decision(ctx: Context, task: str, key: str, at: str | None) -> Logged:
    """The last decision taken in the Inbox on the part, which must be the one of `at`, where given, and the viewer's own."""
    body = _repo(ctx, "inbox_decisions").get(record_key(task, key))
    logged = Logged.model_validate(body) if body else None
    if at is not None and (logged is None or at != logged.row.at):
        raise HTTPException(409, STALE)
    if logged is None or logged.by != ctx.principal.user_id:
        raise HTTPException(403, NOT_YOURS)
    return logged


def drop_log(ctx: Context, logged: Logged) -> None:
    _repo(ctx, "inbox_decisions").delete(record_key(logged.row.task, logged.row.key))


def own_log(ctx: Context) -> list[DoneRow]:
    return [Logged.model_validate(v).row for _, v in _repo(ctx, "inbox_decisions").list_items(by=ctx.principal.user_id)]
