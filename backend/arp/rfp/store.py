"""The RFP tables: library import, the detect-and-fill run, auto-fill, and the project as the API returns it."""

from __future__ import annotations

import asyncio
import logging
from datetime import date

from sqlalchemy import select, update

from arp.core.auth import needs_second_person
from arp.db import models as m
from arp.db.session import transaction
from arp.job_runtime.job_manager import JobManager
from arp.platform.llm.base import LLMClient
from arp.rfp import case_studies as cases
from arp.rfp import figures as figs
from arp.rfp.compare import compare
from arp.rfp.detect import Known, find_questions, known_questions
from arp.rfp.documents import active as active_documents
from arp.rfp.draft import APPROVED, DRAFTED, NO_SOURCE, STALE_SOURCE, Draft, Entry, draft_answer, fact_check, flags_for
from arp.rfp.library import extract_pairs
from arp.rfp.locations import Layout
from arp.rfp.match import SAME, SIMILAR, Match, Matcher
from arp.rfp.stewardship_bridge import LIVE_STEWARDSHIP_TITLE, cites_live
from arp.rfp.text import CHECK_FIGURE, LEFT_BLANK, SEVERAL_ANSWERS, SIMILAR_QUESTION, has_figures, normalise, plus_12_months
from arp.schemas.rfp import (
    RfpFigureRow,
    RfpLibraryEntryOut,
    RfpProjectOut,
    RfpProjectSummary,
    RfpQuestionOut,
    RfpRange,
    RfpSourceOut,
)
from arp.storage.factories import get_run_store

logger = logging.getLogger(__name__)
KNOWN_STEP_SECONDS = 5  # the upload waits this long for the questions found by code; later, the job does everything


def today() -> date:
    return date.today()


def source_label(e: m.RfpLibraryEntry) -> str:
    if e.source_file:
        return f"{e.source_file} {e.source_location or ''}".strip()
    if e.source_project_id is not None:
        return f"project {e.source_project_id}"
    return f"written by {e.written_by}"


def entry_out(e: m.RfpLibraryEntry) -> RfpLibraryEntryOut:
    return RfpLibraryEntryOut(
        id=e.id, question=e.question, answer=e.answer, tags=e.tags, source=source_label(e), source_file=e.source_file,
        source_location=e.source_location, source_project_id=e.source_project_id, written_by=e.written_by,
        approved_on=e.approved_on, review_by=e.review_by, owner=e.owner, has_figures=e.has_figures, status=e.status,
    )


async def import_library(files: list[tuple[str, bytes]], llm: LLMClient) -> tuple[int, list[str]]:
    """(entries imported, questions of the dropped pairs) for (file name, bytes) of .docx/.xlsx files."""
    imported, dropped = 0, []
    for name, data in files:
        pairs, lost = await extract_pairs(data, "." + name.rsplit(".", 1)[-1], llm, today=today())
        dropped += lost
        with transaction() as s:
            s.add_all(
                m.RfpLibraryEntry(question=p.question, answer=p.answer, tags=[], source_file=name, source_location=p.location,
                                  approved_on=p.approved_on, review_by=p.review_by, has_figures=has_figures(p.answer),
                                  status="active")
                for p in pairs
            )
        imported += len(pairs)
    return imported, dropped


def _active_entries(s) -> list[Entry]:
    rows = s.scalars(select(m.RfpLibraryEntry).where(m.RfpLibraryEntry.status == "active").order_by(m.RfpLibraryEntry.id))
    return [Entry(e.id, e.question, e.answer, e.review_by, e.approved_on) for e in rows]


def source_flags(s, sources: list[dict], answer: str) -> list[str]:
    """`check figure` by part 1's rule; `stale source` when a cited entry or document is past its review-by date or a
    cited document is retired; `simulated figures` when a figure source is simulated."""
    entry_ids = [src["entry_id"] for src in sources if src.get("entry_id") is not None]
    doc_ids = [src["document_id"] for src in sources if src.get("document_id") is not None]
    review_bys = list(s.scalars(select(m.RfpLibraryEntry.review_by).where(m.RfpLibraryEntry.id.in_(entry_ids)))) if entry_ids else []
    docs = list(s.scalars(select(m.RfpReferenceDocument).where(m.RfpReferenceDocument.id.in_(doc_ids)))) if doc_ids else []
    flags = flags_for(answer, review_bys + [d.review_by for d in docs], today())
    if any(d.status == "retired" for d in docs) and STALE_SOURCE not in flags:
        flags.append(STALE_SOURCE)
    if figs.simulated_in(sources):  # worked out from the stored sources, so an edit keeps it
        flags.append(figs.SIMULATED_FIGURES)
    if cases.withdrawn_in(sources):
        flags.append(cases.WITHDRAWN_FLAG)
    return flags


