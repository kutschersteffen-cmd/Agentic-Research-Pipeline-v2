"""The stored document index: indexing, the CLI and the sections endpoint (spec central-evidence-pipeline, slice 2)."""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text, update
from typer.testing import CliRunner

from arp.api.deps import settings_dep
from arp.api.main import app as api
from arp.cli import app as cli
from arp.config import Settings, get_settings
from arp.db.models import Document
from arp.db.postgres_models import ChunkEmbeddingModel, DocumentChunkModel, DocumentSectionModel, SectionHitModel
from arp.db.session import transaction
from arp.ingestion.outline import text_page_breaks
from arp.retrieval import embeddings, index
from arp.retrieval import sections as sec
from arp.retrieval.index import index_documents, repage_row
from arp.schemas.common import DocType, SourceDocument
from arp.storage.document_store import DocumentContentStore, derive_doc_id
from tests.test_document_sections import WordTokenizer

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
import demo_pack  # noqa: E402

TEXT_A = "Cover.\n# Item 1. Business\nWe make steel. We sell steel in Europe.\n# Item 7A. Market risk\nPrices may fall.\n"
TEXT_B = "# Note 4 – Segments\nTwo segments. One is large.\n"


@pytest.fixture(autouse=True)
def offline_models(monkeypatch):
    monkeypatch.setattr(sec, "_tokenizer", lambda: WordTokenizer())
    monkeypatch.setattr(embeddings, "embed_texts", lambda texts: np.ones((len(texts), 384), dtype=np.float32))


@pytest.fixture
def settings(pg, tmp_path):
    return Settings(anthropic_api_key="unused", postgres_dsn=pg, document_store_dir=tmp_path / "store")


def source(doc_id: str, full_text: str, company: str = "c1") -> SourceDocument:
    return SourceDocument(doc_id=doc_id, company_id=company, doc_type=DocType.ANNUAL_REPORT_10K, title=doc_id,
                          full_text=full_text, content_key=f"key_{doc_id}", parser_version="pv1")


def rows(dsn: str, model) -> int:
    with transaction(dsn) as session:
        return session.scalar(select(func.count()).select_from(model))


def test_indexing_stores_sections_chunks_and_vectors_once(settings):
    docs = [source("d1", TEXT_A), source("d2", TEXT_B), source("d3", TEXT_B + "More.\n")]
    first = index_documents(docs, settings, embed=True)
    sections, chunks = rows(settings.postgres_dsn, DocumentSectionModel), rows(settings.postgres_dsn, DocumentChunkModel)
    assert (first.documents, first.sections, first.chunks) == (3, sections, chunks)
    assert rows(settings.postgres_dsn, ChunkEmbeddingModel) == chunks
    again = index_documents(docs, settings, embed=True)
    assert (again.documents, again.sections, again.chunks, again.unchanged) == (0, 0, 0, 3)
    assert rows(settings.postgres_dsn, DocumentChunkModel) == chunks


def test_a_chunk_holds_its_document_text_inside_its_section(settings):
    index_documents([source("d1", TEXT_A)], settings, embed=False)
    with transaction(settings.postgres_dsn) as session:
        found = session.execute(select(
            DocumentChunkModel.char_start, DocumentChunkModel.char_end, DocumentChunkModel.text,
            DocumentSectionModel.char_start, DocumentSectionModel.char_end,
        ).join(DocumentSectionModel, DocumentSectionModel.section_id == DocumentChunkModel.section_id)).all()
        tsv_hits = session.scalar(text("SELECT count(*) FROM document_chunks WHERE tsv @@ to_tsquery('simple', 'steel')"))
    assert found and all(TEXT_A[a:b] == body for a, b, body, _, _ in found)
    assert all(sa <= a and b <= sb for a, b, _, sa, sb in found)
    assert tsv_hits >= 1


