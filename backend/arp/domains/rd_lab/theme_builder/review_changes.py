"""The changes of a review (spec theme-lab-quarterly-review): the last approved list (the base) against the ratings of the version as they stand
without the review. Pure functions: the stores, the registry and the runs are read by `reviews.py`."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel

from arp.domains.rd_lab.theme_builder.ratings import CompanyRating, RatingSource
from arp.domains.rd_lab.theme_builder.review_store import Answer, ApprovedList, Decision, LeaveRule

MEMBERS = ("High", "Medium", "Low")  # a member is a company rated one of these
ChangeKind = Literal["joins", "leaves", "level"]
Level = Literal["High", "Medium", "Low", "None", "not_in_index"]
Cause = Literal["left_index", "new_in_index", "person", "filters", "theme", "new_report", "settings", "not_read", "same_report", "unknown"]
Status = Literal["stays", "joins", "level", "leaves", "kept"]


class Change(BaseModel):
    company_id: str
    name: str
    change: ChangeKind
    before: Level
    after: Level
    reason: str
    source: RatingSource | None
    causes: list[Cause]
    suggestion: Answer | None
    automatic: bool  # a member that is no longer in the index leaves by itself
    answer: Answer | None


class Count(BaseModel):
    accepted: int
    open: int


class ToRead(BaseModel):
    new_filings: int
    new_companies: int
    again: int
    all: int


class Summary(BaseModel):
    before: int  # members of the base
    joins: Count
    leaves: Count
    levels: Count
    after: int  # members of the list as it stands now
    unchanged: int
    waiting: int  # companies that wait for a person's decision or level
    to_read: ToRead | None  # null for a review that was submitted, approved or cancelled


class Member(BaseModel):
    company_id: str
    name: str
    status: Status
    rating: Level
    reason: str


@dataclass
class Inputs:
    base: ApprovedList
    base_rows: list[CompanyRating]
    base_companies: dict[str, str | None] | None  # company id -> `left_out_by`; null for a list from before the review
    base_kept: list[str]  # members of the base that were kept with a `leaves` in the review that made it
    version: int  # of the review
    leave_rule: LeaveRule
    decisions: dict[str, Decision]
    draft: list[CompanyRating]
    left_out: dict[str, str]  # applied filters: company id -> `left_out_by`
    in_index: set[str] | None  # null: every company is in the index
    corrected_at: dict[str, str]  # company id -> when a person corrected it
    settings_differ: bool
    canon: Callable[[str], object]  # the registry company of an id; the id itself without one


@dataclass
class ChangeSet:
    changes: list[Change]
    by_key: dict[object, Change]
    index: set[object] | None
    waiting: int
    unchanged: int
    keys: list[object] = field(default_factory=list)  # every company that is a member of the base or has a draft row


def newest_by_company(rows: list[CompanyRating], canon: Callable[[str], object]) -> dict[object, CompanyRating]:
    """One row per registry company: the newest rating of a company that two runs named by different ids."""
    return {canon(r.company_id): r for r in sorted(rows, key=lambda r: r.rated_at)}


def _waiting(row: CompanyRating) -> bool:
    return row.decision == "open" or row.rating == "Unclear"


def _causes(i: Inputs, key: object, b: CompanyRating | None, d: CompanyRating | None, in_index: bool, base_keys: set[object] | None, left: dict[object, str]) -> list[Cause]:
    if not in_index:
        return ["left_index"]
    if base_keys is not None and key not in base_keys:
        return ["new_in_index"]
    approved_at = i.base.approved_at[:19]
    corrected = next((at for cid, at in i.corrected_at.items() if i.canon(cid) == key), None)
    causes: list[Cause] = []
    if (corrected and corrected[:19] > approved_at) or (d is not None and d.decision in ("belongs", "left_out") and d.rated_at[:19] > approved_at):
        causes.append("person")
    if key in left or (base_keys is not None and i.base_companies and any(i.canon(c) == key and by for c, by in i.base_companies.items())):
        causes.append("filters")
    if i.version != i.base.version:
        causes.append("theme")
    reports = b is not None and d is not None and b.report is not None and d.report is not None
    if reports and b.report.doc_id != d.report.doc_id:
        causes.append("new_report")
    if i.settings_differ:
        causes.append("settings")
    if d is None and key not in left:
        causes.append("not_read")
    if not causes:
        causes.append("same_report" if reports else "unknown")
    return causes


def _suggestion(i: Inputs, kind: ChangeKind, key: object, causes: list[Cause], automatic: bool) -> Answer | None:
    if kind != "leaves" or automatic:
        return "accept"
    if "person" in causes or "filters" in causes:
        return "accept"
    if "not_read" in causes:
        return None
    if any(i.canon(c) == key for c in i.base_kept):
        return "accept"
    return {"first": "accept", "ask": None, "second": "keep"}[i.leave_rule]


def _reason(d: CompanyRating | None, in_index: bool, left: bool) -> str:
    if not in_index:
        return "It is not in the index."
    if left:
        return "Your filters leave it out."
    if d is None:
        return "ARP has no result for this company in this review."
    return d.correction.reason if d.correction else d.rationale


def compute(i: Inputs) -> ChangeSet:
    """The changes, each with its answer; the first line of the table that fits a company decides."""
    canon = i.canon
    base = newest_by_company(i.base_rows, canon)
    draft = newest_by_company(i.draft, canon)
    base_keys = None if i.base_companies is None else {canon(c) for c in i.base_companies}
    left = {canon(c): by for c, by in i.left_out.items()}
    index = None if i.in_index is None else {canon(c) for c in i.in_index}
    decided = {canon(cid): dec for cid, dec in i.decisions.items()}
    keys = list(dict.fromkeys([*draft, *(k for k, r in base.items() if r.rating in MEMBERS)]))
    changes: dict[object, Change] = {}
    waiting = unchanged = 0
    for key in keys:
        b, d = base.get(key), draft.get(key)
        in_index = index is None or key in index
        was = b is not None and b.rating in MEMBERS
        now = d is not None and d.rating in MEMBERS
        if not in_index:
            kind: ChangeKind | None = "leaves" if was else None
        elif d is not None and _waiting(d):
            waiting, kind = waiting + 1, None
        elif now and not was:
            kind = "joins"
        elif was and not now:
            kind = "leaves"
        elif was and now and b.rating != d.rating:
            kind = "level"
        else:
            kind = None
            unchanged += was and now
        if kind is None:
            continue
        automatic = not in_index and (base_keys is None or key in base_keys)
        before: Level = b.rating if was else "None"
        after: Level = "not_in_index" if not in_index else d.rating if d is not None else "None"
        causes = _causes(i, key, b, d, in_index, base_keys, left)
        dec = decided.get(key)
        answer = "accept" if automatic else dec.answer if dec and (dec.change, dec.before, dec.after) == (kind, before, after) else None
        row = d or b
        changes[key] = Change(
            company_id=row.company_id, name=row.name, change=kind, before=before, after=after, reason=_reason(d, in_index, key in left),
            source=d.source if d and in_index else None, causes=causes, suggestion=_suggestion(i, kind, key, causes, automatic), automatic=automatic, answer=answer)
    ordered = sorted(changes.values(), key=lambda c: (c.name.casefold(), c.company_id))
    return ChangeSet(ordered, changes, index, waiting, unchanged, keys)


def _count(changes: list[Change], kind: ChangeKind) -> Count:
    own = [c for c in changes if c.change == kind]
    return Count(accepted=sum(c.answer == "accept" for c in own), open=sum(c.answer is None for c in own))


def members_of(cs: ChangeSet, rows: list[CompanyRating], base_rows: list[CompanyRating], canon: Callable[[str], object]) -> list[Member]:
    """The companies of the list as it stands and the ones that left, by name."""
    now = {canon(r.company_id): r for r in rows}
    was = {canon(r.company_id): r for r in base_rows if r.rating in MEMBERS}
    members = []
    for key in dict.fromkeys([*now, *was]):
        row, change = now.get(key), cs.by_key.get(key)
        if row is not None and row.rating in MEMBERS:
            status: Status = "kept" if row.kept else change.change if change and change.change != "leaves" else "stays"
            members.append(Member(company_id=row.company_id, name=row.name, status=status, rating=row.rating, reason=change.reason if change else ""))
        elif key in was:
            gone = was[key]
            members.append(Member(company_id=gone.company_id, name=gone.name, status="leaves", rating=change.after if change else "None",
                                   reason=change.reason if change else ""))
    return sorted(members, key=lambda m: (m.name.casefold(), m.company_id))


def summarize(cs: ChangeSet, rows: list[CompanyRating], base_rows: list[CompanyRating], to_read: ToRead | None) -> Summary:
    return Summary(
        before=sum(r.rating in MEMBERS for r in base_rows), joins=_count(cs.changes, "joins"), leaves=_count(cs.changes, "leaves"),
        levels=_count(cs.changes, "level"), after=sum(r.rating in MEMBERS for r in rows), unchanged=cs.unchanged, waiting=cs.waiting, to_read=to_read)
