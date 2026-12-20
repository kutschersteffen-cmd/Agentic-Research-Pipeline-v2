"""Evidence re-index (spec evidence-reindex): a section belongs to one chunker, a document has one current parser version.

The migration, the dry run, the unpinned reads, the stale listing and the funnel's chunk ids. The Desk upload label is in
tests/test_desk_uploads.py. Rows that a running app cannot reach (an old chunker, two parser versions) are built by SQL."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest
from alembic import command
from sqlalchemy import func, select, text
from typer.testing import CliRunner

from arp.cli import app as cli
from arp.cli.db import db_app
from arp.config import Settings, get_settings
from arp.db import models as m
from arp.db.migrations import alembic_config
from arp.db.postgres_models import DocumentChunkModel, DocumentIndexStateModel, DocumentSectionModel
from arp.db.session import transaction
from arp.domains.stewardiq.semantic import _search_policy_passages
from arp.extraction.preview_hits import preview_hits
from arp.research import funnel
from arp.retrieval import embeddings, evidence
from arp.retrieval import sections as sec
from arp.retrieval.evidence import EvidenceRequest, find_evidence
from arp.retrieval.index import index_documents, sections_of_document
from arp.retrieval.section_search import SearchSectionsRequest, search_sections
from arp.schemas.common import DocType, SourceDocument
from arp.storage.document_store import DocumentContentStore, derive_doc_id
from tests.postgres_helpers import rebuild_database
from tests.test_document_sections import WordTokenizer

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
import evidence_reindex_dryrun  # noqa: E402

BEFORE = "0028_vds_voting_analytics"  # the revision before the migration
TEXT = "Cover.\n# Item 1. Business\nWe make steel. We sell steel in Europe.\n# Item 7A. Market risk\nPrices may fall.\n"


@pytest.fixture(autouse=True)
def offline_models(monkeypatch):
    monkeypatch.setattr(sec, "_tokenizer", lambda: WordTokenizer())
    monkeypatch.setattr(embeddings, "embed_texts", lambda texts: np.ones((len(texts), 384), dtype=np.float32))
    evidence.clear_caches()


@pytest.fixture
def settings(pg, tmp_path):
    return Settings(anthropic_api_key="unused", postgres_dsn=pg, document_store_dir=tmp_path / "store", evidence_profile="fulltext")


def sql(dsn: str, statement: str, **params):
    with transaction(dsn) as s:
        return s.execute(text(statement), params)


def one(dsn: str, statement: str, **params):
    with transaction(dsn) as s:
        return s.execute(text(statement), params).scalar_one()


def put_section(dsn: str, section_id: str, key: str, parser: str, chunker: str | None, ordinal: int = 0, start: int = 0, end: int = 500,
                role: str = "body") -> None:
    cols = "section_id, content_key, parser_version, ordinal, heading, heading_path, role, level, kind, char_start, char_end, page_start, page_end"
    vals = ":sid, :key, :pv, :o, 'h', '[]'::jsonb, :role, 1, 'text', :a, :b, 1, 1"
    if chunker is not None:
        cols, vals = cols.replace("parser_version,", "parser_version, chunker_version,"), vals.replace(":pv,", ":pv, :ch,")
    sql(dsn, f"INSERT INTO document_sections ({cols}) VALUES ({vals})",
        sid=section_id, key=key, pv=parser, ch=chunker, o=ordinal, role=role, a=start, b=end)


def put_chunk(dsn: str, chunk_id: str, doc: str, company: str, key: str, parser: str, chunker: str, section_id: str,
              start: int = 0, end: int = 50, body: str = "scope emissions") -> None:
    sql(dsn, "INSERT INTO document_chunks (chunk_id, doc_id, company_id, doc_type, content_key, parser_version, chunker_version, "
             "section_id, char_start, char_end, page, token_count, text) "
             "VALUES (:c, :d, :co, '10-K', :k, :pv, :ch, :s, :a, :b, 1, 3, :t)",
        c=chunk_id, d=doc, co=company, k=key, pv=parser, ch=chunker, s=section_id, a=start, b=end, t=body)


def put_vector(dsn: str, chunk_id: str) -> None:
    sql(dsn, "INSERT INTO chunk_embeddings (chunk_id, embed_model, embedding) VALUES (:c, 'minilm', :v)",
        c=chunk_id, v="[" + ",".join(["0.1"] * 384) + "]")


def upgrade(dsn: str) -> str:
    result = CliRunner().invoke(db_app, ["upgrade"])
    assert result.exit_code == 0, result.output
    return result.output


@pytest.fixture
def before_migration(pg):
    """The test database at the revision before the migration; rebuilt at the head afterwards."""
    command.downgrade(alembic_config(pg), BEFORE)
    yield pg
    rebuild_database(pg)


# --- B2-B03: a section belongs to one chunker ----------------------------------------------------------------------


def test_a_re_cut_gets_its_own_sections_and_leaves_the_old_cut_alone(settings):  # AC-1, AC-2, AC-3
    dsn = settings.postgres_dsn
    put_section(dsn, "sec_key_d1_pv1_0", "key_d1", "pv1", "1", 0, 0, len(TEXT), role="untitled")
    put_chunk(dsn, "chk_d1_pv1_1_0_20", "d1", "c1", "key_d1", "pv1", "1", "sec_key_d1_pv1_0", 0, 20, "Cover. Item 1.")
    put_chunk(dsn, "chk_d1_pv1_1_20_90", "d1", "c1", "key_d1", "pv1", "1", "sec_key_d1_pv1_0", 20, 90, "We make steel.")
    doc = SourceDocument(doc_id="d1", company_id="c1", doc_type=DocType.ANNUAL_REPORT_10K, title="d1", full_text=TEXT,
                         content_key="key_d1", parser_version="pv1")
    sql(dsn, "DELETE FROM document_index_state")  # a document indexed before the state existed
    assert index_documents([doc], settings, embed=False).documents == 1
    c, sc = DocumentChunkModel, DocumentSectionModel
    with transaction(dsn) as s:
        fresh = s.execute(select(sc.chunker_version, sc.char_start, c.char_start, c.char_end, sc.char_end)
                          .join(sc, sc.section_id == c.section_id).where(c.chunker_version == "2")).all()
        old = s.scalars(select(c.chunk_id).where(c.chunker_version == "1")).all()
        old_section = s.scalar(select(sc.chunker_version).where(sc.section_id == "sec_key_d1_pv1_0"))
    assert fresh and all(chunker == "2" and s_start <= a and b <= s_end for chunker, s_start, a, b, s_end in fresh)
    assert sorted(old) == ["chk_d1_pv1_1_0_20", "chk_d1_pv1_1_20_90"] and old_section == "1"
    found = find_evidence(EvidenceRequest(company_id="c1", query="steel business", profile="fulltext", k=3), settings)
    top = found.passages[0]
    assert top.section_id.startswith("sec_key_d1_pv1_2_") and top.role != "untitled"
    assert top.context_char_start <= top.char_start and top.char_end <= top.context_char_end


def test_a_section_from_before_the_chunker_was_in_its_id_is_shared_not_duplicated(settings):
    dsn = settings.postgres_dsn
    put_section(dsn, "sec_key_pv1_0", "key", "pv1", "2", 0, 0, 7, role="untitled")  # a chunker-2 section with an old-format id
    doc = SourceDocument(doc_id="d2", company_id="c1", doc_type=DocType.ANNUAL_REPORT_10K, title="d2", full_text=TEXT,
                         content_key="key", parser_version="pv1")
    assert index_documents([doc], settings, embed=False).documents == 1
    assert one(dsn, "SELECT count(*) FROM document_sections WHERE content_key = 'key' AND ordinal = 0") == 1
    assert one(dsn, "SELECT count(*) FROM document_chunks c LEFT JOIN document_sections s USING (section_id) WHERE s.section_id IS NULL") == 0
    assert one(dsn, "SELECT count(*) FROM document_chunks WHERE section_id = 'sec_key_pv1_0'") >= 1


# --- the migration -------------------------------------------------------------------------------------------------


def test_the_migration_repairs_the_index_keeps_what_is_right_and_downgrades(before_migration):  # AC-5..15b
    dsn = before_migration
    for sid, key in (("sec_kx_P_0", "kx"), ("sec_ke_P_0", "ke")):
        put_section(dsn, sid, key, "P", None)
    put_chunk(dsn, "chk_D_P_1_0_50", "D", "c1", "kx", "P", "1", "sec_kx_P_0", 0, 50)  # a
    put_chunk(dsn, "chk_D_P_2_50_100", "D", "c1", "kx", "P", "2", "sec_kx_P_0", 50, 100)  # b, attached to the chunker-1 section
    put_vector(dsn, "chk_D_P_1_0_50")
    put_vector(dsn, "chk_D_P_2_50_100")
    put_section(dsn, "sec_orphan", "ko", "P", None)  # no chunk, no hit
    put_section(dsn, "sec_hit", "kh", "P", None)  # no chunk, a hit
    sql(dsn, "INSERT INTO section_hits (field_id, doc_type, role, doc_id, section_id) VALUES ('f', '10-K', 'body', 'H', 'sec_hit')")
    sql(dsn, "INSERT INTO section_hits (field_id, doc_type, role, doc_id, section_id) VALUES ('f', '10-K', 'body', 'D', 'sec_kx_P_0')")
    put_chunk(dsn, "chk_E_P_2_0_50", "E", "c1", "ke", "P", "2", "sec_ke_P_0")  # one parser, one chunker
    out = upgrade(dsn)
    assert "evidence_reindex: deleted 1 chunks, 0 documents without index state" in out.splitlines()
    assert one(dsn, "SELECT chunker_version FROM document_sections WHERE section_id = 'sec_kx_P_0'") == "1"  # AC-5
    assert one(dsn, "SELECT array_agg(chunk_id ORDER BY chunk_id) FROM document_chunks WHERE doc_id IN ('D', 'E')") == [
        "chk_D_P_1_0_50", "chk_E_P_2_0_50"]  # AC-6, AC-13
    assert one(dsn, "SELECT count(*) FROM chunk_embeddings") == 2  # AC-7
    assert one(dsn, "SELECT count(*) FROM document_sections WHERE section_id = 'sec_orphan'") == 0  # AC-10
    assert one(dsn, "SELECT chunker_version FROM document_sections WHERE section_id = 'sec_hit'") == "1"  # AC-11
    assert one(dsn, "SELECT count(*) FROM section_hits h JOIN document_sections s USING (section_id)") == 2  # AC-12
    assert one(dsn, "SELECT array_agg(parser_version) FROM document_index_state WHERE doc_id = 'E'") == ["P"]  # AC-14
    assert one(dsn, "SELECT count(*) FROM document_index_state WHERE doc_id = 'D'") == 1
    # the second run over its own output deletes nothing (AC-9)
    before = one(dsn, "SELECT count(*) FROM document_chunks")
    command.stamp(alembic_config(dsn), BEFORE)
    assert "deleted 0 chunks" in upgrade(dsn)
    assert one(dsn, "SELECT count(*) FROM document_chunks") == before
    # and the way back (AC-15, AC-15b)
    put_section(dsn, "sec_ke_P_2_1", "ke", "P", "2", 1)
    put_chunk(dsn, "chk_E_P_2_60_90", "E", "c1", "ke", "P", "2", "sec_ke_P_2_1", 60, 90)
    command.downgrade(alembic_config(dsn), BEFORE)
    assert one(dsn, "SELECT count(*) FROM document_sections WHERE section_id = 'sec_ke_P_2_1'") == 0
    assert one(dsn, "SELECT count(*) FROM document_chunks WHERE chunk_id = 'chk_E_P_2_60_90'") == 0
    assert one(dsn, "SELECT count(*) FROM document_chunks WHERE chunk_id = 'chk_D_P_1_0_50'") == 1
    assert one(dsn, "SELECT count(*) FROM document_sections WHERE section_id = 'sec_kx_P_0'") == 1
    assert one(dsn, "SELECT to_regclass('document_index_state') IS NULL")
    assert one(dsn, "SELECT count(*) FROM information_schema.columns WHERE column_name = 'chunker_version' AND table_name = 'document_sections'") == 0
    assert one(dsn, "SELECT count(*) FROM information_schema.columns WHERE column_name = 'parser_version' AND table_name = 'desk_uploads'") == 0
    assert one(dsn, "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = 'uq_document_sections_ordinal'") == (
        "UNIQUE (content_key, parser_version, ordinal)")


def test_a_document_with_two_parser_versions_gets_no_state_row(before_migration):  # AC-41, AC-41b
    dsn = before_migration
    for parser in ("A", "B"):
        put_section(dsn, f"sec_k_{parser}_0", "k", parser, None)
        put_chunk(dsn, f"chk_D_{parser}_2_0_50", "D", "c1", "k", parser, "2", f"sec_k_{parser}_0")
    assert "evidence_reindex: deleted 0 chunks, 1 documents without index state" in upgrade(dsn).splitlines()
    assert one(dsn, "SELECT count(*) FROM document_index_state WHERE doc_id = 'D'") == 0


def test_the_dry_run_counts_per_company_and_changes_nothing(before_migration):  # AC-42, AC-43
    dsn = before_migration
    put_section(dsn, "sec_a", "ka", "P", None)
    put_chunk(dsn, "a1", "D1", "c1", "ka", "P", "1", "sec_a")
    put_chunk(dsn, "a2", "D1", "c1", "ka", "P", "2", "sec_a", 50, 100)
    put_section(dsn, "sec_b", "kb", "P", None)
    put_chunk(dsn, "b1", "D2", "c2", "kb", "P", "1", "sec_b")
    for n in (2, 3, 4):
        put_chunk(dsn, f"b{n}", "D2", "c2", "kb", "P", "2", "sec_b", n * 50, n * 50 + 50)
    chunks = one(dsn, "SELECT count(*) FROM document_chunks")
    lines, total_chunks, total_documents = evidence_reindex_dryrun.dry_run(dsn)
    assert lines == ["c1: 1 chunks, 0 documents", "c2: 3 chunks, 0 documents"]
    assert (total_chunks, total_documents) == (4, 0)
    assert one(dsn, "SELECT count(*) FROM document_chunks") == chunks
    upgrade(dsn)
    assert evidence_reindex_dryrun.dry_run(dsn)[1:] == (0, 0)  # after the migration nothing is left to delete


# --- B2-B05: unpinned reads see the current parser version ----------------------------------------------------------


@pytest.fixture
def two_parsers(pg):
    """Document D of company C read by parsers A and B (two identical chunks each, text "scope emissions")."""
    with transaction(pg) as s:
        company = m.Company(name="Acme")
        s.add(company)
        s.flush()
        cid = str(company.id)
    for parser in ("A", "B"):
        put_section(pg, f"sec_{parser}0", "k", parser, "2", 0 if parser == "A" else 1, 0, 100)
        for a, b in ((0, 50), (50, 100)):
            put_chunk(pg, f"chk_D_{parser}_2_{a}_{b}", "D", cid, "k", parser, "2", f"sec_{parser}0", a, b)
    sql(pg, "INSERT INTO document_index_state (doc_id, parser_version) VALUES ('D', 'B')")
    return cid


def ids(hits) -> list[str]:
    return [h.chunk_id for h in hits]


def test_search_sections_reads_the_state_s_parser_version(two_parsers, pg):  # AC-17, AC-19, AC-23, AC-26
    request = SearchSectionsRequest(query="scope emissions", company_ids=[two_parsers])
    assert ids(search_sections(request).hits) == ["chk_D_B_2_0_50", "chk_D_B_2_50_100"]
    sql(pg, "UPDATE document_index_state SET parser_version = 'A'")
    assert ids(search_sections(request).hits) == ["chk_D_A_2_0_50", "chk_D_A_2_50_100"]
    sql(pg, "DELETE FROM document_index_state")
    assert len(search_sections(request).hits) == 4


def test_preview_hits_find_evidence_and_policy_passages_follow_the_same_rule(two_parsers, pg, settings):  # AC-20, AC-21, AC-26b
    assert preview_hits(pg, ["scope emissions"], [two_parsers], [])["chunks"] == 2
    got = find_evidence(EvidenceRequest(company_id=two_parsers, query="scope emissions", profile="fulltext", k=10), settings)
    assert sorted(p.chunk_id for p in got.passages) == ["chk_D_B_2_0_50", "chk_D_B_2_50_100"]
    with transaction(pg) as s:
        assert {h["doc_id"] for h in _search_policy_passages(s, "scope emissions", 10) if h["source"] == "document_chunk"} == {"D"}
        assert len([h for h in _search_policy_passages(s, "scope emissions", 10) if h["source"] == "document_chunk"]) == 2
    sql(pg, "DELETE FROM document_index_state")
    evidence.clear_caches()
    assert preview_hits(pg, ["scope emissions"], [two_parsers], [])["chunks"] == 4
    with transaction(pg) as s:
        assert len([h for h in _search_policy_passages(s, "scope emissions", 10) if h["source"] == "document_chunk"]) == 4


def test_a_request_that_pins_the_parser_version_ignores_the_state(two_parsers, pg, settings):  # AC-28, AC-29
    put_section(pg, "sec_E", "ke", "P", "2")
    put_chunk(pg, "chk_E_P_2_0_50", "E", two_parsers, "ke", "P", "2", "sec_E")
    sql(pg, "INSERT INTO document_index_state (doc_id, parser_version) VALUES ('E', 'P')")
    pinned = find_evidence(EvidenceRequest(doc_ids=["D"], parser_versions={"D": "A"}, query="scope emissions",
                                           profile="fulltext", k=10), settings)
    assert sorted(p.chunk_id for p in pinned.passages) == ["chk_D_A_2_0_50", "chk_D_A_2_50_100"]
    both = find_evidence(EvidenceRequest(doc_ids=["D", "E"], parser_versions={"D": "A"}, query="scope emissions",
                                         profile="fulltext", k=10), settings)
    assert {p.doc_id for p in both.passages} == {"D"}


def test_the_sections_listing_shows_the_current_parser_version_only(two_parsers, pg):  # AC-22
    put_section(pg, "sec_B1", "k", "B", "2", 2, 100, 200)
    put_chunk(pg, "chk_D_B_2_100_150", "D", two_parsers, "k", "B", "2", "sec_B1", 100, 150)
    with transaction(pg) as s:
        assert [x["section_id"] for x in sections_of_document(s, "D")] == ["sec_B0", "sec_B1"]


def test_indexing_a_document_again_under_an_older_label_makes_that_label_current(settings):  # AC-24, AC-25
    dsn = settings.postgres_dsn
    docs = {p: SourceDocument(doc_id="d1", company_id="c1", doc_type=DocType.ANNUAL_REPORT_10K, title="d1", full_text=TEXT,
                              content_key="key_d1", parser_version=p) for p in ("A", "B")}
    index_documents([docs["A"]], settings, embed=False)
    index_documents([docs["B"]], settings, embed=False)
    assert one(dsn, "SELECT parser_version FROM document_index_state WHERE doc_id = 'd1'") == "B"
    count = one(dsn, "SELECT count(*) FROM document_chunks")
    assert index_documents([docs["A"]], settings, embed=False).unchanged == 1
    assert one(dsn, "SELECT parser_version FROM document_index_state WHERE doc_id = 'd1'") == "A"
    assert one(dsn, "SELECT count(*) FROM document_chunks") == count


def test_stale_lists_a_document_with_two_parser_versions_and_no_state_and_writes_it(pg, tmp_path, monkeypatch):  # AC-16, AC-16b
    monkeypatch.setenv("ARP_DOCUMENT_STORE_DIR", str(tmp_path / "store"))
    get_settings.cache_clear()
    store = DocumentContentStore(tmp_path / "store", dsn=pg)
    settings = Settings(anthropic_api_key="unused", postgres_dsn=pg, document_store_dir=tmp_path / "store")
    doc_id = derive_doc_id("acme", "10-K", "key_a")
    store.register_document(doc_id=doc_id, company_id="acme", doc_type="10-K", content_key="key_a", title="a",
                            local_path=None, source_url=None)
    for parser in ("A", "B"):  # B is the later parse
        store.store("key_a", key_kind="file_bytes", parser_version=parser, source_suffix=".txt", byte_size=1, text=TEXT,
                    page_breaks=[], table_spans=[])
        index_documents([SourceDocument(doc_id=doc_id, company_id="acme", doc_type=DocType.ANNUAL_REPORT_10K, title="a", full_text=TEXT,
                                        content_key="key_a", parser_version=parser)], settings, embed=False)
    sql(pg, "DELETE FROM document_index_state")
    count = one(pg, "SELECT count(*) FROM document_chunks")
    result = CliRunner().invoke(cli, ["documents", "index", "--stale", "--no-embed"])
    assert result.exit_code == 0, result.output
    assert result.output.strip().splitlines()[-1] == "indexed 0 documents, 0 sections, 0 chunks (1 unchanged, 0 unreadable)"
    assert one(pg, "SELECT count(*) FROM document_chunks") == count
    assert one(pg, "SELECT parser_version FROM document_index_state WHERE doc_id = :d", d=doc_id) == "B"
    with transaction(pg) as s:
        assert s.scalar(select(func.count()).select_from(DocumentIndexStateModel)) == 1
    again = CliRunner().invoke(cli, ["documents", "index", "--stale", "--no-embed"])
    assert again.output.strip().splitlines()[-1] == "indexed 0 documents, 0 sections, 0 chunks (0 unchanged, 0 unreadable)"


# --- the funnel's chunk ids ----------------------------------------------------------------------------------------


def stub_cut(monkeypatch, text_: str, chunker: str = "2"):
    chunk = sec.Chunk(section_ordinal=0, char_start=12, char_end=90, page=1, token_count=5, text=text_)
    monkeypatch.setattr(funnel, "sections_of", lambda doc: [])
    monkeypatch.setattr(funnel, "chunks_of", lambda doc, sections: [chunk])
    monkeypatch.setattr(funnel, "CHUNKER_VERSION", chunker)


def funnel_doc(parser: str | None = "pv") -> SourceDocument:
    return SourceDocument(doc_id="d", company_id="c", doc_type=DocType.ANNUAL_REPORT_10K, title="t", full_text="x", parser_version=parser)


def test_funnel_chunk_ids_name_the_parser_and_the_chunker(monkeypatch):  # AC-37, AC-38, AC-39
    stub_cut(monkeypatch, "One. Two. Three.")
    assert [c.chunk_id for c in funnel.chunks_for([funnel_doc()])] == ["chk_d_pv_2_f12_90"]
    stub_cut(monkeypatch, "One. Two. Three. Four.")
    assert [c.chunk_id for c in funnel.chunks_for([funnel_doc()])] == ["chk_d_pv_2_f12_90#s0", "chk_d_pv_2_f12_90#s1"]
    stub_cut(monkeypatch, "One. Two.")
    assert [c.chunk_id for c in funnel.chunks_for([funnel_doc(None)])] == ["chk_d_none_2_f12_90"]


def test_a_re_cut_embeds_the_passages_again_and_keeps_both_sets_of_vectors(monkeypatch, pg):  # AC-40, AC-40b
    from arp.storage.postgres_embeddings import PgVectorEmbeddingsStore

    store, embedded = PgVectorEmbeddingsStore(pg), []

    def embed(texts, load=None):
        embedded.append(list(texts))
        return np.ones((len(texts), 384), dtype=np.float32), {"model": "embed"}

    monkeypatch.setattr(funnel.models, "embed", embed)
    for chunker in ("2", "3"):
        stub_cut(monkeypatch, "One. Two.", chunker)
        funnel.passage_vectors(funnel.chunks_for([funnel_doc()]), store)
    assert [len(batch) for batch in embedded] == [1, 1]
    assert one(pg, "SELECT count(*) FROM chunk_embeddings") == 2


def test_a_re_cut_with_more_sections_than_the_old_cut_is_deleted_whole_and_cut_again(before_migration, settings):
    """Review of the build PR: main's re-cut reused the old section ids for the ordinals both cuts had, so only some of the
    chunker-2 chunks were mis-attached. The migration must not leave the right half behind as an index nobody re-cuts."""
    dsn = before_migration
    put_section(dsn, "sec_key_pv1_0", "key", "pv1", None, 0, 0, len(TEXT))  # chunker 1's only section, reused by ordinal 0
    put_chunk(dsn, "chk_d_pv1_1_0_90", "d", "c1", "key", "pv1", "1", "sec_key_pv1_0", 0, 90, "old cut")
    put_chunk(dsn, "chk_d_pv1_2_0_7", "d", "c1", "key", "pv1", "2", "sec_key_pv1_0", 0, 7, "Cover.")  # mis-attached
    for ordinal, (a, b) in enumerate(((7, 70), (70, len(TEXT))), start=1):  # new sections: attached right
        put_section(dsn, f"sec_key_pv1_{ordinal}", "key", "pv1", None, ordinal, a, b)
        put_chunk(dsn, f"chk_d_pv1_2_{a}_{b}", "d", "c1", "key", "pv1", "2", f"sec_key_pv1_{ordinal}", a, b, TEXT[a:b])
    lines = upgrade(dsn).splitlines()
    assert "evidence_reindex: deleted 3 chunks, 0 documents without index state" in lines
    assert any("arp documents index --stale" in line for line in lines)
    assert one(dsn, "SELECT count(*) FROM document_chunks WHERE chunker_version = '2'") == 0
    assert one(dsn, "SELECT count(*) FROM document_chunks WHERE chunker_version = '1'") == 1
    doc = SourceDocument(doc_id="d", company_id="c1", doc_type=DocType.ANNUAL_REPORT_10K, title="d", full_text=TEXT,
                         content_key="key", parser_version="pv1")
    assert index_documents([doc], settings, embed=False).documents == 1  # not skipped as "indexed"
    assert [h.text for h in find_evidence(EvidenceRequest(company_id="c1", query="Cover", profile="fulltext", k=3), settings).passages]