def test_the_unreadable_and_the_no_vector_cases(settings):
    counts = index_documents([source("blank", "  \n"), source("d1", TEXT_B)], settings, embed=False)
    assert (counts.documents, counts.unreadable) == (1, 1)
    assert rows(settings.postgres_dsn, ChunkEmbeddingModel) == 0


def test_a_nul_byte_in_a_freshly_parsed_text_is_stored_as_a_space(settings):
    counts = index_documents([source("d1", TEXT_B.replace("Two", "Two\x00"))], settings, embed=False)
    assert counts.documents == 1
    with transaction(settings.postgres_dsn) as s:
        texts = s.scalars(select(DocumentChunkModel.text).where(DocumentChunkModel.doc_id == "d1")).all()
    assert any("Two " in t for t in texts) and not any("\x00" in t for t in texts)


def test_a_failing_embedder_leaves_nothing_half_indexed(settings, monkeypatch):
    def boom(texts):
        raise RuntimeError("model down")

    monkeypatch.setattr(embeddings, "embed_texts", boom)
    with pytest.raises(RuntimeError):
        index_documents([source("d1", TEXT_B)], settings, embed=True)
    assert rows(settings.postgres_dsn, DocumentChunkModel) == 0


def test_two_documents_with_the_same_text_share_their_sections(settings):
    a, b = source("d1", TEXT_B), source("d2", TEXT_B)
    a.content_key = b.content_key = "same"
    counts = index_documents([a, b], settings, embed=False)
    assert (counts.sections, counts.chunks) == (1, 2)  # one shared section, one chunk per document
    assert rows(settings.postgres_dsn, DocumentSectionModel) == 1


# --- the registry and the CLI --------------------------------------------------------------------------------------


@pytest.fixture
def registry(pg, tmp_path, monkeypatch):
    monkeypatch.setenv("ARP_DOCUMENT_STORE_DIR", str(tmp_path / "store"))
    get_settings.cache_clear()
    store = DocumentContentStore(tmp_path / "store", dsn=pg)

    def add(company: str, name: str, body: str) -> str:
        key = f"key_{name}"
        store.store(key, key_kind="file_bytes", parser_version="pv1", source_suffix=".txt", byte_size=len(body),
                    text=body, page_breaks=[], table_spans=[])
        doc_id = derive_doc_id(company, "10-K", key)
        store.register_document(doc_id=doc_id, company_id=company, doc_type="10-K", content_key=key, title=name,
                                local_path=None, source_url=None)
        return doc_id

    return add


def run_index(*args: str):
    result = CliRunner().invoke(cli, ["documents", "index", *args])
    return result, result.output.strip().splitlines()[-1] if result.output.strip() else ""


def test_cli_indexes_the_registry_and_skips_what_is_done(registry, pg):
    registry("acme", "a", TEXT_A), registry("acme", "b", TEXT_B), registry("beta", "c", TEXT_B + "More.\n")
    result, last = run_index("--all")
    assert result.exit_code == 0, result.output
    sections, chunks = rows(pg, DocumentSectionModel), rows(pg, DocumentChunkModel)
    assert last == f"indexed 3 documents, {sections} sections, {chunks} chunks (0 unchanged, 0 unreadable)"
    assert rows(pg, ChunkEmbeddingModel) == chunks
    _, last = run_index("--all")
    assert last == "indexed 0 documents, 0 sections, 0 chunks (3 unchanged, 0 unreadable)"


def test_cli_company_option_takes_a_universe_id_and_counts_unparsed_documents_unreadable(registry, pg):
    registry("acme", "a", TEXT_A)
    registry("beta", "c", TEXT_B)
    with transaction(pg) as session:  # a registered document nobody parsed
        session.execute(text("UPDATE documents SET content_key = 'never_parsed' WHERE title = 'c'"))
    _, last = run_index("--company", "acme", "--no-embed")
    assert last.startswith("indexed 1 documents") and last.endswith("(0 unchanged, 0 unreadable)")
    _, last = run_index("--company", "beta")
    assert last == "indexed 0 documents, 0 sections, 0 chunks (0 unchanged, 1 unreadable)"


