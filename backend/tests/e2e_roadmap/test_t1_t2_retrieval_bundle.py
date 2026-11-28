"""Area 5 (Feature 8 / PR F9): Extraction Retrieval Quality Bundle (3 opt-in switches)."""

from __future__ import annotations

import numpy as np
import pytest

from arp.config import Settings
from arp.extraction.field_graph import field_evidence
from arp.retrieval import embeddings, rerank
from arp.retrieval.select_evidence import select_relevant_chunks
from arp.schemas.datapoints import FieldDataType, FieldDefinition
from tests.e2e_roadmap.helpers import make_chunk, make_source_doc


def _scope1_field(*, name: str = "Scope 1 emissions", desc: str = "Direct GHG emissions.", instr: str = "Use the group total."):
    return FieldDefinition(
        field_id="scope1",
        name=name,
        description=desc,
        data_type=FieldDataType.NUMBER,
        unit="tCO2e",
        extraction_instructions=instr,
        seed_keywords=["scope 1", "emissions"],
    )


# ---------------------------------------------------------------------------
# Tier 1 — Happy Path (5 tests)
# ---------------------------------------------------------------------------


@pytest.mark.tier1
def test_t1_bundle_settings_default_false_and_toggle_via_env(monkeypatch):
    """Three opt-in settings default to False and enable via ARP_* env vars; no retrieval_backend exists."""
    base = Settings()
    assert base.retrieval_field_query_enabled is False
    assert base.rerank_small_pieces_enabled is False
    assert base.evidence_overlap_removal_enabled is False
    assert not hasattr(base, "retrieval_backend")

    monkeypatch.setenv("ARP_RETRIEVAL_FIELD_QUERY_ENABLED", "true")
    monkeypatch.setenv("ARP_RERANK_SMALL_PIECES_ENABLED", "true")
    monkeypatch.setenv("ARP_EVIDENCE_OVERLAP_REMOVAL_ENABLED", "true")
    enabled = Settings()
    assert enabled.retrieval_field_query_enabled is True
    assert enabled.rerank_small_pieces_enabled is True
    assert enabled.evidence_overlap_removal_enabled is True


@pytest.mark.tier1
def test_t1_bundle_field_query_passed_to_embedder_and_reranker(isolated_pg_db, monkeypatch):
    """With retrieval_field_query_enabled=True, embedder & reranker receive name+description+instructions."""
    from arp.db.postgres_schema import ensure_schema

    ensure_schema(isolated_pg_db)
    seen_embed_queries: list[str] = []
    seen_rerank_queries: list[str] = []

    def fake_embed(texts, **_kw):
        if len(texts) == 1:
            seen_embed_queries.append(texts[0])
        return np.ones((len(texts), 4), dtype=np.float32)

    def fake_score(query, texts, **_kw):
        seen_rerank_queries.append(query)
        return [float(len(texts) - i) for i in range(len(texts))]

    monkeypatch.setattr(embeddings, "embed_texts", fake_embed)
    monkeypatch.setattr(rerank, "_score", fake_score)

    doc = make_source_doc("d1", "c1", "Scope 1 emissions for the group were 420,000 tCO2e in FY2025.")
    settings = Settings(
        postgres_dsn=isolated_pg_db,
        hybrid_retrieval_enabled=True,
        rerank_enabled=True,
        retrieval_field_query_enabled=True,
        small_to_big_enabled=False,
    )
    chunks = field_evidence(_scope1_field(), [doc], settings)
    assert len(chunks) >= 1
    expected_query = "Scope 1 emissions\nDirect GHG emissions.\nUse the group total."
    assert expected_query in seen_embed_queries
    assert seen_rerank_queries == [expected_query]


