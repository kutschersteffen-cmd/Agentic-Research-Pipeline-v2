"""Turns what a run read from an issuer's green bond report (the `gbf_*` facts) into pools and figures to calculate with.

A model reads what the report prints and answers what a figure stands for; the fixed rules here decide what counts. What a
rule keeps out stays visible with its reason."""

from __future__ import annotations

import re
from collections.abc import Iterable

from pydantic import BaseModel

from arp.domains.argus.green_bonds.model import Level
from arp.domains.argus.green_bonds.package import FigureEntry, Package, PoolBondEntry, PoolEntry
from arp.schemas.common import Citation
from arp.schemas.datapoints import ExtractedField

IMPACT = {"gbf_avoided_co2": "ghg_avoided", "gbf_capacity": "re_capacity", "gbf_generation": "re_generation", "gbf_energy_savings": "energy_savings"}
REFERENCES = ("gbf_reference_amount", "gbf_eligible_assets", "gbf_allocated")  # the first the report states
EFFECTS = {  # what a CO2 figure can be other than avoided
    "stored": "The CO2 is stored, not avoided",
    "emitted": "The projects emit this CO2",
    "enabled": "The CO2 is avoided by others whom the projects only connect",
}
SAME_SUM = 0.001  # of a total: how far its parts may miss it by rounding
_ISIN = re.compile(r"\b[A-Z]{2}[A-Z0-9]{9}\d\b")
_TOTAL = re.compile(r"\b(total|overall|all green bonds)\b", re.I)


class HeldBond(BaseModel):
    isin: str
    issue_year: int | None = None


def package_of(rows: list[ExtractedField], issuer: str, bonds: list[HeldBond], said: dict[str, str] | None = None) -> Package:
    """One pool for each bond the report has CO2 figures for, by name or by issue year, and one for all others. `said` is what
    a person answers for the whole report where it leaves a question open, such as `{"share": "financed"}`."""
    rows = [_with_answers(r, said or {}) for r in rows if _source(r)]  # ARP shows no figure without the page it is from
    note = "Answered by a person: " + ", ".join(f"{k} = {v}" for k, v in said.items()) if said else None
    slug = re.sub(r"[^a-z0-9]+", "-", issuer.lower()).strip("-")
    pools: dict[str, PoolEntry] = {}
    lines: dict[str, list[ExtractedField]] = {}
    for bond in bonds:
        level = next((lv for lv in ("bond", "issue_year") if _rows_at(rows, lv, bond, "gbf_avoided_co2")), "portfolio")
        pool_id = ":".join([slug, level, *([bond.isin] if level == "bond" else [str(bond.issue_year)] if level == "issue_year" else [])])
        if pool_id not in pools:
            pools[pool_id] = PoolEntry(pool_id=pool_id, issuer=issuer, name=f"Green bond report of {issuer}", level=level, note=note)
            lines[pool_id] = _rows_at(rows, level, bond)
            pools[pool_id].allocated_share = _allocated_share(lines[pool_id])
        pools[pool_id].bonds.append(_covered(rows, bond))
    return Package(pools=list(pools.values()), figures=[f for pool_id, own in lines.items() for f in _figures(own, pool_id)])


def _source(row: ExtractedField) -> Citation | None:
    return next((c for c in row.citations if c.page and c.source_filename), None)


def _with_answers(row: ExtractedField, said: dict[str, str]) -> ExtractedField:
    missing = [f"{k}={v}" for k, v in said.items() if k not in _answers(row)]
    return row.model_copy(update={"qualifiers": [*row.qualifiers, *missing]}) if row.field_id in IMPACT and missing else row


def _answers(row: ExtractedField) -> dict[str, str]:
    return dict(q.split("=", 1) for q in row.qualifiers if "=" in q)


def _amount(row: ExtractedField) -> float | None:
    return row.canonical_value if row.canonical_value is not None else row.value if isinstance(row.value, float) else None


