"""What the Inbox routes answer, and the one rule that puts an open part into a list for a person."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, PrivateAttr

from arp.config import Settings
from arp.core.auth import ROLE_RANK, Principal, needs_second_person
from arp.db.runs import RunStore
from arp.stewardship.config_store import StreamStore
from arp.storage.document_store import DocumentContentStore

Workspace = Literal["Argus View", "Theme Lab", "StewardIQ", "Design Studio", "Data Hub", "Agent ARP"]
Verb = Literal["approve", "change", "reject", "send_back", "retry", "dismiss", "got_it"]

SINGLE = "-"  # the key of the one part of a task without parts of its own
WROTE = "You wrote this. A second person decides."
DECIDED_FIRST = "You decided first. A second person confirms."
DISAGREE = "Two people disagree. A third person decides."
STALE = "This changed in the meantime. Check it again."
ALONE = "You decide this alone."


class Task(BaseModel):
    id: str
    title: str
    why: str
    about: str = ""  # the companies of the open parts: `Engie SA and 8 more`
    workspace: Workspace
    open: int
    unit: tuple[str, str] | None = None
    due: date | None = None
    since: datetime | None = None
    can_decide: bool = False
    waits_for: str | None = None
    withdraw: bool = False
    href: str


class TaskPart(BaseModel):
    key: str
    cells: list[str]
    status: Literal["open", "waiting", "done"]
    label: str | None = None


class TaskDetail(BaseModel):
    id: str
    title: str
    workspace: Workspace
    unit: tuple[str, str] | None
    href: str
    columns: list[str]
    parts: list[TaskPart]


class PartFact(BaseModel):
    label: str
    value: str


class Section(BaseModel):
    title: str
    lines: list[str]


class Quote(BaseModel):
    text: str
    place: str = ""
    src: str | None = None  # the address of its document; None when ARP does not hold it
    title: str = ""
    page: int | None = None


class Button(BaseModel):
    verb: Verb
    label: str
    value: str | None = None
    reason: bool = False


class Change(BaseModel):
    kind: Literal["choice", "text"]
    label: str
    options: list[str] = []
    value: str = ""
    unit: str | None = None
    share: bool = False
    quote: bool = False


class Decided(BaseModel):
    label: str
    reason: str = ""
    reopen: bool
    at: str


class Part(BaseModel):
    title: str
    facts: list[PartFact] = []
    reasons: list[str] = []  # route reason codes; the page has the sentence of each
    sections: list[Section] = []
    quotes: list[Quote] = []
    buttons: list[Button] = []
    change: Change | None = None
    note: str | None = None
    decided: Decided | None = None
    etag: str = ""
    href: str
    _seen: dict = PrivateAttr(default_factory=dict)  # what the source read to build the part, for its `decide`


class DecisionIn(BaseModel):
    task: str
    key: str = SINGLE
    verb: Verb
    reason: str = ""
    value: str | None = None
    share: str | None = None
    quote: str | None = None
    etag: str = ""


class DecisionOut(BaseModel):
    label: str
    reopen: bool
    waiting: bool = False
    note: str | None = None  # who still has to decide, where `waiting`
    at: str = ""  # when, for `reopen`
    _before: dict = PrivateAttr(default_factory=dict)  # what a reopen has to put back, stored with the decision


class TaskRef(BaseModel):
    task: str


class ReopenIn(TaskRef):
    key: str = SINGLE
    at: str | None = None  # the time of the decision meant


class Inbox(BaseModel):
    you: list[Task]
    waiting: list[Task]


class DoneRow(BaseModel):
    task: str
    key: str
    title: str
    workspace: Workspace
    label: str
    reason: str
    at: str
    reopen: bool
    note: str | None = None


class DoneRows(BaseModel):
    rows: list[DoneRow]


@dataclass(frozen=True)
class Context:
    """Who asks, and the stores the sources read."""

    settings: Settings
    dsn: str
    run_store: RunStore
    content_store: DocumentContentStore
    streams: StreamStore
    principal: Principal


@dataclass(frozen=True)
class Place:
    """The list an open part is in for one person; `note` says why they cannot decide it."""

    waiting: bool = False
    note: str | None = None


@dataclass
class OpenTask:
    """A task with the place of each open part. `task` turns it into the row of one list."""

    id: str
    title: str
    why: str
    workspace: Workspace
    href: str
    places: list[Place]
    unit: tuple[str, str] | None = None
    due: date | None = None
    since: datetime | None = None
    withdraw: bool = False
    names: list[str] = field(default_factory=list)  # the company of each place, in the same order, "" where unknown

    def task(self, *, waiting: bool) -> Task | None:
        places = [p for p in self.places if p.waiting == waiting]
        if not places:
            return None
        return Task(
            id=self.id, title=self.title, why=self.why, about=_about(n for p, n in zip(self.places, self.names, strict=False) if p.waiting == waiting), workspace=self.workspace, open=len(places), unit=self.unit, due=self.due,
            since=self.since, can_decide=any(p.note is None for p in places), waits_for="A second person" if waiting else None,
            withdraw=waiting and self.withdraw, href=self.href,
        )


def _about(names: Iterable[str]) -> str:
    """The company with the most open parts, and how many others there are."""
    ranked = [n for n, _ in Counter(n for n in names if n).most_common()]
    return ranked[0] + (f" and {len(ranked) - 1} more" if len(ranked) > 1 else "") if ranked else ""


def single(task: OpenTask, title: str) -> TaskDetail:
    """The detail of a task without parts of its own."""
    status = "waiting" if task.places[0].waiting else "open"
    return TaskDetail(id=task.id, title=task.title, workspace=task.workspace, unit=task.unit, href=task.href, columns=["Item"],
                      parts=[TaskPart(key=SINGLE, cells=[title], status=status)])  # fmt: skip


def for_viewer(part: Part, place: Place) -> Part:
    """The part without its buttons for a person who may only read it."""
    return part.model_copy(update={"buttons": [], "change": None, "note": place.note}) if place.note else part


def place_for(principal: Principal, *, authors: Iterable[str | None] = (), role: str = "approver") -> Place:
    """Where a part goes for a person who wrote it, whose role is too low, or who may decide it, in this order."""
    if needs_second_person(principal.user_id, authors, principal.approves_own):
        return Place(waiting=True, note=WROTE)
    if ROLE_RANK[principal.role] < ROLE_RANK[role]:
        return Place(note=f"You can read this. Only people with the role “{role.capitalize()}” decide.")
    return Place()


def used_elsewhere(workspace: str) -> HTTPException:
    return HTTPException(409, f"Already used elsewhere. Change it in {workspace}.")


def not_found() -> HTTPException:
    return HTTPException(404, "This task is not there any more")


def seal(part: Part, *state: object, **seen: object) -> Part:
    """The part with its etag: a hash of what the panel shows and of `state`. `seen` goes to the source's `decide`."""
    body = part.model_dump(mode="json", exclude={"etag"}) | {"state": state}
    raw = json.dumps(body, sort_keys=True, default=str)
    sealed = part.model_copy(update={"etag": hashlib.sha256(raw.encode()).hexdigest()[:16]})
    sealed._seen = seen
    return sealed


def words(code: str) -> str:
    """`fact_correction` as `Fact correction`."""
    text = code.replace("_", " ").strip()
    return text[:1].upper() + text[1:]


def percent(share: float | None) -> str:
    return "None" if share is None else f"{round(share * 100)} %"
