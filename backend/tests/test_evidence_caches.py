"""The evidence service's per-process caches (spec evidence-speed, slice 1): token data per chunk, vectors per query text."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pytest
from sqlalchemy import event, select, update
from sqlalchemy.engine import Engine

from arp.config import Settings
from arp.core import model_registry
from arp.db.postgres_models import DocumentChunkModel
from arp.db.session import transaction
from arp.retrieval import embeddings, evidence
from arp.retrieval.evidence import EvidenceRequest, clear_caches, find_evidence
from arp.retrieval.index import index_documents
from arp.schemas.common import DocType, SourceDocument


@pytest.fixture
def settings(pg, tmp_path):
    return Settings(anthropic_api_key="unused", postgres_dsn=pg, document_store_dir=tmp_path / "store",
                    evidence_profile="lean", rerank_enabled=False)


def doc(doc_id: str, chunks: int = 40) -> SourceDocument:
    sections = [f"# Part {s}\n" + " ".join(f"Gas stations {doc_id}{s}x{i} sell fuel and coffee. " + f"word{doc_id}{s}x{i} " * 30 for i in range(chunks // 3))
                for s in range(3)]
    return SourceDocument(doc_id=doc_id, company_id="c1", doc_type=DocType.ANNUAL_REPORT_10K, title=doc_id,
                          full_text="\n".join(sections), content_key=f"key_{doc_id}", parser_version="pv1")


def request(**kw) -> EvidenceRequest:
    kw = {"query": "gas stations fuel", "queries": ["coffee sales", "word count"], "keywords": ["gas", "fuel", "coffee"]} | kw
    return EvidenceRequest(company_id="c1", field_id="f1", spread=True, **kw)


@pytest.fixture
def embedded(monkeypatch):
    """The embedder, counting the texts it receives (a list per call)."""
    calls: list[list[str]] = []
    real = embeddings.embed_texts

    def counting(texts):
        calls.append(list(texts))
        return real(texts)

    monkeypatch.setattr(embeddings, "embed_texts", counting)
    return calls


@pytest.fixture
def indexed(settings):
    index_documents([doc("d1")], settings, embed=True)
    clear_caches()


def dump(settings, req: EvidenceRequest) -> dict:
    return find_evidence(req, settings).model_dump()


def fresh_dump(settings, req: EvidenceRequest) -> dict:
    clear_caches()
    return dump(settings, req)


def test_a_second_search_gives_the_same_package(settings, indexed):
    req = request()
    first = fresh_dump(settings, req)
    assert first["passages"] and dump(settings, req) == first


def test_a_search_after_other_keywords_equals_a_search_on_cold_caches(settings, indexed):
    req2 = request(keywords=["stations", "sell"])
    dump(settings, request())
    assert dump(settings, req2) == fresh_dump(settings, req2)


def test_a_chunk_is_tokenized_once_over_five_searches(settings, indexed, monkeypatch):
    seen: list[str] = []
    real = evidence.financial_tokenize
    monkeypatch.setattr(evidence, "financial_tokenize", lambda text: seen.append(text) or real(text))
    for keywords in (["gas"], ["fuel"], ["coffee"], ["stations"], ["sell"]):
        dump(settings, request(keywords=keywords))
    chunk_texts = [t for t in seen if len(t.split()) > 20]  # the others are query words
    assert chunk_texts and len(chunk_texts) == len(set(chunk_texts))


def test_a_chunk_whose_text_changed_is_tokenized_again(settings, indexed):
    req = request()
    dump(settings, req)
    with transaction(settings.postgres_dsn) as session:
        chunk_id = session.scalars(select(DocumentChunkModel.chunk_id).order_by(DocumentChunkModel.chunk_id)).first()
        session.execute(update(DocumentChunkModel).where(DocumentChunkModel.chunk_id == chunk_id)
                        .values(text="Gas stations fuel coffee " * 40))
    assert dump(settings, req) == fresh_dump(settings, req)


def test_query_vectors_are_embedded_once_and_only_the_new_texts_later(settings, indexed, embedded):
    req = request()
    dump(settings, req)
    dump(settings, req)
    assert [len(c) for c in embedded] == [3]
    dump(settings, request(query="gas stations fuel", queries=["new one", "new two"]))
    assert embedded[1] == ["new one", "new two"]


def test_a_failing_vector_stage_falls_back_even_when_the_vectors_are_cached(settings, indexed, monkeypatch):
    dump(settings, request())
    monkeypatch.setenv("ARP_EVIDENCE_FAIL", "vector")
    pkg = find_evidence(request(), settings)
    assert pkg.fallbacks == ["vector_unavailable"] and "vector" not in pkg.stages and "fuse" not in pkg.stages


def test_a_failed_embed_caches_nothing(settings, indexed, monkeypatch):
    real = embeddings.embed_texts
    calls: list[int] = []

    def flaky(texts):
        calls.append(len(texts))
        if len(calls) == 1:
            raise RuntimeError("no model")
        return real(texts)

    monkeypatch.setattr(embeddings, "embed_texts", flaky)
    req = request()
    assert find_evidence(req, settings).fallbacks == ["vector_unavailable"]
    again = dump(settings, req)
    assert calls == [3, 3] and again == fresh_dump(settings, req)


def test_another_embed_model_revision_embeds_again(settings, indexed, embedded, monkeypatch):
    dump(settings, request())
    entry = model_registry.entry("embed")
    monkeypatch.setattr(model_registry, "entry", lambda key: entry.model_copy(update={"revision": "other"}))
    dump(settings, request())
    assert [len(c) for c in embedded] == [3, 3]


def test_the_caches_drop_the_least_recently_used_entry(monkeypatch):
    cache = evidence._Lru()
    for key in "AB":
        cache.put(key, key, 2)
    cache.get("A")
    cache.put("C", "C", 2)
    assert (cache.get("A"), cache.get("B"), cache.get("C")) == ("A", None, "C")


def test_the_query_vector_cache_holds_2048_texts(monkeypatch):
    monkeypatch.setattr(embeddings, "embed_texts", lambda texts: np.ones((len(texts), 4), dtype=np.float32))
    for start in range(0, 2100, 100):
        evidence._query_vectors([f"text {i}" for i in range(start, start + 100)])
    assert len(evidence._QUERY_VECTORS) == evidence.QUERY_VECTOR_CACHE == 2048


def test_threads_share_small_caches_without_a_wrong_result(settings, indexed, monkeypatch):
    monkeypatch.setattr(evidence, "TOKEN_CACHE_CHUNKS", 10)
    monkeypatch.setattr(evidence, "QUERY_VECTOR_CACHE", 10)
    requests = [request(keywords=[w], queries=[f"extra {w}"]) for w in ("gas", "fuel", "coffee", "stations", "sell")]
    expected = [fresh_dump(settings, r) for r in requests]
    clear_caches()
    with ThreadPoolExecutor(8) as pool:
        got = list(pool.map(lambda r: dump(settings, r), requests * 20))
    assert got == expected * 20
    assert len(evidence._TOKENS) <= 10 and len(evidence._QUERY_VECTORS) <= 10


def test_the_sql_per_search_does_not_grow_with_the_document(settings):
    index_documents([doc("small", 40), doc("large", 400)], settings, embed=True)
    statements: list[str] = []

    def record(conn, cursor, statement, *rest):
        statements.append(statement)

    counts = []
    for doc_id in ("small", "large"):
        clear_caches()
        statements.clear()
        event.listen(Engine, "before_cursor_execute", record)
        try:
            find_evidence(EvidenceRequest(doc_ids=[doc_id], query="gas stations fuel", queries=["coffee sales"], keywords=["gas"]), settings)
        finally:
            event.remove(Engine, "before_cursor_execute", record)
        counts.append(len(statements))
    assert counts[0] == counts[1] > 0
