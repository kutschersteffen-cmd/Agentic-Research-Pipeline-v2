"""Area 4 (Features 4 & 5 / PR F4): Retrieval Ranking Trace, Sub-Step Times & Parse Report."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from pathlib import Path

import numpy as np
import pytest

from arp.db.postgres_schema import ensure_schema
from arp.ingestion.local_files import parse_file_to_text_with_pages, parser_version
from arp.job_runtime import trace as canonical_trace
from arp.retrieval.select_evidence import select_relevant_chunks
from arp.storage.document_store import DocumentContentStore
from tests.e2e_roadmap.helpers import make_chunk, minimal_pdf_bytes

LEGACY_PARSED_SCHEMA = """
CREATE TABLE IF NOT EXISTS parsed_content (
    id              INTEGER PRIMARY KEY,
    content_key     TEXT    NOT NULL,
    key_kind        TEXT    NOT NULL,
    parser_version  TEXT    NOT NULL,
    source_suffix   TEXT    NOT NULL,
    full_text       TEXT    NOT NULL,
    page_breaks     TEXT    NOT NULL DEFAULT '[]',
    table_spans     TEXT    NOT NULL DEFAULT '[]',
    text_sha256     TEXT    NOT NULL,
    char_len        INTEGER NOT NULL,
    byte_size       INTEGER NOT NULL,
    created_at      TEXT    NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS ix_parsed_content_key
    ON parsed_content (content_key, parser_version);
CREATE TABLE IF NOT EXISTS file_identity (
    abs_path     TEXT    PRIMARY KEY,
    size_bytes   INTEGER NOT NULL,
    mtime_ns     INTEGER NOT NULL,
    content_key  TEXT    NOT NULL,
    seen_at      TEXT    NOT NULL
);
"""

EXPECTED_REPORT_KEYS = {
    "parser",
    "parser_version",
    "page_count",
    "short_pages",
    "ocr",
    "tables_found",
    "tables_kept",
    "parse_seconds",
}

EXPECTED_FIELD_ENTRY_KEYS = {
    "field_id",
    "grouped",
    "skipped",
    "not_found_reason",
    "passages",
    "extractor",
    "verifier",
    "adjudicator",
    "vision",
    "retrieval",
    "near_misses",
    "seconds",
    "gate",
    "gate_dropped",
    "ranking",
    "sub_seconds",
}


# ---------------------------------------------------------------------------
# Tier 1 — Happy Path (6 tests)
# ---------------------------------------------------------------------------


@pytest.mark.tier1
def test_t1_trace_bm25_ranks_all_hits_in_explain():
    """BM25-only selection populates explain['ranks'], ranked_count, and ranks_capped for all hits."""
    chunks = [
        make_chunk(f"c{i}", f"Scope 1 carbon emissions {'carbon ' * (10 - i)}metric." if i < 10 else "Unrelated boilerplate.")
        for i in range(20)
    ]
    explain: dict = {}
    selected = select_relevant_chunks(chunks, ["carbon", "emissions"], max_chunks=5, explain=explain)
    assert len(selected) == 5
    assert explain["ranked_count"] == 10
    assert explain["ranks_capped"] is False
    assert len(explain["ranks"]) == 10
    bm25_ranks = sorted(v["bm25"] for v in explain["ranks"].values())
    assert bm25_ranks == list(range(1, 11))
    assert "pieces" not in explain


@pytest.mark.tier1
def test_t1_trace_hybrid_and_rerank_ranks_recorded_with_pieces(monkeypatch):
    """Hybrid + rerank + small-to-big parents records bm25/vector/fused/rerank ranks and winning pieces."""
    from arp.retrieval import embeddings, rerank

    parents = {f"p{i}": make_chunk(f"p{i}", f"Parent {i} scope emissions section.") for i in range(6)}
    pieces = []
    for i in range(6):
        pieces.append(make_chunk(f"p{i}#0", f"Emissions scope data {i}" if i < 4 else "Other text", char_start=0, char_end=40))
        pieces.append(make_chunk(f"p{i}#1", f"Emissions emissions scope {i}" if i < 4 else "More text", char_start=40, char_end=80))
    parent_map = {f"p{i}#0": parents[f"p{i}"] for i in range(6)} | {f"p{i}#1": parents[f"p{i}"] for i in range(6)}

    def fake_embed(texts, **_kwargs):
        vecs = np.zeros((len(texts), 4), dtype=np.float32)
        for idx in range(len(texts)):
            vecs[idx, 0] = 1.0 / (idx + 1)
            vecs[idx, 1] = 1.0
        return vecs

    monkeypatch.setattr(embeddings, "embed_texts", fake_embed)
    monkeypatch.setattr(rerank, "_score", lambda query, texts, **_kw: [float(len(texts) - i) for i in range(len(texts))])

    explain: dict = {}
    selected = select_relevant_chunks(
        pieces,
        ["emissions", "scope"],
        max_chunks=3,
        hybrid_retrieval_enabled=True,
        rerank_candidates=4,
        parents=parent_map,
        explain=explain,
    )
    assert len(selected) == 3
    assert explain["ranked_count"] == 6
    assert all("vector" in explain["ranks"][c.chunk_id] and "fused" in explain["ranks"][c.chunk_id] for c in selected)
    assert [explain["ranks"][c.chunk_id]["rerank"] for c in selected] == [1, 2, 3]
    assert set(explain["pieces"].keys()) == {c.chunk_id for c in selected}
    for pid, win in explain["pieces"].items():
        assert set(win.keys()) <= {"bm25", "vector"}
        assert all(w.startswith(f"{pid}#") for w in win.values())


@pytest.mark.tier1
def test_t1_trace_canonical_field_entry_has_exact_16_keys_with_ranking_and_sub_seconds():
    """arp.job_runtime.trace.field_entry exposes exact 16 keys including ranking and sub_seconds."""
    entry = canonical_trace.field_entry(
        "f_scope1",
        ranking={"ranks": {"c1": {"bm25": 1}}, "ranked_count": 1, "ranks_capped": False},
        sub_seconds={"gate": 0.1234, "vision": 0.456},
    )
    assert set(entry.keys()) == EXPECTED_FIELD_ENTRY_KEYS
    assert entry["ranking"]["ranked_count"] == 1
    assert entry["sub_seconds"] == {"gate": 0.12, "vision": 0.46}

    default_entry = canonical_trace.field_entry("f_empty")
    assert set(default_entry.keys()) == EXPECTED_FIELD_ENTRY_KEYS
    assert default_entry["ranking"] is None
    assert default_entry["sub_seconds"] == {}


@pytest.mark.tier1
def test_t1_parse_report_text_and_html_exact_8_keys(tmp_path):
    """parse_file_with_report returns 4-tuple with exact 8-key report for .txt and .html files."""
    from arp.ingestion.local_files import parse_file_with_report

    txt = tmp_path / "memo.txt"
    txt.write_text("Annual revenue increased by 12 percent in FY2025.", encoding="utf-8")
    text, breaks, spans, report = parse_file_with_report(txt)
    assert "Annual revenue" in text
    assert breaks == []
    assert spans == []
    assert set(report.keys()) == EXPECTED_REPORT_KEYS
    assert report["parser"] == "text"
    assert report["parser_version"] == parser_version()
    assert report["page_count"] is None
    assert report["short_pages"] == []
    assert report["ocr"] is None
    assert report["tables_found"] is None
    assert report["tables_kept"] == 0
    assert isinstance(report["parse_seconds"], float) and report["parse_seconds"] >= 0.0

    html = tmp_path / "filing.html"
    html.write_text("<html><body><h1>Report</h1><p>Scope 1 emissions 500 tCO2e.</p></body></html>", encoding="utf-8")
    _, _, _, html_report = parse_file_with_report(html)
    assert html_report["parser"] == "html"
    assert html_report["page_count"] is None


@pytest.mark.tier1
def test_t1_parse_report_persisted_and_cached_in_sqlite_document_store(tmp_path, isolated_pg_db):
    """DocumentContentStore persists parse_report and returns identical dict on cache hit without re-parsing."""
    from arp.ingestion.local_files import parse_file_with_report

    ensure_schema(isolated_pg_db)
    doc_path = tmp_path / "sample.txt"
    doc_path.write_text("Total capex was EUR 1,200 million in 2025.", encoding="utf-8")
    store = DocumentContentStore(tmp_path / "content_store", enabled=True, dsn=isolated_pg_db)

    calls = 0

    def tracked_parse(path: Path):
        nonlocal calls
        calls += 1
        return parse_file_with_report(path)

    first = store.get_or_parse(doc_path, parser_version=parser_version(), parse=tracked_parse)
    assert calls == 1
    assert first.parse_report is not None
    assert set(first.parse_report.keys()) == EXPECTED_REPORT_KEYS

    def must_not_run(_path: Path):
        raise AssertionError("parse callback should not be invoked on SQLite cache hit")

    second = store.get_or_parse(doc_path, parser_version=parser_version(), parse=must_not_run)
    assert second.parse_report == first.parse_report
    looked_up = store.lookup(first.content_key, parser_version())
    assert looked_up is not None and looked_up.parse_report == first.parse_report


@pytest.mark.tier1
def test_t1_parse_report_pdf_parser_version_and_local_source_wiring(tmp_path, isolated_pg_db, monkeypatch):
    """parser_version stays logic=3|... and LocalFileDocumentSource stores parse_report in content.db."""
    from arp.ingestion import local_files
    from arp.ingestion.local_files import LocalFileDocumentSource
    from arp.schemas.common import CompanyRef

    ensure_schema(isolated_pg_db)
    assert parser_version().startswith("logic=3|")
    docs_root = tmp_path / "docs"
    comp_dir = docs_root / "acme" / "annual_report"
    comp_dir.mkdir(parents=True)
    pdf_path = comp_dir / "annual-2025.pdf"
    pdf_path.write_bytes(minimal_pdf_bytes(["Page 1 has plenty of detailed financial disclosure text over fifty chars.", "Hi"]))

    long_p1 = "Page 1 has plenty of detailed financial disclosure text exceeding fifty characters cleanly."
    short_p2 = "Hi"
    monkeypatch.setattr(
        local_files,
        "parse_file_to_text_with_pages",
        lambda _p: (f"{long_p1}\n\n{short_p2}", [0, len(long_p1) + 2], []),
    )

    store = DocumentContentStore(tmp_path / "store", enabled=True, dsn=isolated_pg_db)
    source = LocalFileDocumentSource(docs_root, content_store=store)
    docs = asyncio.run(source.fetch(CompanyRef(company_id="acme", name="Acme")))
    assert len(docs) == 1
    ckey = store.content_key_for_file(pdf_path)
    cached = store.lookup(ckey, parser_version())
    assert cached is not None and cached.parse_report is not None
    assert cached.parse_report["page_count"] == 2
    assert cached.parse_report["short_pages"] == [2]


# ---------------------------------------------------------------------------
# Tier 2 — Boundary & Negative Checks (6 tests)
# ---------------------------------------------------------------------------


@pytest.mark.tier2
def test_t2_trace_rank_cap_100_union_returned_reranked_chunks(monkeypatch):
    """TRACE_RANK_CAP=100 caps ranks, while unioning any returned chunk pulled from beyond rank 100."""
    from arp.retrieval import rerank
    from arp.retrieval.select_evidence import TRACE_RANK_CAP

    assert TRACE_RANK_CAP == 100
    chunks = [make_chunk(f"c{i:03d}", f"carbon target item {i} {'carbon ' * (150 - i)}") for i in range(150)]
    explain_bm25: dict = {}
    select_relevant_chunks(chunks, ["carbon"], max_chunks=5, explain=explain_bm25)
    assert explain_bm25["ranked_count"] == 150
    assert explain_bm25["ranks_capped"] is True
    assert len(explain_bm25["ranks"]) == 100

    # Reranker pulls 12 chunks from positions 109..120 (0-based 108..119)
    def boost_tail(_query, texts, **_kw):
        return [10.0 if idx >= 108 else 0.1 for idx in range(len(texts))]

    monkeypatch.setattr(rerank, "_score", boost_tail)
    explain_rr: dict = {}
    selected = select_relevant_chunks(chunks, ["carbon"], max_chunks=12, rerank_candidates=120, explain=explain_rr)
    assert len(selected) == 12
    assert explain_rr["ranks_capped"] is True
    assert len(explain_rr["ranks"]) == 112
    assert all(c.chunk_id in explain_rr["ranks"] for c in selected)


@pytest.mark.tier2
def test_t2_trace_empty_query_and_reused_explain_clears_stale_pieces():
    """Empty query yields empty ranks; reusing explain without parents clears stale 'pieces' key."""
    parent = make_chunk("p1", "Carbon emissions disclosure text.")
    piece = make_chunk("p1#0", "Carbon emissions disclosure text.")
    explain: dict = {}
    select_relevant_chunks([piece], ["carbon"], max_chunks=1, parents={"p1#0": parent}, explain=explain)
    assert "pieces" in explain

    select_relevant_chunks([parent], [], max_chunks=1, explain=explain)
    assert explain["ranks"] == {}
    assert explain["ranked_count"] == 0
    assert explain["ranks_capped"] is False
    assert "pieces" not in explain


@pytest.mark.tier2
def test_t2_trace_explain_causes_zero_selection_drift_and_walkthrough_strips_internals(isolated_env, isolated_pg_db):
    """select_relevant_chunks output is identical with vs without explain; walkthrough hides ranking/sub_seconds."""
    from arp.config import Settings
    from arp.db.runs import RunStore
    from arp.schemas.common import JobStatus, RunManifest
    from arp.walkthrough import view as wt_view

    ensure_schema(isolated_pg_db)
    chunks = [make_chunk(f"c{i}", f"Scope emissions figure {i} {'emissions ' * (5 - i)}") for i in range(6)]
    without_exp = select_relevant_chunks(chunks, ["emissions"], max_chunks=4)
    with_exp = select_relevant_chunks(chunks, ["emissions"], max_chunks=4, explain={})
    assert [c.chunk_id for c in without_exp] == [c.chunk_id for c in with_exp]

    base_entry = canonical_trace.field_entry("f1")
    rich_entry = canonical_trace.field_entry(
        "f1",
        ranking={"ranks": {"c0": {"bm25": 1}}, "ranked_count": 1, "ranks_capped": False},
        sub_seconds={"gate": 0.25},
    )
    assert set(base_entry.keys()) == EXPECTED_FIELD_ENTRY_KEYS
    assert set(rich_entry.keys()) == EXPECTED_FIELD_ENTRY_KEYS

    run_store = RunStore(isolated_pg_db, isolated_env["runs_dir"])
    settings = Settings(runs_dir=isolated_env["runs_dir"], postgres_dsn=isolated_pg_db)
    outputs: list[dict] = []
    for run_id, trace_entry in (("wt_base", base_entry), ("wt_rich", rich_entry)):
        run_store.save_manifest(RunManifest(run_id=run_id, run_type="extraction", status=JobStatus.COMPLETED))
        run_store.append_result(
            run_id,
            {
                "company_id": "c1",
                "name": "Acme Corp",
                "schema_id": "sch_wt",
                "run_id": run_id,
                "fields": [
                    {
                        "field_id": "f1",
                        "field_name": "Scope 1",
                        "value": 420.0,
                        "unit": "tCO2e",
                        "period_end": "2025-12-31",
                        "basis": None,
                        "citations": [],
                    }
                ],
                "documents": [],
            },
        )
        canonical_trace.write_trace(run_store, run_id, "c1", {"fields": {"f1": trace_entry}})
        wt = wt_view.build_walkthrough(
            run_store, None, settings, run_id=run_id, company_id="c1", item="f1", period_end="2025-12-31", basis=None
        )
        outputs.append(wt)

    wt_base, wt_rich = outputs
    assert wt_base["recorded"] is True and wt_rich["recorded"] is True
    rich_json = json.dumps(wt_rich)
    assert '"ranking"' not in rich_json
    assert '"sub_seconds"' not in rich_json
    assert {k: v for k, v in wt_base.items() if k not in {"run_id", "trace_run_id"}} == {
        k: v for k, v in wt_rich.items() if k not in {"run_id", "trace_run_id"}
    }


@pytest.mark.tier2
def test_t2_parse_report_first_three_elements_identical_to_parse_file_to_text_with_pages(tmp_path):
    """parse_file_with_report(path)[:3] matches parse_file_to_text_with_pages(path) identically."""
    from arp.ingestion.local_files import parse_file_with_report

    txt = tmp_path / "identical.txt"
    txt.write_text("Revenue 2025: EUR 450 million.\nCapex 2025: EUR 90 million.", encoding="utf-8")
    raw = parse_file_to_text_with_pages(txt)
    with_rep = parse_file_with_report(txt)
    assert with_rep[:3] == raw


@pytest.mark.tier2
def test_t2_parse_report_legacy_sqlite_content_db_upgrades_without_reparsing(tmp_path, isolated_pg_db):
    """Legacy content.db without parse_report column upgrades cleanly and reads legacy rows as None."""
    ensure_schema(isolated_pg_db)
    store_dir = tmp_path / "legacy_store"
    store_dir.mkdir(parents=True)
    db_path = store_dir / "content.db"
    doc_path = tmp_path / "legacy.txt"
    doc_path.write_text("Legacy cached text.", encoding="utf-8")

    # Build legacy SQLite schema explicitly WITHOUT parse_report column (no trailing comma)
    conn = sqlite3.connect(db_path)
    conn.executescript(LEGACY_PARSED_SCHEMA)
    import hashlib

    ckey = hashlib.sha256(doc_path.read_bytes()).hexdigest()
    conn.execute(
        "INSERT INTO parsed_content (content_key, key_kind, parser_version, source_suffix, full_text, "
        "page_breaks, table_spans, text_sha256, char_len, byte_size, created_at) "
        "VALUES (?, 'file_sha256', ?, '.txt', 'Legacy cached text.', '[]', '[]', ?, 19, 19, '2026-01-01T00:00:00Z')",
        (ckey, parser_version(), hashlib.sha256(b"Legacy cached text.").hexdigest()),
    )
    conn.commit()
    conn.close()

    store = DocumentContentStore(store_dir, enabled=True, dsn=isolated_pg_db)
    cached = store.get_or_parse(
        doc_path,
        parser_version=parser_version(),
        parse=lambda _p: (_ for _ in ()).throw(AssertionError("should hit legacy cache")),
    )
    assert cached.full_text == "Legacy cached text."
    assert cached.parse_report is None


@pytest.mark.tier2
def test_t2_parse_report_short_page_49_vs_50_boundary_and_no_ingestion_import_in_cache(tmp_path, monkeypatch):
    """Pages with 49 stripped chars are short_pages; 50 stripped chars are not; cache never imports arp.ingestion."""
    from arp.ingestion import local_files
    from arp.ingestion.local_files import parse_file_with_report
    from tests.e2e_roadmap.helpers import BACKEND_ROOT

    cache_src = (BACKEND_ROOT / "arp" / "storage" / "parsed_content_cache.py").read_text(encoding="utf-8")
    assert "arp.ingestion" not in cache_src

    p49 = "a" * 49
    p50 = "b" * 50
    pdf = tmp_path / "boundary.pdf"
    pdf.write_bytes(minimal_pdf_bytes([p49, p50]))
    monkeypatch.setattr(
        local_files,
        "parse_file_to_text_with_pages",
        lambda _p: (f"{p49}\n\n{p50}", [0, len(p49) + 2]),
    )
    _, _, spans, report = parse_file_with_report(pdf)
    assert spans == []
    assert report["tables_kept"] == 0
    assert report["page_count"] == 2
    assert report["short_pages"] == [1]
