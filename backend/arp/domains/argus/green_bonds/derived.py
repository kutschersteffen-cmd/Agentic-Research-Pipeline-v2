"""Yearly values derived from figures that cover several years. A report states such a figure for a period; divided by the
years of that period it is an average, which the report itself does not state. It is shown with its own sum and is never
part of a total. Without a printed period nothing is derived: ARP does not guess how long a project runs."""

from __future__ import annotations

import re
from datetime import date, datetime

from arp.domains.argus.green_bonds.model import CalculationInput, DerivedFigure, Figure, Pool, Position

DAYS_PER_YEAR = 365.25
_YEAR = r"(?:19|20)\d{2}"
_DAY = rf"\d{{1,2}} [A-Z][a-z]{{2,8}} {_YEAR}"
_TO = r"\s*(?:-|–|to|until|through|bis)\s*"
_DAYS = re.compile(rf"({_DAY}){_TO}({_DAY})")
_YEARS = re.compile(rf"\b({_YEAR}){_TO}({_YEAR})\b")
_SPAN = re.compile(r"\b(\d{1,2}(?:\.\d)?)[ -]years?\b(?! ago)", re.I)
MAX_YEARS = 60


def years_of(text: str) -> float | None:
    """How many years the period in a text covers; None where it names none or more than one."""
    found = {_between(*m) for m in _DAYS.findall(text)} or {int(b) - int(a) + 1.0 for a, b in _YEARS.findall(text)}
    found = found or {float(n) for n in _SPAN.findall(text)}
    years = next(iter(found)) if len(found) == 1 else None
    return years if years and 1 < years <= MAX_YEARS else None


def _between(first: str, last: str) -> float | None:
    a, b = _day(first), _day(last)
    return round(((b - a).days + 1) / DAYS_PER_YEAR, 2) if a and b else None


def _day(text: str) -> date | None:
    for form in ("%d %b %Y", "%d %B %Y"):
        try:
            return datetime.strptime(text, form).date()
        except ValueError:
            continue
    return None


def derived_of(pool: Pool, position: Position, held_eur: float, data: CalculationInput) -> list[DerivedFigure]:
    """The avoided CO2 a year that follows from the pool's figures over several years, for the nominal held."""
    out = []
    for f in pool.figures:
        years = years_of(f"{f.label or ''} {f.quote}") if f.field == "ghg_avoided" and f.yearly is False and f.value else None
        rate = data.eur_per_unit.get(f.reference_currency or "")
        if years and rate and f.reference_amount and _share_known(f):
            yearly = f.value * (f.financing_share or 1) / years
            if yearly / (f.reference_amount * rate) * 1e6 <= data.rules.highest_avoided_per_million:
                out.append(DerivedFigure(
                    security_id=position.security_id, bond=position.name, ref=f.ref, label=f.label, stated=f.value, years=years, yearly=yearly,
                    amount=yearly * pool.allocated_share * held_eur / (f.reference_amount * rate), document=f.document, page=f.page))
    return out


def _share_known(figure: Figure) -> bool:
    return figure.whole_project is False or bool(figure.financing_share)