def test_cli_asks_for_a_scope_and_rejects_an_unknown_company(registry):
    assert run_index()[0].exit_code == 2
    result, _ = run_index("--company", "nobody")
    assert result.exit_code == 2 and "nobody" in result.output


def test_cli_parses_a_local_file_nobody_parsed(pg, tmp_path, monkeypatch):
    monkeypatch.setenv("ARP_DOCUMENT_STORE_DIR", str(tmp_path / "store"))
    get_settings.cache_clear()
    store = DocumentContentStore(tmp_path / "store", dsn=pg)
    path = tmp_path / "report.txt"
    path.write_text(TEXT_B)
    key = store.content_key_for_file(path)
    store.register_document(doc_id=derive_doc_id("acme", "10-K", key), company_id="acme", doc_type="10-K",
                            content_key=key, title="report.txt", local_path=str(path), source_url=None)
    result, last = run_index("--all", "--no-embed")
    assert result.exit_code == 0, result.output
    assert last.startswith("indexed 1 documents") and store.latest(key) is not None


def test_text_page_breaks_cut_at_a_line_break_in_the_last_fifth_else_at_the_size():
    assert text_page_breaks("a" * 10_000) == [0, 3000, 6000, 9000]
    assert text_page_breaks("a" * 2_500 + "\n" + "b" * 2_000) == [0, 2501]
    assert text_page_breaks("short text") == [0]


def test_an_html_filing_gets_text_pages_and_repage_row_fixes_one_indexed_on_page_one(registry, pg, tmp_path):
    html_id, pdf_id = registry("acme", "h", "# Item 1\n" + "alpha beta gamma delta\n" * 450), registry("acme", "p", "# Item 1\n" + "alpha beta gamma delta\n" * 450 + "x")
    with transaction(pg) as session:
        session.execute(text("UPDATE documents SET source_url = 'https://x.test/r.HTM?y=1' WHERE title = 'h'"))
    store = DocumentContentStore(tmp_path / "store", dsn=pg)

    def row(doc_id: str) -> Document:
        with transaction(pg) as session:
            found = session.get(Document, doc_id)
            session.expunge(found)
        return found

    def pages(doc_id: str) -> set[int]:
        with transaction(pg) as session:
            return set(session.scalars(select(DocumentChunkModel.page).where(DocumentChunkModel.doc_id == doc_id)))

    run_index("--all", "--no-embed")
    assert pages(html_id) <= {1, 2, 3, 4} and 4 in pages(html_id) and pages(pdf_id) == {1}
    settings = Settings(anthropic_api_key="unused", postgres_dsn=pg, document_store_dir=tmp_path / "store")
    assert repage_row(settings, store, row(html_id)) == 0  # numbered already
    assert repage_row(settings, store, row(pdf_id)) == 0  # not HTML
    with transaction(pg) as session:
        session.execute(update(DocumentChunkModel).where(DocumentChunkModel.doc_id == html_id).values(page=1))
    assert repage_row(settings, store, row(html_id)) > 0
    assert 4 in pages(html_id)
    with transaction(pg) as session:
        sections = session.execute(select(DocumentSectionModel.page_start, DocumentSectionModel.page_end).where(
            DocumentSectionModel.content_key == "key_h").order_by(DocumentSectionModel.char_start)).all()
    assert sections[0][0] == 1 and sections[-1][1] == 4
    assert repage_row(settings, store, row(html_id)) == 0


# --- the sections endpoint -------------------------------------------------------------------------------------------


@pytest.fixture
def client(settings):
    api.dependency_overrides[settings_dep] = lambda: settings
    yield TestClient(api)
    api.dependency_overrides.pop(settings_dep, None)


