"""Makes the figures of a list sure: the second look searches the reports for what the rules doubt, and a person compares figures
with the page, the ones that matter most first. Both leave a record; a corrected figure becomes a new version."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Callable
from functools import cache
from pathlib import Path

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from arp.db.green_bond_models import ImpactFigure, ImpactFigureCheck
from arp.domains.argus.green_bonds.behind_report import parts, shown_one_by_one
from arp.domains.argus.green_bonds.calculation import calculate, counted_figures, held_part
from arp.domains.argus.green_bonds.checks import doubts, open_points
from arp.domains.argus.green_bonds.figure_statements import about_figure
from arp.domains.argus.green_bonds.intake import write_figures
from arp.domains.argus.green_bonds.model import MEASURES, CalculationInput, Figure, Level, Pool
from arp.domains.argus.green_bonds.package import FigureEntry
from arp.domains.argus.green_bonds.rulebook import WRONG
from arp.domains.argus.projects.store import Conflict, NotFound
from arp.extraction.second_look import OpenPoint, Report, SecondLook, printed_as, said_at_the_figure, second_look

SECOND_LOOK = "second look"  # who made a version or a record that no person made
MAX_ROUNDS = 3
_ABOUT = {
    "ghg_avoided": r"CO ?[2₂]|GHG|greenhouse|emission|émission|avoided", "re_capacity": r"capacit|\bMW\b",
    "re_generation": r"generat|electricity produc|[MG]Wh", "energy_savings": r"energy sav|savings|Einspar"}
_ANY_FIGURE = re.compile(r"\bimpact|\bindicator|\bmetrics|\bfigures|\bdata\b", re.IGNORECASE)
_SETTLED = {("span", "total"): {"yearly": False}, ("share", "whole_project"): {"whole_project": True}}


class FigureToCheck(Figure):
    pool: str
    level: Level
    issuer: str | None
    bonds: int = Field(description="Bonds of the list whose result uses the figure.")
    held_part: float = Field(description="What the figure adds to the result of the list, in its own unit.")
    doubt: str | None
    has_page: bool = Field(description="ARP holds the report and can show the page.")


class ToCheck(BaseModel):
    """The counted figures of a list: avoided CO2 first, by tonnes, then the other measures. Last what the
    investor report rests on beyond that, such as quotes, uses and regions; it adds no tonnes."""

    figures: list[FigureToCheck]
    confirmed: float = Field(description="Tonnes of avoided CO2 whose figures a person confirmed.")
    total: float


class LookedAgain(BaseModel):
    figures: int = 0
    settled: int = 0
    without_report: int = 0


def report_path(folder: Path, document: str) -> Path | None:
    """The stored report of this name; None when ARP does not hold it. A name with a folder in it is no name of a report."""
    path = folder / document
    return path if Path(document).name == document and path.suffix.lower() == ".pdf" and path.is_file() else None


def stored_report(folder: Path, document: str) -> str:
    if (path := report_path(folder, document)) is None:
        raise NotFound("ARP does not hold this report.")
    return str(path)


# A person's check


def to_check(data: CalculationInput, folder: Path) -> ToCheck:
    result = calculate(data)
    held: Counter[str] = Counter()
    used_by: dict[str, list] = defaultdict(list)
    for position, bond in zip(data.positions, result.bonds, strict=True):
        if bond.pool_id:
            pool = data.pools[bond.pool_id]
            used_by[bond.pool_id].append(bond)
            for f in (f for m in bond.measures for f in counted_figures(pool, m, data)):
                held[f.ref] += held_part(f, pool, position.nominal * data.eur_per_unit[position.currency], data)
    found = []
    for pool_id, bonds in used_by.items():
        pool = data.pools[pool_id]
        doubted = doubts(pool, data.eur_per_unit)
        found += [FigureToCheck(
            **f.model_dump(), pool=pool.name, level=pool.level, issuer=bonds[0].issuer, bonds=len(bonds), held_part=held[f.ref],
            doubt=doubted.get(f.ref), has_page=report_path(folder, f.document) is not None) for f in pool.figures if f.ref in held]
    found.sort(key=lambda f: (MEASURES.index(f.field), -f.held_part))
    found += [FigureToCheck(
        **f.model_dump(), pool=pool.name, level=pool.level, issuer=issuer, bonds=1, held_part=0, doubt=None, has_page=report_path(folder, f.document) is not None)
        for issuer, pool, f in _behind_the_report(data, used_by, held)]
    total = result.totals["ghg_avoided"]
    return ToCheck(figures=found, confirmed=total.confirmed, total=total.amount)


def _behind_the_report(data: CalculationInput, used_by: dict[str, list], held: Counter[str]) -> list[tuple[str | None, Pool, Figure]]:
    """What the investor report rests on beside the counted figures, once: what the reports say about a counted figure, then the
    largest positions, then what the sums of the report add up."""
    behind = parts(data)
    found = [(bonds[0].issuer, pool, said) for pool_id, bonds in used_by.items() for pool in [data.pools[pool_id]]
             for f in pool.figures if f.ref in held and f.field == "ghg_avoided" for said in about_figure(f, pool)]
    found += [(position.issuer, pool, f) for position, pool, f in shown_one_by_one(data, behind)]
    found += [(part.position.issuer, part.pool, f) for part in behind for f in part.figures]
    once = {f.ref: (issuer, pool, f) for issuer, pool, f in reversed(found) if f.ref not in held}
    return list(reversed(once.values()))


def confirm(session: Session, figure_id: int, value: float | None, wrong: str | None, by: str) -> None:
    """Records what a person saw on the page: the figure is right, it is `value` instead, or it is `wrong` and must not count."""
    row = session.get(ImpactFigure, figure_id)
    if row is None:
        raise NotFound("ARP does not know this figure.")
    if _newest(session, row.ref) is not row:
        raise Conflict("Someone corrected this figure in the meantime. Load the list again.")
    if wrong:
        _next_version(session, row, {"left_out": f"{WRONG} {wrong}"}, by)
        return
    note, version = None, row.version
    if value is not None and value != row.value:
        _next_version(session, row, {"value": value}, by)
        note, version = f"Corrected from {row.value:g}", row.version + 1
    session.add(ImpactFigureCheck(ref=row.ref, version=version, outcome="confirmed", note=note, checked_by=by))
    session.flush()


def _newest(session: Session, ref: str) -> ImpactFigure:
    return session.scalars(select(ImpactFigure).where(ImpactFigure.ref == ref).order_by(ImpactFigure.version.desc()).limit(1)).one()


def _next_version(session: Session, row: ImpactFigure, change: dict, by: str) -> None:
    entry = FigureEntry.model_validate(row, from_attributes=True, extra="ignore")
    write_figures(session, [entry.model_copy(update=change)], by, in_arp=True)


# The second look


def look_again(session: Session, data: CalculationInput, folder: Path) -> LookedAgain:
    """First what the page says right at each number, then a search of the report for every doubt that another reading of a figure
    would clear. A reading is taken over only when the report says so, and only one that stops a figure from counting too much:
    what would make more count is for a person."""
    report_of = cache(lambda document: Report(str(path)) if (path := report_path(folder, document)) else None)
    done = LookedAgain()
    for pool in data.pools.values():
        for f in [f for f in pool.figures if f.field in MEASURES and f.value and not f.left_out and not f.confirmed_by]:
            if report := report_of(f.document):
                _read_at_the_figure(session, pool, f, report, done)
        _clear_doubts(session, pool, data.eur_per_unit, report_of, done)
    return done


def _read_at_the_figure(session: Session, pool: Pool, figure: Figure, report: Report, done: LookedAgain) -> None:
    number = printed_as(report, figure.page, figure.value or 0)
    for (question, answer), change in _SETTLED.items():
        already = all(getattr(figure, key) == value for key, value in change.items())
        if already or (question == "span" and figure.field == "re_capacity"):
            continue
        said = said_at_the_figure(report, figure.page, number, question)
        if said and said.answer == answer:
            done.figures += 1
            _take_over(session, pool, figure, change, f"Page {said.page} says so ({said.place}): “{said.quote}”", done)
            return


def _clear_doubts(session: Session, pool: Pool, eur_per_unit: dict[str, float], report_of: Callable[[str], Report | None], done: LookedAgain) -> None:
    """One settled figure can clear or raise a doubt about others, so the rules are asked again after each round."""
    seen: set[tuple[str, str]] = set()
    for _ in range(MAX_ROUNDS):
        cases = {ref: found for ref, found in open_points(pool, eur_per_unit).items() if (ref, found[0].why) not in seen}
        settled = done.settled
        for f in [f for f in pool.figures if f.ref in cases and not f.confirmed_by]:
            seen.add((f.ref, cases[f.ref][0].why))
            if report := report_of(f.document):
                _look_at(session, pool, f, cases[f.ref], report, done)
            else:
                done.without_report += 1
        if done.settled == settled:
            return


def _look_at(session: Session, pool: Pool, figure: Figure, found: list[OpenPoint], report: Report, done: LookedAgain) -> None:
    done.figures += 1
    number = printed_as(report, figure.page, figure.value or 0)
    looks = [second_look(report, figure.page, number, s, _speaks_of(figure.field)) for s in found if s.question != "unit"]
    if settled := next((look for look in looks if look.settled), None):
        change = _SETTLED[settled.open_point.question, settled.open_point.suspected]
        _take_over(session, pool, figure, change, f"{settled.open_point.why}. {settled.summary()}", done)
    else:
        _record(session, figure.ref, figure.version, _account(found, looks))


def _take_over(session: Session, pool: Pool, figure: Figure, change: dict, note: str, done: LookedAgain) -> None:
    done.settled += 1
    _next_version(session, _newest(session, figure.ref), change, SECOND_LOOK)
    pool.figures = [f.model_copy(update={**change, "version": f.version + 1}) if f.ref == figure.ref else f for f in pool.figures]
    _record(session, figure.ref, figure.version + 1, note)


def _record(session: Session, ref: str, version: int, note: str) -> None:
    session.add(ImpactFigureCheck(ref=ref, version=version, outcome="looked_again", note=note, checked_by=SECOND_LOOK))
    session.flush()


def _account(found: list[OpenPoint], looks: list[SecondLook]) -> str:
    """What a person reads about a case the report leaves open."""
    would_fit = {("span", "total"): "covers several years", ("share", "whole_project"): "stands for the whole project"}
    readings = " or ".join(would_fit.get((s.question, s.suspected), f"was read {s.suspected.replace('larger', 'too small').replace('smaller', 'too large')}") for s in found)
    return " ".join([f"{found[0].why}. The figure would fit if it {readings}.", *(f"{look.summary()}." for look in looks)])


def _speaks_of(field: str):
    own = re.compile(_ABOUT[field], re.IGNORECASE)
    others = re.compile("|".join(words for name, words in _ABOUT.items() if name != field), re.IGNORECASE)
    return lambda sentence: bool(own.search(sentence) or (_ANY_FIGURE.search(sentence) and not others.search(sentence)))
