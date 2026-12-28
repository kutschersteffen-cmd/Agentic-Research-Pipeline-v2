"""What changed in the risks of the same companies over three annual reports in a row."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Mapping as Table
from difflib import SequenceMatcher
from typing import NamedTuple

import numpy as np

from arp.domains.rd_lab.company_risks.mapping import Mapped

YEARS = 3  # 0 is the newest report
_FEWEST, _UNLIKE = 8, 1.6  # a company counts when each report gave this many statements, and no report 1.6 times those of another


class Named(NamedTuple):
    company: str
    year: int
    heading: str


class Trend(NamedTuple):
    companies: list[str]  # those whose three reports can be compared
    repeated_pct: int  # statements that stand almost word for word in the next report
    names: dict[tuple[str, int], dict[int, list[int]]]  # company and year -> category -> statements


def compare(statements: list[Named], mapped: Mapped) -> Trend:
    at: dict[tuple[str, int], list[int]] = defaultdict(list)
    for i, s in enumerate(statements):
        at[s.company, s.year].append(i)
    companies = [c for c in dict.fromkeys(s.company for s in statements) if _comparable([len(at[c, y]) for y in range(YEARS)])]
    same = _Same(len(statements))
    older = repeated = 0
    for company in companies:
        for year in range(YEARS - 1):
            now, before = at[company, year], at[company, year + 1]
            older += len(before)
            for a, b in _pairs(now, before, statements, mapped.vectors):
                same.join(a, b)
                repeated += 1
    likely = _shared(mapped.likely, same)
    smoothed = Mapped(mapped.vectors, likely)
    names = {key: _by_category(rows, smoothed) for key, rows in at.items() if key[0] in set(companies)}
    return Trend(companies, round(100 * repeated / older) if older else 0, names)


def _comparable(counts: list[int]) -> bool:
    return min(counts) >= _FEWEST and max(counts) <= _UNLIKE * min(counts)


def _pairs(now: list[int], before: list[int], statements: list[Named], vectors: np.ndarray) -> list[tuple[int, int]]:
    """Each statement with the one of the report before that says the same, the closest pairs first."""
    alike = vectors[now] @ vectors[before].T
    near = sorted(((alike[p, q], p, int(q)) for p in range(len(now)) for q in np.argsort(-alike[p])[:4]), reverse=True)
    pairs: dict[int, int] = {}
    for score, p, q in near:
        if p in pairs or q in pairs.values():
            continue
        letters = SequenceMatcher(None, _plain(statements[now[p]].heading), _plain(statements[before[q]].heading), autojunk=False).ratio()
        if letters >= 0.8 or (score >= 0.9 and letters >= 0.5):
            pairs[p] = q
    return [(now[p], before[q]) for p, q in pairs.items()]


def _plain(heading: str) -> str:
    return re.sub(r"\W+", " ", heading.lower()).strip()


class _Same:
    """Statements that are the same one over the years."""

    def __init__(self, count: int) -> None:
        self._parent = list(range(count))

    def find(self, i: int) -> int:
        while self._parent[i] != i:
            i = self._parent[i]
        return i

    def join(self, a: int, b: int) -> None:
        self._parent[self.find(a)] = self.find(b)


def _shared(likely: np.ndarray, same: _Same) -> np.ndarray:
    """The same statement gets the same category in every year: otherwise a change of one word would look like a new risk."""
    groups: dict[int, list[int]] = defaultdict(list)
    for i in range(len(likely)):
        groups[same.find(i)].append(i)
    out = likely.copy()
    for rows in groups.values():
        out[rows] = likely[rows].mean(axis=0)
    return out


def _by_category(rows: list[int], mapped: Mapped) -> dict[int, list[int]]:
    found: dict[int, list[int]] = defaultdict(list)
    for i in rows:
        for category in mapped.categories_of(i):
            found[category].append(i)
    return found


def counts(trend: Trend, category: int) -> list[int]:
    """Companies that name the category, oldest report first."""
    return [sum(category in trend.names[c, y] for c in trend.companies) for y in reversed(range(YEARS))]


def changes(names: Table[tuple[str, int], dict[int, list[int]]], companies: list[str], category: int) -> tuple[list[str], list[str]]:
    """Companies that name it now and did not two reports before, and the other way round."""
    now, then = ({c for c in companies if category in names[c, y]} for y in (0, YEARS - 1))
    return [c for c in companies if c in now - then], [c for c in companies if c in then - now]
