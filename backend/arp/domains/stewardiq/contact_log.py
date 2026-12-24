"""Setting an objective and logging a contact by hand (spec `company-stewardship-page`, slice 2): what is stored where, and
how a contact moves the engagement's step. Reading them back is `company_stewardship`."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, Field, StringConstraints
from sqlalchemy.orm import Session

from arp.db.postgres_models import StwActivityModel
from arp.db.session import transaction
from arp.domains.stewardiq.case_studies.store import CaseStudies
from arp.domains.stewardiq.company_stewardship import ANSWERED_KINDS, STEP_OF_STAGE, _kind, find_engagement
from arp.domains.stewardiq.voice.words import CounterpartLevel
from arp.schemas.common import now_iso
from arp.schemas.engagement import (
    MILESTONE_ORDER,
    ActivityType,
    Commitment,
    CorrespondenceEntry,
    CorrespondenceType,
    EngagementIssue,
    MilestoneStage,
    Objective,
    ObjectiveType,
)
from arp.storage.postgres_engagement_store import PostgresEngagementStore


def _not_in_the_future(day: date) -> date:
    if day > datetime.now(UTC).date():
        raise ValueError("The date of a contact cannot be in the future.")
    return day


Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
OptionalText = Annotated[str, StringConstraints(strip_whitespace=True)] | None
LoggedKind = Literal["call", "meeting", "letter", "email", "shareholder_meeting"]


class DatedText(BaseModel):
    text: Text
    due: date | None = None


class PointIn(BaseModel):
    question: Text
    answer: OptionalText = None


class ObjectiveIn(BaseModel):
    theme: Text
    engagement_id: str | None = None
    description: Text
    target_date: date
    measured_by: OptionalText = None
    next_step: OptionalText = None
    next_step_due: date | None = None


class ContactIn(BaseModel):
    engagement_id: str
    kind: LoggedKind
    date: Annotated[date, AfterValidator(_not_in_the_future)]
    title: Text
    summary: Text
    with_whom: OptionalText = None
    points: list[PointIn] = []
    notes: str | None = None  # word for word, so not stripped
    answered: bool = False
    sent_text: str | None = None
    promise: DatedText | None = None
    next_step: DatedText | None = None
    next_step_done: bool = False  # the step planned before is done; a new `next_step` replaces it anyway
    place: OptionalText = None
    minutes: Annotated[int, Field(ge=1)] | None = None
    our_side: OptionalText = None
    level: CounterpartLevel | None = None
    answer_requested: bool | None = None
    started_by: Literal["us", "company"] | None = None
    shared_id: Annotated[str, StringConstraints(pattern=r"^[\w-]{1,64}$")] | None = None  # the same on every row of one letter or meeting


class AnswerIn(BaseModel):
    index: Annotated[int, Field(ge=0)]
    answer: Text


class AnswersIn(BaseModel):
    answers: Annotated[list[AnswerIn], Field(min_length=1)]


class NoSuchContact(LookupError):
    """The company has no contact with this id."""


class NoSuchQuestion(ValueError):
    """An answer to a question that was not asked, or that has its answer."""


class EngagementClosed(ValueError):
    """A closed engagement takes no new contact and no new objective."""


ANSWERS_ADDED = "Answers added"
_DETAILS = {"title", "notes", "points", "sent_text", "place", "minutes", "our_side", "shared_id", "level", "answer_requested", "started_by"}
_ACTIVITY_TYPE = {"shareholder_meeting": ActivityType.AGM_INTERVENTION}


def stage_after(current: MilestoneStage, kind: str, answered: bool, promised: bool) -> MilestoneStage:
    """Where a contact brings the engagement: a call or a meeting means the company answered, a letter alone does not.
    It never goes back."""
    if promised:
        reached = MilestoneStage.COMMITMENT_MADE
    elif kind in ANSWERED_KINDS:
        reached = MilestoneStage.DIALOGUE_OPENED
    else:
        reached = MilestoneStage.RESPONSE_RECEIVED if answered else MilestoneStage.CONTACTED
    return max(current, reached, key=MILESTONE_ORDER.index)


def _open_issue(store: PostgresEngagementStore, company_id: str, engagement_id: str) -> EngagementIssue:
    if not store.is_open(company_id, engagement_id):
        raise EngagementClosed("This engagement is closed.")
    return next(i for i in store.get(company_id).issues if i.issue_id == engagement_id)


def add_objective(store: PostgresEngagementStore, company_id: str, engagement_id: str, body: ObjectiveIn) -> str:
    objective = Objective(
        description=body.description, objective_type=ObjectiveType.STRATEGIC, started_at=now_iso(),
        target_date=body.target_date.isoformat(), proof_statement=body.measured_by or None)
    with store.lock(company_id):
        _open_issue(store, company_id, engagement_id)
        store.add_objective(company_id, engagement_id, objective)
        if body.next_step:
            store.set_next_step(company_id, engagement_id, body.next_step, body.next_step_due)
    return objective.objective_id


def log_contact(store: PostgresEngagementStore, company_id: str, body: ContactIn, by: str) -> str:
    """Stores the contact, then the new version of the case study."""
    contact_id = store_contact(store, company_id, body, by)
    CaseStudies(store.dsn, store).after_change(body.engagement_id, body.title)
    return contact_id


def store_contact(store: PostgresEngagementStore, company_id: str, body: ContactIn, by: str) -> str:
    """Writes the contact, its promise, the next step and the new stage together or not at all. A caller that holds the
    lock of the company keeps the version of the case study itself, once the lock is released."""
    engagement_id, day = body.engagement_id, body.date.isoformat()
    with store.lock(company_id):
        before = _open_issue(store, company_id, engagement_id).milestone_stage
        after = stage_after(before, body.kind, body.answered, body.promise is not None)
        steps = (STEP_OF_STAGE[before], STEP_OF_STAGE[after])
        moved = steps[0] != steps[1]
        activity_type = _ACTIVITY_TYPE.get(body.kind) or ActivityType(body.kind)
        entry = CorrespondenceEntry(
            date=day, summary=body.summary, logged_by=by, activity_type=activity_type,
            type=CorrespondenceType.OTHER if body.kind == "shareholder_meeting" else CorrespondenceType(body.kind))
        details = {
            **body.model_dump(include=_DETAILS, exclude_none=True),
            "answered": body.answered or body.promise is not None,
            **({"step_before": steps[0], "step_after": steps[1]} if moved else {}),
        }
        store.add_correspondence(company_id, engagement_id, entry, participants=body.with_whom or None, contact=details)
        if body.promise:
            promise = Commitment(text=body.promise.text, made_at=day, recorded_by=by,
                                 target_date=body.promise.due and body.promise.due.isoformat())
            store.add_commitment(company_id, engagement_id, promise, source_activity_id=entry.entry_id)
        if body.next_step:
            store.set_next_step(company_id, engagement_id, body.next_step.text, body.next_step.due)
        elif body.next_step_done:
            store.finish_next_step(company_id, engagement_id)
        if after != before:
            store.set_milestone_stage(company_id, engagement_id, after, reason=body.title, changed_at=day)
    return entry.entry_id


def engagement_of(session: Session, registry_id: UUID, contact_id: str) -> tuple[str, str]:
    """The desk's company id and the engagement of one of the company's contacts."""
    contact = session.get(StwActivityModel, contact_id)
    company_id = contact and contact.engagement_id and find_engagement(session, registry_id, contact.engagement_id)
    if not company_id:
        raise NoSuchContact("Contact not found.")
    return company_id, contact.engagement_id


def add_answers(store: PostgresEngagementStore, registry_id: UUID, contact_id: str, body: AnswersIn) -> None:
    """Fills in answers that came after the contact was stored; the company has answered it now."""
    with transaction(store.dsn) as session:
        company_id, engagement_id = engagement_of(session, registry_id, contact_id)
    with store.lock(company_id) as session:
        before = _open_issue(store, company_id, engagement_id).milestone_stage
        row = session.get(StwActivityModel, contact_id)
        contact = (row.extension_metadata or {}).get("contact") or {}
        points = [dict(p) for p in contact.get("points") or []]
        for new in body.answers:
            if new.index >= len(points) or points[new.index].get("answer"):
                raise NoSuchQuestion("This question has an answer, or was not asked.")
            points[new.index]["answer"] = new.answer
        after = stage_after(before, _kind(row.activity_type, row.type), answered=True, promised=False)
        steps = (STEP_OF_STAGE[before], STEP_OF_STAGE[after])
        moved = {"step_before": contact.get("step_before") or steps[0], "step_after": steps[1]} if steps[0] != steps[1] else {}
        store.set_contact(company_id, contact_id, {**contact, **moved, "points": points, "answered": True})
        if after != before:
            store.set_milestone_stage(company_id, engagement_id, after, reason=ANSWERS_ADDED)
    CaseStudies(store.dsn, store).after_change(engagement_id, ANSWERS_ADDED)