def set_run_status(project_id: int, run_status: str, **values) -> None:
    with transaction() as s:
        s.execute(update(m.RfpProject).where(m.RfpProject.id == project_id).values(run_status=run_status, **values))


def drafted_from(s, match: Match) -> dict:
    """The question fields of an answer copied by code from the entry `match` found."""
    e = match.entry
    sources = [{"entry_id": e.id, "quote": e.answer, "match": match.kind, **({"checked": False} if match.kind == SIMILAR else {})}]
    flags = source_flags(s, sources, e.answer)
    flags += [SEVERAL_ANSWERS] * match.several + [SIMILAR_QUESTION] * (match.kind == SIMILAR)
    return dict(status=DRAFTED, answer=e.answer, sources=sources, flags=flags, base_entry_id=e.id, document_priority=0)


async def known_for_upload(data: bytes, suffix: str) -> list[Known] | None:
    """The questions the code finds by matching, or None when the step failed or took longer than KNOWN_STEP_SECONDS
    (the job then does everything)."""
    with transaction() as s:
        entries = _active_entries(s)
    try:
        return await asyncio.wait_for(asyncio.to_thread(lambda: known_questions(Layout(data, suffix), entries)), KNOWN_STEP_SECONDS)
    except Exception:  # noqa: BLE001 - a file the step cannot read is the job's to report
        return None


def add_known(s, project_id: int, found: list[Known]) -> None:
    s.add_all(m.RfpQuestion(project_id=project_id, position=i, location=k.location, answer_location=k.answer_location,
                            question=k.question, **drafted_from(s, k.match))
              for i, k in enumerate(found))


def _of_project(project_id: int, status: str, only_ids: set[int] | None):
    """The select of the project's questions with `status`, only `only_ids` when given."""
    query = select(m.RfpQuestion).where(m.RfpQuestion.project_id == project_id, m.RfpQuestion.status == status)
    return query if only_ids is None else query.where(m.RfpQuestion.id.in_(only_ids))


def fill_same(s, project_id: int, entries: list[Entry], only_ids: set[int] | None = None) -> None:
    """A `no source` question whose text equals an active entry's gets that entry's answer, without a model."""
    matcher = Matcher(entries)
    # FOR UPDATE: a person's edit saved while this runs waits for it and then wins, or is read here as no longer `no source`
    for q in s.scalars(_of_project(project_id, NO_SOURCE, only_ids).with_for_update()):
        match = matcher.match(q.question, similar=False)
        if match is not None:
            for name, value in drafted_from(s, match).items():
                setattr(q, name, value)


def _write_if_unchanged(qid: int, read: tuple[str, list[str]], **values) -> None:
    """Writes only when the question is still the drafted answer with the flags the caller read."""
    with transaction() as s:
        q = s.get(m.RfpQuestion, qid, with_for_update=True)
        if q is not None and q.status == DRAFTED and (q.answer, q.flags) == read:
            for name, value in values.items():
                setattr(q, name, value)


async def check_similar(project_id: int, verifier: LLMClient, limit: asyncio.Semaphore, only_ids: set[int] | None = None) -> None:
    """The second model checks each drafted answer copied for a similar question. Nothing found: the flag goes. Something
    found: the answer is cleared and the question is drafted as any other. A model error leaves it as it is."""
    with transaction() as s:
        todo = [(q.id, q.question, q.answer, list(q.flags), list(q.sources))
                for q in s.scalars(_of_project(project_id, DRAFTED, only_ids).order_by(m.RfpQuestion.position))
                if SIMILAR_QUESTION in q.flags and q.sources]

    async def one(qid: int, question: str, answer: str, flags: list[str], sources: list[dict]) -> None:
        try:
            async with limit:
                found = await fact_check(verifier, question, [f"[E{sources[0]['entry_id']}] {answer}"], answer)
        except Exception:  # noqa: BLE001 - the answer and its flag stay
            return
        if found.unsupported or found.unanswered:
            _write_if_unchanged(qid, (answer, flags), status=NO_SOURCE, answer="", sources=[], flags=[], base_entry_id=None,
                                document_priority=None)
        else:
            _write_if_unchanged(qid, (answer, flags), flags=[f for f in flags if f != SIMILAR_QUESTION],
                                sources=[{**sources[0], "checked": True}])

    await asyncio.gather(*(one(*row) for row in todo))