def test_sections_endpoint_lists_sections_with_chunk_and_hit_counts(client, registry, settings):
    doc_id = registry("acme", "a", TEXT_A)
    registry("acme", "z", "# Other\nNot indexed.\n")
    result, _ = run_index("--company", "acme", "--no-embed")
    assert result.exit_code == 0
    with transaction(settings.postgres_dsn) as session:
        first = session.scalars(select(DocumentSectionModel).where(DocumentSectionModel.role == "business")).one()
        session.add(SectionHitModel(field_id="f", doc_type="10-K", role="business", doc_id=doc_id, section_id=first.section_id))
    body = client.get(f"/api/documents/{doc_id}/sections").json()
    assert [s["role"] for s in body] == ["untitled", "business", "market risk"]
    assert set(body[0]) == {"section_id", "role", "heading_path", "page_start", "page_end", "char_start", "char_end",
                            "chunk_count", "confirmed_hits"}
    assert [s["confirmed_hits"] for s in body] == [0, 1, 0]
    with transaction(settings.postgres_dsn) as session:
        total = session.scalar(select(func.count()).select_from(DocumentChunkModel).where(DocumentChunkModel.doc_id == doc_id))
    assert sum(s["chunk_count"] for s in body) == total


def test_sections_endpoint_answers_404_for_an_unknown_document_and_empty_for_an_unindexed_one(client, registry):
    doc_id = registry("acme", "a", TEXT_A)
    assert client.get("/api/documents/doc_nope/sections").status_code == 404
    unindexed = client.get(f"/api/documents/{doc_id}/sections")
    assert (unindexed.status_code, unindexed.json()) == (200, [])


# --- a chunker bump keeps the vectors it can (spec evidence-speed, slice 2) --------------------------------------------

PAGE_1 = "# Item 1. Business\nWe make steel. Scope 3 emissions 1)\n1) Scope 3 only\n"
PAGE_2 = "# Item 7A. Market risk\nPrices may fall.\n# Note 4 – Segments\nTwo segments. One is large.\n"


class CountingEmbedder:
    """Vectors that depend on the text, and a list of the texts asked for."""

    def __init__(self) -> None:
        self.texts: list[str] = []

    def __call__(self, texts) -> np.ndarray:
        self.texts += list(texts)
        return np.array([np.random.default_rng(int(hashlib.md5(t.encode()).hexdigest()[:8], 16)).random(384) for t in texts], dtype=np.float32)


@pytest.fixture
def embedder(monkeypatch) -> CountingEmbedder:
    counting = CountingEmbedder()
    monkeypatch.setattr(embeddings, "embed_texts", counting)
    return counting


def footnoted(doc_id: str = "d1") -> SourceDocument:
    """Page 1 is one chunk that cites a footnote; page 2 has two sections without any."""
    doc = source(doc_id, PAGE_1 + PAGE_2)
    return doc.model_copy(update={"page_breaks": [0, len(PAGE_1)]})


def index_under(monkeypatch, version: str, doc: SourceDocument, settings: Settings):
    with monkeypatch.context() as m:
        m.setattr(sec, "CHUNKER_VERSION", version)
        m.setattr(index, "CHUNKER_VERSION", version)
        m.setattr(index, "footnotes_for_chunk", lambda *args, **kwargs: [])  # the old chunkers embedded no footnotes
        return index_documents([doc], settings, embed=True)


def vectors_by_span(dsn: str, version: str) -> dict[tuple[int, int], list[float]]:
    with transaction(dsn) as session:
        found = session.execute(select(DocumentChunkModel.char_start, DocumentChunkModel.char_end, ChunkEmbeddingModel.embedding).join(
            ChunkEmbeddingModel, ChunkEmbeddingModel.chunk_id == DocumentChunkModel.chunk_id).where(
            DocumentChunkModel.chunker_version == version)).all()
    return {(a, b): list(v) for a, b, v in found}


