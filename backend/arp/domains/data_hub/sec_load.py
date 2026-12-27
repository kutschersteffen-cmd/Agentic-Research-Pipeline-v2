"""`arp db companies load-sec` (spec sec-company-data, slice 3): SEC company facts become the figures the company page shows, and the
imported totals they replace are closed. `plan` decides, `store` writes, so a dry run lists exactly what a load would change."""

from __future__ import annotations

import csv
import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import NamedTuple
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from arp.core.csv_safe import csv_row
from arp.core.fiscal_year import fiscal_year_of
from arp.db import models as m
from arp.db.company_list import SEC_SOURCE, figure_like, metric_of, totals_by_year
from arp.db.company_merge import not_merged_away
from arp.db.company_view import CompanyFactRow, facts
from arp.db.observations import close_facts
from arp.db.providers import ProviderRow, ensure_source, ingest_rows, record_load
from arp.domains.data_hub.sec_figures import Figure, Metric, figures

SOURCE_NAME = "SEC company facts"
UNIT = "USD million"
LOADED: dict[Metric, str] = {
    "revenue": "Revenue", "operating_income": "Operating income", "capex": "Capex", "rnd": "R&D", "free_cash_flow": "Free cash flow"}
ROUNDING = 0.0501  # the import keeps one decimal of USD million
YEARS = 5  # as many fiscal years as the company page shows
BEFORE_IMPORT = 2020  # the import starts with 2021
NET_DEBT = "net_debt"  # only imported; closed where the import dates it to the wrong year
ORDER = {metric: i for i, metric in enumerate((*LOADED, NET_DEBT))}
CSV_COLUMNS = ("company", "cik", "metric", "fiscal_year", "shown_today", "new_value", "change_pct", "status")
_ALL = 5000  # `facts()` needs a limit


class Company(NamedTuple):
    id: UUID
    name: str
    cik: str


class Change(NamedTuple):
    """One figure of the company page that a load changes, in USD million; None where the page shows nothing."""

    metric: str
    fiscal_year: int
    shown_today: float | None
    new_value: float | None
    status: str

    def cells(self) -> list[str]:
        old, new = self.shown_today, self.new_value
        pct = "" if not old or new is None else f"{(new - old) / abs(old) * 100:.1f}"
        return [self.metric, str(self.fiscal_year), _cell(old), _cell(new), pct, self.status]


@dataclass
class Plan:
    write: list[Figure] = field(default_factory=list)
    close: list[CompanyFactRow] = field(default_factory=list)
    changes: list[Change] = field(default_factory=list)


def _cell(value: float | None) -> str:
    return "" if value is None else f"{value:.15g}"


def companies(session: Session, only: Iterable[UUID] = ()) -> list[Company]:
    """The companies with an SEC number, by name; `only` these when given."""
    c, i = m.Company, m.CompanyIdentifier
    query = (select(c.id, c.name, i.value).join(i, i.company_id == c.id)
             .where(i.scheme == m.IdScheme.CIK, i.valid_to.is_(None), not_merged_away()).order_by(c.name, c.id, i.value))
    if only := list(only):
        query = query.where(c.id.in_(only))
    return [Company(*row) for row in session.execute(query)]


def foreign_currency(found: list[Figure]) -> str | None:
    """The currency the company reports in when it is not the page's."""
    return next((f.unit for f in found if f.unit != "USD"), None)


def loaded_figures(facts_json: dict) -> list[Figure]:
    """One figure per metric and fiscal year since the one before the import starts: of two years that end in one, after a change of the
    year end, the later."""
    out: dict[tuple[str, int], Figure] = {}
    for f in figures(facts_json, LOADED, years=range(BEFORE_IMPORT, date.today().year + 2)):
        out.setdefault((f.metric, f.fiscal_year), f)
    return list(out.values())