class RunNotes:
    """What the RFP job keeps in the parameters of its run: `finding_done`, `not_checked` (ranges of the file the model has
    not read) and `open_ids` (questions this run has not finished). Without a run store nothing is kept."""

    def __init__(self, run_store=None, run_id: str | None = None) -> None:
        self.run_store, self.run_id = run_store, run_id

    def get(self) -> dict:
        manifest = self.run_store.load_manifest(self.run_id) if self.run_store is not None and self.run_id else None
        return manifest.params if manifest is not None else {}

    def update(self, change) -> None:
        if self.run_store is not None and self.run_id:
            JobManager(self.run_store)._update(self.run_id, lambda manifest: change(manifest.params))

    def open(self, ids: list[int]) -> None:
        self.update(lambda params: params.__setitem__("open_ids", ids))

    def finished(self, qid: int) -> None:
        self.update(lambda params: params["open_ids"].remove(qid) if qid in params.get("open_ids", []) else None)


def _store_draft(qid: int, d: Draft) -> None:
    """One answer, in its own transaction, as soon as it is ready."""
    with transaction() as s:
        # WHERE status: a colleague may have edited the question while its draft was being written
        s.execute(update(m.RfpQuestion).where(m.RfpQuestion.id == qid, m.RfpQuestion.status == NO_SOURCE)
                  # flags again here: a cited document may have been retired while the draft was written
                  .values(status=d.status, answer=d.answer, sources=d.sources,
                          flags=source_flags(s, d.sources, d.answer) if d.sources else d.flags,
                          base_entry_id=d.base_entry_id, document_priority=d.document_priority))


async def autofill(project_id: int, llm: LLMClient, verifier: LLMClient, settings=None, *,
                   holdings: bool = False, only_ids: set[int] | None = None, notes: RunNotes | None = None) -> None:
    """Fills `no source` questions from identical library questions by code, checks the answers copied for similar
    ones, then drafts every `no source` question again from the active library and reference documents, each answer
    stored when it is ready; never touches edited, approved, left blank. A question whose draft fails stays `no source`;
    when every draft fails the error is raised, so the run ends `failed`.
    `only_ids`: only these questions. `holdings`: the person who started the run may see holdings, so figures of them are offered."""
    notes = notes or RunNotes()
    limit = asyncio.Semaphore(settings.rfp_max_concurrent_llm_calls if settings is not None else 4)
    with transaction() as s:
        entries = _active_entries(s)
        fill_same(s, project_id, entries, only_ids)
    await check_similar(project_id, verifier, limit, only_ids)
    with transaction() as s:
        docs = active_documents(s)
        todo = [(q.id, q.question) for q in s.scalars(_of_project(project_id, NO_SOURCE, only_ids).order_by(m.RfpQuestion.position))]
    notes.open([qid for qid, _ in todo])
    day = today()
    offer = figs.offerer(day, holdings)
    errors: list[Exception] = []

    async def one(qid: int, question: str) -> None:
        try:
            async with limit:
                d = await draft_answer(question, entries, llm, verifier, today=day, settings=settings, documents=docs,
                                       figures=await asyncio.to_thread(offer, question, ()),
                                       case_studies=await asyncio.to_thread(cases.offer, question))
            _store_draft(qid, d)
        except Exception as exc:  # noqa: BLE001 - this question stays `no source`, the others go on
            logger.exception("RFP question %s could not be drafted", qid)
            errors.append(exc)
        finally:
            notes.finished(qid)

    try:
        await asyncio.gather(*(one(qid, question) for qid, question in todo))
    finally:
        notes.open([])
    if todo and len(errors) == len(todo):  # an expired key must not look like an empty library
        raise errors[0]


def run_params(run_store, run_id: str | None) -> dict:
    return RunNotes(run_store, run_id).get()


