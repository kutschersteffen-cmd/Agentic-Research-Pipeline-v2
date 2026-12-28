"""Which figures a page prints with a physical unit or a currency, found from its layout without a model. Compared with what the readings
have, they are the figures nobody read: the loop asks for them, so a value is missed only where the page gives no sign of it."""

from __future__ import annotations

import re
from dataclasses import dataclass

from arp.checks.numeric import candidates
from arp.extraction.page_layout import PageLayout, Word, cells_of, is_number, rows_of_words
from arp.normalise.units import dimensions_in, names_money

_NUMBER = re.compile(r"(?<![\w.,])\d{1,3}(?:[ \u00a0]\d{3})+(?![\w.,]*\d)|(?<![\w.,])\d(?:[\d.,’']*\d)?")
_YEAR = re.compile(r"(?:19|20)\d\d")
_WORDS_BEHIND = 3  # a unit stands this close to its number
_CURRENCY_BEFORE = 6  # characters before a number that can name its currency: "EUR 21", "€21"
_DATE = re.compile(r"\d{1,2}/\d{1,2}/\d{2,4}")
_WORDS_BESIDE = 4  # a cell with more words than these is running text, which has no column
MAX_LABEL = 80
MONEY = "currency"  # as in the table of units


@dataclass(frozen=True)
class PrintedFigure:
    text: str
    label: str  # of its row, else the heading of its column
    dimensions: frozenset[str]

    @property
    def values(self) -> list[float]:
        return candidates(self.text)

    def can_be(self, dimension: str) -> bool:
        """Reports write "tonnes" for tonnes of CO2, so a plain mass can be emissions."""
        return dimension in self.dimensions or (dimension == "emissions" and "mass" in self.dimensions)


def figures_with_units(layout: PageLayout) -> list[PrintedFigure]:
    """Every number that has a physical unit or a currency (not a share): it stands behind the number, a currency also before it,
    or for a number in a table in the heading of its column or in the name of its row."""
    found = []
    for row in rows_of_words(layout.words):
        cells = cells_of(row)
        for at, cell in enumerate(cells):
            in_table = len(re.sub(r"[^\W\d_]+", "x", _NUMBER.sub("", cell.text)).split()) <= _WORDS_BESIDE
            name = " ".join(c.text for c in cells[:at] if not is_number(c.text))
            dates = [m.span() for m in _DATE.finditer(cell.text)]
            for m in _NUMBER.finditer(cell.text):
                if _YEAR.fullmatch(m.group()) or not any(candidates(m.group())) or any(a <= m.start() < b for a, b in dates):
                    continue
                before = f"{name} {cell.text[:m.start()]}".strip()
                behind = _NUMBER.split(" ".join([cell.text[m.end():], *(c.text for c in cells[at + 1:])]))[0]
                if behind.lstrip().startswith("%"):
                    continue
                units = _measures(" ".join(behind.split()[:_WORDS_BEHIND])) or _measures(before[-_CURRENCY_BEFORE:]) & {MONEY}
                if not units and in_table:
                    units = _measures(layout.heading_above(cell)) or _measures(name) or _further_up(layout, cell)
                if units:
                    label = name or cell.text[:m.start()].strip() or layout.heading_above(cell)
                    found.append(PrintedFigure(m.group(), label[:MAX_LABEL], frozenset(units)))
    return found


def _measures(text: str) -> set[str]:
    """A physical unit goes before a currency: "tCO2e per EUR 1 million" is no amount."""
    return dimensions_in(text) or ({MONEY} if names_money(text) else set())


def _further_up(layout: PageLayout, cell: Word) -> set[str]:
    """The unit of the nearest line above in the same column that names one: sub-headings and dashes can stand between. A narrow
    heading can stand just beside its number, so when none stands above it a little more room is given."""
    for room in (0, cell.height):
        above = [w for w in layout.words
                 if w.y1 <= cell.y0 + 1 and min(w.x1, cell.x1 + room) > max(w.x0, cell.x0 - room) and not is_number(w.text)]
        for row in reversed(rows_of_words(above)):
            if units := _measures(" ".join(w.text for w in row)):
                return units
    return set()
