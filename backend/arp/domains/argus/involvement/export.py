"""The Excel file of a company's controversial activities: the verdicts, the evidence behind them and the rules they follow."""

from __future__ import annotations

import io
from collections.abc import Iterable, Iterator
from typing import Any
from uuid import UUID

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font
from sqlalchemy import select

from arp.db import models as m
from arp.db.session import transaction
from arp.domains.argus.involvement.model import Block, SearchedDocument
from arp.domains.argus.involvement.overview import ActivityVerdict, InvolvementOverview, overview
from arp.domains.argus.involvement.rules import VerdictRules, newest_rules
from arp.domains.argus.involvement.verdict import VerdictName

SHOWN: dict[VerdictName, str] = {
    "no_statement": "No statement possible", "involved": "Involved", "limited": "No sign confirmed, evidence incomplete",
    "not_involved_stated": "Not involved, stated by the company", "not_involved_derived": "Not involved, derived"}
_RULES = {
    "involved_above_pct": "Involved above, % of group revenue", "accept_denial": "A denial by the company is enough",
    "denial_max_age_years": "A denial may be older by, years", "max_unexplained_pct": "Unexplained revenue, at most, % of group revenue",
    "min_confidence": "Lowest accepted confidence", "use_profile": "The company profile must fit too", "require_search": "The document search must be complete",
    "nli_threshold": "Text match counts as named from, 0 to 1", "open_wording": "Open wording"}
_VERDICTS = ["Company", "Financial year", "Activity", "Proposed verdict", "Confidence", "Reasons", "Confirmed verdict", "Confirmed by", "Confirmed on",
             "Changed since confirmed", "Unexplained revenue %", "Rules version", "Evidence collected on"]
_EVIDENCE = ["Activity", "Kind", "Result", "Text", "Note", "Document", "Page", "Document year", "Link", "Share of revenue from %", "Share of revenue to %",
             "Added or corrected by", "Rejected by"]
_DOCUMENTS = ["Document", "Document year", "Searched", "Pages", "Pages without readable text", "Language", "Search words fit the language"]
_LANGUAGES = {"en": "English", "de": "German", "fr": "French", "es": "Spanish", "it": "Italian", "nl": "Dutch"}  # what `detect_language` knows
_NOT_RECORDED = "This search did not record its documents. Collect again."
_WIDTH = {"Document": 50, "Text": 70, "Note": 40, "Reasons": 50, "Value": 70, "Definition": 60, "Search words": 60, "Activity": 32, "Rule": 45, "Proposed verdict": 38, "Confirmed verdict": 38}


def _verdicts(company: str, shown: InvolvementOverview) -> Iterator[list[Any]]:
    for a in shown.activities:
        c = a.confirmed
        yield [company, shown.year, a.name, SHOWN[a.verdict], a.confidence, "\n".join(a.reasons), c and SHOWN[c.verdict], c and c.confirmed_by, c and c.confirmed_at[:10],
               a.changed_since_confirmed, shown.unexplained_pct, shown.rules_version, shown.collected_at and shown.collected_at[:10]]


def _block_name(block: Block) -> str:
    if block.kind == "profile":
        return "Company profile"
    return f"Segment {block.segment}" if block.kind == "segment" else f"Other revenue in {block.segment or 'the group'}"


def _evidence(a: ActivityVerdict, blocks: dict[str, Block], titles: dict[str, str]) -> Iterator[list[Any]]:
    def document(doc_id: str | None) -> str | None:
        return doc_id and titles.get(doc_id, doc_id)

    for i in a.items:
        yield [a.name, "Evidence item", i.effect, i.quote, i.note, document(i.doc_id), i.page, i.doc_year, i.url, i.share_low_pct, i.share_high_pct, i.added_by, i.rejected_by]
    for f in a.fits:
        block = blocks[f.block]
        yield [a.name, _block_name(block), f"{f.answer}, {f.level}" if f.level else f.answer, block.text, f.note, document(block.source.doc_id), block.source.page,
               block.source.doc_year, None, None, None, f.corrected_by, None]
    if s := a.search:
        yield [a.name, "Document search", "complete" if s.search_complete else "incomplete", ", ".join(s.words), f"{s.passages} passages in {s.documents} documents", *[None] * 8]


def _documents(documents: list[SearchedDocument] | None) -> Iterator[list[Any]]:
    yes_no = {True: "yes", False: "no", None: "unknown"}
    if documents is None:
        yield [_NOT_RECORDED]
    for d in documents or []:
        known = [d.pages, ", ".join(map(str, d.empty_pages)) or None, _LANGUAGES.get(d.language or "", "unknown"), yes_no[d.words_fit]] if d.searched else [None] * 4
        yield [d.title, d.year, yes_no[d.searched], *known]


def _rules(rules: VerdictRules) -> Iterator[list[Any]]:
    for name, label in _RULES.items():
        value = getattr(rules, name)
        yield [label, "off" if value is None else "\n".join(value) if isinstance(value, list) else value]
    yield []
    yield ["Activity", "Definition", "Search words", "Related industries (NACE)"]
    for a in rules.activities:
        yield [a.name, a.definition, ", ".join(a.search_words), ", ".join(a.related_nace)]


def _sheet(book: Workbook, title: str, header: list[str], rows: Iterable[list[Any]]) -> None:
    sheet = book.create_sheet(title)
    for r, row in enumerate([header, *rows], 1):
        for c, value in enumerate(row, 1):
            cell = sheet.cell(r, c, ILLEGAL_CHARACTERS_RE.sub("", value) if isinstance(value, str) else value)
            if isinstance(value, str):
                cell.data_type = "s"  # a quote that starts with "=" stays text
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            cell.font = Font(bold=r == 1)
    for c, name in enumerate(header, 1):
        sheet.column_dimensions[sheet.cell(1, c).column_letter].width = _WIDTH.get(name, 18)
    sheet.freeze_panes = "A2"


def workbook(dsn: str, company_id: UUID, year: int | None) -> tuple[str, bytes]:
    """The company's name and the file."""
    shown, rules = overview(dsn, company_id, year), newest_rules(dsn)
    with transaction(dsn) as s:
        company = s.get_one(m.Company, company_id).name
        titles = {doc_id: title for doc_id, title in s.execute(select(m.Document.doc_id, m.Document.title).where(m.Document.company_id == company_id))}
    blocks = {b.id: b for b in shown.blocks}
    book = Workbook()
    book.remove(book.active)
    _sheet(book, "Verdicts", _VERDICTS, _verdicts(company, shown))
    _sheet(book, "Evidence", _EVIDENCE, (row for a in shown.activities for row in _evidence(a, blocks, titles)))
    _sheet(book, "Searched documents", _DOCUMENTS, _documents(shown.documents) if shown.collected_at else [])
    _sheet(book, "Rules", ["Rule", "Value"], [["Version", rules.version], ["Saved by", rules.saved_by or "Standard"], *_rules(rules)])
    out = io.BytesIO()
    book.save(out)
    return company, out.getvalue()
