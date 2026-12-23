"""The voting season of one year (spec fast-rfp-and-reports, slice 3): the figures of the votes page for that year
and fund, the companies with the highest share against, and the items voted against management."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from arp.reporting.standard.content import (
    Chart,
    Label,
    Num,
    Quoted,
    ReportContent,
    Section,
    Series,
    Table,
    empty_section,
    said,
)

MIN_VOTED_FOR_RANKING = 5  # the rule of the votes page


@dataclass(frozen=True)
class Figures:
    meetings: int
    items: int
    voted: int
    against_management: int
    against_pct: float


@dataclass(frozen=True)
class VoteLine:
    company: str
    meeting_date: date | None
    item_number: str | None
    description: str | None
    vote: str | None
    rationale: str | None


def _figures_cells(f: Figures, key: str) -> tuple[Num, ...]:
    return (Num(f.items, "int", f"{key}.items"), Num(f.voted, "int", f"{key}.voted"),
            Num(f.against_management, "int", f"{key}.against_management"), Num(f.against_pct, "pct1", f"{key}.against_pct"))


_COLUMNS = ("Items", "Voted", "Against management", "Against")


def _totals(f: Figures, year: int, fund: str | None) -> Section:
    if not f.items:
        return empty_section("Totals")
    n = _figures_cells(f, "totals")
    scope = said(" for ", Label(fund)) if fund else ()
    first = said(Num(f.meetings, "int", "totals.meetings"), " meeting in " if f.meetings == 1 else " meetings in ", Label(str(year)), *scope, " with ", n[0], " items.")
    second = said(n[1], " items were voted, ", n[2], " of them against management (", n[3], " of all items).")
    return Section("Totals", (first, second))


def _grouped(heading: str, key_label: str, rows: list[tuple[str, Figures]], *, chart: bool = False) -> Section:
    if not rows:
        return empty_section(heading)
    cells = tuple((Label(k), *_figures_cells(f, f"{heading}.{k}")) for k, f in rows)
    table = Table((key_label, *_COLUMNS), cells)
    drawn = Chart("bar", key_label, tuple(k for k, _ in rows), (Series("Against", tuple(c[4] for c in cells)),)) if chart else None  # type: ignore[arg-type]
    return Section(heading, table=table, chart=drawn)


def _ranking(rows: list[tuple[str, Figures]]) -> Section:
    heading = "Companies with the highest share against"
    if not rows:
        return empty_section(heading)
    section = _grouped(heading, "Company", rows)
    rule = said("Only companies with at least ", Num(MIN_VOTED_FOR_RANKING, "int", "MIN_VOTED_FOR_RANKING"), " voted items are ranked.")
    return Section(heading, (rule,), section.table)


def against_items(lines: list[VoteLine]) -> Section:
    heading = "Items against management"
    if not lines:
        return empty_section(heading)
    quoted = lambda text, what: Quoted(text, what) if text else None  # noqa: E731
    rows = tuple(
        (Label(v.company), Label(v.meeting_date.isoformat()) if v.meeting_date else None, Label(v.item_number) if v.item_number else None,
         quoted(v.description, "vote item"), Label(v.vote) if v.vote else None, quoted(v.rationale, "vote rationale"))
        for v in lines
    )
    return Section(heading, table=Table(("Company", "Date", "Item", "Description", "Vote", "Rationale"), rows))


def build(
    year: int, as_of: date, fund: str | None, totals: Figures, by_category: list[tuple[str, Figures]],
    by_region: list[tuple[str, Figures]], top_against: list[tuple[str, Figures]], against_lines: list[VoteLine],
) -> ReportContent:
    sections = (
        _totals(totals, year, fund), _grouped("Votes by category", "Category", by_category, chart=True),
        _grouped("Votes by region", "Region", by_region), _ranking(top_against), against_items(against_lines),
    )
    return ReportContent(f"Voting season {year}", fund or "All funds", as_of, sections)
