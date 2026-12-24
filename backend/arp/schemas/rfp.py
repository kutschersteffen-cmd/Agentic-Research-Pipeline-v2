from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field


class RfpLibraryEntryOut(BaseModel):
    id: int
    question: str
    answer: str
    tags: list[str]
    source: str  # "<file> <location>", "project <id>" or "written by <user>"
    source_file: str | None
    source_location: str | None
    source_project_id: int | None
    written_by: str | None
    approved_on: date
    review_by: date
    owner: str | None
    has_figures: bool
    status: str


class RfpLibraryEntryEdit(BaseModel):
    answer: str | None = Field(default=None, min_length=1)
    tags: list[str] | None = None
    owner: str | None = None
    review_by: date | None = None


class RfpLibraryImportOut(BaseModel):
    imported: int
    dropped: list[str]


class RfpDocumentOut(BaseModel):
    id: int
    title: str
    filename: str
    document_date: date
    review_by: date
    priority: int
    status: str
    uploaded_by: str
    pages: int | None  # page count of a PDF; null for Word


class RfpDocumentEdit(BaseModel):
    title: str | None = Field(default=None, min_length=1)
    review_by: date | None = None
    priority: int | None = Field(default=None, ge=1)


class RfpFigureRow(BaseModel):
    label: str
    value: str


class RfpSourceOut(BaseModel):
    kind: Literal["entry", "document", "figure", "case_study"]  # a source stored before kinds existed is an entry
    entry_id: int | None = None
    entry_question: str | None = None
    quote: str
    source: str | None = None
    file: str | None
    location: str | None = None
    written_by: str | None = None
    document_id: int | None = None
    title: str | None = None
    priority: int | None = None
    page: int | None = None  # where a document quote starts; null for Word
    # kind `figure`: one group of StewardIQ figures of one day; `label`, `value`, `of` (the target) and `rows` are the texts shown
    figure: str | None = None
    year: int | None = None
    label: str | None = None
    value: str | None = None
    of: str | None = None
    as_of: str | None = None
    simulated: bool | None = None
    rows: list[RfpFigureRow] | None = None
    # kind `case_study`: a released version of a case study; `title` and `quote` are shown, `slot` is `named` or `anonymous`
    issue_id: str | None = None
    company_id: str | None = None
    slot: str | None = None
    released_at: str | None = None
    withdrawn: bool | None = None  # the cited version is gone and an edit was saved


class RfpSegment(BaseModel):
    text: str
    change: Literal["kept", "added", "removed"]


class RfpQuestionOut(BaseModel):
    id: int
    location: str
    answer_location: str
    question: str
    answer: str
    status: str
    flags: list[str]
    assignee: str | None
    last_editor: str | None
    sources: list[RfpSourceOut]
    document_priority: int | None  # 0: drafted from approved answers only; null: nothing drafted
    base_entry_id: int | None
    kept_share: int | None  # kept words as a whole percentage of kept, added and removed words
    segments: list[RfpSegment]  # the answer compared with the base entry's answer; empty without a base entry
    unchanged: bool  # an unchanged copy of an approved answer that "approve all unchanged" would approve


class RfpProjectSummary(BaseModel):
    id: int
    investor: str
    due_date: date | None
    filename: str
    run_status: str
    not_located: int
    question_count: int
    approved_count: int
    decided_count: int  # approved or left blank


class RfpRange(BaseModel):
    first: str  # a location, e.g. `Sheet1!A12`
    last: str


class RfpProjectOut(RfpProjectSummary):
    questions: list[RfpQuestionOut]
    answered_count: int  # questions whose status is not `no source`
    open_count: int  # questions the running job has not finished and that have no answer yet
    not_checked: list[RfpRange]  # parts of the file the model has not read


class RfpAnswerIn(BaseModel):
    answer: str


class RfpAssigneeIn(BaseModel):
    user_id: str | None


class RfpApproveIn(BaseModel):
    confirmed_flags: list[str] = Field(default_factory=list)
    seen_answer: str | None = None  # the answer the approver read; 409 when the question has another one by now


class RfpCaseStudyOut(BaseModel):
    """The version of a released case study that RFP answers use; `text` is what `Insert as draft` puts into the answer."""

    issue_id: str
    title: str
    slot: str
    released_at: str
    content_sha256: str
    text: str


class RfpEngagementOut(BaseModel):
    company_id: str
    issue_id: str
    theme: str


class RfpCaseStudiesOut(BaseModel):
    released: list[RfpCaseStudyOut]
    engagements: list[RfpEngagementOut]


class RfpCaseStudyIn(BaseModel):
    issue_id: str
    content_sha256: str
    seen_answer: str  # the answer the person saw; 409 when the question has another one by now


class RfpApproveUnchangedIn(BaseModel):
    question_ids: list[int]
    confirm_figures: bool = False  # the approver has checked the figures of the answers that have `check figure`


class RfpApproveUnchangedOut(BaseModel):
    approved: int
    skipped: int
    project: RfpProjectOut


class RfpAutofillIn(BaseModel):
    include_live_stewardship: bool = Field(False, deprecated=True)  # ignored: figures are always offered by the words of the question
    only_not_checked: bool = False  # read only the parts of the file not read before, and draft only what that finds
