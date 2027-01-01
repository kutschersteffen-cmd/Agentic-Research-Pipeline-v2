"""RFP answers as Inbox tasks: one task per project, one part per drafted or edited answer."""

from __future__ import annotations

from collections import defaultdict

from sqlalchemy import select

from arp.api.inbox import records
from arp.api.inbox.model import (
    ALONE,
    Button,
    Context,
    DecisionIn,
    DecisionOut,
    OpenTask,
    Part,
    PartFact,
    Place,
    Quote,
    Section,
    TaskDetail,
    TaskPart,
    for_viewer,
    not_found,
    place_for,
    seal,
    used_elsewhere,
    words,
)
from arp.api.routers import rfp
from arp.db import models as m
from arp.db.session import transaction
from arp.rfp import figures as figs
from arp.rfp import store as rfp_store
from arp.rfp.text import APPROVED, DRAFTED, EDITED
from arp.schemas.rfp import RfpApproveIn, RfpProjectOut, RfpQuestionOut, RfpSourceOut

FLAG = {
    "check figure": "Check the figures", "stale source": "The source is past its review date", "disclosure wording": "Check the disclosure wording",
    "similar question": "Check that the similar question means the same", "several answers": "Several approved answers fit. Check that this is the right one",
    "simulated figures": "Simulated figures seen", "withdrawn case study": "Withdrawn case study: text checked",
}


def _place(ctx: Context, last_editor: str | None) -> Place:
    return place_for(ctx.principal, authors=[last_editor])


def _open_answers(ctx: Context) -> dict[m.RfpProject, list[m.RfpQuestion]]:
    with transaction(ctx.dsn) as s:
        rows = s.execute(
            select(m.RfpProject, m.RfpQuestion).join(m.RfpQuestion, m.RfpQuestion.project_id == m.RfpProject.id)
            .where(m.RfpQuestion.status.in_((DRAFTED, EDITED)), m.RfpQuestion.answer.regexp_match(r"\S")).order_by(m.RfpProject.id, m.RfpQuestion.position)
        ).all()
        s.expunge_all()
    out = defaultdict(list)
    for project, question in rows:
        out[project].append(question)
    return out


def task_id(project_id: int) -> str:
    return f"rfp:{project_id}"


def contents(ctx: Context) -> dict[str, str]:
    """Record key -> answer of every answer that waits for an approval."""
    return {records.record_key(task_id(p.id), str(q.id)): q.answer for p, questions in _open_answers(ctx).items() for q in questions}


def tasks(ctx: Context) -> list[OpenTask]:
    returned, out = records.returned(ctx), []
    for project, questions in _open_answers(ctx).items():
        id_ = task_id(project.id)
        places = [_place(ctx, q.last_editor) for q in questions if not records.is_out(returned.get(records.record_key(id_, str(q.id))), q.answer)]
        if places:
            out.append(OpenTask(
                id=id_, title=f"RFP of {project.investor}", workspace="Agent ARP", unit=("answer", "answers"), due=project.due_date,
                why=ALONE if ctx.principal.approves_own else "A second person approves each answer",
                since=project.created_at, places=places, href=f"#/agent?mode=rfp&project={project.id}",
            ))
    return out


def _project(task: str) -> RfpProjectOut:
    id_ = task.removeprefix("rfp:")
    if not id_.isdigit():
        raise not_found()
    return rfp.get_project(int(id_))


def _status(ctx: Context, q: RfpQuestionOut, returned: records.Returned | None) -> tuple[str, str | None]:
    if q.status == APPROVED:
        return "done", "Approved"
    if records.is_out(returned, q.answer):
        return "done", "Sent back"
    return "waiting" if _place(ctx, q.last_editor).waiting else "open", None


def _parts(project: RfpProjectOut) -> list[RfpQuestionOut]:
    return [q for q in project.questions if q.status in (DRAFTED, EDITED, APPROVED) and q.answer.strip()]


