from __future__ import annotations

import functools
import threading
from collections import OrderedDict

import bm25s
import Stemmer

from arp.retrieval.financial_tokens import financial_tokenize
from arp.schemas.common import DocumentChunk

# Building the index measured at ~40ms on a realistic ~500-chunk
# corpus -- well over the ~20ms gate this cache's existence was
# conditioned on. A multi-field extraction schema calls
# select_relevant_chunks once per field over the same document set, so
# this eliminates most of that cost.
_MAX_CACHED_INDEXES = 16
_EN_STOPWORDS = frozenset(bm25s.tokenization.STOPWORDS_EN)


@functools.lru_cache(maxsize=200_000)
def _stem_cached(stemmer: Stemmer.Stemmer, tok: str) -> str:
    return stemmer.stemWord(tok)


def _tokenize_for_bm25(text: str, stemmer: Stemmer.Stemmer) -> list[str]:
    out: list[str] = []
    for tok in financial_tokenize(text):
        if tok in _EN_STOPWORDS or (len(tok) == 1 and tok.isalpha()):  # single letters: bm25s dropped them on main too
            continue
        out.append(_stem_cached(stemmer, tok) if tok.isalpha() else tok)
    return out


class BM25Index:
    """BM25 over a list of texts (bm25s with financial tokenization, UK->US normalization, and English stemmer)."""

    def __init__(self, ids: list[str], texts: list[str]) -> None:
        self._ids = ids
        self._stemmer = Stemmer.Stemmer("english")
        self._bm25 = bm25s.BM25()
        if ids:
            tokenized = [_tokenize_for_bm25(t, self._stemmer) for t in texts]
            self._bm25.index(tokenized, show_progress=False)

    def retrieve(self, query: str) -> list[tuple[str, float]]:
        if not self._ids:
            return []
        q_tokens = _tokenize_for_bm25(query, self._stemmer)
        if not q_tokens:
            return [(cid, 0.0) for cid in self._ids]
        indexes, scores = self._bm25.retrieve([q_tokens], k=len(self._ids), show_progress=False)
        return [(self._ids[int(i)], float(score)) for i, score in zip(indexes[0], scores[0], strict=True)]


class BM25IndexCache:
    """Caches a built BM25Index (plus its chunk_id -> DocumentChunk
    lookup) per distinct candidate set, so a multi-field/multi-activity
    caller that re-selects evidence from the same document corpus doesn't
    rebuild the index every time.

    Keyed on the ordered tuple of candidate chunk_ids -- distinct filter
    combinations (a different doc_type_filter) naturally produce a
    different key, so this only reuses an index when the corpus being
    indexed is exactly the same. Filtering happens on the *candidate set
    before* it reaches this cache, never on retrieved results after
    (BM25 scores depend on corpus statistics like IDF/avgdl, so indexing
    the unfiltered corpus and filtering results afterward would silently
    change ranking and scores) -- select_evidence.py preserves that order.

    Same pattern as arp.ingestion.chunk_spans.ChunkSpanCache: a plain
    dict-guarding lock, never held across the (expensive) build itself.
    A lost race just costs one redundant build, not a correctness issue,
    since the built index is a pure function of its key.
    """

    def __init__(self) -> None:
        self._entries: OrderedDict[tuple, tuple[BM25Index, dict[str, DocumentChunk]]] = OrderedDict()
        self._lock = threading.Lock()

    @staticmethod
    def make_key(candidates: list[DocumentChunk], texts: dict[str, str] | None = None) -> tuple:
        """`texts`: the index text per chunk_id when it differs from chunk.text (context headers)."""
        ids = tuple(c.chunk_id for c in candidates)
        if texts is None or all(texts[c.chunk_id] is c.text for c in candidates):
            return ids
        return ids + (hash(tuple(texts[c.chunk_id] for c in candidates)),)

    def get_or_build(
        self, key: tuple, candidates: list[DocumentChunk], texts: dict[str, str] | None = None
    ) -> tuple[BM25Index, dict[str, DocumentChunk]]:
        with self._lock:
            cached = self._entries.get(key)
            if cached is not None:
                self._entries.move_to_end(key)
                return cached

        by_id = {c.chunk_id: c for c in candidates}
        retriever = BM25Index([c.chunk_id for c in candidates], [(texts or {}).get(c.chunk_id, c.text) for c in candidates])
        entry = (retriever, by_id)

        with self._lock:
            self._entries[key] = entry
            self._entries.move_to_end(key)
            while len(self._entries) > _MAX_CACHED_INDEXES:
                self._entries.popitem(last=False)
        return entry

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()


INDEX_CACHE = BM25IndexCache()
