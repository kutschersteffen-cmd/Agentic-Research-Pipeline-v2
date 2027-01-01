"""The evidence service: `find_evidence` returns cited passages from the stored document index to every workspace.

Owns the stages (section map, full-text, vector, fusion, rerank), their fallbacks and the answer shape. Cutting and
storing documents is `arp/retrieval/index.py`; what a caller asks for and what it does with the passages is the
caller's. Spec: central-evidence-pipeline, slice 3.
"""

from __future__ import annotations

import math
import os
import re
from bisect import bisect_left
from collections import Counter, OrderedDict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from itertools import accumulate
from threading import Lock
from typing import Literal, NamedTuple

import Stemmer
from pydantic import BaseModel
from sqlalchemy import ColumnElement, func, select, tuple_
from sqlalchemy.dialects.postgresql import distinct_on

from arp.config import Settings
from arp.core import model_registry
from arp.db.index_state import current_parser
from arp.db.postgres_models import ChunkEmbeddingModel, DocumentChunkModel, DocumentSectionModel, SectionHitModel
from arp.db.session import require_dsn, transaction
from arp.retrieval import embeddings, learned_ranking, rerank
from arp.retrieval.financial_tokens import (
    STOPWORDS,
    expand_tsquery_word,
    financial_tokenize,
    normalize_token,
    sanitize_tsquery_phrase,
    uk_us_variants,
)
from arp.retrieval.sections import CHUNKER_VERSION, extract_esrs_refs
from arp.schemas.common import DocType, DocumentChunk

Profile = Literal["fulltext", "lean", "rerank"]

EMBED_MODEL = "minilm"  # the key `chunk_embeddings.embed_model` holds the registry's MiniLM under
RRF_K = 60
ESRS_RRF_BOOST = 0.015
RANKED_SECTIONS = 3  # sections whose best chunk scores highest, when no confirmed hit names a section
NEAR_MISSES = 5
CONTEXT_CHARS = 3500  # width of the text shown around a passage
# shortcut: only the best-scoring matches are candidates; a query whose words every chunk shares stops at this many
MAX_CANDIDATES = 1000
BM25_K1, BM25_B = 1.5, 0.75
TOKEN_CACHE_CHUNKS = 8192  # chunks whose token data a process keeps: a company's fields all read the same candidates
QUERY_VECTOR_CACHE = 2048  # query texts whose vector a process keeps: the field questions are the same for every company
QUERY_ONLY_WEIGHT = 0.05  # a word of the query that is no keyword still makes a chunk a candidate, but barely ranks it
TABLE_HEADING_WEIGHT = 3  # how often a table's heading counts in its score: the heading names the table, its rows rarely do
CELLS_WITHOUT_WORDS = re.compile(r"(?<=\|)(?:[^|\w]|\d)*(?=\|)")  # figures and rules: they say nothing about what a table holds
FULLTEXT_WEIGHT = 0.5  # in the fusion; measured on the retrieval gold set, where the vector ranking is the better half
# For a value that is a number the words are the better half, in every reading: 218 tagged figures of nine annual reports,
# 12 passages each: 184 found with 0.5, 195 with 2. The gold set asks for no number, so it says nothing about this weight.
FULLTEXT_WEIGHT_NUMBER = 2.0


class EvidenceRequest(BaseModel):
    company_id: str | None = None  # exactly one of company_id and doc_ids
    doc_ids: list[str] | None = None  # search only these indexed documents
    parser_versions: dict[str, str] = {}  # doc_id -> the parser version to search; empty: every stored version of the documents
    query: str
    queries: list[str] = []  # additional declarative queries fused via RRF
    decompose_long_query: bool = True  # split >14-word multi-clause survey questions into atomic sub-queries
    keywords: list[str] = []
    exclude: list[str] = []  # a chunk that contains one of these words or phrases is no candidate
    esrs_refs: list[str] = []  # statutory ESRS / EU Taxonomy tags receiving +0.015 additive RRF boost
    synonyms: dict[str, list[str]] = {}  # caller-supplied phrase synonym map (e.g. from topic pack)
    language: str | None = None  # optional document language hint for rerank_model='auto'
    doc_types: list[str] = []
    field_id: str | None = None
    section_map: bool = True
    k: int = 8
    profile: Profile | None = None  # None: settings.evidence_profile
    context_chars: int = CONTEXT_CHARS
    spread: bool = False  # skip a chunk whose context window mostly repeats a better one's, so the k passages cover k places
    tables: int = 0  # of the k places, how many the best tables may take (a field whose value is a number)
    best_first: bool = False  # the passages in the order of the whole ranking, not those of the ranked sections first


class Scores(BaseModel):
    fulltext: float | None = None
    vector: float | None = None
    rrf: float | None = None
    rerank: float | None = None


class Passage(BaseModel):
    chunk_id: str
    doc_id: str
    doc_type: str
    section_id: str
    role: str
    heading_path: list[str]
    page: int
    char_start: int
    char_end: int
    text: str
    context_char_start: int
    context_char_end: int
    scores: Scores


class EvidencePackage(BaseModel):
    profile: Profile
    section_map: bool
    stages: list[str]
    fallbacks: list[str]
    passages: list[Passage]
    near_misses: list[Passage] = []  # the passages ranked just below `passages`, for the walkthrough trace
    candidates: int = 0  # chunks that matched a query word


