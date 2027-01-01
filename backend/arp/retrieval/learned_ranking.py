"""The learned ranking: orders the passages the search found for a number field by 25 simple measurements and one weighted
sum. No model, no graphics card, a few hundredths of a second per field.

The weights come from a logistic regression on the tagged figures (XBRL) of nine English annual reports; they only fit the
measurements exactly as computed here, so neither may change alone. Chosen with `rerank_model="learned"`.
Spec: learned-ranking.
"""

from __future__ import annotations

import math
import re
from bisect import bisect_left
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
from threading import Lock

import numpy as np

from arp.core.fiscal_year import fiscal_year_of
from arp.retrieval.financial_tokens import STOPWORDS, financial_tokenize
from arp.schemas.common import SourceDocument

WINDOW = 3500  # characters around a passage that the window measurements read; cut at the document's ends only
RRF_K = 60
FULLTEXT_WEIGHT = 0.5  # the fusion the weights were learned with; the search's own weight for numbers is another one
NEAR_HITS = 50  # of the best hits, how many count as neighbours
MAX_LINE, MAX_LABEL = 400, 140
QUESTION_WORDS = frozenset({"fiscal", "year", "group", "end"})  # say nothing about which figure a question without keywords wants
NUMBER_CELL = re.compile(r"[-(]?[$€£]?\s*[\d.,]+\)?%?")
YEAR = re.compile(r"(?<!\d)20\d\d(?!\d)")

INTERCEPT = -5.344722381101795
# One line per measurement, in the order `_measure` returns them: its mean, its spread, its weight.
WEIGHTS = np.array([
    (0.29140658152752585, 0.16376231738380742, 0.0397721155544768),  # full-text score, share of the best
    (0.02289273424362384, 0.07511469679138302, 0.18593416088409082),  # full-text rank, 1 / rank
    (4.652771385598843, 1.005520459445273, 0.08202070572744226),  # full-text rank, log
    (0.03170294137028253, 0.08380315173632882, -0.171939345718635),  # best table row in the passage
    (0.0719924720294089, 0.1292378779552518, 0.5746931503364405),  # best table row in the window
    (0.15366116195238072, 0.2861759691040959, -0.0704970530552421),  # three best table rows in the window
    (9.183943349303808, 11.77853686628846, 0.2770316411175987),  # table rows in the window
    (0.04819867967588029, 0.04132349787456374, 0.3012325049471144),  # share of digits in the window
    (0.0480696866862271, 0.05556777843683892, 0.11446653089055116),  # share of digits in the passage
    (3.8281960855942563, 3.86963785707662, 0.16008995917277982),  # the report year in the window
    (2.523400727804083, 2.866310760115233, -0.027043764947383628),  # the year before in the window
    (0.5925252553636913, 0.49136450535206927, 0.17117348004077215),  # "consolidated"
    (0.272232447697863, 0.44510891040091893, -0.03284091775003913),  # "balance sheet"
    (0.6021918424121506, 0.4894454283619474, -0.07754123412368344),  # "statement"
    (0.18866424065305665, 0.3912416707763402, -0.15047208305526574),  # "segment"
    (0.3223694378486224, 0.46738355061960146, -0.06402590456670466),  # "in millions"
    (0.006642968541441277, 0.08123324141260582, -0.019478355346693375),  # "pro forma" or "parent company"
    (0.553690995692222, 0.2643060121607624, 0.29292779903694016),  # place in the document, 0 to 1
    (0.8715018335604794, 1.4018219735413484, 0.7017969075359577),  # best hits inside the window
    (0.32994693223771904, 0.12054714476507959, -0.27609572740063887),  # closeness in meaning
    (0.5192071833888663, 0.1872740316536162, 0.38470233880882676),  # closeness in meaning, share of the best
    (0.02221041837825432, 0.07527249926208635, 0.07744346640160449),  # rank by meaning, 1 / rank
    (4.817881656380206, 1.1379226157044742, 0.02684247935924748),  # rank by meaning, log
    (0.022606641212681067, 0.07518423457323317, -0.027023803626700208),  # rank in the fusion, 1 / rank
    (4.723163799442204, 1.0641202879004086, -0.2186694371390206),  # rank in the fusion, log
])


@dataclass(frozen=True)
class NumberField:
    """What the ranking needs to know beyond the hits: the field as its schema words it (keywords without the German ones
    the search adds), and the text and year of each searched document."""

    name: str
    description: str
    keywords: Sequence[str]
    documents: dict[str, SourceDocument]


@dataclass(frozen=True)
class Hit:
    doc_id: str
    centre: int  # middle of the passage in its document
    length: int
    fulltext: float
    vector: float


@dataclass(frozen=True)
class _Text:
    """What the measurements read of one document, computed once for all its fields."""

    lower: str
    digits: np.ndarray  # digits[i]: how many digits stand before character i
    row_starts: list[int]
    row_labels: list[frozenset[str]]
    common_year: int | None


def scores(field: NumberField, hits: Sequence[Hit]) -> np.ndarray:
    """One score per hit, higher is better. `hits` are all passages the full-text search found, best first: ranks count
    among all of them."""
    mean, spread, weight = WEIGHTS.T
    return INTERCEPT + ((_measure(field, hits) - mean) / spread) @ weight