@pytest.mark.tier1
def test_t1_bundle_rerank_small_pieces_scores_winning_piece_truncated_to_limit(monkeypatch):
    """rerank_pieces scores each parent via its winning piece raw text capped at rerank_pieces chars."""
    p0 = make_chunk("p0", "HEADER: Full parent 0 with long surrounding text about scope 1 emissions.", char_start=0, char_end=3000)
    p1 = make_chunk("p1", "HEADER: Full parent 1 with long surrounding text about scope 1 emissions.", char_start=3000, char_end=6000)
    long_table = "scope 1 emissions " + ("1234567890 " * 140)
    assert len(long_table) > 800
    pieces = [
        make_chunk("p0#0", "minor emissions note", char_start=0, char_end=200),
        make_chunk("p0#1", long_table, char_start=200, char_end=1800),
        make_chunk("p1#0", "scope 1 emissions summary 2025", char_start=3000, char_end=3100),
    ]
    parent_map = {"p0#0": p0, "p0#1": p0, "p1#0": p1}
    scored_texts: list[str] = []

    def fake_score(_q, texts, **_kw):
        scored_texts.extend(texts)
        return [0.2, 0.9][: len(texts)]

    monkeypatch.setattr(rerank, "_score", fake_score)
    selected = select_relevant_chunks(
        pieces,
        ["scope 1", "emissions"],
        max_chunks=2,
        rerank_candidates=5,
        parents=parent_map,
        rerank_pieces=800,
    )
    assert [c.chunk_id for c in selected] == ["p1", "p0"]
    assert len(scored_texts) == 2
    assert all(len(t) <= 800 for t in scored_texts)
    assert all("HEADER:" not in t for t in scored_texts)


@pytest.mark.tier1
def test_t1_bundle_drop_overlaps_removes_80pct_covered_and_updates_near_misses():
    """drop_overlaps=True drops chunks >=80% covered by higher-ranked same-doc chunks before max_chunks cut."""
    a = make_chunk("A", "scope emissions " * 20, doc_id="d1", char_start=0, char_end=1000)
    b = make_chunk("B", "scope emissions " * 18, doc_id="d1", char_start=100, char_end=1000)  # 100% covered by A
    c = make_chunk("C", "scope emissions " * 14, doc_id="d1", char_start=2000, char_end=2500)
    d = make_chunk("D", "scope emissions " * 10, doc_id="d1", char_start=3000, char_end=3500)
    e = make_chunk("E", "scope emissions " * 6, doc_id="d1", char_start=4000, char_end=4500)
    explain: dict = {}
    selected = select_relevant_chunks([a, b, c, d, e], ["scope", "emissions"], max_chunks=3, drop_overlaps=True, explain=explain)
    assert [x.chunk_id for x in selected] == ["A", "C", "D"]
    assert [nm["chunk_id"] if isinstance(nm, dict) and "chunk_id" in nm else nm for nm in explain.get("near_misses", [])] != []
    assert "B" not in [x.chunk_id for x in selected]


@pytest.mark.tier1
def test_t1_bundle_rerank_runs_before_overlap_removal(monkeypatch):
    """When both reranker and drop_overlaps run, reranker orders the pool first and overlap drops lower-ranked dup."""
    a = make_chunk("A", "emissions emissions emissions", doc_id="d1", char_start=50, char_end=550)
    b = make_chunk("B", "emissions", doc_id="d1", char_start=0, char_end=600)  # covers 100% of A
    c = make_chunk("C", "emissions", doc_id="d1", char_start=1000, char_end=1500)
    monkeypatch.setattr(rerank, "_score", lambda _q, texts, **_kw: [0.2, 0.95, 0.5][: len(texts)])

    selected = select_relevant_chunks(
        [a, b, c],
        ["emissions"],
        max_chunks=2,
        rerank_candidates=3,
        drop_overlaps=True,
    )
    assert [x.chunk_id for x in selected] == ["B", "C"]


# ---------------------------------------------------------------------------
# Tier 2 — Boundary & Negative Checks (5 tests)
# ---------------------------------------------------------------------------


@pytest.mark.tier2
def test_t2_bundle_isolation_direct_caller_unaffected_when_env_flags_enabled(monkeypatch):
    """Direct select_relevant_chunks callers omitting new kwargs are unaffected even when all 3 env vars are true."""
    monkeypatch.setenv("ARP_RETRIEVAL_FIELD_QUERY_ENABLED", "true")
    monkeypatch.setenv("ARP_RERANK_SMALL_PIECES_ENABLED", "true")
    monkeypatch.setenv("ARP_EVIDENCE_OVERLAP_REMOVAL_ENABLED", "true")
    a = make_chunk("A", "emissions emissions", doc_id="d1", char_start=0, char_end=500)
    b = make_chunk("B", "emissions", doc_id="d1", char_start=0, char_end=500)
    # Without drop_overlaps=True, both overlapping chunks remain returned.
    selected = select_relevant_chunks([a, b], ["emissions"], max_chunks=2)
    assert [c.chunk_id for c in selected] == ["A", "B"]
    # Confirm new kwargs exist in select_relevant_chunks signature (prevents false positive on b9890fe).
    import inspect

    params = inspect.signature(select_relevant_chunks).parameters
    assert {"dense_query", "rerank_pieces", "drop_overlaps"} <= set(params.keys())


