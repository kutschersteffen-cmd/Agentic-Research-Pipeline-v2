"""The engagement list of a year (spec `engagement-desk`, slice 1): its entries, their history and every change of them.
What the company did in the year is `record.py`; reading a file is `list_file.py`."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel
from sqlalchemy.orm import Session

from arp.core.errors import ClientInputError
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.models import AppDocument
from arp.domains.stewardiq.desk.themes import INDIVIDUAL
from arp.schemas.common import now_iso

NAMESPACE = "engagement_lists"
STALE = "Someone else changed this. Reload and try again."
_THEME_ACTIONS = ("added", "themes", "loaded")  # the changes that set a company's themes


class DeskError(ClientInputError):
    """A request the desk refuses, with the status and the text the API answers."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code


class Entry(BaseModel):
    """One company of the list. `why` is the reason it was put on."""

    company_uuid: str
    themes: list[str]
    individual_theme: str | None = None
    lead: str | None = None
    why: str = ""
    not_engaged_reason: str | None = None


class HistoryItem(BaseModel):
    at: str
    by: str
    company_uuid: str
    action: str
    before: list[str] | str | None
    after: list[str] | str | None
    also: dict[str, list[str | None]] = {}  # what changed together with the themes: [before, after]
    reason: str


class EngagementList(BaseModel):
    version: int = 0
    entries: list[Entry] = []
    history: list[HistoryItem] = []  # oldest first

    def entry(self, company_uuid: str) -> Entry | None:
        return next((e for e in self.entries if e.company_uuid == company_uuid), None)

    def themes_set_by_a_person(self, company_uuid: str) -> bool:
        actions = [h.action for h in self.history if h.company_uuid == company_uuid and h.action in _THEME_ACTIONS]
        return bool(actions) and actions[-1] != "loaded"


class Change(BaseModel):
    """Who changes the list and why; every history item carries both."""

    by: str
    reason: str


def this_year() -> int:
    return datetime.now(UTC).year


def _with_individual_text(entry: Entry) -> Entry:
    """`Individual` needs its own text; without that theme there is none."""
    if INDIVIDUAL not in entry.themes:
        return entry.model_copy(update={"individual_theme": None})
    if not entry.individual_theme:
        raise DeskError(422, "Individual needs its own text.")
    return entry


def _log(lst: EngagementList, change: Change, company_uuid: str, action: str, **values) -> None:
    lst.history.append(HistoryItem(at=now_iso(), by=change.by, reason=change.reason, company_uuid=company_uuid, action=action, **values))


def _put(lst: EngagementList, new: Entry, change: Change, action: str) -> None:
    """Stores `new` over the entry of its company and logs what differs: once, or not at all when nothing does.
    `action` names a change of the themes; a change of the lead alone is always `lead`."""
    new = _with_individual_text(new)
    old = lst.entry(new.company_uuid)
    lst.entries = [e for e in lst.entries if e is not old] + [new]
    before = old or Entry(company_uuid=new.company_uuid, themes=[])
    also = {field: [getattr(before, field), getattr(new, field)] for field in ("lead", "individual_theme")
            if getattr(before, field) != getattr(new, field)}
    if before.themes != new.themes or "individual_theme" in also:
        _log(lst, change, new.company_uuid, action, before=before.themes, after=new.themes, also=also)
    elif also:
        _log(lst, change, new.company_uuid, "lead", before=before.lead, after=new.lead)


def add(lst: EngagementList, entry: Entry, change: Change) -> None:
    if lst.entry(entry.company_uuid):
        raise DeskError(409, "Already on the list.")
    _put(lst, entry, change, "added")


def _listed(lst: EngagementList, company_uuid: str) -> Entry:
    if (entry := lst.entry(company_uuid)) is None:
        raise DeskError(404, "This company is not on the list.")
    return entry


def edit(lst: EngagementList, company_uuid: str, values: dict[str, Any], change: Change) -> None:
    """`values` holds the fields to set (`themes`, `individual_theme`, `lead`); a field left out stays."""
    _put(lst, _listed(lst, company_uuid).model_copy(update=values), change, "themes")


