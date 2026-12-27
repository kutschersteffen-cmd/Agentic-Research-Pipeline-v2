"""A result as an Excel file that calculates itself: every total is a formula that leads back to the reported figure, its page
and the exchange rate. Beside the formulas stands what ARP calculated, so a difference shows."""

from __future__ import annotations

import io
from collections.abc import Iterable, Iterator, Sequence
from itertools import count

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet
from pydantic import BaseModel

from arp.domains.argus.green_bonds.bond_checks import BondCheck
from arp.domains.argus.green_bonds.calculation import calculate, counted_figures, not_counted
from arp.domains.argus.green_bonds.checks import MILLION, doubts
from arp.domains.argus.green_bonds.criteria import PROFILE_ONLY
from arp.domains.argus.green_bonds.estimate import FullResult, Step
from arp.domains.argus.green_bonds.financed_share import said
from arp.domains.argus.green_bonds.model import (
    MEASURES,
    BondPool,
    BondResult,
    BondState,
    CalculationInput,
    Figure,
    ImpactResult,
    ImpactStage,
    Level,
)
from arp.domains.argus.green_bonds.money import shared_over
from arp.domains.argus.green_bonds.taxonomy import TaxonomyProfile

NAMES = {"ghg_avoided": "Avoided CO2, t a year", "re_capacity": "Renewable capacity, MW", "re_generation": "Renewable energy, MWh a year",
         "energy_savings": "Energy saved, MWh a year"}
STATES: dict[BondState, str] = {
    "counted": "Counted", "other_goal": "Main goal is not climate", "not_usable": "Figure cannot be used", "not_reported": "Not reported", "older_bond_only": "Older bond only",
    "not_accessible": "Report blocked", "not_found": "No report found", "not_read": "Not read yet"}
LEVELS: dict[Level, str] = {"bond": "This bond", "issue_year": "Bonds of one issue year", "portfolio": "All green bonds of the issuer"}

TEXT, WHOLE, TONNES, RATE, PART = "General", "#,##0", "#,##0.00", "0.0000", "0.0%"
BONDS = {
    "ISIN": (16, TEXT), "Bond": (32, TEXT), "Issuer": (26, TEXT), "Currency": (9, TEXT), "Nominal": (15, WHOLE), "EUR per unit": (12, RATE),
    "Market value, EUR": (17, WHOLE), "Share of portfolio": (12, "0.00%"), **dict.fromkeys(NAMES.values(), (18, TONNES)), "ARP: avoided CO2": (16, TONNES),
    "Status": (22, TEXT), "Report covers": (28, TEXT), "Figures to look at again": (14, TEXT)}
FIGURES = {
    "ISIN": (16, TEXT), "Bond": (32, TEXT), "Measure": (28, TEXT), "Project": (30, TEXT), "Reported value": (16, "#,##0.##"), "Unit": (9, TEXT),
    "Financed part of the project": (14, PART), "Allocated part of the proceeds": (14, PART), "Amount the figure relates to": (18, WHOLE), "Currency of that amount": (12, TEXT),
    "EUR per unit of that amount": (14, RATE), "Nominal held": (15, WHOLE), "EUR per unit held": (12, RATE), "Held part of the figure": (16, TONNES), "Year": (8, TEXT),
    "Document": (34, TEXT), "Page": (7, TEXT), "Quote": (50, TEXT), "Address": (40, TEXT), "Confirmed by": (18, TEXT), "Look at again": (60, TEXT),
    "Proceeds of the bonds, EUR, where they are more than that amount": (22, WHOLE), "Does the report say it is the financed part?": (50, TEXT)}
NOT_COUNTED = {
    "ISIN": (16, TEXT), "Bond": (32, TEXT), "Measure": (28, TEXT), "Project": (30, TEXT), "Reported value": (16, "#,##0.##"), "Unit": (9, TEXT),
    "Why it is not counted": (52, TEXT), "Document": (34, TEXT), "Page": (7, TEXT), "Quote": (50, TEXT), "Address": (40, TEXT)}
GOALS = {"material_reused": "Waste avoided or material reused, t a year", "waste_treated": "Waste treated, t a year", "water_saved": "Water saved or reused, m3 a year",
         "wastewater_treated": "Wastewater treated, m3 a year", "drinking_water": "Drinking water supplied, m3 a year", "land_managed": "Land managed sustainably, ha"}
KINDS = {"counted": "Counts", "average": "Average over several years", "upper_limit": "Upper limit: financed part not stated"}
OTHER_GOALS = {"Measure": (42, TEXT), "Bond": (32, TEXT), "Project": (44, TEXT), "Counts as": (34, TEXT), "Reported value": (18, "#,##0.##"), "Years": (8, "0.0"),
               "ARP: held part": (18, TONNES), "Document": (34, TEXT), "Page": (7, TEXT)}
