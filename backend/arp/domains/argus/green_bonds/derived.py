"""Avoided CO2 that is shown beside the total and never in it (rules 1, 3 and 9 of the rulebook): an average over the years of a
printed period, an upper limit where the report does not say which part of the projects is financed, and CO2 that others avoid
whom the projects connect. Without a printed period no average is made: ARP does not guess how long a project runs."""

from __future__ import annotations

import re
from datetime import date, datetime

from arp.domains.argus.green_bonds.checks import highest_believed, per_million
from arp.domains.argus.green_bonds.model import CalculationInput, DerivedFigure, DerivedKind, Figure, Pool, Position
from arp.domains.argus.green_bonds.money import shared_over
from arp.domains.argus.green_bonds.rulebook import ENABLED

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


def derived_of(pool: Pool, position: Position, held_eur: float, data: CalculationInput, counted: bool) -> list[DerivedFigure]:
    """What a pool's figures say beside the total, for the nominal held. `counted`: the bond has yearly figures in the total;
    a figure over several years can then be about the same tonnes and is left aside."""
    out = []
    for f in pool.figures:
        kind = _kind(f)
        years = 1.0 if f.yearly is not False else None if counted else years_of(f"{f.label or ''} {f.quote}")
        rate = data.eur_per_unit.get(f.reference_currency or "")
        if not kind or not years or not rate or not f.reference_amount:
            continue
        yearly = f.value * f.applied_share() / years
        if (per_million(f, data.eur_per_unit) or 0) / years <= highest_believed(f, data.rules):
            out.append(DerivedFigure(
                kind=kind, share_known=share_known(f), security_id=position.security_id, bond=position.name, ref=f.ref, label=f.label, stated=f.value,
                years=years, yearly=yearly, amount=yearly * pool.allocated_share * held_eur / shared_over(f, pool, data), document=f.document, page=f.page))
    return out


def _kind(figure: Figure) -> DerivedKind | None:
    """The line a figure belongs to; none for one that counts or that stays out altogether."""
    if figure.field != "ghg_avoided" or not figure.value or figure.value < 0 or figure.left_out not in (None, ENABLED):
        return None
    if figure.left_out:
        return "enabled"
    if not share_known(figure):
        return "upper_limit"
    return "average" if figure.yearly is False else None


def share_known(figure: Figure) -> bool:
    return figure.whole_project is False or bool(figure.financing_share)
