"""What the quarterly review keeps per theme (spec theme-lab-quarterly-review): the approved lists and the reviews, in one document of the theme."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Literal

from pydantic import BaseModel, Field

from arp.db.json_document_repo import JsonDocumentRepo

NAMESPACE = "theme_lab_reviews"
Answer = Literal["accept", "keep"]
LeaveRule = Literal["second", "first", "ask"]
ReviewState = Literal["open", "approved", "cancelled"]


class ApprovedList(BaseModel):
    """One approved list as `ratings-approve` keeps it. `companies` and `settings` are null for a list approved before this change."""

    version: int
    approved_at: str
    approved_by: str
    submitted_by: str
    ratings: list[dict[str, Any]]  # the submitted list, as `CompanyRating` rows
    companies: list[dict[str, Any]] | None = None  # `company_id` and `left_out_by` of each company of the applied list
    settings: dict[str, Any] | None = None  # the settings of the newest run and the applied `links`
    review_id: str | None = None  # the review that made it, if one did
    values_copy: str | None = None  # the key of its values and Classification, as in its workspace


class BaseRef(BaseModel):
    """The approved list a review compares with, by what names it in `ReviewDoc.approved`: the lists are kept once, not once per review."""

    version: int
    approved_at: str

    @classmethod
    def of(cls, base: ApprovedList) -> BaseRef:
        return cls(version=base.version, approved_at=base.approved_at)

    def names(self, approved: ApprovedList) -> bool:
        return approved.version == self.version and approved.approved_at == self.approved_at


class Decision(BaseModel):
    answer: Answer
    change: Literal["joins", "leaves", "level"]
    before: str
    after: str
    by: str
    at: str


class Review(BaseModel):
    review_id: str
    name: str
    version: int
    state: ReviewState = "open"
    cut_off: str | None = None
    due: str | None = None
    leave_rule: LeaveRule = "second"
    base: BaseRef
    base_kept: list[str] = Field(default_factory=list)  # the members of the base that were kept with a `leaves` in the review that made it
    decisions: dict[str, Decision] = Field(default_factory=dict)  # by company id
    changes: list[dict[str, Any]] | None = None  # null while open; frozen from the submit on, and at a cancel
    summary: dict[str, Any] | None = None
    members: list[dict[str, Any]] | None = None
    started_by: str
    started_at: str
    approved_at: str | None = None
    sent_at_before: str | None = None  # when the list that was open at the start went to the project, for a cancel


class ReviewDoc(BaseModel):
    approved: list[ApprovedList] = Field(default_factory=list)  # oldest first
    reviews: list[Review] = Field(default_factory=list)  # oldest first


class ReviewStore:
    def __init__(self, dsn: str) -> None:
        self._repo = JsonDocumentRepo(dsn, NAMESPACE)
        self._read: dict[str, ReviewDoc] = {}  # a store lives for one request: the document is read once, not once per question

    def get(self, taxonomy_id: str) -> ReviewDoc:
        """The stored document; callers read it and do not change it (`change` does)."""
        if taxonomy_id not in self._read:
            self._read[taxonomy_id] = ReviewDoc.model_validate(self._repo.get(taxonomy_id) or {})
        return self._read[taxonomy_id]

    def change(self, taxonomy_id: str, edit: Callable[[ReviewDoc], None]) -> ReviewDoc:
        """Applies `edit` to the stored document under its lock; an exception from `edit` changes nothing."""

        def updater(stored: dict | None) -> dict:
            doc = ReviewDoc.model_validate(stored or {})
            edit(doc)
            return doc.model_dump(mode="json")

        self._read[taxonomy_id] = ReviewDoc.model_validate(self._repo.update(taxonomy_id, updater))
        return self._read[taxonomy_id]