STAGE_NAMES: dict[ImpactStage, str] = {
    "realised": "Realised: running and measured", "modelled": "Estimated for running projects", "expected": "Expected: planned, being built or a forecast", "open": "Mixed or not stated"}
STAGES = {"Stage": (42, TEXT), "Bond": (32, TEXT), "Project": (44, TEXT), "ARP: held part": (18, TONNES), "Part of the figure": (12, PART), "Why": (60, TEXT), "Document": (34, TEXT),
          "Page": (7, TEXT), "Quote": (50, TEXT)}
CHECKS = {"ISIN": (16, TEXT), "Bond": (32, TEXT), "Excluded activities": (60, TEXT), "Conduct of the issuer": (44, TEXT), "Proof of the green label": (50, TEXT),
          "Documents with kind and date": (50, TEXT), "Report belongs to the bond": (50, TEXT)}
CHECK_STATES = {"fine": "In order", "person": "Needs a person", "open": "Open", "not_needed": "Not needed"}
GAR = {"climate": "Climate criterion met, with proof", "enabling": "Of it enabling", "transitional": "Of it transitional", "claimed": "Called aligned, without proof", "nuclear": "Nuclear power",
       "gas": "Fossil gas", "dnsh": "No significant harm to other goals", "safeguards": "Minimum safeguards", "aligned": "Aligned: all three with proof"}
GAR_PARTS = set(GAR) - {"dnsh", "safeguards"}
PROOF = {"confirmed": "Confirmed by a reviewer", "evidenced": "Shown in the report", "claimed": "Only claimed", "open": "Not stated", "below": "Below the limit", "no_activity": "No activity"}
TAXONOMY = {"ISIN": (16, TEXT), "Bond": (32, TEXT), **{name: (18, PART if key in GAR_PARTS else TEXT) for key, name in GAR.items()}}
ESTIMATE = {"ISIN": (16, TEXT), "Bond": (32, TEXT), "Reported, t a year": (18, TONNES)}  # then one column for each setting
STEP_NAMES: dict[Step, str] = {"operating": "Not in operation yet", "open_points": "Open points", "reference": "Lower public reference", "life_cycle": "Emissions of the plants", "rebound": "Rebound", "uncertainty": "Uncertainty"}
SUMMARY = ["Measure", "Held part", "Per EUR 1 million of the portfolio", "Bonds with a figure", "ARP: held part", "Difference to ARP"]
NOTES = [
    "Held part = reported value x financed part x allocated part x nominal held in EUR / amount the figure relates to in EUR. Where the bonds of a report raised more than that amount, their proceeds take its place: together they get at most the whole figure.",
    "A bond without a figure is left empty. It means not reported, not zero, and nothing is estimated.",
    "Cells with formulas calculate; the columns named ARP hold what ARP calculated from the same figures.",
]


class BondSheets(BaseModel):
    """Bond -> its checks, and its uses against the EU taxonomy."""

    checks: dict[str, list[BondCheck]]
    taxonomy: dict[str, TaxonomyProfile]