def _names_of(rows: list[ExtractedField], bond: HeldBond) -> set[str]:
    """The names the report uses for a bond: its ISIN, the object it prints the ISIN for, or the only bond it names without an
    ISIN and with the year of issue ("Issue of 4 April 2024")."""
    named = {r.object_name for r in rows if r.object_name and (r.field_id == "gbf_isin" and bond.isin in str(r.value))}
    single = {r.object_name for r in rows if r.object_type == "issue" and _answers(r).get("level") == "bond" and r.object_name and not _ISIN.search(r.object_name)}
    of_year = {n for n in single if bond.issue_year and str(bond.issue_year) in n}
    return {n.lower() for n in {bond.isin, *named, *(of_year if len(of_year) == 1 else ())}}


def _rows_at(rows: list[ExtractedField], level: Level, bond: HeldBond, field: str | None = None) -> list[ExtractedField]:
    found = [r for r in rows if _answers(r).get("level", "portfolio") == level and _amount(r) is not None and field in (None, r.field_id)]
    if level == "bond":
        names = _names_of(rows, bond)
        return [r for r in found if any(n in (r.object_name or "").lower() for n in names)]
    if level == "issue_year":
        return [r for r in found if bond.issue_year and str(bond.issue_year) in (r.object_name or "")]
    return found


def _covered(rows: list[ExtractedField], bond: HeldBond) -> PoolBondEntry:
    """A bond issued after the reporting year is not in the report, nor is one that a list of the bonds with ISINs leaves out."""
    names = _names_of(rows, bond)
    listed = any((r.object_name or "").lower() in names for r in rows)
    isins = any(_ISIN.search(f"{r.object_name} {r.value}") for r in rows)
    last_year = max((int(r.period_end[:4]) for r in rows if r.period_end), default=None)
    if not listed and isins:
        return PoolBondEntry(isin=bond.isin, relation="older_bond", note="The report lists its bonds and not this one.")
    if not listed and bond.issue_year and last_year and bond.issue_year > last_year:
        return PoolBondEntry(isin=bond.isin, relation="older_bond", note="Issued after the reporting year.")
    return PoolBondEntry(isin=bond.isin)


def _figures(rows: list[ExtractedField], pool_id: str) -> list[FigureEntry]:
    """`named`: the report sets its total against this very amount, so all of it stands behind the total."""
    uses = _newest(r for r in rows if r.field_id == "gbf_use_amount")
    reference = _reference(rows, uses)
    used = {r.object_name: _amount(r) for r in uses if reference and r.canonical_unit == reference.canonical_unit}
    categories = {r.object_name: str(r.value) for r in rows if r.field_id == "gbf_use_category" and r.value}
    figures = [_entry(r, "use_of_proceeds", pool_id, category=categories.get(r.object_name)) for r in _without_parts(uses, keep="parts")[0]]
    if reference:
        figures.append(_entry(reference, "pool_amount", pool_id))
    for field, name in IMPACT.items():
        counted, doubled = _without_parts(_once(_newest(r for r in rows if r.field_id == field)), keep="total")
        named = _amount(reference) if reference and reference.field_id == "gbf_reference_amount" and doubled and len(counted) == 1 else None
        for row in [*counted, *doubled]:
            answers = _answers(row)
            figures.append(_entry(
                row, name, pool_id, category=categories.get(row.object_name), timing=answers.get("timing"),
                yearly={"year": True, "total": False}.get(answers.get("span", "")),
                whole_project={"financed": False, "whole_project": True}.get(answers.get("share", "")),
                allocated_amount=named if row in counted and named else used.get(row.object_name), reference_amount=_amount(reference) if reference else None,
                reference_currency=reference.canonical_unit if reference else None,
                left_out="Part of another figure of the report" if row in doubled else _left_out(row, answers)))
    return figures


def _reference(rows: list[ExtractedField], uses: list[ExtractedField]) -> ExtractedField | None:
    """The amount the impact figures are divided by: the one the report names for it, else the assets behind the figures, else
    what is allocated; in the currency the uses are in, since a report may also account for a subsidiary in another one."""
    currencies = [r.canonical_unit for r in uses]
    for field in REFERENCES:
        if found := _newest(r for r in rows if r.field_id == field):
            return max(found, key=lambda r: (currencies.count(r.canonical_unit), _amount(r) or 0))
    return None


