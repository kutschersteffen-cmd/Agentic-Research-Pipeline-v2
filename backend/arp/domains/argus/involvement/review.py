"""What a person does with the evidence of a company: add an item, reject one, correct a fit, confirm a verdict. Nobody sets a
verdict; it follows from the evidence and the rules. The version of the evidence is that of its row, so every change raises it."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from arp.db import models as m
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.session import transaction
from arp.domains.argus.involvement.collect import NAMESPACE
from arp.domains.argus.involvement.items import effect_in, fit_items
from arp.domains.argus.involvement.model import Block, DroppedCorrection, Effect, Evidence, Fit, Item
from arp.domains.argus.involvement.rules import Text, newest_rules
from arp.domains.argus.involvement.verdict import VerdictName, verdict_of

CONFIRMED = "involvement_confirmed"


class Refused(ValueError):
    """The change does not fit the present state; the message says why."""


class NotThere(LookupError):
    pass


class NewItem(BaseModel):
    activity: str
    effect: Effect
    note: Text
    url: str | None = Field(None, pattern=r"^https?://\S+$")
    doc_id: Text | None = None
    doc_year: int | None = Field(None, ge=1900, le=2100)
    page: int | None = Field(None, ge=1)
    quote: Text | None = None

    @model_validator(mode="after")
    def _a_source(self) -> NewItem:
        if not (self.url or self.doc_id):
            raise ValueError("Give a url or a doc_id.")
        return self


class FitCorrection(BaseModel):
    answer: Literal["stated", "denied", "possible", "unlikely"]
    note: Text


class SeenVerdict(BaseModel):
    """What the person confirms: the verdict they read, and the versions it came from."""

    verdict: VerdictName
    rules_version: int
    evidence_version: int | None


class VerdictConfirmation(BaseModel):
    verdict: VerdictName
    reasons: list[str]
    rules_version: int
    evidence_version: int
    item_ids: list[str]
    confirmed_by: str
    confirmed_at: str


def newest_year(dsn: str, company_id: UUID) -> int | None:
    years = [key.partition(":") for key in JsonDocumentRepo(dsn, NAMESPACE).list_keys()]
    return max((int(year) for company, _, year in years if company == str(company_id)), default=None)


def load(dsn: str, company_id: UUID, year: int | None) -> tuple[Evidence | None, int | None]:
    """The evidence of the year with its version."""
    found = JsonDocumentRepo(dsn, NAMESPACE).get_with_version(f"{company_id}:{year}") if year else None
    return (Evidence.model_validate(found[0]), found[1]) if found else (None, None)


def _change(dsn: str, company_id: UUID, year: int | None, change: Callable[[Evidence], None]) -> None:
    """Applies `change` to the stored evidence, one change at a time; an exception in it leaves everything as it was."""
    def updated(old: dict | None) -> dict:
        if old is None:
            raise Refused("Collect the evidence first.")
        evidence = Evidence.model_validate(old)
        change(evidence)
        return evidence.model_dump(mode="json")

    JsonDocumentRepo(dsn, NAMESPACE).update(f"{company_id}:{year}", updated)


def _has_document(company_id: UUID, doc_id: str) -> bool:
    with transaction() as s:
        document = s.get(m.Document, doc_id)
        return document is not None and document.company_id == company_id


def add_item(dsn: str, company_id: UUID, year: int | None, new: NewItem, by: str) -> Item:
    if new.activity not in {a.id for a in newest_rules(dsn).activities}:
        raise NotThere("Activity not found")
    if new.doc_id and not _has_document(company_id, new.doc_id):
        raise NotThere("Document not found")
    # A denial without a year stays one: the verdict says that the year is missing.
    effect = new.effect if new.effect == "against" or year is None else effect_in(year, new.effect, new.doc_year)
    item = Item(**new.model_dump(exclude={"effect"}), effect=effect, kind="analyst", added_by=by)
    _change(dsn, company_id, year, lambda evidence: evidence.items.append(item))
    return item


def reject_item(dsn: str, company_id: UUID, year: int | None, item_id: str, rejected: bool, by: str) -> None:
    def change(evidence: Evidence) -> None:
        item = next((i for i in evidence.items if i.id == item_id), None)
        if item is None:
            raise NotThere("Item not found")
        item.rejected_by = by if rejected else None

    _change(dsn, company_id, year, change)


def _replace_item(evidence: Evidence, new: Fit, by: str) -> None:
    """Rejects the item of the former answer and adds that of the new one. The same answer given again takes the place of its
    own rejected item: a later collection would otherwise reject it as well."""
    added = fit_items([new], evidence.blocks, evidence.year)
    of_fit = [i for i in evidence.items if i.kind == "fit" and (i.block, i.activity) == (new.block, new.activity)]
    again = {i.id for i in of_fit if i.added_by and added and (i.quote, i.note) == (added[0].quote, added[0].note)}
    for i in of_fit:
        i.rejected_by = i.rejected_by or by
    evidence.items = [*(i for i in evidence.items if i.id not in again), *added]


def _settles(dropped: DroppedCorrection, evidence: Evidence, block: Block, activity: str) -> bool:
    """Whether an answer for `block` takes the place of a dropped one: the block is the same part of the company, or that part
    has no text any more."""
    same_part = [b for b in evidence.blocks if b.text and (b.kind, b.segment) == (dropped.kind, dropped.segment)]
    return dropped.activity == activity and (block in same_part or not same_part)


def correct_fit(dsn: str, company_id: UUID, year: int | None, block_id: str, activity: str, correction: FitCorrection, by: str) -> None:
    def change(evidence: Evidence) -> None:
        n = next((n for n, f in enumerate(evidence.fits) if (f.block, f.activity) == (block_id, activity)), None)
        if n is None:
            raise NotThere("Fit not found")
        block = next(b for b in evidence.blocks if b.id == block_id)
        if not block.text:
            raise Refused("This block has no text.")
        evidence.fits[n] = Fit(block=block_id, activity=activity, answer=correction.answer, note=correction.note, corrected_by=by,
                               entailment=evidence.fits[n].entailment)
        _replace_item(evidence, evidence.fits[n], by)
        evidence.dropped_corrections = [d for d in evidence.dropped_corrections if not _settles(d, evidence, block, activity)]

    _change(dsn, company_id, year, change)


def confirmations(dsn: str, company_id: UUID, year: int | None, activities: list[str]) -> dict[str, VerdictConfirmation]:
    """The last confirmation of each activity that has one."""
    found = JsonDocumentRepo(dsn, CONFIRMED).get_many([f"{company_id}:{year}:{a}" for a in activities])
    return {key.rpartition(":")[2]: VerdictConfirmation.model_validate(doc["confirmations"][-1]) for key, doc in found.items()}


def confirm(dsn: str, company_id: UUID, year: int | None, activity_id: str, seen: SeenVerdict, by: str) -> VerdictConfirmation:
    rules = newest_rules(dsn)
    activity = next((a for a in rules.activities if a.id == activity_id), None)
    if activity is None:
        raise NotThere("Activity not found")
    evidence, version = load(dsn, company_id, year)
    now = verdict_of(evidence, activity, rules)
    if evidence is None or version is None or now.verdict == "no_statement":
        raise Refused("There is nothing to confirm.")
    if (seen.verdict, seen.rules_version, seen.evidence_version) != (now.verdict, rules.version, version):
        raise Refused("The verdict changed. Read it again.")
    if now.evidence_outdated:
        raise Refused("Collect the evidence again.")
    confirmed = VerdictConfirmation(
        verdict=now.verdict, reasons=now.reasons, rules_version=rules.version, evidence_version=version,
        item_ids=[i.id for i in evidence.items if i.activity == activity_id and not i.rejected_by],
        confirmed_by=by, confirmed_at=datetime.now(UTC).isoformat())
    JsonDocumentRepo(dsn, CONFIRMED).update(
        f"{company_id}:{year}:{activity_id}",
        lambda old: {"confirmations": [*(old["confirmations"] if old else []), confirmed.model_dump(mode="json")]})
    return confirmed