def workbook(data: CalculationInput, result: ImpactResult, more: BondSheets | None = None) -> bytes:
    """`result`: what ARP calculated from `data`, or calculated when it was saved. `more`: what ARP knows about the bonds today, beside the figures."""
    bonds = calculate(data).bonds
    rate_rows = {currency: row for row, currency in enumerate(data.eur_per_unit, start=2)}
    rates = {currency: _Formula(f"='Exchange rates'!B{row}") for currency, row in rate_rows.items()}
    figures = list(_figures(data, bonds, rates))
    book = Workbook()
    book.active.title = "Summary"
    _summary(book.active, result, len(bonds))
    _table(book.create_sheet("Bonds"), BONDS, _bonds(result, bonds, rates, last=len(figures) + 1))
    _table(book.create_sheet("Figures"), FIGURES, figures)
    if result.stages:
        _table(book.create_sheet("Stages"), STAGES, ([STAGE_NAMES[s.stage], s.bond, s.label, s.amount, s.part, s.why, s.document, s.page, s.quote] for s in result.stages))
    if isinstance(result, FullResult) and result.estimates:
        settings = {e.method.name: (24, TONNES) for e in result.estimates}
        _table(book.create_sheet("Estimate"), ESTIMATE | settings, _estimate(result, len(settings)))
        _table(book.create_sheet("Estimate steps"), {"Taken off, t a year": (28, TEXT)} | settings, ([name, *(e.taken_off[step] for e in result.estimates)] for step, name in STEP_NAMES.items()))
    if result.goal_figures:
        _table(book.create_sheet("Other goals"), OTHER_GOALS, (
            [GOALS[f.measure], f.bond, f.label, KINDS[f.kind], f.stated, f.years, f.amount, f.document, f.page] for f in sorted(result.goal_figures, key=lambda f: list(GOALS).index(f.measure))))
    if more:
        _table(book.create_sheet("Checks"), CHECKS, ([b.isin, b.name, *(f"{CHECK_STATES[c.state]}: {c.note}" for c in more.checks.get(b.security_id, []))] for b in bonds))
        _table(book.create_sheet("EU taxonomy"), TAXONOMY, ([b.isin, b.name, *_taxonomy(more.taxonomy.get(b.security_id))] for b in bonds))
    _table(book.create_sheet("Not counted"), NOT_COUNTED, _not_counted(data, bonds))
    _table(book.create_sheet("Exchange rates"), {"Currency": (12, TEXT), "EUR per unit": (16, RATE)}, data.eur_per_unit.items())
    _table(book.create_sheet("Sources"), {"Document": (50, TEXT), "Address": (80, TEXT), "Pages with a figure": (40, TEXT)}, documents(data))
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def _estimate(result: FullResult, settings: int) -> Iterator[list[object]]:
    counted = [b for b in result.bonds if "ghg_avoided" in b.measures]
    for b in counted:
        yield [b.isin or b.security_id, b.name, b.measures["ghg_avoided"].amount, *(e.by_bond.get(b.security_id, 0.0) for e in result.estimates)]
    yield ["Total", None, *(_Formula(f"=SUM({c}2:{c}{len(counted) + 1})") for c in map(get_column_letter, range(3, 4 + settings)))]


def _taxonomy(profile: TaxonomyProfile | None) -> list[object]:
    if profile is None:
        return [None] * len(GAR)
    dnsh, safeguards = profile.tests
    return [getattr(profile.ratio, name) if name in GAR_PARTS else PROOF[(dnsh if name == "dnsh" else safeguards).level] for name in GAR]


def documents(data: CalculationInput) -> list[tuple[str, str, str]]:
    """Every report the figures come from: its name, its address, the pages with a figure."""
    pages: dict[tuple[str, str], set[int]] = {}
    for pool in data.pools.values():
        for f in [f for f in pool.figures if f.field not in PROFILE_ONLY]:
            pages.setdefault((f.document, (f.document_url or "").split("#")[0]), set()).add(f.page)
    return [(name, address, ", ".join(map(str, sorted(found)))) for (name, address), found in sorted(pages.items())]


def _summary(sheet: Worksheet, result: ImpactResult, bonds: int) -> None:
    last = bonds + 1
    for row, values in enumerate([["Portfolio", result.portfolio], ["Holdings of", result.as_of_date], ["Portfolio volume, EUR", result.volume_eur], ["Bonds", bonds]], start=1):
        _add(sheet, row, values)
    sheet["B3"].number_format = WHOLE
    _add(sheet, 6, SUMMARY)
    _bold(sheet, 6)
    for row, measure in enumerate(MEASURES, start=7):
        letter = _letter(BONDS, NAMES[measure])
        cells = f"Bonds!{letter}2:{letter}{last}"
        _add(sheet, row, [NAMES[measure], _Formula(f"=SUM({cells})"), _Formula(f"=B{row}/$B$3*{MILLION:.0f}"), _Formula(f"=COUNT({cells})"),
                          result.totals[measure].amount, _Formula(f"=ROUND(B{row}-E{row},6)")])
        for cell in (sheet[f"{column}{row}"] for column in "BCEF"):
            cell.number_format = TONNES
    for row, note in enumerate(NOTES, start=12):
        _add(sheet, row, [note])
    for row, name in enumerate(STAGE_NAMES.values() if result.stages else (), start=12 + len(NOTES) + 1):
        _add(sheet, row, [name, _Formula(f'=SUMIF(Stages!A:A,A{row},Stages!D:D)')])
        sheet[f"B{row}"].number_format = TONNES
    for column, width in zip("ABCDEF", (42, 18, 34, 20, 18, 18), strict=True):
        sheet.column_dimensions[column].width = width


