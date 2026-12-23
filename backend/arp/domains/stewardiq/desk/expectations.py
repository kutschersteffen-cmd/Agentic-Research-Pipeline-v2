"""What we expect from companies (spec `engagement-desk`, slice 4): the stored expectations with their versions and the results
a person recorded. Which company meets one is `expectation_results.py`; voting guidelines are `voting_guidelines.py`."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, StrictBool, StrictFloat, StrictInt, StringConstraints, model_validator

from arp.db.json_document_repo import JsonDocumentRepo
from arp.domains.stewardiq.desk.lists import STALE, DeskError
from arp.domains.stewardiq.desk.themes import ThemeId
from arp.schemas.common import new_id, now_iso

NAMESPACE = "engagement_expectations"
SHIPPED_BY = "Shipped with ARP"

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
OptionalText = Annotated[str | None, AfterValidator(lambda text: (text or "").strip() or None)]
Limit = StrictBool | StrictInt | StrictFloat | Text


class FactRule(BaseModel):
    """One published fact and when it is good enough."""

    fact: Text
    op: Literal["at_least", "at_most", "is", "exists"]
    value: Limit | None = None
    unit: OptionalText = None  # of the limit; a value in another unit is not judged

    @model_validator(mode="after")
    def _limit_where_needed(self) -> FactRule:
        if (self.value is None) != (self.op == "exists"):
            raise ValueError("`exists` has no limit, every other condition needs one.")
        return self


class ManualCheck(BaseModel):
    who: Text
    every: Literal["year", "half_year"]


class ExpectationIn(BaseModel):
    text: Text
    theme_id: ThemeId | None = None
    sectors: list[Text] = []  # GICS names; none means all companies
    objective: OptionalText = None
    measured_by: OptionalText = None
    rule: FactRule | None = None
    manual: ManualCheck | None = None

    @model_validator(mode="after")
    def _one_way_to_check(self) -> ExpectationIn:
        if self.rule and self.manual:
            raise ValueError("An expectation is checked by a rule or by a person, not by both.")
        self.sectors = list(dict.fromkeys(self.sectors))
        return self


class CompanyCheckIn(BaseModel):
    """What a person found at one company."""

    company_uuid: str
    result: Literal["met", "not_met"]
    found: Text
    checked_on: date


class RecordedCheck(CompanyCheckIn):
    by: str
    at: str
    version: int = 1  # of the expectation the person looked at


class ExpectationVersion(BaseModel):
    version: int
    text: str
    what_changed: str
    by: str
    at: str


class StoredExpectation(ExpectationIn):
    id: str
    versions: list[ExpectationVersion] = []  # oldest first
    checks: list[RecordedCheck] = []
    asked_since: int = 1  # the version that last changed what is asked; results recorded before it no longer count
    removed: bool = False

    @property
    def version(self) -> int:
        return self.versions[-1].version

    def newest_check(self, company_uuid: str) -> RecordedCheck | None:
        valid = (c for c in self.checks if c.company_uuid == company_uuid and c.version >= self.asked_since)
        return max(valid, key=lambda c: (c.checked_on, c.at), default=None)


_SHIPPED: tuple[tuple[ThemeId, str, str, str], ...] = (  # theme, text, objective, measured by
    ("corporate_governance", "The goals behind the bonus of the executives are published",
     "Publish the goals behind the bonus and their weights", "Goals and weights in the pay report"),
    ("nature", "Water use and restored land are published for each site in a dry region",
     "Publish water use and land restoration for each site", "Figures for every site"),
    ("transition", "A target for 2030 covers the company's own emissions and its energy",
     "Set an emission reduction target for 2030 for Scope 1 and 2", "The published target and its base year"),
    ("ai", "Rules for the use of AI are published and one board member answers for them",
     "Publish rules for the use of AI and name a responsible board member", "Published rules and a named person"),
    ("supply_chain_human_rights", "The main suppliers are audited and the results are published",
     "Audit the main suppliers and publish the results", "Audit results for the main suppliers"),
    ("norm_violations", "The company answers a reported breach of standards and names what it does about it",
     "Answer the reported breach and publish the measures", "The published answer"),
    ("financial_matters", "A company with high debt publishes a limit for it",
     "Publish a limit for debt", "The limit in the annual report"),
)
_CHANGES = {"text": "Text", "theme_id": "Theme", "sectors": "Applies to", "objective": "Objective", "measured_by": "Measured by",
            "rule": "Data link", "manual": "Check by a person"}


def _what_changed(before: ExpectationIn, after: ExpectationIn) -> str:
    changed = [label for field, label in _CHANGES.items() if getattr(before, field) != getattr(after, field)]
    return ", ".join(changed) or "Nothing"


class Expectations:
    """The stored expectations, one document each. The shipped ones are written on the first read."""

    def __init__(self, dsn: str) -> None:
        self._repo = JsonDocumentRepo(dsn, NAMESPACE)

    def all(self) -> list[StoredExpectation]:
        """Those that are not removed, the oldest first."""
        documents = self._repo.list_items()
        if not documents:
            self._store_shipped()
            documents = self._repo.list_items()
        found = [StoredExpectation.model_validate(doc) for _, doc in documents]
        return sorted((e for e in found if not e.removed), key=lambda e: (e.versions[0].at, e.id))

    def _store_shipped(self) -> None:
        now = now_iso()
        for theme_id, text, objective, measured_by in _SHIPPED:
            first = ExpectationVersion(version=1, text=text, what_changed="First version", by=SHIPPED_BY, at=now)
            shipped = StoredExpectation(id=f"exp_{theme_id}", theme_id=theme_id, text=text, objective=objective, measured_by=measured_by, versions=[first])
            self._repo.put_if_absent(shipped.id, shipped.model_dump(mode="json"))

    def get(self, expectation_id: str) -> StoredExpectation:
        return _present(self._repo.get(expectation_id))

    def add(self, new: ExpectationIn, by: str) -> StoredExpectation:
        self.all()  # the shipped ones are stored only while there is none
        first = ExpectationVersion(version=1, text=new.text, what_changed="First version", by=by, at=now_iso())
        stored = StoredExpectation(**new.model_dump(), id=new_id("exp"), versions=[first])
        self._repo.put(stored.id, stored.model_dump(mode="json"))
        return stored

    def edit(self, expectation_id: str, new: ExpectationIn, version: int, by: str, what_changed: str | None) -> StoredExpectation:
        def apply(old: StoredExpectation) -> StoredExpectation:
            _refuse_stale(old, version)
            newest = ExpectationVersion(version=version + 1, text=new.text, what_changed=what_changed or _what_changed(old, new), by=by, at=now_iso())
            asked_since = old.asked_since if (old.text, old.rule) == (new.text, new.rule) else newest.version
            return StoredExpectation(**new.model_dump(), id=old.id, versions=[*old.versions, newest], checks=old.checks, asked_since=asked_since)

        return self._change(expectation_id, apply)

    def remove(self, expectation_id: str, version: int) -> None:
        def apply(old: StoredExpectation) -> StoredExpectation:
            _refuse_stale(old, version)
            return old.model_copy(update={"removed": True})

        self._change(expectation_id, apply)

    def record_check(self, expectation_id: str, check: CompanyCheckIn, by: str) -> None:
        if check.checked_on > datetime.now(UTC).date():
            raise DeskError(422, "The day of the check is in the future.")

        def apply(old: StoredExpectation) -> StoredExpectation:
            recorded = RecordedCheck(**check.model_dump(), by=by, at=now_iso(), version=old.version)
            return old.model_copy(update={"checks": [*old.checks, recorded]})

        self._change(expectation_id, apply)

    def _change(self, expectation_id: str, apply: Callable[[StoredExpectation], StoredExpectation]) -> StoredExpectation:
        return StoredExpectation.model_validate(
            self._repo.update(expectation_id, lambda doc: apply(_present(doc)).model_dump(mode="json")))


def _present(doc: dict | None) -> StoredExpectation:
    if doc is None or doc.get("removed"):
        raise DeskError(404, "Expectation not found")
    return StoredExpectation.model_validate(doc)


def _refuse_stale(old: StoredExpectation, version: int) -> None:
    if old.version != version:
        raise DeskError(409, STALE)