def _allocated_share(rows: list[ExtractedField]) -> float:
    """The part of the proceeds that is spent, where the report states the rest and does not divide by both together."""
    sure = [r for r in rows if not r.review_reasons]
    spent, rest = (_newest(r for r in sure if r.field_id == f) for f in ("gbf_allocated", "gbf_unallocated"))
    reference = _reference(rows, [r for r in rows if r.field_id == "gbf_use_amount"])
    if len(spent) != 1 or len(rest) != 1 or reference is None or not (rest[0].canonical_unit == spent[0].canonical_unit == reference.canonical_unit):
        return 1
    allocated, proceeds = _amount(spent[0]) or 0, (_amount(spent[0]) or 0) + (_amount(rest[0]) or 0)
    return allocated / proceeds if allocated and abs((_amount(reference) or 0) - allocated) <= SAME_SUM * allocated else 1


def _left_out(row: ExtractedField, answers: dict[str, str]) -> str | None:
    if row.review_reasons:
        return "The value waits for a person"
    if "level" not in answers:
        return "The report does not say which bonds the figure is for"
    if row.field_id != "gbf_avoided_co2":
        return None
    if "effect" not in answers:
        return "The report does not say whether the CO2 is avoided"
    if "span" not in answers:
        return "The report does not say whether the figure is for one year"
    return EFFECTS.get(answers["effect"])


def _newest(rows: Iterable[ExtractedField]) -> list[ExtractedField]:
    """The rows of the last period: a report repeats the figures of the years before."""
    rows = list(rows)
    last = max((r.period_end or "" for r in rows), default="")
    return [r for r in rows if (r.period_end or "") == last]


def _once(rows: list[ExtractedField]) -> list[ExtractedField]:
    """A report prints the same figure in a table and in its text: the row that waits for nobody and says most about it stays."""
    best: dict[tuple, ExtractedField] = {}
    for row in sorted(rows, key=lambda r: (bool(r.review_reasons), -len(_answers(r)))):
        best.setdefault((_amount(row), _answers(row).get("effect", "avoided")), row)
    return [r for r in rows if any(r is kept for kept in best.values())]


def _without_parts(rows: list[ExtractedField], keep: str) -> tuple[list[ExtractedField], list[ExtractedField]]:
    """The rows that may be added up, and those they contain already. A row is a total when it is the largest and is called
    so, or when rows printed one after another add up to it."""
    totals, parts = [], []
    for row in sorted(rows, key=lambda r: -(_amount(r) or 0)):
        others = [r for r in rows if r is not row and r not in totals]
        if row in parts or not others:
            continue
        own = others if not totals and _TOTAL.search(row.object_name or "") else _run_adding_up_to(_amount(row) or 0, others)
        if own:
            totals.append(row)
            parts += [r for r in own if r not in parts]
    double = parts if keep == "total" else totals
    return [r for r in rows if r not in double], double


def _run_adding_up_to(total: float, rows: list[ExtractedField]) -> list[ExtractedField]:
    """The rows printed one after another that come nearest to the total; empty when none comes near enough."""
    nearest, best = SAME_SUM * total, []
    for start in range(len(rows)):
        added = 0.0
        for end in range(start, len(rows)):
            added += _amount(rows[end]) or 0
            if end > start and total and abs(added - total) <= nearest:
                nearest, best = abs(added - total), rows[start:end + 1]
    return best


def _entry(row: ExtractedField, field: str, pool_id: str, **more) -> FigureEntry:
    source = _source(row)
    assert source is not None  # package_of dropped the rows without one
    return FigureEntry(
        ref=f"{pool_id}:{row.field_id}:{row.basis}", pool_id=pool_id, field=field, value=_amount(row), unit=row.canonical_unit or row.unit,
        year=int(row.period_end[:4]) if row.period_end else None, label=row.object_name, document=source.source_filename, document_url=source.source_url,
        page=source.page, quote=source.quote, **more)
