"""The evidence document of a company and financial year, as `app_documents` stores it."""

from __future__ import annotations

from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field

BlockKind = Literal["segment", "other", "profile"]
Answer = Literal["stated", "denied", "possible", "unlikely", "unclear"]
Effect = Literal["for", "against", "neutral", "open"]
Level = Literal["high", "medium", "low"]  # how sure an `unlikely` is
Sort = Literal["sells", "own_use", "mention", "denied"]


class TextSource(BaseModel):
    """Where a text stands. `doc_year` is the financial year the document reports on, None when it is unknown."""

    doc_id: str | None = None
    doc_year: int | None = None
    page: int | None = None


class RevenueAmount(BaseModel):
    value: float
    unit: str | None = None


class Block(BaseModel):
    """A text of the company an activity could be part of. Without `text` nothing can be said about it."""

    id: str
    kind: BlockKind
    segment: str | None = None
    text: str | None = None
    source: TextSource = TextSource()
    nace: list[str] = []
    amount: RevenueAmount | None = None


class Fit(BaseModel):
    """What the model says about one activity in one block, with the raw signals `level.py` reads."""

    block: str
    activity: str
    answer: Answer
    quote: str | None = None
    entailment: float | None = None  # None without the `models` extra
    note: str | None = None
    corrected_by: str | None = None  # the person whose answer replaced the model's


class DroppedCorrection(BaseModel):
    """A person's answer the new collection could not keep, because no block has the same kind, segment and text."""

    kind: BlockKind
    segment: str | None
    activity: str
    answer: Answer
    note: str | None
    corrected_by: str


class SearchPassage(BaseModel):
    chunk_id: str
    text: str
    source: TextSource
    sort: Sort | None = None
    quote: str | None = None


class SearchRecord(BaseModel):
    activity: str
    words: list[str]
    documents: int  # indexed documents that were searched
    passages: list[SearchPassage]
    search_complete: bool


class SearchedDocument(BaseModel):
    """A document of the company at the time of the collection. Only one that is indexed is searched; of the others the text is
    not known."""

    doc_id: str
    title: str
    year: int | None  # the financial year it reports on
    searched: bool
    pages: int | None = None  # None when the stored text has no page breaks
    empty_pages: list[int] = []  # the pages without a letter or a digit
    language: str | None = None  # None when it was not recognised
    words_fit: bool | None = None  # whether the search words are in its language; None when that is unknown


class Item(BaseModel):
    id: str = Field(default_factory=lambda: f"itm_{uuid4().hex[:12]}")
    activity: str
    effect: Effect
    kind: Literal["fit", "passage", "published", "analyst"]
    block: str | None = None  # the block of an item made from a fit
    quote: str | None = None
    doc_id: str | None = None
    doc_year: int | None = None
    page: int | None = None
    url: str | None = None
    note: str | None = None
    share_low_pct: float | None = None
    share_high_pct: float | None = None
    rejected_by: str | None = None
    added_by: str | None = None


class Finding(BaseModel):
    """A rule of the schema that an answer or a computed share broke, with its sentence; `row` is the block, the item or the activity."""

    row: str
    field_id: str
    rule: str
    level: int
    sentence: str


class Evidence(BaseModel):
    company_id: str
    year: int
    collected_at: str
    group_revenue: RevenueAmount | None
    consolidation: RevenueAmount | None  # "consolidation and other"
    blocks: list[Block]
    fits: list[Fit]
    searches: list[SearchRecord]
    documents: list[SearchedDocument] | None = None  # None for evidence collected before this was recorded
    items: list[Item]
    activity_hashes: dict[str, str]  # activity -> hash of the definition and search words this was collected with
    dropped_corrections: list[DroppedCorrection] = []
    findings: list[Finding] = []  # empty for evidence collected before the schema checks