def _measure(field: NumberField, hits: Sequence[Hit]) -> np.ndarray:
    in_document: dict[str, _InDocument] = {}
    for doc_id in {h.doc_id for h in hits}:
        best = sorted(h.centre for h in hits[:NEAR_HITS] if h.doc_id == doc_id)
        in_document[doc_id] = _InDocument(field, field.documents[doc_id], best)
    by_meaning = _ranks([h.vector for h in hits])
    fused = _ranks([FULLTEXT_WEIGHT / (RRF_K + i + 1) + 1 / (RRF_K + by_meaning[i] + 1) for i in range(len(hits))])
    best_vector = max(h.vector for h in hits) or 1.0
    return np.array([[
        h.fulltext / hits[0].fulltext, *_rank_pair(rank),
        *in_document[h.doc_id].around(h),
        h.vector, h.vector / best_vector, *_rank_pair(by_meaning[rank]), *_rank_pair(fused[rank]),
    ] for rank, h in enumerate(hits)], dtype=float)


def _ranks(values: list[float]) -> list[int]:
    """The place of each value among all, from 0, highest first; equal values keep their order."""
    places = [0] * len(values)
    for place, i in enumerate(sorted(range(len(values)), key=lambda i: -values[i])):
        places[i] = place
    return places


def _rank_pair(rank: int) -> tuple[float, float]:
    return 1 / (1 + rank), math.log1p(rank)


class _InDocument:
    """The measurements that read one document's text for one field."""

    def __init__(self, field: NumberField, document: SourceDocument, best_centres: list[int]) -> None:
        with _ONE_READER:
            self.text = _read(document.full_text)
        self.best_centres = best_centres
        self.year = _report_year(document) or self.text.common_year
        phrases = _phrases(field)
        self.row_match = np.array([max(len(label & p) / len(label | p) for p in phrases) if phrases else 0.0
                                   for label in self.text.row_labels])

    def around(self, hit: Hit) -> list[float]:
        end_of_text = len(self.text.digits) - 1
        start, end = max(0, hit.centre - hit.length // 2), min(end_of_text, hit.centre + hit.length // 2)
        window_start, window_end = _window(start, end, end_of_text)
        window = self.text.lower[window_start:window_end]
        in_passage, in_window = self._rows(start, end), self._rows(window_start, window_end)
        near = bisect_left(self.best_centres, window_end) - bisect_left(self.best_centres, window_start)
        return [
            in_passage.max(initial=0), in_window.max(initial=0), np.sort(in_window)[-3:].sum(), len(in_window),
            self._digit_share(window_start, window_end), self._digit_share(start, end),
            window.count(str(self.year)) if self.year else 0, window.count(str(self.year - 1)) if self.year else 0,
            "consolidated" in window, "balance sheet" in window, "statement" in window, "segment" in window,
            "in millions" in window or "$ million" in window, "pro forma" in window or "parent company" in window,
            hit.centre / end_of_text, near,
        ]

    def _rows(self, start: int, end: int) -> np.ndarray:
        """How well the label of each table row between the two places fits the field."""
        return self.row_match[bisect_left(self.text.row_starts, start):bisect_left(self.text.row_starts, end)]

    def _digit_share(self, start: int, end: int) -> float:
        return (self.text.digits[end] - self.text.digits[start]) / max(1, end - start)


def _window(start: int, end: int, end_of_text: int) -> tuple[int, int]:
    """WINDOW characters around the passage; what an end of the text cuts off goes to the other side."""
    extra = max(0, WINDOW - (end - start))
    window_start = min(max(0, start - extra // 2), max(0, end_of_text - (end - start) - extra))
    return window_start, min(end_of_text, window_start + (end - start) + extra)


def _report_year(document: SourceDocument) -> int | None:
    plan = document.period_plan
    return fiscal_year_of(plan.current) if plan and plan.current else None


def _phrases(field: NumberField) -> list[frozenset[str]]:
    """The word sets a table row's label is compared with: each keyword and the name, or the description without keywords."""
    if field.keywords:
        return [words for words in map(_label_words, [*field.keywords, field.name]) if words]
    asked = _label_words(field.description)
    return [words for words in [asked - QUESTION_WORDS or asked] if words]


def _label_words(text: str) -> frozenset[str]:
    return frozenset(t for t in financial_tokenize(text) if t not in STOPWORDS and len(t) > 1 and not t[0].isdigit())


_ONE_READER = Lock()  # a company's fields are searched on several threads: the first one reads the document, the others wait


@lru_cache(maxsize=16)  # the documents of the companies being read; every field reads the same ones
def _read(text: str) -> _Text:
    rows = _table_rows(text)
    years = Counter(YEAR.findall(text))
    return _Text(
        lower=text.lower(), digits=np.cumsum([0, *(c.isdigit() for c in text)], dtype=np.int32),
        row_starts=[start for start, _ in rows], row_labels=[label for _, label in rows],
        common_year=int(max(years, key=lambda y: (years[y], y))) if years else None)


def _table_rows(text: str) -> list[tuple[int, frozenset[str]]]:
    """Where each line with a label and a number starts, and the words of the label. The number stands in another cell of
    the line (`|`) or alone on one of the next lines."""
    lines, starts, place = text.splitlines(keepends=True), [], 0
    for line in lines:
        starts.append(place)
        place += len(line)
    rows = []
    for i, line in enumerate(lines):
        label, *cells = (cell.strip() for cell in line.strip().split("|"))
        if not label or len(line.strip()) > MAX_LINE or len(label) > MAX_LABEL or not label[0].isalpha():
            continue
        if any(c.isdigit() for cell in cells for c in cell) or (not cells and _number_follows(lines, i)):
            rows.append((starts[i], _label_words(label)))
    return rows


def _number_follows(lines: list[str], i: int) -> bool:
    following = next((s for s in (line.strip() for line in lines[i + 1:i + 5]) if s not in ("", "$", "€", "£", "|")), "")
    return bool(NUMBER_CELL.fullmatch(following) and any(c.isdigit() for c in following))
