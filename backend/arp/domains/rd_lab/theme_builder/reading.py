"""What a company's stored reading says when it is read (spec theme-company-reading): the share, the level, the risks and
opportunities that are proven, and what the company does about them. No model call; the run stored the two readings and where
each quote was found, and this module decides what to show."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel

from arp.config import Settings, get_settings
from arp.db.runs import RunStore
from arp.research.company_reading import (
    CompanyReadingCheck,
    Level,
    Proven,
    ProvenBusiness,
    ProvenItem,
    StoredReading,
    reading_level,
    share_range,
)

ManagementState = Literal["stated", "not_mentioned", "not_proven"]


class ReadingSource(BaseModel):
    quote: str
    title: str
    page: int | None = None
    url: str | None = None


class ReadingBusiness(BaseModel):
    name: str
    revenue: str
    matches: Literal["fully", "partly", "no"]
    source: ReadingSource | None = None  # none when the quote was not found
    amount: float | None = None  # the number in `revenue`, only when all businesses of the reading agree with the share


class ReadingItem(BaseModel):
    title: str
    text: str
    source: ReadingSource
    management_state: ManagementState
    management: str | None = None
    management_source: ReadingSource | None = None


class ReadingDocument(BaseModel):
    title: str
    url: str | None = None


class CompanyReading(BaseModel):
    businesses: list[ReadingBusiness]
    share_low: float | None
    share_high: float | None
    calculation: str
    share_note: str
    fossil_power_pct: float | None
    fossil_power_source: ReadingSource | None
    risks: list[ReadingItem]
    opportunities: list[ReadingItem]
    risks_left_out: int
    opportunities_left_out: int
    document: ReadingDocument


_NUMBER = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?")
_SHARE_TOLERANCE = 1.0  # percentage points


def _first_number(revenue: str) -> tuple[float, str] | None:
    """The first number of a printed revenue and the text without it; None when it has none or is negative or in brackets."""
    found = _NUMBER.search(revenue)
    if found is None:
        return None
    before = re.sub(r"[^\d(\-−)]+$", "", revenue[: found.start()])  # a currency, a code or a word between the sign and the number does not hide it
    if before.endswith(("(", "-", "−")):
        return None
    rest = "".join((revenue[: found.start()] + revenue[found.end():]).split()).lower()
    return float(found.group().replace(",", "")), rest


def _amounts(businesses: list[ProvenBusiness], low: float | None, high: float | None) -> list[float | None]:
    """The revenue of each business as a number, or none for all: they need the same unit and must give the share of the reading."""
    none: list[float | None] = [None] * len(businesses)
    if len(businesses) < 2 or low is None or high is None:
        return none
    numbers = [_first_number(b.revenue) for b in businesses]
    if any(n is None for n in numbers) or len({n[1] for n in numbers if n}) != 1:
        return none
    amounts = [n[0] for n in numbers if n]
    total = sum(amounts)
    if total <= 0:
        return none
    fully = sum(a for a, b in zip(amounts, businesses, strict=True) if b.matches == "fully")
    partly = sum(a for a, b in zip(amounts, businesses, strict=True) if b.matches == "partly")
    if abs(100 * fully / total - low) > _SHARE_TOLERANCE + 1e-9 or abs(100 * (fully + partly) / total - high) > _SHARE_TOLERANCE + 1e-9:
        return none
    return list(amounts)


def _source(quote: Proven | None, stored: StoredReading) -> ReadingSource | None:
    if quote is None or not quote.found:
        return None
    return ReadingSource(quote=quote.quote, title=stored.document.title, page=quote.page, url=stored.document.url)


def _checked(check: CompanyReadingCheck, kind: str, index: int):
    return next((c for c in check.items if c.kind == kind and c.index == index), None)


def _item(item: ProvenItem, kind: str, index: int, stored: StoredReading) -> ReadingItem | None:
    """The item if its quote was found and the check supports it; an item the check does not name is not supported."""
    verdict = _checked(stored.check, kind, index)
    source = _source(item.evidence, stored)
    if source is None or verdict is None or not verdict.supported:
        return None
    management_source = _source(item.management_evidence, stored) if item.management else None
    if item.management and management_source is not None and verdict.management_supported:
        state: ManagementState = "stated"
    elif not item.management and verdict.management_supported:
        state = "not_mentioned"
    else:
        state = "not_proven"
    stated = state == "stated"
    return ReadingItem(
        title=item.title, text=item.text, source=source, management_state=state,
        management=item.management if stated else None, management_source=management_source if stated else None)


def _items(items: list[ProvenItem], kind: str, stored: StoredReading) -> tuple[list[ReadingItem], int]:
    shown = [r for i, item in enumerate(items) if (r := _item(item, kind, i, stored)) is not None]
    return shown, len(items) - len(shown)


def stored_reading(row: dict | None) -> StoredReading | None:
    return StoredReading.model_validate(row) if row else None


def shares(stored: StoredReading) -> tuple[float | None, float | None]:
    return share_range(stored.draft, stored.check)


def level(stored: StoredReading, settings: Settings | None = None) -> Level:
    return reading_level(stored, settings or get_settings())


def view(stored: StoredReading) -> CompanyReading:
    draft = stored.draft
    low, high = shares(stored)
    risks, risks_left = _items(draft.risks, "risk", stored)
    opportunities, opportunities_left = _items(draft.opportunities, "opportunity", stored)
    fossil = _source(draft.fossil_power_evidence, stored) if stored.check.fossil_power_supported else None
    return CompanyReading(
        businesses=[
            ReadingBusiness(name=b.name, revenue=b.revenue, matches=b.matches, source=_source(b.evidence, stored), amount=amount)
            for b, amount in zip(draft.businesses, _amounts(draft.businesses, low, high), strict=True)],
        share_low=low, share_high=high, calculation=draft.calculation, share_note=stored.check.share_note,
        fossil_power_pct=draft.fossil_power_pct if fossil else None, fossil_power_source=fossil,
        risks=risks, opportunities=opportunities, risks_left_out=risks_left, opportunities_left_out=opportunities_left,
        document=ReadingDocument(title=stored.document.title, url=stored.document.url))


def stored_readings(run_store: RunStore, run_id: str) -> dict[str, StoredReading]:
    """The readings in the result rows of the run, as the run stored them, by company."""
    found: dict[str, StoredReading] = {}
    for row in run_store.read_results(run_id):
        matches = row.get("company_matches") or []
        stored = stored_reading(row.get("company_reading"))
        if stored:
            found[matches[0]["company_id"] if matches else row.get("company_id")] = stored
    return found


def stored_reading_of(run_store: RunStore, run_id: str, company_id: str) -> StoredReading | None:
    return stored_readings(run_store, run_id).get(company_id)


class ExportCells(BaseModel):
    """What the export file prints of a reading, in the columns `READING_COLUMNS`."""

    share_low_pct: str = ""
    share_high_pct: str = ""
    coal_gas_power_pct: str = ""
    risks: str = ""
    opportunities: str = ""


def _number(value: float | None) -> str:
    return "" if value is None else f"{round(value, 1):g}"


_MANAGEMENT_WORDS = {"not_mentioned": "not mentioned", "not_proven": "not proven"}


def _cell(items: list[ReadingItem]) -> str:
    """`title (p. 12): what the company does`, the items joined with ` | `."""
    return " | ".join(
        f"{i.title}{f' (p. {i.source.page})' if i.source.page else ''}: {i.management if i.management_state == 'stated' else _MANAGEMENT_WORDS[i.management_state]}"
        for i in items)


def export_cells(stored: StoredReading) -> ExportCells:
    shown = view(stored)
    return ExportCells(
        share_low_pct=_number(shown.share_low), share_high_pct=_number(shown.share_high), coal_gas_power_pct=_number(shown.fossil_power_pct),
        risks=_cell(shown.risks), opportunities=_cell(shown.opportunities))