@dataclass
class _Match:
    chunk_id: str
    section_id: str
    role: str
    doc_id: str = ""
    centre: int = 0  # middle of the chunk in its document
    length: int = 0
    scores: Scores = field(default_factory=Scores)
    text: str = ""


def _match(row, scores: Scores) -> _Match:
    return _Match(row.chunk_id, row.section_id, row.role, row.doc_id, (row.char_start + row.char_end) // 2,
                  row.char_end - row.char_start, scores, text=row.text)


class _Table(NamedTuple):
    """One whole table with its heading, in the shape `_bm25` scores."""

    chunk_id: str
    section_id: str
    role: str
    doc_id: str
    char_start: int
    char_end: int
    text: str


def find_evidence(req: EvidenceRequest, settings: Settings, number_field: learned_ranking.NumberField | None = None) -> EvidencePackage:
    """`number_field`: the field the learned ranking orders the passages for (`rerank_model="learned"`). Without one, as for a
    text field or a question, that choice leaves the fused order."""
    if (req.company_id is None) == (req.doc_ids is None):
        raise ValueError("EvidenceRequest needs exactly one of company_id and doc_ids")
    profile = req.profile or settings.evidence_profile
    dsn = require_dsn(settings)
    found = _fulltext(dsn, req)
    stages = (["sections"] if req.section_map else []) + ["fulltext"]
    fallbacks: list[str] = []
    ranked = _ranked_sections(dsn, req, found) if req.section_map else None
    order = found
    if profile != "fulltext" and found:
        order = _vector_and_fuse(dsn, req, found, stages, fallbacks)
        if profile == "rerank" and "fuse" in stages:
            if settings.rerank_model != "learned":
                order = _rerank(dsn, req, order, stages, fallbacks, settings)
            elif number_field:
                order = _learned_order(number_field, found, order, settings.evidence_rerank_top, stages)
    if req.spread:
        order = _spread(order, req.context_chars // 3)
    # a quarter of the places at most: with fewer left, `_select` would drop the best passage
    tables = _best_tables(dsn, req, order)[:req.k // 4] if req.tables else []
    picked, near = _select(order, ranked, req.k - len(tables))
    if req.best_first:
        ids = {m.chunk_id for m in picked}
        picked = [m for m in order if m.chunk_id in ids]
    if req.tables:
        picked, near = _with_tables(picked, near, tables, req)
        stages.append("tables")
    passages = _passages(dsn, req.context_chars, picked + near)
    return EvidencePackage(
        profile=profile, section_map=req.section_map, stages=stages, fallbacks=fallbacks,
        passages=passages[: len(picked)], near_misses=passages[len(picked):], candidates=len(found))


def first_passages(parser_versions: dict[str, str], n: int, settings: Settings, exclude: Sequence[str] = ()) -> list[Passage]:
    """The first `n` chunks of the documents (doc_id -> parser version), in the order given: what a field that must be read
    gets when nothing matched. `exclude` leaves chunks out as in `find_evidence`."""
    c, dsn = DocumentChunkModel, require_dsn(settings)
    chunk_ids: list[str] = []
    with transaction(dsn) as session:
        for doc_id, version in parser_versions.items():
            stmt = select(c.chunk_id).where(
                c.chunker_version == CHUNKER_VERSION, c.doc_id == doc_id, c.parser_version == version,
                *without(exclude)).order_by(c.char_start)
            chunk_ids += session.scalars(stmt.limit(n - len(chunk_ids)))
    return _passages(dsn, CONTEXT_CHARS, [_Match(chunk_id, "", "") for chunk_id in chunk_ids])


def report_chunks(doc_id: str, parser_version: str, max_tokens: int, settings: Settings) -> tuple[list[DocumentChunk], bool]:
    """The stored chunks of one document in the order of its text, as many as fit in `max_tokens` by their `token_count`; the second value says
    the rest was left out (from the first chunk that no longer fits)."""
    c = DocumentChunkModel
    with transaction(require_dsn(settings)) as session:
        rows = session.execute(select(c.chunk_id, c.doc_id, c.company_id, c.doc_type, c.page, c.char_start, c.char_end, c.token_count, c.text).where(
            c.chunker_version == CHUNKER_VERSION, c.doc_id == doc_id, c.parser_version == parser_version).order_by(c.char_start)).all()
    chunks, used = [], 0
    for row in rows:
        if used + row.token_count > max_tokens:
            return chunks, True
        used += row.token_count
        chunks.append(DocumentChunk(chunk_id=row.chunk_id, doc_id=row.doc_id, company_id=row.company_id, doc_type=row.doc_type, page=row.page,
                                    text=row.text, char_start=row.char_start, char_end=row.char_end))
    return chunks, False


def _by_closeness(parser_versions: dict[str, str], query: str):
    """The statement over the stored vectors of these documents' chunks: (doc_id, chunk_id, cosine similarity to `query`), unordered."""
    c, e = DocumentChunkModel, ChunkEmbeddingModel
    similarity = (1 - e.embedding.cosine_distance(_query_vectors([query])[0].tolist())).label("similarity")
    return select(c.doc_id, c.chunk_id, similarity).join(e, e.chunk_id == c.chunk_id).where(
        e.embed_model == EMBED_MODEL, c.chunker_version == CHUNKER_VERSION,
        tuple_(c.doc_id, c.parser_version).in_(list(parser_versions.items()))), similarity


def best_chunk_per_document(settings: Settings, parser_versions: dict[str, str], query: str) -> dict[str, tuple[str, float]]:
    """For each document (doc_id -> parser version) the stored chunk closest in meaning to `query`: (chunk_id, cosine similarity).
    A document without stored vectors is not in the answer."""
    stmt, similarity = _by_closeness(parser_versions, query)
    with transaction(require_dsn(settings)) as session:
        rows = session.execute(stmt.order_by(DocumentChunkModel.doc_id, similarity.desc()).ext(distinct_on(DocumentChunkModel.doc_id)))
        return {doc_id: (chunk_id, float(sim)) for doc_id, chunk_id, sim in rows if sim is not None}


def closest_passages(parser_versions: dict[str, str], query: str, n: int, settings: Settings) -> list[Passage]:
    """The `n` chunks of the documents whose stored vectors are closest in meaning to `query`, best first (`scores.vector` is the cosine similarity)."""
    stmt, similarity = _by_closeness(parser_versions, query)
    dsn = require_dsn(settings)
    with transaction(dsn) as session:
        rows = session.execute(stmt.order_by(similarity.desc()).limit(n)).all()
    matches = [_Match(chunk_id, "", "", scores=Scores(vector=float(sim))) for _, chunk_id, sim in rows if sim is not None]
    return _passages(dsn, CONTEXT_CHARS, matches) if matches else []


def chunk_ids_at(settings: Settings, spans: list[tuple[str, str | None, int]]) -> list[str | None]:
    """For each (doc_id, parser_version, offset) the stored chunk holding that offset, None when the document is not indexed."""
    c = DocumentChunkModel
    with transaction(require_dsn(settings)) as session:
        return [session.scalar(select(c.chunk_id).where(
            c.doc_id == doc_id, c.parser_version == (version or "none"), c.chunker_version == CHUNKER_VERSION,
            c.char_start <= offset, offset < c.char_end).limit(1)) for doc_id, version, offset in spans]


# --- stage `fulltext`: the candidates -------------------------------------------------------------------------------


def _scope(req: EvidenceRequest) -> list[ColumnElement[bool]]:
    c = DocumentChunkModel
    where: list[ColumnElement[bool]] = [c.chunker_version == CHUNKER_VERSION]
    where.append(c.doc_id.in_(req.doc_ids) if req.doc_ids is not None else c.company_id == req.company_id)
    if req.parser_versions:  # a re-parsed document keeps its old chunks: their offsets do not fit the text in hand
        where.append(tuple_(c.doc_id, c.parser_version).in_(list(req.parser_versions.items())))
    else:  # unpinned: each document's current parser version (spec evidence-reindex, D2)
        where.append(current_parser(c))
    if req.doc_types:
        where.append(c.doc_type.in_(req.doc_types))
    return [*where, *without(req.exclude)]


def _phrase_pattern(phrases: Sequence[str]) -> str | None:
    """One regular expression, for Postgres and Python alike, that finds any of these words or phrases: whole words in UK or
    US spelling with anything but a word between them (`net zero` finds `net-zero`), without stems. `5` is not found in
    `3.5`, and an entry with no word in it (`%`) is found as it is. None: nothing to find."""
    found = []
    for phrase in phrases:
        words = ["|".join(dict.fromkeys(r"\W+".join(sanitize_tsquery_phrase(v)) for v in [w, *sorted(uk_us_variants(w))]))
                 for w in sanitize_tsquery_phrase(phrase)]
        if words:
            found.append(r"(?<!\w)(?<!\d[.,])" + r"\W+".join(f"(?:{w})" for w in words)
                         + (r"\s*%" if phrase.rstrip().endswith("%") else r"(?!\w)(?![.,]\d)"))
        elif phrase.strip():
            found.append(re.escape(phrase.strip()))
    return "|".join(found) or None


def without(exclude: Sequence[str]) -> list[ColumnElement[bool]]:
    """The filter that leaves out every chunk containing one of these words or phrases; empty when there is none."""
    pattern = _phrase_pattern(exclude)
    return [DocumentChunkModel.text.op("!~*")(pattern)] if pattern else []


def contains_phrase(text: str, phrases: Sequence[str]) -> bool:
    """Whether one of the phrases stands in the text, matched as `without` matches a stored chunk."""
    pattern = _phrase_pattern(phrases)
    return bool(pattern and re.search(pattern, text, re.IGNORECASE))


def _words(text: str) -> list[str]:
    return sanitize_tsquery_phrase(text)


def _content_words(text: str) -> list[str]:
    return [w for w in _words(text) if w not in STOPWORDS and len(w) > 1]


def _fin_content_tokens(text: str) -> list[str]:
    return [t for t in financial_tokenize(text) if t not in STOPWORDS and (len(t) > 1 or any(ch.isdigit() for ch in t))]


def _matched_synonym_phrases(req: EvidenceRequest) -> list[str]:
    if not req.synonyms:
        return []
    haystack = " ".join([req.query, *req.queries, *req.keywords]).lower()
    out: list[str] = []
    for key, phrases in req.synonyms.items():
        if key.strip() and key.strip().lower() in haystack:
            out.extend(phrases)
    return out


_STEMMERS = (Stemmer.Stemmer("english"), Stemmer.Stemmer("german"))
_STEMMER_LOCK = Lock()  # a Stemmer has internal state and fields are searched on several threads


GERMAN_ENDINGS = ("en", "ung", "ern", "keit", "heit")


@lru_cache(maxsize=4096)
def _stems(word: str) -> tuple[str, ...]:
    """The English and German Snowball stems a word also searches by, as prefixes: only for a word of 5+ letters, and only
    a stem of 5+ characters that is shorter than the word and its prefix (`emissions` -> `emiss`, `emission`). The German
    stemmer cuts English words deeper (`interest` -> `inter`, `offsets` -> `offs`): its stem counts only when it is not
    shorter than the English one, or the word looks German (an umlaut or a German ending)."""
    low = word.lower()
    if len(low) < 5 or not low.isalpha():
        return ()
    with _STEMMER_LOCK:
        english, german = (stemmer.stemWord(low) for stemmer in _STEMMERS)

    def usable(stem: str) -> bool:
        return len(stem) >= 5 and stem != low and low.startswith(stem)

    stems = [english] if usable(english) else []
    if usable(german) and german != english and (len(german) >= len(english) or not low.isascii() or low.endswith(GERMAN_ENDINGS)):
        stems.append(german)
    return tuple(stems)


def _word_terms(word: str) -> set[str]:
    """The tsquery terms of one word standing on its own: its UK/US spellings, and `<stem>:*` for each stem."""
    return {*expand_tsquery_word(word), *(f"{s}:*" for s in _stems(word))}


def _safe_tsquery_for_token(token: str, stems: bool = False) -> str | None:
    parts = sanitize_tsquery_phrase(token)
    if not parts:
        return None
    if len(parts) == 1:
        variants = _word_terms(parts[0]) if stems else set(expand_tsquery_word(parts[0]))
        return " | ".join(sorted(variants)) if variants else None
    return " <-> ".join(parts)


def _phrase_tsquery(parts: list[str]) -> str:
    tokens: list[str] = []
    for w in parts:
        variants = sorted(set(expand_tsquery_word(w)))
        tokens.append(f"({' | '.join(variants)})" if len(variants) > 1 else variants[0])
    return " <-> ".join(tokens)


def _tsquery(req: EvidenceRequest) -> str | None:
    """Every content word of the query/sub-queries, keywords, and matched synonyms, OR-joined and UK<->US expanded."""
    terms: set[str] = set()
    for text in (req.query, *req.queries):
        for w in _content_words(text):
            terms.update(_word_terms(w))
    for phrase in req.keywords:
        parts = sanitize_tsquery_phrase(phrase)
        if len(parts) > 1:
            terms.add(_phrase_tsquery(parts))
        elif len(parts) == 1 and parts[0] not in STOPWORDS and len(parts[0]) > 1:
            terms.update(_word_terms(parts[0]))
    for phrase in _matched_synonym_phrases(req):
        parts = [w for w in sanitize_tsquery_phrase(phrase) if w not in STOPWORDS and len(w) > 1]
        if len(parts) > 1:
            clauses = [f"({' | '.join(sorted(set(expand_tsquery_word(w))))})" for w in parts]
            terms.add(f"({' & '.join(clauses)})")
        elif len(parts) == 1:
            terms.update(_word_terms(parts[0]))
    return " | ".join(sorted(terms)) or None


def keyword_tsquery(keywords: list[str]) -> str | None:
    """The OR query `find_evidence` builds from keywords alone; None when there is nothing to search."""
    return _tsquery(EvidenceRequest(company_id="", query="", keywords=keywords))


def _term_weights(req: EvidenceRequest) -> dict[str, float]:
    """Weighted normalized financial tokens: keywords and matched synonyms at full weight, query words at trickle. Each in
    its UK and US spelling, as the search fetches both: else a chunk that says `electrolyzer` scores 0 for `electrolyser`."""
    syn_phrases = _matched_synonym_phrases(req)
    keyword_tokens = {v for k in (*req.keywords, *syn_phrases) for t in _fin_content_tokens(k) for v in uk_us_variants(t)}
    query_tokens = {v for q in (req.query, *req.queries) for t in _fin_content_tokens(q) for v in uk_us_variants(t)}
    query_weight = QUERY_ONLY_WEIGHT if keyword_tokens else 1.0
    all_tokens = sorted(keyword_tokens | query_tokens)
    return {t: 1.0 if t in keyword_tokens else query_weight for t in all_tokens}


def _matches(tsquery: str) -> ColumnElement[bool]:
    return DocumentChunkModel.tsv.bool_op("@@")(func.to_tsquery("simple", tsquery))


def keywords_match(keywords: list[str]) -> ColumnElement[bool] | None:
    """The filter the full-text stage applies for these keywords alone; None: no searchable word among them."""
    query = _tsquery(EvidenceRequest(company_id="", query="", keywords=keywords))
    return None if query is None else _matches(query)


def _fulltext(dsn: str, req: EvidenceRequest) -> list[_Match]:
    """The chunks that share a word with the query, sub-queries, keywords, or synonyms, best BM25 first."""
    query = _tsquery(req)
    if query is None:
        return []
    weights = _term_weights(req)
    if not weights:
        return []
    token_ts = {w: _safe_tsquery_for_token(w) for w in weights}
    active_tokens = [w for w, ts in token_ts.items() if ts is not None]
    stemmed = [w for w in active_tokens if _stems(w)]
    c, s = DocumentChunkModel, DocumentSectionModel
    with transaction(dsn) as session:
        total = session.scalar(select(func.count()).where(*_scope(req)).select_from(c))
        if active_tokens:
            counts_row = session.execute(select(
                *(func.count().filter(_matches(token_ts[w])) for w in active_tokens),
                *(func.count().filter(_matches(_safe_tsquery_for_token(w, stems=True))) for w in stemmed),
            ).where(*_scope(req))).one()
            doc_freq = dict(zip(active_tokens, counts_row, strict=False))
            # a word's idf counts the chunks with the exact word (stems would lower it: recall@5 fell on the gold set),
            # and only a word no chunk holds exactly takes the count with stems, so its prefix hits do not score as rare
            doc_freq |= {w: doc_freq[w] or n for w, n in zip(stemmed, counts_row[len(active_tokens):], strict=True)}
        else:
            doc_freq = {}
        rows = session.execute(select(c.chunk_id, c.section_id, s.role, c.doc_id, c.char_start, c.char_end, c.text)
                               .join(s, s.section_id == c.section_id).where(*_scope(req), _matches(query))).all()
    for w in weights:
        doc_freq.setdefault(w, 0)
    return _bm25(rows, weights, doc_freq, total)


def _row_tokens(text: str) -> Counter[str]:
    toks = financial_tokenize(text)
    toks.extend(normalize_token(w) for w in _words(text))
    return Counter(toks)


class _Lru:
    """A least-recently-used dict that several field threads share; a race may compute an entry twice, never read a wrong one."""

    def __init__(self) -> None:
        self._items: OrderedDict = OrderedDict()
        self._lock = Lock()

    def get(self, key):
        with self._lock:
            value = self._items.get(key)
            if value is not None:
                self._items.move_to_end(key)
            return value

    def put(self, key, value, limit: int) -> None:
        with self._lock:
            self._items[key] = value
            self._items.move_to_end(key)
            while len(self._items) > limit:
                self._items.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._items.clear()

    def __len__(self) -> int:
        return len(self._items)


_TOKENS, _QUERY_VECTORS = _Lru(), _Lru()


def clear_caches() -> None:
    _TOKENS.clear()
    _QUERY_VECTORS.clear()


def _chunk_tokens(chunk_id: str, text: str) -> tuple[_Hits, int]:
    """A chunk's token lookup and length, computed once per process while the chunk's text stays the same."""
    cached = _TOKENS.get(chunk_id)
    if cached is not None and cached[0] == text:
        return cached[1], cached[2]
    counts = _row_tokens(text)
    hits, length = _Hits(counts), sum(counts.values())
    _TOKENS.put(chunk_id, (text, hits, length), TOKEN_CACHE_CHUNKS)
    return hits, length


class _Hits:
    """A chunk's token counts, read by weight key. `of(keys)` is the count of each key's exact token; a chunk with none of
    them falls back to the tokens starting with a key's stem (a chunk the search fetched only through a stem is no longer
    dropped), so a chunk holding an exact word scores as it would without stems (measured: counting stem hits next to
    exact ones cost recall@5 on the gold set)."""

    def __init__(self, counts: Counter[str]) -> None:
        self.counts = counts
        self.tokens = sorted(counts)
        self.running = list(accumulate((counts[t] for t in self.tokens), initial=0))

    def of(self, keys: Iterable[str]) -> dict[str, int]:
        exact = {key: self.counts[key] for key in keys}
        return exact if any(exact.values()) else {key: self.count_with_stems(key) for key in exact}

    def count_with_stems(self, key: str) -> int:
        stems = _stems(key)
        if not stems:
            return self.counts[key]
        prefix = min(stems, key=len)  # both stems prefix the key, so the shorter prefixes the other too
        # tokens are sorted: those starting with `prefix` lie between it and `prefix` + the highest code point
        return self.running[bisect_left(self.tokens, prefix + "\U0010ffff")] - self.running[bisect_left(self.tokens, prefix)]


def _bm25(rows: list, weights: dict[str, float], doc_freq: dict[str, int], total: int) -> list[_Match]:
    """`rows` (chunks that match) scored by BM25 over financial tokens, best first."""
    if not rows:
        return []
    hits, lengths = zip(*(_chunk_tokens(row.chunk_id, row.text) for row in rows), strict=True)
    average = sum(lengths) / len(lengths) or 1.0
    idf = {w: math.log(1 + (total - n + 0.5) / (n + 0.5)) for w, n in doc_freq.items()}
    found = []
    for row, hit, length in zip(rows, hits, lengths, strict=True):
        norm = BM25_K1 * (1 - BM25_B + BM25_B * length / average)
        score = sum(weights[w] * idf[w] * n * (BM25_K1 + 1) / (n + norm) for w, n in hit.of(weights).items() if n)
        if score > 0:
            found.append(_match(row, Scores(fulltext=score)))
    return sorted(found, key=lambda m: (-m.scores.fulltext, m.chunk_id))[:MAX_CANDIDATES]


# --- stage `sections`: which sections get the places ----------------------------------------------------------------


def _ranked_sections(dsn: str, req: EvidenceRequest, found: list[_Match]) -> set[str]:
    """Sections of roles where this field's confirmed values were found, else the sections of the best chunks."""
    from_hits = _sections_of_confirmed_roles(dsn, req)
    if from_hits:
        return from_hits
    best_first = list(dict.fromkeys(m.section_id for m in found))
    return set(best_first[:RANKED_SECTIONS])


def _sections_of_confirmed_roles(dsn: str, req: EvidenceRequest) -> set[str]:
    if req.field_id is None:
        return set()
    h, c, s = SectionHitModel, DocumentChunkModel, DocumentSectionModel
    hits = select(h.role).where(h.field_id == req.field_id)
    if req.doc_types:
        hits = hits.where(h.doc_type.in_(req.doc_types))
    stmt = select(s.section_id).distinct().join(c, c.section_id == s.section_id).where(*_scope(req), s.role.in_(hits))
    with transaction(dsn) as session:
        return set(session.scalars(stmt))


# --- stages `vector` and `fuse` -------------------------------------------------------------------------------------


def _call(stage: Literal["vector", "rerank"], fn: Callable, *args):
    """Calls an embedding or rerank model; `ARP_EVIDENCE_FAIL` (comma list of stage names) makes the call raise, for tests
    that run outside this process."""
    if stage in os.environ.get("ARP_EVIDENCE_FAIL", "").replace(" ", "").split(","):
        raise RuntimeError(f"{stage} failed on request (ARP_EVIDENCE_FAIL)")
    return fn(*args)


_CLAUSE_SPLIT_RE = re.compile(
    r"\s*(?:;|,\s*(?:covering|including|such as|with|and)\s+|\s+and\s+(?:activities|metrics|targets|strategies)\s+)",
    re.IGNORECASE,
)


def decompose_long_query(query: str, *, min_words_to_split: int = 15, max_subqueries: int = 3) -> list[str]:
    """Split long (>14-word) multi-clause survey questions into up to `max_subqueries` atomic probes.

    Short factual queries are returned untouched (`[]`) so latency and precision stay identical.
    """
    cleaned = (query or "").strip().rstrip("?")
    words = cleaned.split()
    if len(words) < min_words_to_split:
        return []
    parts = [p.strip(" ,;:") for p in _CLAUSE_SPLIT_RE.split(cleaned) if p and len(p.strip().split()) >= 3]
    out: list[str] = []
    for part in parts:
        # Strip leading survey boilerplate ("Does the company report ...")
        trimmed = re.sub(
            r"^(?:does|do|has|have|is|are)\s+the\s+(?:company|entity|group|issuer)\s+"
            r"(?:report|disclose|state|assess|have|set)\s+(?:whether\s+|if\s+|how\s+|its\s+|a\s+|an\s+)?",
            "",
            part,
            flags=re.IGNORECASE,
        ).strip()
        if len(trimmed.split()) >= 3 and trimmed.lower() != cleaned.lower():
            out.append(trimmed)
        if len(out) >= max_subqueries:
            break
    return list(dict.fromkeys(out))


def _dedup_queries(req: EvidenceRequest) -> list[str]:
    decomposed = decompose_long_query(req.query) if req.decompose_long_query else []
    ordered = [q.strip() for q in (req.query, *req.queries, *decomposed) if q and q.strip()]
    return list(dict.fromkeys(ordered)) or [req.query]


def _subquery_fulltext_order(found: list[_Match], query_text: str) -> list[_Match]:
    q_tokens = set(_fin_content_tokens(query_text))
    if not q_tokens:
        return found
    scored: list[tuple[int, float, _Match]] = []
    for m in found:
        hit, _ = _chunk_tokens(m.chunk_id, m.text)
        hits = sum(hit.count_with_stems(t) for t in q_tokens)
        if hits > 0:
            scored.append((hits, m.scores.fulltext or 0.0, m))
    scored.sort(key=lambda item: (-item[0], -item[1], item[2].chunk_id))
    return [m for _, _, m in scored]


def _apply_esrs_boost(found: list[_Match], esrs_refs: list[str]) -> None:
    if not esrs_refs:
        return
    wanted = {r.strip().upper() for r in esrs_refs if r.strip()}
    if not wanted:
        return
    for m in found:
        chunk_refs = {r.upper() for r in extract_esrs_refs(m.text)}
        if chunk_refs & wanted:
            m.scores.rrf = (m.scores.rrf or 0.0) + ESRS_RRF_BOOST


def _query_vectors(queries: list[str]):
    """One vector per query text; the texts not seen by this process (with this embed model) are embedded in one call."""
    model = model_registry.entry("embed")
    keys = [(q, model.key, model.revision) for q in queries]
    vectors = [_QUERY_VECTORS.get(k) for k in keys]
    todo = [i for i, v in enumerate(vectors) if v is None]
    if todo:
        fresh = embeddings.embed_texts([queries[i] for i in todo])
        if len(fresh) == 0:
            return fresh
        for i, vector in zip(todo, fresh, strict=True):
            vectors[i] = vector
            _QUERY_VECTORS.put(keys[i], vector, QUERY_VECTOR_CACHE)
    return vectors


def _vector_and_fuse(dsn: str, req: EvidenceRequest, found: list[_Match], stages: list[str], fallbacks: list[str]) -> list[_Match]:
    """The candidates in RRF-fused order across primary + additional queries and optional ESRS boost."""
    queries = _dedup_queries(req)
    try:
        query_vectors = _call("vector", _query_vectors, queries)
    except Exception:  # noqa: BLE001 - a model outage degrades to full-text order, never stops a caller
        query_vectors = None
    if query_vectors is None or len(query_vectors) == 0:
        fallbacks.append("vector_unavailable")
        return found

    chunk_ids = [m.chunk_id for m in found]
    words = FULLTEXT_WEIGHT_NUMBER if req.tables else FULLTEXT_WEIGHT
    any_sim = False
    for idx, (q_text, q_vec) in enumerate(zip(queries, query_vectors, strict=True)):
        similarity = _stored_similarities(dsn, chunk_ids, q_vec.tolist())
        if not similarity:
            continue
        any_sim = True
        for m in found:
            sim = similarity.get(m.chunk_id)
            if sim is not None and (m.scores.vector is None or sim > m.scores.vector):
                m.scores.vector = sim
        ft_ranking = found if idx == 0 else _subquery_fulltext_order(found, q_text)
        vec_ranking = sorted((m for m in found if similarity.get(m.chunk_id) is not None), key=lambda m: -similarity[m.chunk_id])
        for weight, ranking in ((words, ft_ranking), (1.0, vec_ranking)):
            for rank, m in enumerate(ranking, start=1):
                m.scores.rrf = (m.scores.rrf or 0.0) + weight / (RRF_K + rank)

    if not any_sim:
        fallbacks.append("vector_unavailable")
        return found

    _apply_esrs_boost(found, req.esrs_refs)
    stages += ["vector", "fuse"]
    return sorted(found, key=lambda m: -(m.scores.rrf or 0.0))  # stable: ties keep full-text order


def _stored_similarities(dsn: str, chunk_ids: list[str], query_vector: list[float]) -> dict[str, float]:
    e = ChunkEmbeddingModel
    similarity = 1 - e.embedding.cosine_distance(query_vector)
    stmt = select(e.chunk_id, similarity).where(e.embed_model == EMBED_MODEL, e.chunk_id.in_(chunk_ids))
    with transaction(dsn) as session:
        return {cid: float(sim) for cid, sim in session.execute(stmt) if sim is not None}


# --- stage `rerank` ---------------------------------------------------------------------------------------------------


def _rerank(
    dsn: str,
    req: EvidenceRequest,
    order: list[_Match],
    stages: list[str],
    fallbacks: list[str],
    settings: Settings,
) -> list[_Match]:
    """The top fused chunks reordered by `rerank.rerank`; the rest follow in fused order."""
    top, rest = order[:settings.evidence_rerank_top], order[settings.evidence_rerank_top:]
    texts = _texts(dsn, [m.chunk_id for m in top])
    chunks = [
        DocumentChunk(
            chunk_id=m.chunk_id,
            doc_id=m.doc_id or "d",
            company_id=req.company_id or "c",
            doc_type=DocType.OTHER,
            text=texts[m.chunk_id],
            char_start=0,
            char_end=len(texts[m.chunk_id]),
        )
        for m in top
    ]
    scores_out: dict[str, float] = {}
    try:
        _call(
            "rerank",
            lambda: rerank.rerank(
                req.query,
                chunks,
                top_n=len(chunks),
                scores_out=scores_out,
                model=settings.rerank_model,
                language=req.language,
            ),
        )
    except Exception:  # noqa: BLE001 - the reranker is a precision boost, never a hard dependency
        fallbacks.append("rerank_unavailable")
        return order
    if not scores_out:
        fallbacks.append("rerank_unavailable")
        return order
    for m in top:
        m.scores.rerank = scores_out.get(m.chunk_id)
    stages.append("rerank")
    return sorted(top, key=lambda m: -(m.scores.rerank if m.scores.rerank is not None else float("-inf"))) + rest


def _learned_order(
    field: learned_ranking.NumberField, found: list[_Match], order: list[_Match], top: int, stages: list[str],
) -> list[_Match]:
    """The top fused chunks in the order of the learned ranking; the rest follow in fused order. All of `found` is scored, as
    a chunk's ranks among everything the full-text search found are part of its score."""
    hits = [learned_ranking.Hit(m.doc_id, m.centre, m.length, m.scores.fulltext, m.scores.vector or 0.0) for m in found]
    for m, score in zip(found, learned_ranking.scores(field, hits), strict=True):
        m.scores.rerank = float(score)
    stages.append("rerank")
    return sorted(order[:top], key=lambda m: -m.scores.rerank) + order[top:]


def _texts(dsn: str, chunk_ids: list[str]) -> dict[str, str]:
    c = DocumentChunkModel
    with transaction(dsn) as session:
        return {cid: text for cid, text in session.execute(select(c.chunk_id, c.text).where(c.chunk_id.in_(chunk_ids)))}


# --- stage `tables`: places for whole tables --------------------------------------------------------------------------


def _best_tables(dsn: str, req: EvidenceRequest, order: list[_Match]) -> list[_Match]:
    """The chunk to show of each of the `req.tables` best tables: the table's best one in `order`, else its first. A table
    is cut into many chunks, most of them without its heading or any word of the query, so they lose against prose."""
    c, s = DocumentChunkModel, DocumentSectionModel
    with transaction(dsn) as session:
        rows = session.execute(
            select(c.chunk_id, c.section_id, s.role, c.doc_id, c.char_start, c.char_end, c.text, s.heading)
            .join(s, s.section_id == c.section_id).where(*_scope(req), s.kind == "table").order_by(c.doc_id, c.char_start)).all()
    chunks: dict[str, list] = {}
    for row in rows:
        chunks.setdefault(_table_key(row), []).append(row)
    tables = [_Table(key, own[0].section_id, own[0].role, own[0].doc_id, own[0].char_start, own[-1].char_end,
                     _table_words(own[0].heading, "".join(row.text for row in own)))
              for key, own in chunks.items()]
    shown: dict[str, _Match] = {}
    for m in [*order, *(_match(own[0], Scores()) for own in chunks.values())]:
        shown.setdefault(_table_key(m), m)
    return [shown[table.chunk_id] for table in _rank_tables(tables, _term_weights(req))[:req.tables]]


def _table_key(of) -> str:
    return f"{of.doc_id}/{of.section_id}"  # two documents with the same bytes share their sections


@lru_cache(maxsize=TOKEN_CACHE_CHUNKS)  # every field of a company scores the same tables: up to 500 a report
def _table_words(heading: str, text: str) -> str:
    return f"{heading}\n" * TABLE_HEADING_WEIGHT + CELLS_WITHOUT_WORDS.sub("", text)


def _rank_tables(tables: list[_Table], weights: dict[str, float]) -> list[_Match]:
    """The tables that hold a keyword in full, best BM25 first: matches on a keyword's stem or on a bare query word
    ("report", "year") put tables of contents first."""
    counts = {t.chunk_id: _chunk_tokens(t.chunk_id, t.text)[0].counts for t in tables}
    doc_freq = {w: sum(1 for own in counts.values() if own[w]) for w in weights}
    keywords = [w for w, weight in weights.items() if weight == 1.0]
    named = [t for t in tables if any(counts[t.chunk_id][w] for w in keywords)]
    return _bm25(named, weights, doc_freq, len(tables))


def _with_tables(picked: list[_Match], near: list[_Match], tables: list[_Match], req: EvidenceRequest) -> tuple[list[_Match], list[_Match]]:
    """`picked` with a table after each of its first passages, at most k in all. A table that shows the same text as a
    passage leaves its place to the first near miss."""
    mixed = list(picked)
    for i, table in enumerate(tables):
        mixed.insert(2 * i + 1, table)
    mixed = list({m.chunk_id: m for m in mixed + near}.values())
    if req.spread:
        mixed = _spread(mixed, req.context_chars // 3)
    return mixed[:req.k], mixed[req.k:]


# --- the answer ---------------------------------------------------------------------------------------------------------


def _spread(order: list[_Match], gap: int) -> list[_Match]:
    """`order` without the chunks that sit within `gap` characters of a better one in the same section: their context
    windows would mostly show the same text. Windows are clipped to their section, so neighbours across a section
    boundary both stay (a ranked section must not lose its chunks to the section next door)."""
    kept: list[_Match] = []
    for m in order:
        if all(k.section_id != m.section_id or abs(k.centre - m.centre) >= gap for k in kept):
            kept.append(m)
    return kept


def _select(order: list[_Match], ranked: set[str] | None, k: int) -> tuple[list[_Match], list[_Match]]:
    """The `k` passages and the next few below them. With ranked sections, `max(2, k // 4)` places are kept for chunks
    outside them (the ranked ones may be wrong); places the outside cannot fill go back to the ranked sections."""
    if ranked is None:
        picked = order[:k]
    else:
        inside = [m for m in order if m.section_id in ranked]
        outside = [m for m in order if m.section_id not in ranked]
        quota = max(0, k - max(2, k // 4))
        picked = inside[:quota]
        picked += outside[: k - len(picked)]
        picked += inside[quota:][: k - len(picked)]  # the outside ran out: its places go back to the ranked sections
    taken = {m.chunk_id for m in picked}
    return picked, [m for m in order if m.chunk_id not in taken][:NEAR_MISSES]


def _passages(dsn: str, context_chars: int, matches: list[_Match]) -> list[Passage]:
    c, s = DocumentChunkModel, DocumentSectionModel
    stmt = select(c, s).join(s, s.section_id == c.section_id).where(c.chunk_id.in_([m.chunk_id for m in matches]))
    with transaction(dsn) as session:
        rows = {chunk.chunk_id: (chunk, section) for chunk, section in session.execute(stmt)}
        out = []
        for m in matches:
            chunk, section = rows[m.chunk_id]
            start, end = context_window(chunk.char_start, chunk.char_end, section.char_start, section.char_end, context_chars)
            out.append(Passage(
                chunk_id=chunk.chunk_id, doc_id=chunk.doc_id, doc_type=chunk.doc_type, section_id=chunk.section_id,
                role=section.role, heading_path=section.heading_path, page=chunk.page, char_start=chunk.char_start,
                char_end=chunk.char_end, text=chunk.text, context_char_start=start, context_char_end=end, scores=m.scores))
    return out


def context_window(start: int, end: int, section_start: int, section_end: int, width: int) -> tuple[int, int]:
    """At most `width` characters around [start, end), inside the section; width the section boundary cuts off goes to the other side.

    A chunk that does not lie inside its section (a section of another chunker version took the id) has no section: its window is centred on it."""
    extra = max(0, width - (end - start))
    if start < section_start or end > section_end:
        return max(0, start - extra // 2), end + extra - extra // 2
    lo, hi = start - extra // 2, end + extra - extra // 2
    if lo < section_start:
        lo, hi = section_start, hi + section_start - lo
    if hi > section_end:
        lo, hi = lo - (hi - section_end), section_end
    return max(lo, section_start), hi