def detail(ctx: Context, task: str) -> TaskDetail:
    project, returned = _project(task), records.returned(ctx)
    parts = []
    for q in _parts(project):
        status, label = _status(ctx, q, returned.get(records.record_key(task, str(q.id))))
        parts.append(TaskPart(key=str(q.id), cells=[q.question], status=status, label=label))
    return TaskDetail(id=task, title=f"RFP of {project.investor}", workspace="Agent ARP", unit=("answer", "answers"), columns=["Item"],
                      parts=parts, href=f"#/agent?mode=rfp&project={project.id}")  # fmt: skip


def _question(task: str, key: str) -> tuple[int, RfpQuestionOut]:
    project = _project(task)
    question = next((q for q in _parts(project) if str(q.id) == key), None)
    if question is None:
        raise not_found()
    return project.id, question


def _name(s: RfpSourceOut) -> str:
    """What a source is called: a figure by its chip text and its day, a case study by its title."""
    if s.kind == "case_study":
        return f"Case study {s.title}"
    return figs.inbox_text(s.model_dump(), rfp_store.today()) if s.kind == "figure" else s.title or s.source or s.file or ""


def _quote(s: RfpSourceOut, name: str) -> Quote:
    src = f"/api/rfp/documents/{s.document_id}/file" if s.document_id is not None else None
    return Quote(text=s.quote, place=f"Page {s.page}" if s.page else name, src=src, title=name, page=s.page)


def _quotes(answer: str, sources: list[RfpSourceOut], names: list[str]) -> list[Quote]:
    """What each source says. A quote that only repeats the answer is left out, unless its document can be opened at it."""
    return [_quote(s, name) for s, name in zip(sources, names, strict=True)
            if s.quote.strip() and (s.document_id is not None or s.quote.strip() != answer.strip())]  # fmt: skip


def part(ctx: Context, task: str, key: str) -> Part:
    project_id, q = _question(task, key)
    status, _ = _status(ctx, q, records.returned(ctx).get(records.record_key(task, key)))
    names = [_name(s) for s in q.sources]
    sections = [Section(title="Answer", lines=q.answer.splitlines())]
    sections += [Section(title="Source", lines=list(dict.fromkeys(n for n in names if n)))] if any(names) else []
    sections += [Section(title="Check before you approve", lines=[FLAG.get(f, words(f)) for f in q.flags])] if q.flags else []
    body = Part(
        title=q.question, sections=sections, href=f"#/agent?mode=rfp&project={project_id}",
        facts=[PartFact(label="Last edited by", value=q.last_editor)] if q.last_editor else [],
        quotes=_quotes(q.answer, q.sources, names),
        buttons=[] if status == "done" else [Button(verb="approve", label="Approve"), Button(verb="send_back", label="Send back", reason=True)],
    )
    return seal(body if status == "done" else for_viewer(body, _place(ctx, q.last_editor)), q.status, status, q.last_editor,
                workspace="Agent ARP", project_id=project_id, question=q)  # fmt: skip


def decide(ctx: Context, req: DecisionIn, shown: Part) -> DecisionOut:
    project_id, q = shown._seen["project_id"], shown._seen["question"]
    if req.verb == "send_back":
        records.send_back(ctx, req, shown, workspace="Agent ARP", authors=[q.last_editor], content=q.answer)
        return DecisionOut(label="Sent back", reopen=True)
    before = rfp.before_approval(project_id, q.id)
    rfp.approve(project_id, q.id, RfpApproveIn(confirmed_flags=q.flags, seen_answer=q.answer), ctx.principal)
    out = DecisionOut(label="Approved", reopen=True)
    out._before = before
    return out


def reopen(ctx: Context, logged: records.Logged) -> None:
    task, key = logged.row.task, logged.row.key
    if logged.row.label == "Sent back":
        records.sent_back_by_viewer(ctx, logged)
        records.end_send_back(ctx.dsn, task, key)
    elif not rfp.take_back_approval(int(task.removeprefix("rfp:")), int(key), logged.before, ctx.principal.user_id):
        raise used_elsewhere("Agent ARP")
