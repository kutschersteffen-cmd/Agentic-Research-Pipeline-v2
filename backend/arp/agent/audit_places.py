"""Where a number of an answer stands in the steps of its audit trail (spec agent-audit-trail). A number is given a place only when
the text around it names what the place holds, a company, a subject or a reason: a wrong place is worse than none."""
from __future__ import annotations

import re
from bisect import bisect_left, bisect_right
from collections import Counter
from dataclasses import dataclass

from arp.agent.audit_model import AuditStep, AuditTable
from arp.agent.audit_words import ASKED_REASONS, LABELS, REASONS, SUBJECTS, Words
from arp.core.company_names import core_words, words

_MEASURES = ("votes", "against_management", "against_share", "meetings", "with_published_reason", "all", "total", "median")  # a text need not name these
_COUNTS = ("votes", "against_management", "with_published_reason", "meetings")  # never a percentage
_NAME_COLUMNS = ("group", "company", "security", "portfolio", "company_name", "issuer_name", "portfolio_name", "metric_name", "name", "sector", "country")
_NOT = frozenset(["no", "none", "not", "kein", "keine", "keinen", "ohne"])
_FILLERS = _NOT | frozenset(["a", "the", "of", "our", "das", "der", "die", "den", "ein", "eine", "einer", "unser", "unsere", "unserer", "davon"])
_WORD = re.compile(r"[^\W_]+(?:[.'’][^\W_]+)*")
_CLAUSE_END = re.compile(r"[.;](?=\s|$)")
_PART_END = re.compile(r"[.,;:](?=\s|$)|[()]")


@dataclass(frozen=True)
class _Place:
    size: float
    step: int
    row: int | None
    label: str
    names: frozenset[str]  # what the text has to name
    measure: str


class Places:
    """Every number of the steps with its place: calculated figures come before the values they were made from."""

    def __init__(self, steps: list[AuditStep], say: Words) -> None:
        self.say = say
        self.part = say.label("against_management")
        self.measures = {say.label(m) for m in _MEASURES}
        self.counts = {say.label(m) for m in _COUNTS}
        self.fixed = {say.pair(p) for p in (*LABELS.values(), *REASONS.values())} - self.measures
        self.topics = self.fixed | {say.figure(f"{s}: votes").removesuffix(f": {say.label('votes')}") for s in SUBJECTS} | {say.label(r) for r in ASKED_REASONS}
        self.name_columns = {say.label(c) for c in _NAME_COLUMNS}
        figures, cells = [], []
        for n, step in enumerate(steps, 1):
            for table in step.tables:
                for f in table.figures:
                    if f.shown is not None:
                        *names, last = f.label.split(": ")
                        named = {*names, *([] if last in self.measures else [last])}
                        figures.append(_Place(abs(f.shown), n, None, f.label, frozenset(named), last))
                cells += self._cells(n, table)
        self.groups = [sorted(g, key=lambda p: p.size) for g in (figures, cells)]
        names = {name for group in self.groups for p in group for name in p.names}
        short = {name: tuple(core_words(name)) for name in names}
        shared = Counter(short.values())
        # the words a text has to have: "Nucor" for "Nucor Corporation", but all of "Siemens AG" where "Siemens Limited" stands beside it
        self.words = {name: key if shared[key] == 1 else tuple(words(name)) for name, key in short.items() if key}
        self.by_first: dict[str, set[str]] = {}
        for name, key in self.words.items():
            self.by_first.setdefault(key[0], set()).add(name)

    def _cells(self, n: int, table: AuditTable) -> list[_Place]:
        """The values of a table; a yes or no (1 or 0) of a row that a figure counts is no place of a number."""
        named = [i for i, c in enumerate(table.columns) if c in self.name_columns]
        out = []
        for r, row in enumerate(table.rows, 1):
            names = [str(row[i]) for i in named if row[i]][:1]
            for value, column in zip(row, table.columns, strict=True):
                if isinstance(value, int | float) and not isinstance(value, bool) and not (table.figures and value in (0, 1)):
                    out.append(_Place(abs(float(value)), n, r, column, frozenset(names or ([column] if len(table.rows) > 1 else [])), column))
        return out

    def _at(self, value: float, slack: float, line: Line, position: int, percent: bool) -> str | None:
        """Of the places with this value the one the text names. "3 of 5": the second number is the whole."""
        before, after, needed = line.names_at(position)
        named = before | after
        whole = re.search(r"\b(?:of|von)\s+$", line.text[:position]) is not None
        part = re.match(r"\S+\s+(?:of|von)\s+\d", line.text[position:]) is not None

        said = re.search(r"([^\W\d_]+):\s*$", line.text[:position])  # "meetings: 2"
        told = next((m for m in self.measures if said and words(m) == words(said[1])), None)

        def ruled_out(p: _Place) -> bool:
            return (percent and p.measure in self.counts) or (told is not None and p.measure in self.measures and p.measure != told)

        def total(p: _Place) -> bool:
            """A figure of everything asked for: its sentence may name the subject or reason of the question, but no company or year."""
            return not p.names and (needed is None or needed in self.topics) and line.says(p.measure)

        def fits(p: _Place) -> bool:
            if whole and p.measure in after - before:  # "3 of 5 name a reason": the 5 are all, not those with the reason
                return False
            return p.names <= named and (needed in p.names if needed else not p.names)

        def order(p: _Place) -> tuple:
            wrong_side = (whole and p.measure == self.part) or (part and p.measure != self.part)
            return percent != ("%" in p.measure), -sum(map(len, p.names)), wrong_side, not line.says(p.measure), p.step, p.row or 0

        for group in self.groups:
            low, high = bisect_left(group, value - slack, key=lambda p: p.size), bisect_right(group, value + slack, key=lambda p: p.size)
            held = [p for p in group[low:high] if not ruled_out(p)]
            found = [p for p in held if fits(p)] or [p for p in held if total(p)]
            if found:
                best = min(found, key=order)
                return f"{self.say('Step', 'Schritt')} {best.step}, " + (f"{self.say('row', 'Zeile')} {best.row}, " if best.row else "") + best.label
        return None

    def find(self, text: str, value: float, line: Line, position: int) -> str | None:
        size = abs(value)
        written = re.match(r"[-−$€£\s]*([\d.,]+)", text)
        decimals = _decimals(written[1]) if written else 0
        digits = float(re.sub(r"[.,]", "", written[1])) / 10**decimals if written else size
        scale = round(size / digits) if digits and size > digits * 10 else 1
        slack = 0.5 * 10**-decimals * scale + 1e-9
        stored_as = [1, *([1e6, 1e3, 1e9] if scale > 1 else []), *([100] if "%" in text else [])]  # in millions, thousands or billions; a fraction
        return next((place for unit in stored_as if (place := self._at(size / unit, slack / unit, line, position, "%" in text))), None)


