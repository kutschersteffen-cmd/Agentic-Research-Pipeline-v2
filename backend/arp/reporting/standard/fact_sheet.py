"""The one-page fact sheet of a company (spec company-page, slice 4): what Overview says, in its names and its order.
The `company` report stays the long version. Excel is written by `xlsx`; the other formats by `fact_sheet_files`."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from textwrap import wrap

from arp.core.regions import country_name
from arp.reporting.standard.company import CompanyInputs, Segment, not_shown
from arp.reporting.standard.company_overview import (
    fact_sections,
    figure_sections,
    in_billions,
    money_num,
)
from arp.reporting.standard.content import (
    Label,
    Num,
    ReportContent,
    Section,
    Table,
    cell_text,
    said,
    sentence_text,
)

KEY_FIGURES = "Key figures"
FINANCIALS = "Financials"
ABOUT = "What the company does"
NOTES = ("Sources", "Not shown")
_AXES = {"segment": "By segment", "operating_segment": "By segment", "geography": "By region", "product_company": "By product line"}
_REGION_CODES = {"EMEA", "APAC", "LATAM", "ASEAN"}
_MAX_PARTS, _MAX_PARTS_OF_THREE = 8, 5  # lines of a breakdown; fewer when there are three, so that the page holds them
_MAX_HOLDERS = 5
_CUT = {"title": 48, "subtitle": 110, "label": 50, "value": 50, "line": 340, "source": 150}  # characters
_ABOUT_LINES, _ABOUT_WIDTH = 10, 34  # the description and its source on the slide, which has the least room; characters in a line


def segment_name(name: str, axis: str) -> str:
    """A segment's name as the page shows it (`segmentName` in the frontend): the region `UNITED STATES` as `United States`."""
    if name == "Non-US":
        return "Rest of the world"
    words = name.removesuffix(" Segment")
    shouted = axis == "geography" and len(words) > 3 and words == words.upper() and words not in _REGION_CODES
    return re.sub(r"\b[a-z]", lambda m: m[0].upper(), words.lower()) if shouted else words


def _breakdown(axis: str, parts: list[Segment], year: int | None, limit: int) -> Section:
    billions = in_billions((p.value, p.unit) for p in parts)
    rows = tuple(
        (Label(segment_name(p.name, axis)), money_num((p.value, p.unit), f"segment.{axis}.{p.name}", billions=billions),
         None if p.share_pct is None else Num(p.share_pct, "pct1", f"segment.{axis}.{p.name}.share"))
        for p in parts[:limit]
    )  # fmt: skip
    heading = _AXES[axis] + (f", FY{year}" if year else "") + (f" (largest {limit})" if len(parts) > limit else "")
    return Section(heading, table=Table(("Name", "Revenue", "Share"), rows))


def _breakdowns(c: CompanyInputs) -> list[Section]:
    found = [(axis, parts) for axis in _AXES if (parts := [s for s in c.segments if s.axis == axis])]
    limit = _MAX_PARTS if len(found) < 3 else _MAX_PARTS_OF_THREE
    return [_breakdown(axis, parts, parts[0].fy or c.segment_year, limit) for axis, parts in found]


def _sources(c: CompanyInputs) -> Section | None:
    names = sorted({label for label, _ in c.sources})
    return Section("Sources", (said(Label(", ".join(names)), "."),)) if names else None


def _held_in(section: Section) -> Section:
    """Only the largest weights: a company of a large index is in every portfolio."""
    rows = section.table.rows
    if section.heading != "Held in" or len(rows) <= _MAX_HOLDERS:
        return section
    return Section(f"Held in (largest {_MAX_HOLDERS})", table=Table(section.table.columns, rows[:_MAX_HOLDERS]))


