from __future__ import annotations

import asyncio
import hashlib
import mimetypes
from datetime import date
from pathlib import PurePath
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from sqlalchemy import select

from arp.api.auth import Principal, current_user, require_role
from arp.api.deps import blob_store_dep, get_llm_client, get_run_store, settings_dep
from arp.api.inline_file import inline_headers
from arp.api.run_scheduling import schedule_job
from arp.core.auth import needs_second_person
from arp.core.zip_guard import check_zip
from arp.db import models as m
from arp.db.session import transaction
from arp.domains.stewardiq import rfp_case_studies as stewardiq_cases
from arp.job_runtime.job_manager import JobManager
from arp.job_runtime.jobs import job_alive
from arp.platform.storage.document_blob_store import upload_or_fail
from arp.rfp import case_studies as cases
from arp.rfp import documents, store
from arp.rfp.draft import APPROVED, DRAFTED, EDITED, LEFT_BLANK
from arp.rfp.fill import FillRefused, fill
from arp.rfp.locations import SUFFIXES
from arp.rfp.text import has_figures, normalise, plus_12_months
from arp.schemas.rfp import (
    RfpAnswerIn,
    RfpApproveIn,
    RfpApproveUnchangedIn,
    RfpApproveUnchangedOut,
    RfpAssigneeIn,
    RfpAutofillIn,
    RfpCaseStudiesOut,
    RfpCaseStudyIn,
    RfpCaseStudyOut,
    RfpDocumentEdit,
    RfpDocumentOut,
    RfpEngagementOut,
    RfpLibraryEntryEdit,
    RfpLibraryEntryOut,
    RfpLibraryImportOut,
    RfpProjectOut,
    RfpProjectSummary,
)