async def detect_and_fill(project_id: int, data: bytes, suffix: str, llm: LLMClient, verifier: LLMClient,
                          settings=None, *, holdings: bool = False, only_new: bool = False,
                          notes: RunNotes | None = None) -> None:
    """Finds the questions the file still holds (the ranges not read before, else the whole file), then drafts. `only_new`:
    only the questions this step adds. Batches that fail twice stay in `not_checked` and the run still ends `done`."""
    notes = notes or RunNotes()
    try:
        layout = Layout(data, suffix)
        with transaction() as s:
            taken = {loc for q in questions_of(s, project_id) for loc in (q.location, q.answer_location)}
        ranges = [(r["first"], r["last"]) for r in notes.get().get("not_checked", [])] or None
        limit = asyncio.Semaphore(settings.rfp_max_concurrent_llm_calls if settings is not None else 4)
        found = await find_questions(layout, llm, taken, ranges=ranges, limit=limit)
        with transaction() as s:
            have = {q.location for q in questions_of(s, project_id)}
            added = [m.RfpQuestion(project_id=project_id, position=0, location=d.location, answer_location=d.answer_location,
                                   question=d.question, answer="", status=NO_SOURCE, flags=[], sources=[])
                     for d in found.questions if d.location not in have]
            s.add_all(added)
            s.flush()
            for i, q in enumerate(sorted(questions_of(s, project_id), key=lambda q: layout.order.get(q.location, 0))):
                q.position = i
            added_ids = {q.id for q in added}
        notes.update(lambda params: params.update(finding_done=not found.not_read,
                                                  not_checked=[{"first": a, "last": b} for a, b in found.not_read]))
        set_run_status(project_id, "drafting", not_located=found.not_located)
        await autofill(project_id, llm, verifier, settings, holdings=holdings,
                       only_ids=added_ids if only_new else None, notes=notes)
        set_run_status(project_id, "done")
    except Exception:
        set_run_status(project_id, "failed")
        raise


def is_unchanged(q: m.RfpQuestion, base: m.RfpLibraryEntry | None) -> bool:
    """An unchanged copy of an active entry's answer that code matched (or whose similar question the check passed),
    with no flag but `check figure`: what "approve all unchanged" may approve."""
    src = q.sources[0] if len(q.sources) == 1 else {}
    return (q.status == DRAFTED and base is not None and base.status == "active" and q.answer == base.answer
            and src.get("entry_id") == base.id and (src.get("match") == SAME or (src.get("match") == SIMILAR and src.get("checked") is True))
            and set(q.flags) <= {CHECK_FIGURE})


def library_match(s, q: m.RfpQuestion) -> m.RfpLibraryEntry | None:
    """The active library entry with the question and answer of `q`, the newest approval of several."""
    same = [e for e in s.scalars(select(m.RfpLibraryEntry).where(m.RfpLibraryEntry.answer == q.answer, m.RfpLibraryEntry.status == "active"))
            if normalise(e.question) == normalise(q.question)]
    return max(same, key=lambda e: (e.approved_on, e.id)) if same else None


def is_dated(src: dict) -> bool:
    """A source that is true on one day: figures, and the old live evidence."""
    return figs.is_figure(src) or cites_live([src]) or cases.is_case_study(src)


def not_library(sources: list[dict]) -> bool:
    """An answer with such a source never becomes a library entry."""
    return any(is_dated(src) for src in sources)


def approve_question(s, project_id: int, q: m.RfpQuestion, user_id: str) -> None:
    """Approves a drafted or edited answer. It is a library entry: an active entry with the same question and answer is
    renewed (approved today, review in 12 months, this approver as owner), otherwise a new entry is added. An answer with live
    figures is no library entry: they are true on the day it was drafted, not for the next 12 months. The approver is kept on
    its figures, so only that person can take the approval back in the Inbox."""
    q.status = APPROVED
    if not_library(q.sources):
        q.sources = [{**src, "approved_by": user_id} if is_dated(src) else src for src in q.sources]
        return
    day = today()
    if (e := library_match(s, q)) is not None:
        e.approved_on, e.review_by, e.owner = day, plus_12_months(day), user_id
        return
    s.add(m.RfpLibraryEntry(
        question=q.question, answer=q.answer, tags=[], source_project_id=project_id if q.sources else None,
        written_by=None if q.sources else q.last_editor, approved_on=day, review_by=plus_12_months(day),
        owner=user_id, has_figures=has_figures(q.answer), status="active",
    ))


def approve_unchanged(s, project_id: int, question_ids: list[int], confirm_figures: bool, user_id: str, approves_own: bool = False) -> tuple[int, int]:
    """(approved, skipped): each question is locked and checked again; the others of `question_ids` are skipped."""
    ids = sorted(set(question_ids))
    rows = list(s.scalars(select(m.RfpQuestion).where(m.RfpQuestion.project_id == project_id, m.RfpQuestion.id.in_(ids))
                          .order_by(m.RfpQuestion.id).with_for_update())) if ids else []
    bases = {e.id: e for e in s.scalars(select(m.RfpLibraryEntry).where(
        m.RfpLibraryEntry.id.in_({q.base_entry_id for q in rows} - {None})))} if rows else {}
    approved = 0
    for q in rows:
        if is_unchanged(q, bases.get(q.base_entry_id)) and not cases.gone(q.sources) and not needs_second_person(user_id, [q.last_editor], approves_own) and (confirm_figures or not q.flags):
            approve_question(s, project_id, q, user_id)
            approved += 1
    return approved, len(ids) - approved


