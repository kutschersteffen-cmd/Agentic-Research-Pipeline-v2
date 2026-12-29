"""Puts risk statements into the categories. No language model and no paid call: it learns from the statements themselves.

A statement whose heading matches the words of exactly one category is a sure example of it. A regression learns from those examples, and from
`read_by_hand.json` (statements Claude read, kept as a hash of the heading), how each category is worded, and then decides on all statements.
`scripts/risk_mapping_check.py` holds back what Claude read: on 393 such statements 71 % got the same category and 79 % the same area."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Sequence
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

import numpy as np

from arp.core.errors import ClientInputError
from arp.domains.rd_lab.company_risks.categories import BY_KEY, CATEGORIES, KEYS, NO_CAUSE

if TYPE_CHECKING:
    from scipy.sparse import csr_matrix

NOWHERE = len(KEYS)  # the class of statements that name no cause
_CLASSES = (*KEYS, "none")
_SURE, _ALSO = 0.5, 0.3  # a statement gets its first category from _SURE up, and a second one from _ALSO up
_ENOUGH_EXAMPLES = 1000  # with fewer the words decide alone
_DIMENSIONS = 350
_WORDS_COUNT = 2.5  # how much more likely a category is when its words stand in the heading
_BY_HAND_COUNTS = 8  # one statement read by hand against one sure example
_BODY_READ = 500  # characters
_VARIABLE_RATE = re.compile(
    r"variable[- ]rate|floating[- ]rate|interest rate risk|(rising|higher|increas\w*|changes in|fluctuat\w*).{0,20}interest rates?", re.IGNORECASE)
_ABROAD = re.compile(r"risks? .{0,40}(international|foreign|global)|international (operations|sales)", re.IGNORECASE)


class ExtraMissing(ClientInputError):
    status_code = 503


class Text(NamedTuple):
    """What the mapping reads of a statement."""

    heading: str
    body: str
    financial: bool  # of a bank or insurer, whose rules have a category of their own


class Mapped(NamedTuple):
    vectors: np.ndarray  # statements x dimensions, of length 1: similar wording points the same way
    likely: np.ndarray  # statements x categories, the last column is "names no cause"

    def categories_of(self, i: int) -> list[int]:
        first, second = np.argsort(-self.likely[i])[:2]
        return [int(c) for c, least in ((first, _SURE), (second, _ALSO)) if self.likely[i, c] >= least and c != NOWHERE]

    def uncertain(self, i: int) -> bool:
        return bool(self.likely[i].max() < _SURE)


def hinted(text: Text) -> list[int]:
    """The categories whose words stand in the heading, the special ones before the general ones."""
    hits = [c.key for c in CATEGORIES if c.words.search(text.heading)]
    return [_CLASSES.index(key) for key in _settled(hits, text)] or ([NOWHERE] if NO_CAUSE.search(text.heading) else [])


def _settled(hits: list[str], text: Text) -> list[str]:
    """Pairs of categories whose words often stand together."""
    special = [key for key in hits if not BY_KEY[key].weak]
    if "abroad" in hits and ({"fx", "geopolitics"} & set(hits) or _ABROAD.search(text.heading)):
        return ["abroad"]
    if "control" in hits:
        return ["control"]
    if "interest" in hits and "debt" in hits:
        return ["interest" if _VARIABLE_RATE.search(text.heading) else "debt"]
    if text.financial and "rules" in hits and not special:
        return ["finrules"]
    return next(([key] for key in ("tariffs", "china") if key in hits), special or hits)


class Mapping:
    """Learns once from `texts`; `apply` then also fits statements of other years."""

    def __init__(self, texts: Sequence[Text], by_hand: dict[str, int] | None = None) -> None:
        """`by_hand` stands in for `read_by_hand()`; `scripts/risk_mapping_check.py` holds a part of it back."""
        try:
            from sklearn.decomposition import TruncatedSVD
            from sklearn.feature_extraction.text import TfidfVectorizer
        except ImportError as exc:
            raise ExtraMissing('Sorting risks needs scikit-learn: pip install "arp[risks]".') from exc
        enough = len(texts) >= _ENOUGH_EXAMPLES
        self._headings = TfidfVectorizer(ngram_range=(1, 2), min_df=3 if enough else 1, sublinear_tf=True)
        self._bodies = TfidfVectorizer(min_df=5 if enough else 1, sublinear_tf=True, stop_words="english")
        self._headings.fit([t.heading for t in texts])
        self._bodies.fit([t.body[:_BODY_READ] or "none" for t in texts])
        words = self._words(texts)
        self._svd = TruncatedSVD(max(1, min(_DIMENSIONS, *(n - 1 for n in words.shape))), random_state=0).fit(words)
        self._model = None
        hints = [hinted(t) for t in texts]
        if sum(len(h) == 1 for h in hints) >= _ENOUGH_EXAMPLES:
            read = read_by_hand() if by_hand is None else by_hand
            self._learn(self._svd.transform(words), hints, [read.get(fingerprint(t.heading)) for t in texts])

    def _words(self, texts: Sequence[Text]) -> csr_matrix:
        from scipy.sparse import hstack

        bodies = self._bodies.transform([t.body[:_BODY_READ] for t in texts])
        return hstack([self._headings.transform([t.heading for t in texts]), 0.7 * bodies]).tocsr()

    def _learn(self, vectors: np.ndarray, hints: list[list[int]], by_hand: list[int | None]) -> None:
        from sklearn.linear_model import LogisticRegression

        rows = [i for i, h in enumerate(hints) if by_hand[i] is not None or len(h) == 1]
        classes = np.array([hints[i][0] if by_hand[i] is None else by_hand[i] for i in rows])
        rare = np.minimum(3, np.sqrt(500 / np.maximum(np.bincount(classes, minlength=len(_CLASSES)), 20)))
        weights = np.array([1 if by_hand[i] is None else _BY_HAND_COUNTS for i in rows]) * rare[classes]
        self._model = LogisticRegression(C=3, max_iter=400).fit(vectors[rows] * 4, classes, sample_weight=weights)

    def apply(self, texts: Sequence[Text]) -> Mapped:
        vectors = self._svd.transform(self._words(texts))
        hints = [hinted(t) for t in texts]
        likely = np.zeros((len(texts), len(_CLASSES)))
        if self._model is None:
            for i, hint in enumerate(hints):
                likely[i, hint[:2]] = (0.6, 0.4)[:len(hint)] if len(hint) > 1 else 1
        else:
            likely[:, self._model.classes_] = self._model.predict_proba(vectors * 4)
            for i, hint in enumerate(hints):
                likely[i, hint] *= _WORDS_COUNT
            likely /= likely.sum(axis=1, keepdims=True)
        return Mapped(vectors / np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-9), likely)


def fingerprint(heading: str) -> str:
    return hashlib.sha256(" ".join(heading.split()).encode()).hexdigest()[:16]


@cache
def read_by_hand() -> dict[str, int]:
    """The category of each statement a reader sorted, by the fingerprint of its heading: no text of a company is kept in the code."""
    read = json.loads(Path(__file__).with_name("read_by_hand.json").read_text())
    return {key: _CLASSES.index(name) for key, name in read.items()}
