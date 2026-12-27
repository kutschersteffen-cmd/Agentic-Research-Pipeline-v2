"""The run of `arp db companies load-sec` over many companies (spec sec-us-companies): each one is loaded on its own, so a failure costs only
that company, and the outcome names what is missing for each."""

from __future__ import annotations

import csv
from collections.abc import Callable, Iterable, Iterator
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Literal, NamedTuple

import httpx
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

import arp.domains.data_hub.sec_load as sec_load
from arp.core.csv_safe import csv_row
from arp.domains.data_hub.sec_figures import Figure
from arp.platform.sec_client import SecRefused

REPORT_COLUMNS = ("company", "cik", "status", "newest_year", "currency", "figures", "changed", "gaps", "note")


class Outcome(NamedTuple):
    company: sec_load.Company
    status: Literal["loaded", "no_figures", "failed"]
    note: str = ""
    newest_year: int | None = None
    currency: str = ""
    figures: int = 0
    gaps: str = ""  # the figures its filings give no safe answer for
    changes: list[sec_load.Change] = []
    closed: list[str] = []  # the fields of the figures the load closes

    def cells(self) -> list[str]:
        return [self.company.name, self.company.cik, self.status, str(self.newest_year or ""), self.currency, str(self.figures),
                str(len(self.changes)), self.gaps, self.note]


def run(
    companies: Iterable[sec_load.Company], fetch: Callable[[str], dict | None], transaction: Callable[[], AbstractContextManager[Session]],
    *, store: bool,
) -> Iterator[Outcome]:
    """One outcome per company. Those that fail are tried once more at the end; when SEC refuses the caller, the run stops, as every
    further request would be refused too."""
    again = []
    for company in companies:
        try:
            outcome = _load(company, fetch, transaction, store)
        except SecRefused:
            yield from (Outcome(c, "failed", "not tried again: SEC refused the request") for c in again)
            raise
        if outcome.status == "failed":
            again.append(company)
        else:
            yield outcome
    for done, company in enumerate(again):
        try:
            yield _load(company, fetch, transaction, store)
        except SecRefused:
            yield from (Outcome(c, "failed", "SEC refused the second try") for c in again[done:])
            raise


def _load(company: sec_load.Company, fetch: Callable[[str], dict | None], transaction: Callable[[], AbstractContextManager[Session]], store: bool) -> Outcome:
    try:
        found = sec_load.loaded_figures(fetch(company.cik) or {})
        if not found:
            return Outcome(company, "no_figures", "SEC has no figures from annual reports")
        loaded, without_rate = sec_load.in_usd(found)
        with transaction() as session:
            planned = sec_load.plan(session, company.id, loaded)
            if store:
                sec_load.store(session, company, planned)
    except SecRefused:
        raise
    except (httpx.HTTPError, ValueError, KeyError, TypeError, SQLAlchemyError) as exc:  # an odd answer of SEC must not end the run
        return Outcome(company, "failed", f"{type(exc).__name__}: {exc}")
    note = ""
    if without_rate:
        periods = ", ".join(sorted({f.period_end for f in without_rate}))
        note = f"no {without_rate[0].unit.partition('/')[0]} exchange rate for {periods} (see arp/normalise/usd.py)"
    return Outcome(company, "loaded", note, max(f.fiscal_year for f in found), next(f.unit for f in found if len(f.unit) == 3),
                   sum(f.value is not None for f in found), _gaps(found), planned.changes, [f.field_id for f in planned.close])


def _gaps(found: list[Figure]) -> str:
    return "; ".join(f"{f.metric} {f.fiscal_year} {f.status}" for f in found if f.status in ("contradictory", "implausible"))


def write_report(path: Path, outcomes: list[Outcome]) -> None:
    with path.open("w", newline="", encoding="utf-8") as fh:
        out = csv.writer(fh)
        out.writerow(REPORT_COLUMNS)
        out.writerows(csv_row(o.cells()) for o in outcomes)
