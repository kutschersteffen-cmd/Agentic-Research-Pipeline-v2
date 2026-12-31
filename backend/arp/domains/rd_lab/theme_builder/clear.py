"""The clear results of a list and who approved them (spec theme-lab-three-pages, slice 4).

A result that needs no decision is approved as a group, not one company at a time. An approval counts for the result the person saw: it
is stored with the run and the level of the rating, so a new result opens the company again. A decision, a correction or a decided change of an
open review is a person's word and needs no approval.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterable
from datetime import UTC, datetime
from typing import Literal, TypeVar

from pydantic import BaseModel, Field

from arp.db.json_document_repo import JsonDocumentRepo
from arp.domains.rd_lab.governance import GovernanceError
from arp.domains.rd_lab.theme_builder.ratings import CompanyRating, RatingsState
from arp.domains.rd_lab.theme_builder.reviews import Layer

NAMESPACE = "theme_lab_clear"
Group = Literal["in_theme", "no_link", "not_found"]
GROUPS: tuple[Group, ...] = ("in_theme", "no_link", "not_found")
_IN_THEME = {"High", "Medium", "Low"}
T = TypeVar("T")


class Approval(BaseModel):
    run_id: str
    level: str
    by: str
    at: str


class ClearDoc(BaseModel):
    approvals: dict[str, Approval] = Field(default_factory=dict)  # by company id


class ClearCompany(BaseModel):
    company_id: str
    name: str
    approved_by: str | None = None
    approved_at: str | None = None


class ClearGroup(BaseModel):
    group: Group
    companies: list[ClearCompany]


class ClearValue(BaseModel):
    """A clear value that waits for approval, or has it (spec theme-lab-values)."""

    company_id: str
    name: str
    field_id: str
    field: str
    value: str | float | bool | None
    unit: str | None
    warnings: list[str] = Field(default_factory=list, description="A big change from the year before; a clear value with a warning stands first.")
    approved_by: str | None = None
    approved_at: str | None = None


class ClearValuesGroup(BaseModel):
    """The values with a proven quote: `items` instead of `companies`."""

    group: Literal["values"] = "values"
    items: list[ClearValue]


def group_of(row: CompanyRating) -> Group | None:
    """The clear group of a rating, or none if it needs a person: a decision, a correction, a kept row, or a level the model did not settle."""
    if row.decision is not None or row.correction is not None or row.kept:
        return None
    if row.not_read is not None:
        return "not_found"
    if row.rating in _IN_THEME:
        return "in_theme"
    return "no_link" if row.rating == "None" else None


def needs_person(row: CompanyRating) -> bool:
    """A decision that is open, a level that is unclear, or a company that belongs to the theme without a level."""
    return row.decision == "open" or row.rating == "Unclear" or (row.decision == "belongs" and row.rating == "None")


def decided_in(layer: Layer | None) -> Callable[[str], bool]:
    """Whether a company has a decided change in the open review. The layer works its changes out when it is put on a list, so this looks late."""
    seen: dict[str, tuple[object, set[object]]] = {}

    def decided(company_id: str) -> bool:
        if layer is None or layer.cs is None:
            return False
        if "keys" not in seen or seen["keys"][0] is not layer.cs:
            seen["keys"] = (layer.cs, {layer.canon(c.company_id) for c in layer.cs.changes if c.answer is not None})
        return layer.canon(company_id) in seen["keys"][1]

    return decided


def _valid(approval: Approval | None, row: CompanyRating) -> bool:
    return approval is not None and approval.run_id == row.run_id and approval.level == row.rating


def groups(rows: Iterable[CompanyRating], doc: ClearDoc, decided: Callable[[str], bool] = lambda _id: False) -> list[ClearGroup]:
    """The three groups, always all three. `decided`: the company has a decided change in the open review."""
    found: dict[Group, list[ClearCompany]] = {g: [] for g in GROUPS}
    for row in rows:
        group = None if decided(row.company_id) else group_of(row)
        if group is None:
            continue
        approval = doc.approvals.get(row.company_id)
        ok = _valid(approval, row)
        found[group].append(ClearCompany(
            company_id=row.company_id, name=row.name, approved_by=approval.by if ok and approval else None, approved_at=approval.at if ok and approval else None))
    return [ClearGroup(group=g, companies=found[g]) for g in GROUPS]


def counts(
    rows: list[CompanyRating], state: RatingsState, doc: ClearDoc, decided: Callable[[str], bool] = lambda _id: False,
) -> tuple[int, int]:
    """`clear_open` and `points_open`. A list that waits for approval or is approved has none open."""
    if state in ("in_review", "approved"):
        return 0, 0
    clear_open = sum(c.approved_by is None for g in groups(rows, doc, decided) for c in g.companies)
    return clear_open, sum(needs_person(r) for r in rows)


class ClearStore:
    def __init__(self, dsn: str) -> None:
        self._repo = JsonDocumentRepo(dsn, NAMESPACE)

    def get(self, key: str) -> ClearDoc:
        return ClearDoc.model_validate(self._repo.get(key) or {})

    def many(self, keys: list[str]) -> dict[str, ClearDoc]:
        stored = self._repo.get_many(keys)
        return {k: ClearDoc.model_validate(stored.get(k) or {}) for k in keys}

    def hold(self, key: str, work: Callable[[ClearDoc], T]) -> T:
        """Runs `work` with the approvals while nobody can change them: a submit reads them here, so a take-back cannot slip in between."""
        done: list[T] = []

        def keep(stored: dict | None) -> dict:
            done.append(work(ClearDoc.model_validate(stored or {})))
            return stored or {}

        self._repo.update(key, keep)
        return done[0]

    def drop(self, key: str, matches: Callable[[str], bool]) -> None:
        """Forgets the approvals of the companies that `matches`: a person's word on a company (a decision, a correction, an answer of the review, or
        taking one back) replaces an approval of the result, which must not come back when that word is undone."""
        def edit(stored: dict | None) -> dict:
            doc = ClearDoc.model_validate(stored or {})
            doc.approvals = {c: a for c, a in doc.approvals.items() if not matches(c)}
            return doc.model_dump(mode="json")

        self._repo.update(key, edit)

    def set(
        self, key: str, rows: list[CompanyRating], company_ids: Collection[str], approved: bool, user: str, decided: Callable[[str], bool] = lambda _id: False,
        guard: Callable[[], None] = lambda: None,
    ) -> ClearDoc:
        """Approves these companies, or takes the approval back. Nothing is stored if one of them is in no group. `guard` runs under the lock and may refuse."""
        by_id = {r.company_id: r for r in rows if group_of(r) is not None and not decided(r.company_id)}
        if any(c not in by_id for c in company_ids):
            raise GovernanceError("The results have changed. Look at them again.", 422)
        at = datetime.now(UTC).isoformat()

        def edit(stored: dict | None) -> dict:
            guard()
            doc = ClearDoc.model_validate(stored or {})
            for company_id in company_ids:
                if approved:
                    row = by_id[company_id]
                    doc.approvals[company_id] = Approval(run_id=row.run_id, level=row.rating, by=user, at=at)
                else:
                    doc.approvals.pop(company_id, None)
            return doc.model_dump(mode="json")

        return ClearDoc.model_validate(self._repo.update(key, edit))
