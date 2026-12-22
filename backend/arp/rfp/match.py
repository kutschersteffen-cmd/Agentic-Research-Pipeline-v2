"""Matching an RFP question against the active library entries (spec fast-rfp-and-reports, slice 1). Pure code.

*Same*: the normalised questions are equal. *Similar*: not the same, at least 5 words, word sets with a Jaccard
similarity of at least 0.85, the same numbers and the same negation words. Candidates for *similar* come from a
prefix index over the words (rarest first), not from comparing every line with every entry."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass

from arp.rfp.draft import Entry
from arp.rfp.text import normalise, numbers

SAME, SIMILAR = "same", "similar"
MIN_WORDS, MIN_JACCARD_PCT = 5, 85
NEGATIONS = frozenset({"no", "not", "never", "without", "except", "excluding", "kein", "keine", "nicht", "nie", "ohne", "außer"})
_WORD = re.compile(r"\w+")


def words(text: str) -> frozenset[str]:
    return frozenset(_WORD.findall(normalise(text)))


@dataclass(frozen=True)
class Match:
    kind: str  # SAME | SIMILAR
    entry: Entry  # the latest approved of the matching entries, then the highest id
    several: bool = False  # SAME only: the matching entries do not all give the same answer


def _latest(entries: list[Entry]) -> Entry:
    return max(entries, key=lambda e: (e.approved_on, e.id))


class Matcher:
    def __init__(self, entries: list[Entry]) -> None:
        self._same: dict[str, list[Entry]] = defaultdict(list)
        sets = [(e, words(e.question)) for e in entries]
        for e in entries:
            self._same[normalise(e.question)].append(e)
        self._freq = Counter(w for _, ws in sets for w in ws)
        self._index: dict[str, list[tuple[Entry, frozenset[str]]]] = defaultdict(list)
        for e, ws in sets:
            if len(ws) >= MIN_WORDS:
                for w in self._prefix(ws):
                    self._index[w].append((e, ws))

    def _prefix(self, ws: frozenset[str]) -> list[str]:
        """The rarest words of `ws`: two sets with Jaccard >= 0.85 always share one (prefix filtering)."""
        n = len(ws)
        keep = n - (MIN_JACCARD_PCT * n + 99) // 100 + 1
        return sorted(ws, key=lambda w: (self._freq.get(w, 0), w))[:keep]

    def match(self, question: str, *, similar: bool = True) -> Match | None:
        same = self._same.get(normalise(question))
        if same:
            return Match(SAME, _latest(same), several=len({e.answer for e in same}) > 1)
        ws = words(question)
        if not similar or len(ws) < MIN_WORDS:
            return None
        nums, negs = numbers(question), ws & NEGATIONS
        found = {e.id: e for w in self._prefix(ws) for e, es in self._index.get(w, ())
                 if len(ws & es) * 100 >= MIN_JACCARD_PCT * len(ws | es)
                 and numbers(e.question) == nums and es & NEGATIONS == negs}
        return Match(SIMILAR, _latest(list(found.values()))) if found else None