router = APIRouter(prefix="/api/rfp", tags=["rfp"])
_approver = require_role("approver")
_analyst = require_role("analyst")
_MEDIA = {
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


def _suffix(name: str | None) -> str:
    suffix = PurePath(name or "").suffix.lower()
    if suffix not in SUFFIXES:
        raise HTTPException(400, f"{name or 'The file'} is not a .docx or .xlsx file.")
    return suffix


def _entry(s, entry_id: int) -> m.RfpLibraryEntry:
    e = s.get(m.RfpLibraryEntry, entry_id)
    if e is None:
        raise HTTPException(404, "Library entry not found")
    return e


def _project(s, project_id: int) -> m.RfpProject:
    p = s.get(m.RfpProject, project_id)
    if p is None:
        raise HTTPException(404, "RFP project not found")
    return p


def _question(s, project_id: int, qid: int, lock: bool = False) -> m.RfpQuestion:
    q = s.get(m.RfpQuestion, qid, with_for_update=lock)
    if q is None or q.project_id != project_id:
        raise HTTPException(404, "Question not found")
    return q


# --- library -----------------------------------------------------------------------------------


@router.get("/library", response_model=list[RfpLibraryEntryOut])
def list_library() -> list[RfpLibraryEntryOut]:
    with transaction() as s:
        return [store.entry_out(e) for e in s.scalars(select(m.RfpLibraryEntry).order_by(m.RfpLibraryEntry.id))]


@router.post("/library/import", response_model=RfpLibraryImportOut, dependencies=[Depends(_approver)])
async def import_library(files: list[UploadFile] = File(...), llm=Depends(get_llm_client),
                         settings=Depends(settings_dep)) -> RfpLibraryImportOut:
    loaded = []
    for f in files:
        _suffix(f.filename)
        data = await f.read(settings.max_upload_bytes + 1)
        if len(data) > settings.max_upload_bytes:
            raise HTTPException(413, f"File is larger than the {settings.max_upload_bytes // 1_000_000} MB upload limit.")
        check_zip(data)
        loaded.append((PurePath(f.filename).name, data))
    imported, dropped = await store.import_library(loaded, llm)
    return RfpLibraryImportOut(imported=imported, dropped=dropped)


@router.put("/library/{entry_id}", response_model=RfpLibraryEntryOut, dependencies=[Depends(_approver)])
def edit_library_entry(entry_id: int, body: RfpLibraryEntryEdit) -> RfpLibraryEntryOut:
    with transaction() as s:
        e = _entry(s, entry_id)
        for name, value in body.model_dump(exclude_unset=True).items():
            if value is not None or name == "owner":
                setattr(e, name, value)
        e.has_figures = has_figures(e.answer)
        return store.entry_out(e)


@router.post("/library/{entry_id}/retire", response_model=RfpLibraryEntryOut, dependencies=[Depends(_approver)])
def retire_library_entry(entry_id: int) -> RfpLibraryEntryOut:
    with transaction() as s:
        e = _entry(s, entry_id)
        e.status = "retired"
        return store.entry_out(e)


# --- reference documents ------------------------------------------------------------------------


def _document(s, document_id: int, lock: bool = False) -> m.RfpReferenceDocument:
    d = s.get(m.RfpReferenceDocument, document_id, with_for_update=lock)
    if d is None:
        raise HTTPException(404, "Reference document not found")
    return d


def _retire(s, d: m.RfpReferenceDocument) -> None:
    d.status = "retired"
    documents.flag_stale(s, d.id)


@router.get("/documents", response_model=list[RfpDocumentOut])
def list_documents() -> list[RfpDocumentOut]:
    with transaction() as s:
        return [documents.doc_out(d) for d in s.scalars(
            select(m.RfpReferenceDocument).order_by(m.RfpReferenceDocument.priority, m.RfpReferenceDocument.id))]


@router.post("/documents", response_model=RfpDocumentOut)
async def upload_document(
    file: UploadFile = File(...),
    title: str = Form(..., min_length=1),
    document_date: date = Form(...),
    priority: int = Form(1, ge=1),
    replaces: int | None = Form(None),
    user: Principal = Depends(_approver),
    blobs=Depends(blob_store_dep),
    settings=Depends(settings_dep),
) -> RfpDocumentOut:
    """Parses and stores a .pdf or .docx as `active`; with `replaces`, retires that document in the same transaction."""
    name = PurePath(file.filename or "").name
    data = await file.read(settings.max_upload_bytes + 1)  # the house upload limit, as in routers/documents.py
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(413, f"File is larger than the {settings.max_upload_bytes // 1_000_000} MB upload limit.")
    text, page_breaks = await asyncio.to_thread(documents.parse, name, data)  # 400 on a wrong type or a scan
    with transaction() as s:
        old = _document(s, replaces, lock=True) if replaces is not None else None  # 404 stores nothing
        key = hashlib.sha256(data).hexdigest()
        upload_or_fail(blobs, key, data)
        d = m.RfpReferenceDocument(title=title, filename=name, content_key=key, full_text=text, page_breaks=page_breaks,
                                   document_date=document_date, review_by=plus_12_months(document_date),
                                   priority=priority, status="active", uploaded_by=user.user_id)
        s.add(d)
        if old is not None:
            _retire(s, old)
        s.flush()
        return documents.doc_out(d)


@router.get("/documents/{document_id}/file", response_class=Response)
def get_document_file(document_id: int, blobs=Depends(blob_store_dep)) -> Response:
    """The uploaded file itself."""
    with transaction() as s:
        d = _document(s, document_id)
        name, key = d.filename, d.content_key
    if not blobs.exists(key):
        raise HTTPException(404, "ARP does not hold this document")
    media = mimetypes.guess_type(name)[0] or "application/octet-stream"
    return Response(blobs.get(key), media_type=media, headers=inline_headers(media))


@router.put("/documents/{document_id}", response_model=RfpDocumentOut, dependencies=[Depends(_approver)])
def edit_document(document_id: int, body: RfpDocumentEdit) -> RfpDocumentOut:
    with transaction() as s:
        d = _document(s, document_id)
        for name, value in body.model_dump(exclude_unset=True).items():
            if value is not None:  # a field left out (or null) stays as it is
                setattr(d, name, value)
        return documents.doc_out(d)


@router.post("/documents/{document_id}/retire", response_model=RfpDocumentOut, dependencies=[Depends(_approver)])
def retire_document(document_id: int) -> RfpDocumentOut:
    with transaction() as s:
        d = _document(s, document_id)
        _retire(s, d)
        return documents.doc_out(d)


# --- projects ----------------------------------------------------------------------------------


def _sees_holdings(user: Principal) -> bool:
    """Whether the person who starts a run may see holdings: only then is the share of financed emissions offered."""
    return "holdings_reader" in user.roles


@router.get("/projects", response_model=list[RfpProjectSummary])
def list_projects() -> list[RfpProjectSummary]:
    with transaction() as s:
        return store.project_summaries(s)


@router.post("/projects", response_model=RfpProjectOut)
async def create_project(
    file: UploadFile = File(...),
    investor: str = Form(..., min_length=1),
    due_date: date | None = Form(None),
    include_live_stewardship: bool = Form(False, deprecated=True),  # ignored: figures are offered by the words of the question
    user: Principal = Depends(current_user),
    blobs=Depends(blob_store_dep),
    settings=Depends(settings_dep),
    run_store=Depends(get_run_store),
) -> RfpProjectOut:
    """Stores the investor's file unchanged and starts finding and auto-filling its questions in the background."""
    del include_live_stewardship  # deprecated and ignored
    _suffix(file.filename)  # 400 for a file that is not .docx or .xlsx
    data = await file.read(settings.max_upload_bytes + 1)
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(413, f"File is larger than the {settings.max_upload_bytes // 1_000_000} MB upload limit.")
    check_zip(data)  # before anything is stored
    key = hashlib.sha256(data).hexdigest()
    upload_or_fail(blobs, key, data)
    known = await store.known_for_upload(data, _suffix(file.filename))  # questions found by code; None: the job finds all
    created: dict[str, int] = {}

    def create() -> str:  # called once both model clients resolved, so a missing key leaves no project behind
        run_id = JobManager(run_store).create_run("rfp", {"finding_done": False, "not_checked": []}, 0).run_id
        with transaction() as s:
            p = m.RfpProject(investor=investor, due_date=due_date, filename=PurePath(file.filename).name, content_key=key,
                             run_id=run_id, run_status="detecting", created_by=user.user_id)
            s.add(p)
            s.flush()
            created["id"] = p.id
            store.add_known(s, p.id, known or [])
        return run_id

    schedule_job("rfp_detect", create_fn=create, settings=settings, run_store=run_store,
                 params=lambda _run_id: {"project_id": created["id"], "holdings": _sees_holdings(user)})
    return get_project(created["id"])


@router.get("/projects/{project_id}", response_model=RfpProjectOut)
def get_project(project_id: int) -> RfpProjectOut:
    with transaction() as s:
        return store.project_out(s, _project(s, project_id))


@router.post("/projects/{project_id}/autofill", response_model=RfpProjectOut)
def autofill_project(
    project_id: int,
    body: RfpAutofillIn | None = None,
    user: Principal = Depends(current_user),
    settings=Depends(settings_dep),
    run_store=Depends(get_run_store),
) -> RfpProjectOut:
    """Drafts every `no source` question again, e.g. after the library has grown. A project whose questions were not
    all found (its detection failed, or parts of the file were not read) finds them first; `only_not_checked` reads only
    those parts and drafts only the questions that adds."""
    only_new = bool(body.only_not_checked) if body is not None else False
    # One transaction with the project row locked from the check to the new run_id, so two quick clicks start one run.
    with transaction() as s:
        p = s.get(m.RfpProject, project_id, with_for_update=True)
        if p is None:
            raise HTTPException(404, "RFP project not found")
        if p.run_status in ("detecting", "drafting") and job_alive(run_store.dsn, p.run_id):
            raise HTTPException(409, "This RFP is still being processed.")
        last = store.run_params(run_store, p.run_id)
        done = last.get("finding_done", bool(store.questions_of(s, project_id)))  # no key: a project from before it
        not_checked = last.get("not_checked", [])
        if only_new and not not_checked:
            return store.project_out(s, p)  # every part of the file has been read: nothing to start
        redetect = not done or bool(not_checked)

        def create() -> str:
            run_id = JobManager(run_store).create_run(
                "rfp", {"project_id": project_id, "finding_done": done, "not_checked": not_checked}, 0).run_id
            p.run_status, p.run_id = ("detecting" if redetect else "drafting"), run_id
            return run_id

        schedule_job("rfp_draft", create_fn=create, settings=settings, run_store=run_store,
                     params={"project_id": project_id, "redetect": redetect, "holdings": _sees_holdings(user),
                             "only_new": only_new})
    return get_project(project_id)


def _retire_approved_entry(s, project_id: int, q: m.RfpQuestion) -> None:
    """Editing an approved answer withdraws it: the library entry this project's own approval made is retired, so the old
    answer is not drafted from again while the edit waits for a new approval. An entry that was only renewed, one from
    a library file, and one another project's approved question has the same question and answer for, stay."""
    stale = s.scalars(select(m.RfpLibraryEntry).where(
        m.RfpLibraryEntry.answer == q.answer, m.RfpLibraryEntry.status == "active",
        m.RfpLibraryEntry.source_project_id == project_id if q.sources
        else m.RfpLibraryEntry.source_project_id.is_(None) & (m.RfpLibraryEntry.written_by == q.last_editor),
    ))
    held_elsewhere = {normalise(o.question) for o in s.scalars(select(m.RfpQuestion).where(
        m.RfpQuestion.project_id != project_id, m.RfpQuestion.status == APPROVED, m.RfpQuestion.answer == q.answer))}
    for entry in stale:
        if normalise(entry.question) == normalise(q.question) and normalise(entry.question) not in held_elsewhere:
            entry.status = "retired"


@router.put("/projects/{project_id}/questions/{qid}", response_model=RfpProjectOut)
def edit_answer(project_id: int, qid: int, body: RfpAnswerIn, user: Principal = Depends(current_user)) -> RfpProjectOut:
    """Edits a draft or writes an answer by hand, on any status; the sources stay as they are."""
    with transaction() as s:
        q = _question(s, project_id, qid)
        if q.status == APPROVED:
            _retire_approved_entry(s, project_id, q)
        q.answer, q.status, q.last_editor = body.answer, EDITED, user.user_id
        q.sources = cases.mark_withdrawn(q.sources)  # an edit of an answer whose case study version is gone checks its text
        q.flags = store.source_flags(s, q.sources, body.answer)
        return store.project_out(s, _project(s, project_id))


@router.put("/projects/{project_id}/questions/{qid}/assignee", response_model=RfpProjectOut)
def assign(project_id: int, qid: int, body: RfpAssigneeIn) -> RfpProjectOut:
    with transaction() as s:
        _question(s, project_id, qid).assignee = body.user_id or None
        return store.project_out(s, _project(s, project_id))


@router.post("/projects/{project_id}/questions/{qid}/leave-blank", response_model=RfpProjectOut)
def leave_blank(project_id: int, qid: int) -> RfpProjectOut:
    with transaction() as s:
        q = _question(s, project_id, qid)
        if q.status == APPROVED:
            _retire_approved_entry(s, project_id, q)
        q.status = LEFT_BLANK
        return store.project_out(s, _project(s, project_id))


@router.post("/projects/{project_id}/questions/{qid}/approve", response_model=RfpProjectOut)
def approve(project_id: int, qid: int, body: RfpApproveIn, user: Principal = Depends(_approver)) -> RfpProjectOut:
    """Four-eyes: the approver confirms every flag and may not be the answer's last editor. The answer becomes a new
    library entry."""
    with transaction() as s:
        q = _question(s, project_id, qid, lock=True)  # two approvers at once: the second waits, then sees `approved`
        if q.status not in (DRAFTED, EDITED):
            raise HTTPException(409, f"Only a drafted or edited answer can be approved; this one is {q.status}.")
        if body.seen_answer is not None and q.answer != body.seen_answer:
            raise HTTPException(409, "This changed in the meantime. Check it again.")
        if not q.answer.strip():
            raise HTTPException(409, "An empty answer cannot be approved.")
        if cases.gone(q.sources):
            raise HTTPException(409, cases.GONE)
        missing = [f for f in q.flags if f not in body.confirmed_flags]
        if missing:
            raise HTTPException(409, f"Confirm every flag before approving: {', '.join(missing)}.")
        if needs_second_person(user.user_id, [q.last_editor], user.approves_own):
            raise HTTPException(403, "You edited this answer last; another approver must approve it.")
        store.approve_question(s, project_id, q, user.user_id)
        return store.project_out(s, _project(s, project_id))


def before_approval(project_id: int, qid: int) -> dict:
    """What `take_back_approval` puts back: the question, and the library entry its approval would renew."""
    with transaction() as s:
        q = _question(s, project_id, qid)
        e = store.library_match(s, q)
        renewed = None if e is None else {"id": e.id, "approved_on": e.approved_on.isoformat(), "review_by": e.review_by.isoformat(), "owner": e.owner}
        return {"status": q.status, "answer": q.answer, "last_editor": q.last_editor, "renewed": renewed}


def take_back_approval(project_id: int, qid: int, before: dict, by: str) -> bool:
    """Puts an answer `by` approved back to the state it had `before` that. False when it was edited or approved by somebody else since."""
    with transaction() as s:
        q = _question(s, project_id, qid, lock=True)
        e, renewed = store.library_match(s, q), before["renewed"]
        if q.status != APPROVED or (q.answer, q.last_editor) != (before["answer"], before["last_editor"]):
            return False
        if store.not_library(q.sources):  # its approval made no library entry; only its approver takes it back
            if any(src.get("approved_by", by) != by for src in q.sources if store.is_dated(src)):
                return False
            q.sources = [{k: v for k, v in src.items() if k != "approved_by"} for src in q.sources]
            q.status = before["status"]
            return True
        if e is None or e.owner != by:
            return False
        if renewed and renewed["id"] == e.id:
            e.approved_on, e.review_by, e.owner = date.fromisoformat(renewed["approved_on"]), date.fromisoformat(renewed["review_by"]), renewed["owner"]
        else:
            _retire_approved_entry(s, project_id, q)
        q.status = before["status"]
        return True


@router.get("/case-studies", response_model=RfpCaseStudiesOut)
def case_studies_of(company_uuid: str, user: Principal = Depends(_analyst)) -> RfpCaseStudiesOut:
    """The released case studies of a company (the version the rule picks) and its engagements, for `Use in RFP Q&A`."""
    try:
        found = stewardiq_cases.of_company(str(UUID(company_uuid)))
    except ValueError:
        found = None
    if found is None:
        raise HTTPException(404, "Company not found.")
    released, engagements = found
    return RfpCaseStudiesOut(
        released=[RfpCaseStudyOut(issue_id=c.issue_id, title=c.title, slot=c.slot, released_at=c.released_at,
                                  content_sha256=c.content_sha256, text=c.answer) for c in released],
        engagements=[RfpEngagementOut(**e) for e in engagements])


@router.post("/projects/{project_id}/questions/{qid}/case-study", response_model=RfpProjectOut)
def insert_case_study(project_id: int, qid: int, body: RfpCaseStudyIn, user: Principal = Depends(_analyst)) -> RfpProjectOut:
    """Puts the released text of a case study into a question as an edited answer; it replaces a draft, never a settled answer."""
    with transaction() as s:
        q = _question(s, project_id, qid, lock=True)
        if q.status in (APPROVED, LEFT_BLANK):
            raise HTTPException(409, "This question is already settled.")
        if q.answer != body.seen_answer:
            raise HTTPException(409, "The answer has changed. Load the RFP again.")
        if not stewardiq_cases.engagement_known(body.issue_id):
            raise HTTPException(404, "Engagement not found.")
        cs = cases.current([body.issue_id]).get(body.issue_id)
        if cs is None or cs.content_sha256 != body.content_sha256:
            raise HTTPException(409, "The case study is no longer released.")
        q.answer, q.status, q.last_editor, q.base_entry_id, q.document_priority = cs.answer, EDITED, user.user_id, None, None
        q.sources = [cases.source_of(cs, cases.quote_of(cs.answer))]
        q.flags = store.source_flags(s, q.sources, q.answer)
        return store.project_out(s, _project(s, project_id))


@router.post("/projects/{project_id}/approve-unchanged", response_model=RfpApproveUnchangedOut)
def approve_unchanged(project_id: int, body: RfpApproveUnchangedIn, user: Principal = Depends(_approver)) -> RfpApproveUnchangedOut:
    """Approves the shown questions that are unchanged copies of an approved answer; the others are skipped. One
    transaction, each question locked and checked again, so an answer that arrived later is never approved unseen."""
    with transaction() as s:
        _project(s, project_id)
        approved, skipped = store.approve_unchanged(s, project_id, body.question_ids, body.confirm_figures, user.user_id, user.approves_own)
        return RfpApproveUnchangedOut(approved=approved, skipped=skipped, project=store.project_out(s, _project(s, project_id)))


@router.get("/projects/{project_id}/export")
def export(project_id: int, blobs=Depends(blob_store_dep)) -> Response:
    """The investor's original file with every approved answer written in. `X-RFP-Unapproved`: questions not approved."""
    with transaction() as s:
        p = _project(s, project_id)
        questions = store.questions_of(s, project_id)
        filename, key = p.filename, p.content_key
        answers = [(q.answer_location, q.answer) for q in questions if q.status == APPROVED]
        unapproved = len(questions) - len(answers)
    suffix = _suffix(filename)
    try:
        data = fill(blobs.get(key), suffix, answers)
    except FillRefused as exc:
        raise HTTPException(409, str(exc)) from None
    fallback = filename.encode("ascii", "replace").decode().replace("?", "_").replace('"', "")  # headers are latin-1
    return Response(data, media_type=_MEDIA[suffix], headers={
        "Content-Disposition": f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{quote(filename)}",
        "X-RFP-Unapproved": str(unapproved),
    })