def _bonds(result: ImpactResult, bonds: list[BondResult], rates: dict[str, _Formula], last: int) -> Iterator[list[object]]:
    in_arp = {b.security_id: b.measures.get("ghg_avoided") for b in result.bonds}
    measure, isin, part = (f"Figures!${c}$2:${c}${last}" for c in (_letter(FIGURES, name) for name in ("Measure", "ISIN", "Held part of the figure")))
    for row, b in enumerate(bonds, start=2):
        parts = [_Formula(f'=SUMIFS({part},{isin},A{row},{measure},"{NAMES[m]}")') if m in b.measures else None for m in MEASURES]
        known = in_arp.get(b.security_id)
        yield [b.isin or b.security_id, b.name, b.issuer, b.currency, b.nominal, rates.get(b.currency), b.market_value_eur, _Formula(f"=G{row}/Summary!$B$3"), *parts,
               known.amount if known else None, STATES[b.state], LEVELS[b.level] if b.level else None, b.doubtful or None]


def _figures(data: CalculationInput, bonds: list[BondResult], rates: dict[str, _Formula]) -> Iterator[list[object]]:
    """One row for each bond and figure that counts."""
    row = 2
    for bond_row, b in enumerate(bonds, start=2):
        if not b.pool_id:
            continue
        pool = data.pools[b.pool_id]
        doubted = doubts(pool, data.eur_per_unit)
        for measure, f in ((m, f) for m in b.measures for f in counted_figures(pool, m, data)):
            isin, name, nominal, rate = (_Formula(f"=Bonds!{column}{bond_row}") for column in "ABEF")
            relates = f.reference_amount * data.eur_per_unit[f.reference_currency]
            over = shared_over(f, pool, data)
            divisor = f"V{row}" if over > relates else f"(I{row}*K{row})"
            yield [isin, name, NAMES[measure], _project(f), f.value, f.unit, f.financing_share or 1, pool.allocated_share, f.reference_amount, f.reference_currency,
                   rates[f.reference_currency or ""], nominal, rate, _Formula(f"=E{row}*G{row}*H{row}*L{row}*M{row}/{divisor}"), f.year,
                   f.document, f.page, f.quote, f.document_url, f.confirmed_by, None if f.confirmed_by else doubted.get(f.ref),
                   over if over > relates else None, said(f, pool) or "Not stated in the report"]
            row += 1


def _not_counted(data: CalculationInput, bonds: list[BondResult]) -> Iterator[list[object]]:
    """The impact figures in the reports about the bonds that stay out."""
    links = {p.security_id: p.pools for p in data.positions}
    for b, link in [(bond, link) for bond in bonds for link in links[bond.security_id]]:
        pool = data.pools[link.pool_id]
        reasons = not_counted(pool, data.rules, data.eur_per_unit)
        for f in pool.figures:
            if f.field in NAMES and (why := _why(b, link, data, reasons.get(f.ref))):
                yield [b.isin or b.security_id, b.name, NAMES[f.field], _project(f), f.value, f.unit, why, f.document, f.page, f.quote, f.document_url]


def _why(b: BondResult, link: BondPool, data: CalculationInput, reason: str | None) -> str | None:
    if link.relation == "older_bond" and not data.rules.count_older_bonds:
        return "The report covers an older bond"
    if reason or link.pool_id == b.pool_id:
        return reason
    return "Another report of the bond is counted" if b.pool_id else f"No exchange rate for {b.currency}"


def _project(f: Figure) -> str | None:
    return f.label or f.category


def _letter(columns: dict[str, tuple[int, str]], name: str) -> str:
    return get_column_letter(list(columns).index(name) + 1)


class _Formula(str):
    """Text that Excel calculates. All other text stays text, so nothing a report prints can become a formula."""


def _add(sheet: Worksheet, row: int, values: Sequence[object]) -> None:
    for column, value in enumerate(values, start=1):
        cell = sheet.cell(row=row, column=column)
        cell.value = ILLEGAL_CHARACTERS_RE.sub("", value) if isinstance(value, str) else value
        if isinstance(value, str) and not isinstance(value, _Formula):
            cell.data_type = "s"


def _table(sheet: Worksheet, columns: dict[str, tuple[int, str]], rows: Iterable[Sequence[object]]) -> None:
    """A sheet with one table. `columns`: name -> width and number format."""
    _add(sheet, 1, list(columns))
    _bold(sheet, 1)
    for row, values in enumerate(rows, start=2):
        _add(sheet, row, values)
    for letter, (width, number_format) in zip(map(get_column_letter, count(1)), columns.values(), strict=False):
        sheet.column_dimensions[letter].width = width
        for cell in sheet[letter][1:]:
            cell.number_format = number_format
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions


def _bold(sheet: Worksheet, row: int) -> None:
    for cell in sheet[row]:
        cell.font = Font(bold=True)