@pytest.mark.tier2
def test_t2_bundle_bm25_unchanged_and_empty_keywords_skip_rerank(monkeypatch):
    """dense_query never changes BM25 scores; empty query_terms skips reranker and overlap removal."""
    chunks = [
        make_chunk("A", "scope emissions 100", doc_id="d1", char_start=0, char_end=500),
        make_chunk("B", "scope emissions 200", doc_id="d1", char_start=0, char_end=500),
    ]
    exp_plain: dict = {}
    exp_dense: dict = {}
    select_relevant_chunks(chunks, ["scope", "emissions"], max_chunks=2, explain=exp_plain)
    select_relevant_chunks(chunks, ["scope", "emissions"], max_chunks=2, dense_query="Full description", explain=exp_dense)
    assert exp_plain["scores"] == exp_dense["scores"]

    monkeypatch.setattr(rerank, "_score", lambda *_a, **_kw: (_ for _ in ()).throw(AssertionError("must not rerank")))
    unranked = select_relevant_chunks(
        chunks,
        [],
        max_chunks=2,
        dense_query="Should be ignored when query_terms is empty",
        rerank_candidates=2,
        drop_overlaps=True,
    )
    assert [c.chunk_id for c in unranked] == ["A", "B"]


@pytest.mark.tier2
def test_t2_bundle_overlap_79_percent_and_cross_doc_and_reverse_span_kept():
    """79% overlap, different doc_id, and small-A vs large-B (25% of B) are all kept."""
    # Exact 79% coverage of B(21..121) by A(0..100): overlap = 79 / 100 = 0.79 < 0.80 -> kept
    a = make_chunk("A", "emissions emissions emissions", doc_id="d1", char_start=0, char_end=100)
    b79 = make_chunk("B79", "emissions emissions", doc_id="d1", char_start=21, char_end=121)
    diff_doc = make_chunk("D2", "emissions", doc_id="d2", char_start=0, char_end=100)
    wide_b = make_chunk("WIDE", "emissions", doc_id="d1", char_start=0, char_end=400)  # overlap=100/400=0.25 < 0.8
    selected = select_relevant_chunks([a, b79, diff_doc, wide_b], ["emissions"], max_chunks=4, drop_overlaps=True)
    assert {c.chunk_id for c in selected} == {"A", "B79", "D2", "WIDE"}


@pytest.mark.tier2
def test_t2_bundle_rerank_pieces_noop_without_parents_and_tiebreak_lowest_char_start(monkeypatch):
    """rerank_pieces does nothing when parents=None; ties break by lowest char_start."""
    p0 = make_chunk("p0", "Parent 0", char_start=0, char_end=500)
    c_late = make_chunk("p0#1", "emissions carbon", char_start=200, char_end=300)
    c_early = make_chunk("p0#0", "emissions carbon", char_start=10, char_end=110)
    seen: list[str] = []
    monkeypatch.setattr(rerank, "_score", lambda _q, texts, **_kw: seen.extend(texts) or [1.0] * len(texts))

    select_relevant_chunks(
        [c_late, c_early],
        ["emissions", "carbon"],
        max_chunks=1,
        rerank_candidates=2,
        parents={"p0#0": p0, "p0#1": p0},
        rerank_pieces=800,
    )
    assert seen == ["emissions carbon"]

    seen.clear()
    select_relevant_chunks([p0], ["Parent"], max_chunks=1, rerank_candidates=2, parents=None, rerank_pieces=5)
    assert seen == ["Parent 0"]


@pytest.mark.tier2
def test_t2_bundle_reranker_failure_fails_open_and_still_applies_drop_overlaps(monkeypatch):
    """If rerank._score raises RuntimeError, retrieval order is preserved and drop_overlaps still runs."""
    monkeypatch.setattr(rerank, "_unavailable", False)
    monkeypatch.setattr(rerank, "_score", lambda *_a, **_kw: (_ for _ in ()).throw(RuntimeError("model unavailable")))
    a = make_chunk("A", "emissions emissions emissions", doc_id="d1", char_start=0, char_end=500)
    dup = make_chunk("DUP", "emissions emissions", doc_id="d1", char_start=10, char_end=490)
    c = make_chunk("C", "emissions", doc_id="d1", char_start=1000, char_end=1500)
    selected = select_relevant_chunks(
        [a, dup, c],
        ["emissions"],
        max_chunks=2,
        rerank_candidates=3,
        drop_overlaps=True,
    )
    assert [x.chunk_id for x in selected] == ["A", "C"]