def test_a_new_chunker_reuses_the_vector_of_every_chunk_without_footnotes(settings, embedder, monkeypatch):
    old = index_under(monkeypatch, "1", footnoted(), settings)
    assert old.vectors_embedded == old.chunks and old.vectors_reused == 0
    embedder.texts.clear()
    new = index_documents([footnoted()], settings, embed=True)
    assert len(embedder.texts) == 1 and embedder.texts[0].endswith("Footnotes: 1) Scope 3 only")
    assert (new.vectors_reused, new.vectors_embedded) == (new.chunks - 1, 1)
    before, after = vectors_by_span(settings.postgres_dsn, "1"), vectors_by_span(settings.postgres_dsn, "2")
    assert before.keys() == after.keys()
    assert sorted(span for span in after if after[span] != before[span]) == [min(after)]  # only the footnoted chunk


def test_a_chunk_whose_section_heading_changed_is_embedded_again(settings, embedder, monkeypatch):
    index_under(monkeypatch, "1", footnoted(), settings)
    with transaction(settings.postgres_dsn) as session:
        session.execute(update(DocumentSectionModel).where(DocumentSectionModel.heading == "Item 7A. Market risk").values(heading_path=["Other"]))
    embedder.texts.clear()
    index_documents([footnoted()], settings, embed=True)
    assert len(embedder.texts) == 2 and any(t.startswith("Item 7A. Market risk\n") for t in embedder.texts)  # the footnoted one and the changed section's


def test_a_chunk_whose_text_changed_is_embedded_again(settings, embedder, monkeypatch):
    index_under(monkeypatch, "1", footnoted(), settings)
    with transaction(settings.postgres_dsn) as session:
        session.execute(update(DocumentChunkModel).where(DocumentChunkModel.text.like("%Prices may fall.%")).values(text="Prices could fall."))
    embedder.texts.clear()
    index_documents([footnoted()], settings, embed=True)
    assert len(embedder.texts) == 2 and any("Prices may fall." in t for t in embedder.texts)


def test_only_the_chunker_versions_in_vector_reuse_from_lend_vectors(settings, embedder, monkeypatch):
    first = index_under(monkeypatch, "0", footnoted(), settings)
    embedder.texts.clear()
    index_documents([footnoted()], settings, embed=True)
    assert len(embedder.texts) == first.chunks


def test_vectors_stored_under_the_new_chunk_ids_are_used_as_they_are(settings, embedder):
    first = index_documents([footnoted()], settings, embed=True)
    with transaction(settings.postgres_dsn) as session:
        session.execute(text("DELETE FROM document_chunks WHERE doc_id = 'd1'"))
    embedder.texts.clear()
    again = index_documents([footnoted()], settings, embed=True)
    assert embedder.texts == [] and again.vectors_reused == first.chunks


def test_no_embed_copies_no_vector(settings, embedder, monkeypatch):
    index_under(monkeypatch, "1", footnoted(), settings)
    index_documents([footnoted()], settings, embed=False)
    assert vectors_by_span(settings.postgres_dsn, "2") == {}


def test_a_failing_embedder_after_a_bump_leaves_the_old_index_alone(settings, embedder, monkeypatch):
    index_under(monkeypatch, "1", footnoted(), settings)
    monkeypatch.setattr(embeddings, "embed_texts", lambda texts: (_ for _ in ()).throw(RuntimeError("no model")))
    with pytest.raises(RuntimeError):
        index_documents([footnoted()], settings, embed=True)
    with transaction(settings.postgres_dsn) as session:
        versions = set(session.scalars(select(DocumentChunkModel.chunker_version)))
        new_vectors = session.scalar(select(func.count()).select_from(ChunkEmbeddingModel).where(ChunkEmbeddingModel.chunk_id.like("%\\_2\\_%")))
    assert versions == {"1"} and new_vectors == 0


def register_footnoted(store: DocumentContentStore, company: str, name: str) -> str:
    key = f"key_{name}"
    store.store(key, key_kind="file_bytes", parser_version="pv1", source_suffix=".txt", byte_size=1, text=PAGE_1 + PAGE_2,
                page_breaks=[0, len(PAGE_1)], table_spans=[])
    doc_id = derive_doc_id(company, "10-K", key)
    store.register_document(doc_id=doc_id, company_id=company, doc_type="10-K", content_key=key, title=name, local_path=None, source_url=None)
    return doc_id