def build(c: CompanyInputs, as_of: date) -> ReportContent:
    figures = {s.heading: s for s in figure_sections(c.overview)}
    facts = [figures.get("At a glance"), *map(_held_in, fact_sections(c.overview))]
    sections = [figures.get(KEY_FIGURES), figures.get(ABOUT), *_breakdowns(c), figures.get(FINANCIALS), *facts, _sources(c), not_shown(c)]
    ticker = dict(c.overview.glance).get("Ticker")
    subtitle = " · ".join(filter(None, ["Fact sheet", ticker, c.sector, c.country and country_name(c.country)]))
    return ReportContent(c.name, subtitle, as_of, tuple(s for s in sections if s is not None), one_page=True)


# ---- the page the writers draw ---------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Block:
    """A heading with lines or a table; `columns` is empty where the table needs no head."""

    heading: str
    lines: tuple[str, ...] = ()
    columns: tuple[str, ...] = ()
    rows: tuple[tuple[str, ...], ...] = ()
    shares: tuple[float, ...] = ()  # percent per row, for the bars

    def texts(self) -> list[str]:
        return [self.heading, *self.lines, *self.columns, *(t for r in self.rows for t in r)]


@dataclass(frozen=True)
class Page:
    title: str
    subtitle: str
    figures: tuple[tuple[str, str, str], ...]  # label, value and what it refers to
    about: tuple[Block, ...]
    breakdowns: tuple[Block, ...]
    financials: tuple[Block, ...]
    facts: tuple[Block, ...]
    notes: tuple[Block, ...]
    closing: str

    def drawn(self, columns: Iterable[tuple[Block, ...]]) -> list[str]:
        """Every text in the order a writer draws it, which puts the blocks in `columns`."""
        return [self.title, self.subtitle, *(t for f in self.figures for t in f), *(t for col in columns for b in col for t in b.texts()), self.closing]


def _cut(text: str, place: str) -> str:
    return text if len(text) <= _CUT[place] else text[: _CUT[place] - 1].rstrip() + "…"


def _about(description: str, source: str) -> tuple[str, str]:
    """The longer the title of the source, the shorter the description."""
    source = _cut(source, "source")
    lines = _ABOUT_LINES - len(wrap(source, _ABOUT_WIDTH))
    return " ".join(wrap(description, _ABOUT_WIDTH, max_lines=lines, placeholder="…", break_on_hyphens=False, break_long_words=False)), source


def _figure(row: tuple) -> tuple[str, str, str]:
    label, value, year, share = map(cell_text, row)
    if label == "Rating" and row[1] is None:
        return label, value, "not rated yet"
    return _cut(label, "label"), value, " · ".join(filter(None, [row[2] and year, row[3] and f"{share} of revenue"]))


def _block(section: Section) -> Block:
    texts = [sentence_text(s) for s in section.sentences]
    lines = _about(*texts) if section.heading == ABOUT else tuple(_cut(t, "line") for t in texts)
    if section.table is None:
        return Block(section.heading, lines)
    rows = tuple((_cut(cell_text(r[0]), "label"), *(_cut(cell_text(c), "value") for c in r[1:])) for r in section.table.rows)
    shares = tuple(r[2].value if r[2] else 0.0 for r in section.table.rows) if section.table.columns == ("Name", "Revenue", "Share") else ()
    return Block(section.heading, lines, section.table.columns if section.heading == FINANCIALS else (), rows, shares)


def page_of(content: ReportContent) -> Page:
    by_kind: dict[str, list[Block]] = {"about": [], "breakdowns": [], "financials": [], "facts": [], "notes": []}
    figures: tuple[tuple[str, str, str], ...] = ()
    for section in content.sections:
        if section.heading == KEY_FIGURES:
            figures = tuple(_figure(r) for r in section.table.rows)
            continue
        block = _block(section)
        kind = "breakdowns" if block.shares else "about" if section.heading == ABOUT else "financials" if section.heading == FINANCIALS else "notes" if section.heading in NOTES else "facts"
        by_kind[kind].append(block)
    subtitle = f"{_cut(content.subtitle, 'subtitle')} · {content.as_of.isoformat()}"
    return Page(_cut(content.title, "title"), subtitle, figures, **{k: tuple(v) for k, v in by_kind.items()}, closing=sentence_text(content.closing))