def plan(session: Session, company_id: UUID, found: list[Figure]) -> Plan:
    """`found` replaces the imported total, `contradictory` leaves the page empty, `not_reported` keeps an imported total unless the
    import dates it to the wrong year. Only the newest years are written; the older ones tell wrong years apart."""
    out = Plan()
    if not found:
        return out
    patterns = [p for metric in (*LOADED, NET_DEBT) for p in figure_like(metric)]
    stored = [f for f in facts(session, company_id, field_like=patterns, limit=_ALL) if f.basis == "" and f.period_end]
    by_key = {(f.metric, f.fiscal_year): f for f in found}
    wrong_years = _wrong_years(stored, by_key)
    newest = set(sorted({year for _, year in by_key}, reverse=True)[:YEARS])
    by_key = {key: f for key, f in by_key.items() if key[1] in newest}
    for metric, year in sorted({*by_key, *((metric_of(f.field_id), fiscal_year_of(f.period_end)) for f in stored)}, key=lambda k: (ORDER[k[0]], -k[1])):
        mine = [f for f in stored if (metric_of(f.field_id), fiscal_year_of(f.period_end)) == (metric, year)]
        _plan_one(out, metric, year, mine, by_key.get((metric, year)), year in wrong_years)
    return out


def _plan_one(out: Plan, metric: str, year: int, mine: list[CompanyFactRow], figure: Figure | None, wrong_year: bool) -> None:
    value = figure.value / 1e6 if figure and figure.value is not None else None
    status = figure.status if figure else "not_reported"
    imported = [f for f in mine if not _from_sec(f)]
    same = [f for f in mine if _from_sec(f) and (figure is None or value is not None and (f.value, f.period_end.isoformat()) == (value, figure.period_end))]
    left = same + (imported if status == "not_reported" and not wrong_year else [])
    out.close += [f for f in mine if f not in left]
    if value is not None and not same:
        out.write.append(figure)
    before, after = (totals_by_year(rows, metric).get(year) for rows in (mine, left))
    old, new = before and before.value, after.value if value is None and after else value
    if old != new:
        out.changes.append(Change(metric, year, old, new, "wrong_year" if wrong_year and status == "not_reported" else status))


def _from_sec(f: CompanyFactRow) -> bool:
    return f.field_id.startswith(f"prov:{SEC_SOURCE}:")


def _wrong_years(stored: list[CompanyFactRow], found: dict[tuple[str, int], Figure]) -> set[int]:
    """The years under which the import holds another year's figures: more of its totals equal SEC's of a neighbouring year than of the
    year itself (Home Depot's year to 2026-02-01 is imported as 2025). Two zeros say nothing about the year."""
    def hits(year: int, sec_year: int) -> int:
        pairs = ((f.value, found.get((metric_of(f.field_id), sec_year))) for f in stored
                 if not _from_sec(f) and fiscal_year_of(f.period_end) == year)
        return sum(1 for old, sec in pairs if sec and sec.value and abs(old - sec.value / 1e6) <= ROUNDING)

    years = {fiscal_year_of(f.period_end) for f in stored}
    return {y for y in years if max(hits(y, y - 1), hits(y, y + 1)) > hits(y, y)}


def store(session: Session, company: Company, planned: Plan) -> None:
    """Closes what the plan replaces and records the new figures as one load of the source, dated by its newest filing."""
    close_facts(session, [f.fact_id for f in planned.close])
    if not planned.write:
        return
    source_id = ensure_source(session, SEC_SOURCE, name=SOURCE_NAME, kind="api", licence=m.Licence.REDISTRIBUTABLE, id_scheme=m.IdScheme.CIK)
    payload = json.dumps({"cik": company.cik, "figures": [f.model_dump() for f in planned.write]}, sort_keys=True).encode()
    load = record_load(session, source_id, payload, request={"cik": company.cik},
                       as_of=date.fromisoformat(max(f.filed_at for f in planned.write)))
    ingest_rows(session, load.load_id, [
        ProviderRow([(m.IdScheme.CIK, company.cik)], f.metric, LOADED[f.metric], UNIT, "number", date.fromisoformat(f.period_end), f.value / 1e6)
        for f in planned.write], {"group": "financials"})


def write_changes(path: Path, rows: list[tuple[Company, Change]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as fh:
        out = csv.writer(fh)
        out.writerow(CSV_COLUMNS)
        out.writerows(csv_row([company.name, company.cik, *change.cells()]) for company, change in rows)