def remove(lst: EngagementList, company_uuid: str, change: Change) -> None:
    entry = _listed(lst, company_uuid)
    lst.entries.remove(entry)
    _log(lst, change, company_uuid, "removed", before=entry.themes, after=[])


def set_not_engaged(lst: EngagementList, company_uuid: str, change: Change) -> None:
    entry = _listed(lst, company_uuid)
    if entry.not_engaged_reason == change.reason:
        return
    _log(lst, change, company_uuid, "not_engaged", before=entry.not_engaged_reason, after=change.reason)
    entry.not_engaged_reason = change.reason


def load(lst: EngagementList, items: list[Entry], removed: list[str], change: Change) -> None:
    """Puts the checked file on the list. An item without a lead leaves the lead as it is."""
    for item in items:
        old = lst.entry(item.company_uuid)
        kept = {"why": old.why, "not_engaged_reason": old.not_engaged_reason, "lead": item.lead or old.lead} if old else {"why": change.reason}
        if old and set(old.themes) == set(item.themes):
            kept["themes"] = old.themes  # another order is no change
        _put(lst, item.model_copy(update=kept), change, "loaded")
    for company_uuid in removed:
        if lst.entry(company_uuid):
            remove(lst, company_uuid, change)


class EngagementLists:
    """The stored lists, one document per year."""

    def __init__(self, dsn: str) -> None:
        self._repo = JsonDocumentRepo(dsn, NAMESPACE)

    def get(self, year: int) -> EngagementList:
        """A year without a list has version 0 and no entry."""
        return EngagementList.model_validate(self._repo.get(str(year)) or {})

    def all(self) -> dict[int, EngagementList]:
        return {int(year): EngagementList.model_validate(doc) for year, doc in self._repo.list_items()}

    def change(self, year: int, version: int, apply: Callable[[EngagementList], None]) -> EngagementList:
        """Runs `apply` on the stored list when `version` is still its version; an error in it stores nothing."""

        def updated(doc: dict | None) -> dict:
            lst = EngagementList.model_validate(doc or {})
            if lst.version != version:
                raise DeskError(409, STALE)
            apply(lst)
            lst.version += 1
            return lst.model_dump()

        return EngagementList.model_validate(self._repo.update(str(year), updated))

    def hand_over(self, year: int, company_uuid: str, before: str, lead: str, by: str) -> None:
        """The company's entry gets the new lead when it still has the one before, whatever else changed on the list."""

        def updated(doc: dict | None) -> dict:
            lst = EngagementList.model_validate(doc or {})
            entry = lst.entry(company_uuid)
            if entry and entry.lead == before:
                edit(lst, company_uuid, {"lead": lead}, Change(by=by, reason="Handed over"))
                lst.version += 1
            return lst.model_dump()

        if self.get(year).entry(company_uuid):
            self._repo.update(str(year), updated)


    def add_themes(self, session: Session, year: int, company_uuid: str, themes: list[str], change: Change) -> None:
        """The company stands on the list for these themes too, whatever else changed; a company not on it is put there.
        It never starts a list. Stored when the caller's transaction commits."""

        def updated(doc: dict | None) -> dict:
            if doc is None:
                raise DeskError(409, f"There is no engagement list {year} yet.")
            lst = EngagementList.model_validate(doc)
            entry = lst.entry(company_uuid)
            if entry is None:
                add(lst, Entry(company_uuid=company_uuid, themes=themes, why=change.reason), change)
            elif new := [t for t in themes if t not in entry.themes]:
                edit(lst, company_uuid, {"themes": entry.themes + new}, change)
            else:
                return lst.model_dump()
            lst.version += 1
            return lst.model_dump()

        self._repo.update(str(year), updated, session)


def entry_of(session: Session, year: int, company_uuid: str) -> Entry | None:
    """One company's entry, read in the caller's session."""
    document = session.get(AppDocument, (NAMESPACE, str(year)))
    return EngagementList.model_validate(document.payload).entry(company_uuid) if document else None