def _summary(p: m.RfpProject, questions: list[m.RfpQuestion]) -> dict:
    return dict(id=p.id, investor=p.investor, due_date=p.due_date, filename=p.filename, run_status=p.run_status,
                not_located=p.not_located, question_count=len(questions),
                approved_count=sum(q.status == APPROVED for q in questions),
                decided_count=sum(q.status in (APPROVED, LEFT_BLANK) for q in questions))


def questions_of(s, project_id: int) -> list[m.RfpQuestion]:
    return list(s.scalars(select(m.RfpQuestion).where(m.RfpQuestion.project_id == project_id).order_by(m.RfpQuestion.position)))


def project_summaries(s) -> list[RfpProjectSummary]:
    return [RfpProjectSummary(**_summary(p, questions_of(s, p.id)))
            for p in s.scalars(select(m.RfpProject).order_by(m.RfpProject.id.desc()))]


def project_out(s, p: m.RfpProject) -> RfpProjectOut:
    # before the questions: an answer is stored first and leaves `open_ids` after, so a question missing there has its answer below
    params = run_params(get_run_store(), p.run_id)
    questions = questions_of(s, p.id)
    ids = ({src.get("entry_id") for q in questions for src in q.sources} | {q.base_entry_id for q in questions}) - {None}
    doc_ids = {src.get("document_id") for q in questions for src in q.sources} - {None}
    # whatever their status: a retired base entry still compares
    entries = {e.id: e for e in s.scalars(select(m.RfpLibraryEntry).where(m.RfpLibraryEntry.id.in_(ids)))} if ids else {}
    docs = {d.id: d for d in s.scalars(select(m.RfpReferenceDocument).where(m.RfpReferenceDocument.id.in_(doc_ids)))} \
        if doc_ids else {}

    def source(src: dict) -> RfpSourceOut:
        if figs.is_figure(src):
            return RfpSourceOut(kind="figure", file=None, quote="", figure=src["figure"], year=src["year"], label=src["label"],
                                value=src["value"], of=src.get("of"), as_of=src["as_of"], simulated=src.get("simulated", False),
                                rows=[RfpFigureRow(**r) for r in src["rows"]])
        if cases.is_case_study(src):
            return RfpSourceOut(kind="case_study", file=None, quote=src["quote"], title=src["title"], issue_id=src["issue_id"],
                                company_id=src.get("company_id"), slot=src["slot"], released_at=src["released_at"],
                                withdrawn=bool(src.get("withdrawn")))
        if cites_live([src]):
            return RfpSourceOut(kind="document", title=LIVE_STEWARDSHIP_TITLE, file=None, quote=src["quote"])
        if src.get("document_id") is not None:
            d = docs[src["document_id"]]
            return RfpSourceOut(kind="document", document_id=d.id, title=d.title, file=d.filename, priority=d.priority,
                                quote=src["quote"], page=src.get("page"))
        e = entries[src["entry_id"]]
        return RfpSourceOut(kind="entry", entry_id=e.id, entry_question=e.question, quote=src["quote"],
                            source=source_label(e), file=e.source_file, location=e.source_location,
                            written_by=e.written_by)

    def question(q: m.RfpQuestion) -> RfpQuestionOut:
        base = entries.get(q.base_entry_id)
        segments, kept_share = compare(base.answer, q.answer) if base else ([], None)
        return RfpQuestionOut(id=q.id, location=q.location, answer_location=q.answer_location, question=q.question,
                              answer=q.answer, status=q.status, flags=q.flags, assignee=q.assignee,
                              last_editor=q.last_editor, sources=[source(src) for src in q.sources],
                              document_priority=q.document_priority, base_entry_id=q.base_entry_id,
                              kept_share=kept_share, segments=segments, unchanged=is_unchanged(q, base))

    open_ids = set(params.get("open_ids", []))
    return RfpProjectOut(**_summary(p, questions), questions=[question(q) for q in questions],
                         answered_count=sum(q.status != NO_SOURCE for q in questions),
                         open_count=sum(q.id in open_ids and q.status == NO_SOURCE for q in questions),
                         not_checked=[RfpRange(**r) for r in params.get("not_checked", [])])