@pytest.fixture
def stale_registry(pg, tmp_path, monkeypatch, embedder):
    """Registered documents, indexed under chunker 1 with their vectors."""
    monkeypatch.setenv("ARP_DOCUMENT_STORE_DIR", str(tmp_path / "store"))
    get_settings.cache_clear()
    store = DocumentContentStore(tmp_path / "store", dsn=pg)
    settings = Settings(anthropic_api_key="unused", postgres_dsn=pg, document_store_dir=tmp_path / "store")

    def add(company: str, name: str) -> str:
        doc_id = register_footnoted(store, company, name)
        with transaction(pg) as session:
            row = session.get(Document, doc_id)
            session.expunge(row)
        index_under(monkeypatch, "1", index._load(row, store), settings)
        return doc_id

    return add


def chunk_versions(dsn: str, doc_id: str) -> set[str]:
    with transaction(dsn) as session:
        return set(session.scalars(select(DocumentChunkModel.chunker_version).where(DocumentChunkModel.doc_id == doc_id)))


def test_cli_stale_brings_old_documents_up_and_then_has_nothing_left(stale_registry, registry, pg):
    doc_id = stale_registry("acme", "a")
    never_indexed = registry("acme", "z", "# Other\nNot indexed.\n")
    n = len(vectors_by_span(pg, "1"))
    result = CliRunner().invoke(cli, ["documents", "index", "--stale"])
    lines = result.output.strip().splitlines()
    assert result.exit_code == 0, result.output
    assert lines[0] == f"vectors: {n - 1} reused, 1 embedded"
    assert lines[1] == f"indexed 1 documents, 3 sections, {n} chunks (0 unchanged, 0 unreadable)"  # its own sections now: a section belongs to one chunker
    assert chunk_versions(pg, doc_id) == {"1", "2"} and chunk_versions(pg, never_indexed) == set()
    _, last = run_index("--stale")
    assert last == "indexed 0 documents, 0 sections, 0 chunks (0 unchanged, 0 unreadable)"


def test_cli_stale_can_be_limited_to_one_company(stale_registry, pg):
    a, b = stale_registry("acme", "a"), stale_registry("beta", "b")
    run_index("--stale", "--company", "acme")
    assert chunk_versions(pg, a) == {"1", "2"} and chunk_versions(pg, b) == {"1"}


def test_the_demo_import_brings_the_index_up_and_reports_it(stale_registry, settings, capsys, monkeypatch):
    stale_registry("acme", "a")
    unreadable = stale_registry("acme", "gone")
    with transaction(settings.postgres_dsn) as session:  # its parsed text is not in the content store
        session.execute(text("UPDATE documents SET content_key = 'never_parsed' WHERE doc_id = :d"), {"d": unreadable})
    n = len(vectors_by_span(settings.postgres_dsn, "1"))  # both documents cut the same way
    assert demo_pack._index_stale(settings)
    out = capsys.readouterr().out.strip()
    assert out == f"ok document index: 1 documents brought to chunker 2 ({n - 1} vectors reused, 1 embedded); 1 unreadable"
    assert demo_pack._index_stale(settings)
    assert capsys.readouterr().out.strip().startswith("ok document index: 0 documents brought")


def test_the_demo_import_reports_a_failing_model_and_goes_on(stale_registry, settings, capsys, monkeypatch):
    stale_registry("acme", "a")
    monkeypatch.setattr(embeddings, "embed_texts", lambda texts: (_ for _ in ()).throw(RuntimeError("no model")))
    assert not demo_pack._index_stale(settings)
    assert capsys.readouterr().out.strip() == (
        "FAIL document index: no model; run python -m arp documents index --stale once the MiniLM model is available")
