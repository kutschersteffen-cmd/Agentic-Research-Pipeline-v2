"""The results of one Argus project (spec fast-rfp-and-reports, slice 3): per field the companies with a value and the
share a person approved, per company the cells with a value. The full table of companies and fields is only in Excel."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from arp.reporting.standard.content import NO_DATA, Label, Num, Quoted, ReportContent, Section, Table, empty_section, said

SHOWN = ("approved", "unreviewed", "calculated")  # cells whose value is shown
MARKS = {"approved": "", "unreviewed": "not reviewed", "calculated": "calculated", "not_disclosed": "not disclosed"}
IN_REVIEW = "needs_you"


@dataclass(frozen=True)
class ResultCellIn:
    value: object
    unit: str | None
    status: str


@dataclass(frozen=True)
class ProjectInputs:
    project: str
    year: int | None
    fields: list[tuple[str, str]]  # field id, name
    rows: list[tuple[str, dict[str, ResultCellIn]]]  # company name, its cells by field id


def _has_value(cell: ResultCellIn) -> bool:
    return cell.status in SHOWN and cell.value is not None


def _per_field(inp: ProjectInputs) -> Section:
    heading = "Companies with a value per field"
    if not inp.fields:
        return empty_section(heading)
    rows = []
    for fid, name in inp.fields:
        have = [c for _, cells in inp.rows if (c := cells.get(fid)) is not None and _has_value(c)]
        approved = sum(1 for c in have if c.status == "approved")
        share = Num(approved / len(have) * 100, "pct1", f"{fid}.approved_share") if have else None
        rows.append((Label(name), Num(len(have), "int", f"{fid}.companies"), share))
    return Section(heading, table=Table(("Field", "Companies with a value", "Share approved"), tuple(rows)))


def _per_company(inp: ProjectInputs) -> Section:
    heading = "Values per company"
    if not inp.rows:
        return empty_section(heading)
    rows = tuple((Label(name), Num(sum(1 for c in cells.values() if _has_value(c)), "int", f"{name}.cells")) for name, cells in inp.rows)
    return Section(heading, table=Table(("Company", "Cells with a value"), rows))


def _value_cell(cell: ResultCellIn, source: str):
    if cell.status == "not_disclosed" or cell.value is None:
        return None
    if isinstance(cell.value, bool) or not isinstance(cell.value, int | float):
        return Quoted(str(cell.value), source)
    return Num(cell.value, "number", source)


def _full(inp: ProjectInputs) -> Section:
    rows = tuple(
        (Label(company), Label(name), _value_cell(cell, f"{company}.{fid}"), Label(cell.unit or ""), Label(MARKS[cell.status]))
        for company, cells in inp.rows
        for fid, name in inp.fields
        if (cell := cells.get(fid)) is not None and (_has_value(cell) or cell.status == "not_disclosed")
    )
    if not rows:
        return Section("All values", (said(NO_DATA),), excel_only=True)
    return Section("All values", table=Table(("Company", "Field", "Value", "Unit", "Mark"), rows), excel_only=True)


def _not_shown(inp: ProjectInputs) -> Section | None:
    n = sum(1 for _, cells in inp.rows for c in cells.values() if c.status == IN_REVIEW)
    if not n:
        return None
    line = said(Num(n, "int", "cells.in_review"), " value is still in review and not shown" if n == 1 else " values are still in review and not shown")
    return Section("Not shown", (line,))


def build(inp: ProjectInputs, as_of: date) -> ReportContent:
    year = (said("Results of the year ", Label(str(inp.year)), "."),) if inp.year else ()
    first = Section("Overview", year + (said(Num(len(inp.rows), "int", "companies"), " company and " if len(inp.rows) == 1 else " companies and ",
                                          Num(len(inp.fields), "int", "fields"), " field." if len(inp.fields) == 1 else " fields."),))
    sections = (first, _per_field(inp), _per_company(inp), _full(inp), _not_shown(inp))
    return ReportContent(inp.project, "Project results", as_of, tuple(s for s in sections if s is not None))