class Line:
    """One line of an answer and what it names: each name with the places in the text where it ends."""

    def __init__(self, text: str, places: Places) -> None:
        self.text = text
        found = [(m.start(), m.end(), "".join(words(re.sub(r"['’]s$", "", m.group())))) for m in _WORD.finditer(text)]
        self.words = [w for _, _, w in found]
        self.named: dict[str, list[int]] = {}
        for i, (_, _, word) in enumerate(found):
            for name in places.by_first.get(word, ()):
                key = places.words[name]
                end = found[i + len(key) - 1][1] if tuple(self.words[i:i + len(key)]) == key else None
                if end is not None and not re.match(r"-\d", text[end:]):  # "2025-05-01" names no year
                    self.named.setdefault(name, []).append(end)
        stops = [0, *(m.end() for m in _CLAUSE_END.finditer(text)), len(text) + 1]
        clauses = [[f for f in found if start <= f[0] < stop] for start, stop in zip(stops, stops[1:], strict=False)]
        for name in places.words.keys() & places.fixed - self.named.keys():
            asked = [w for w in words(name) if w not in _FILLERS]  # "No stored reason" is "No reason stored"
            for clause in clauses if len(asked) > 1 else []:
                ends = [next((e for _, e, w in clause if w.startswith(a)), None) for a in asked]
                denied = _NOT.isdisjoint(words(name)) or any(w in _NOT for _, _, w in clause)
                if None not in ends and denied:
                    self.named.setdefault(name, []).append(max(ends))

    def says(self, label: str) -> bool:
        return all(any(w.startswith(a) for w in self.words) for a in words(label) if a not in _FILLERS)

    def names_at(self, position: int) -> tuple[set[str], set[str], str | None]:
        """For a number at this position: the names before it, those right after it in the same part of the sentence, and the one it
        belongs to. That is the last one before it in its clause, else the first one after it, else the last one of the line before it."""
        first = max((m.end() for m in _CLAUSE_END.finditer(self.text, 0, position)), default=0)
        stop = _PART_END.search(self.text, position)
        last = stop.start() if stop else len(self.text)
        ends = [(end, len(name), name) for name, where in self.named.items() for end in where]
        before = [e for e in ends if e[0] <= position]
        after = [(end, -length, name) for end, length, name in ends if position < end <= last]
        near = [e for e in before if e[0] >= first] if after else before
        return {e[2] for e in before}, {e[2] for e in after}, max(near)[2] if near else min(after)[2] if after else None


def _decimals(text: str) -> int:
    last = re.search(r"[.,](\d+)\D*$", text)
    return len(last[1]) if last and (len(last[1]) != 3 or text.startswith("0")) else 0
