"""What people add to the record of a goal (spec `voice-influence`, decisions 2, 5, 7 and 21): records with a source, the
details of a contact, links to the goal and exclusions with a reason. One document per goal in `app_documents`; no row of
the engagement store changes. A change that is refused raises `DeskError` and stores nothing."""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, BeforeValidator, Field, StringConstraints, model_validator
from sqlalchemy.orm import Session

from arp.db.json_document_repo import JsonDocumentRepo
from arp.domains.stewardiq.desk.lists import STALE, DeskError
from arp.domains.stewardiq.voice.words import (
    AddedValue,
    ChosenType,
    CompanyDocument,
    CounterpartLevel,
    ObstacleDocument,
    RecognitionDocument,
    RequestKey,
    RoleDocument,
)
from arp.schemas.common import new_id, now_iso

NAMESPACE = "voice_facts"


def _iso_day(day: object) -> object:
    if not (isinstance(day, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", day)):
        raise ValueError("The date is a day like 2026-03-01.")
    return day


def _not_in_the_future(day: date) -> date:
    if day > datetime.now(UTC).date():
        raise ValueError("The date cannot be in the future.")
    return day


Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
Source = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
Term = Annotated[str, StringConstraints(strip_whitespace=True, min_length=4)]
PastDay = Annotated[date, BeforeValidator(_iso_day), AfterValidator(_not_in_the_future)]


class Seen(BaseModel):
    version: int  # the version the caller saw


class _Sourced(Seen):
    source: Source


class ReasonRecord(_Sourced):
    kind: Literal["reason"]
    text: Text


class RequestRecord(Seen):
    kind: Literal["request"]
    request: RequestKey
    terms: Annotated[list[Term], Field(min_length=1, max_length=5)]


class ChangeRecord(_Sourced):
    kind: Literal["change"]
    proven: Annotated[int, Field(ge=1)]
    total: Annotated[int, Field(le=20)]
    document: CompanyDocument
    date: PastDay

    @model_validator(mode="after")
    def _not_more_than_all(self) -> ChangeRecord:
        if self.proven > self.total:
            raise ValueError("More sub-targets proven than the goal has.")
        return self


class AddedValueRecord(_Sourced):
    kind: Literal["added_value"]
    value: AddedValue


class ObstacleRecord(_Sourced):
    kind: Literal["obstacle"]
    text: Text
    document: ObstacleDocument
    date: PastDay


class ObstacleRemovedRecord(_Sourced):
    kind: Literal["obstacle_removed"]
    document: ObstacleDocument
    date: PastDay


class RecognitionRecord(_Sourced):
    kind: Literal["recognition"]
    document: RecognitionDocument
    date: PastDay
    quote: Text


class RoleRecord(_Sourced):
    kind: Literal["role"]
    document: RoleDocument
    date: PastDay


AnyRecord = Annotated[
    ReasonRecord | RequestRecord | ChangeRecord | AddedValueRecord | ObstacleRecord | ObstacleRemovedRecord | RecognitionRecord | RoleRecord,
    Field(discriminator="kind")]


class Excluded(BaseModel):
    reason: str
    by: str
    at: str


class Kept(BaseModel):
    """What every stored entry has beside its own fields."""

    id: str
    by: str
    at: str
    excluded: Excluded | None = None


class ContactDetails(BaseModel):
    level: CounterpartLevel | None = None
    answer_requested: bool | None = None
    started_by: Literal["us", "company"] | None = None
    about_obstacle: bool | None = None
    our_side: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None = None


class GoalLinkIn(ContactDetails, Seen):
    linked: bool
    type: ChosenType | None = None

    def details(self) -> dict:
        """The details that were sent, and the type if one was chosen; what was left out stays as it is."""
        sent = self.model_dump(include=set(ContactDetails.model_fields), exclude_unset=True)
        return {**sent, "type": self.type} if self.type else sent


class StoredContact(ContactDetails):
    type: ChosenType | None = None
    cleared: list[str] = []  # details a person set to `Not recorded`, over what the contact log says
    by: str
    at: str


class StoredLink(BaseModel):
    """`linked`: a person linked the row; without it the entry only excludes a row that is linked by itself."""

    linked: bool = False
    by: str
    at: str
    excluded: Excluded | None = None


class Facts(BaseModel):
    version: int = 0
    records: list[dict] = []  # the fields of an `AnyRecord` and those of `Kept`
    contacts: dict[str, StoredContact] = {}  # by activity_id
    links: dict[str, StoredLink] = {}  # by `contact:<id>`, `promise:<id>` or `escalation:<stage>`

    def in_use(self, kind: str) -> dict | None:
        return next((r for r in self.records if r["kind"] == kind and not r["excluded"]), None)

    def is_excluded(self, link_id: str) -> bool:
        return link_id in self.links and self.links[link_id].excluded is not None


def change_facts(session: Session, dsn: str, objective_id: str, version: int, apply: Callable[[Facts], None]) -> None:
    """Applies one change to the facts of a goal inside the caller's transaction; `version` is the one the caller saw."""

    def updated(document: dict | None) -> dict:
        facts = Facts.model_validate(document or {})
        if facts.version != version:
            raise DeskError(409, STALE)
        apply(facts)
        facts.version += 1
        return facts.model_dump(mode="json")

    JsonDocumentRepo(dsn, NAMESPACE).update(objective_id, updated, session=session)


def add_record(facts: Facts, record: AnyRecord, by: str) -> None:
    fields = record.model_dump(mode="json", exclude={"version"})
    _refuse_second(facts, fields["kind"])
    facts.records.append({**fields, **Kept(id=new_id("vr"), by=by, at=now_iso()).model_dump()})


def exclude_record(facts: Facts, record_id: str, reason: str, by: str) -> None:
    record = _record(facts, record_id)
    if record["excluded"]:
        raise DeskError(409, "This is already excluded.")
    record["excluded"] = _excluded(reason, by).model_dump()


def restore_record(facts: Facts, record_id: str) -> None:
    record = _record(facts, record_id)
    if not record["excluded"]:
        raise DeskError(409, "This is not excluded.")
    _refuse_second(facts, record["kind"])
    record["excluded"] = None


def _record(facts: Facts, record_id: str) -> dict:
    found = next((r for r in facts.records if r["id"] == record_id), None)
    if not found:
        raise DeskError(404, "Record not found")
    return found


def _refuse_second(facts: Facts, kind: str) -> None:
    if facts.in_use(kind):
        raise DeskError(409, "Exclude the stored record first.")


def exclude_link(facts: Facts, link_id: str, reason: str, by: str) -> None:
    link = facts.links.setdefault(link_id, StoredLink(by=by, at=now_iso()))
    if link.excluded:
        raise DeskError(409, "This is already excluded.")
    link.excluded = _excluded(reason, by)


def restore_link(facts: Facts, link_id: str) -> None:
    if not facts.is_excluded(link_id):
        raise DeskError(409, "This is not excluded.")
    link = facts.links[link_id]
    link.excluded = None
    if not link.linked:
        del facts.links[link_id]


def _excluded(reason: str, by: str) -> Excluded:
    return Excluded(reason=reason, by=by, at=now_iso())
