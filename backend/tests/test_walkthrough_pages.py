"""walkthrough-pages slice 1: pages per chunk and passage, the page image sizes, the run roll-up filters."""

from __future__ import annotations

import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from arp.api.auth import Principal, current_user
from arp.api.deps import get_document_content_store, get_run_store, settings_dep
from arp.api.main import app
from arp.argus.run_walkthrough import MAX_CELLS
from arp.config import Settings
from arp.ingestion.parsing import chunk_document, small_pieces
from arp.job_runtime import trace
from arp.schemas.common import DocType, DocumentChunk, RunManifest, SourceDocument, TableSpan
from arp.storage.document_store import DocumentContentStore
from arp.storage.run_store import RunStore
from tests.pdf_fixtures import FILLER, make_pdf
from tests.postgres_helpers import pg_dsn

TEXT = "word " * 60  # 300 chars, no sentence end, newline or heading
BREAKS = [0, 100, 200]


def _doc(page_breaks=BREAKS, **over) -> SourceDocument:
    return SourceDocument(doc_id="d1", company_id="c1", doc_type=DocType.OTHER, title="T", full_text=TEXT,
                          page_breaks=page_breaks, **over)


@pytest.fixture(autouse=True)
def _no_sections(monkeypatch):
    monkeypatch.setattr("arp.config.Settings.section_chunking_enabled", False, raising=False)


def test_chunks_carry_first_and_last_page():  # AC-1
    chunks = chunk_document(_doc(), chunk_chars=120, overlap_chars=0)
    for c in chunks:
        assert c.page_start == sum(b <= c.char_start for b in (100, 200)) + 1
        assert c.page_end == sum(b <= c.char_end - 1 for b in (100, 200)) + 1
    assert any(c.page_end > c.page_start for c in chunks)


def test_no_page_breaks_no_pages():  # AC-2
    assert {(c.page_start, c.page_end) for c in chunk_document(_doc(page_breaks=[]))} == {(None, None)}


def test_a_whole_table_chunk_spans_its_pages():  # AC-4
    doc = _doc(table_spans=[TableSpan(table_id="t1", char_start=150, char_end=250)])
    table = next(c for c in chunk_document(doc) if c.table_id == "t1")
    assert (table.page_start, table.page_end) == (2, 3)


def test_small_pieces_carry_pages():  # AC-5
    pieces = small_pieces(_doc(), Settings(anthropic_api_key="unused", small_chunk_chars=120))
    assert pieces and all(p.page_start == sum(b <= p.char_start for b in (100, 200)) + 1 for p in pieces)


def test_trace_passage_keeps_pages_only_when_known():  # AC-6a, AC-6b
    chunk = DocumentChunk(doc_id="d", company_id="c", doc_type=DocType.OTHER, text="x", char_start=0, char_end=1)
    assert "page_start" not in trace.passage(chunk) and "page_end" not in trace.passage(chunk)
    assert trace.passage(chunk.model_copy(update={"page_start": 4, "page_end": 5}))["page_end"] == 5


# --- page images ---


@pytest.fixture
def stored_pdf(tmp_path):
    folder = tmp_path / "docs" / "c1" / DocType.SUSTAINABILITY_REPORT.value
    folder.mkdir(parents=True)
    make_pdf(folder / "r.pdf", [f"p{i}\n{FILLER}" for i in range(5)], n_pages=5)
    app.dependency_overrides[settings_dep] = lambda: Settings(anthropic_api_key="unused", documents_dir=tmp_path / "docs")
    yield TestClient(app)
    app.dependency_overrides.pop(settings_dep, None)


PAGE = "/api/documents/c1/sustainability_report/r.pdf/pages"


def test_thumbnail_is_small_and_both_sizes_are_cacheable(stored_pdf):  # AC-10, AC-11
    full, thumb = stored_pdf.get(f"{PAGE}/2?size=full"), stored_pdf.get(f"{PAGE}/2?size=thumb")
    assert (thumb.status_code, thumb.headers["content-type"]) == (200, "image/png")
    assert Image.open(io.BytesIO(thumb.content)).width <= 0.15 * Image.open(io.BytesIO(full.content)).width
    assert stored_pdf.get(f"{PAGE}/2").content == full.content
    assert full.headers["cache-control"] == thumb.headers["cache-control"] == "private, max-age=86400"


def test_bad_size_is_422_and_missing_page_404(stored_pdf):  # AC-12, AC-13
    assert stored_pdf.get(f"{PAGE}/2?size=huge").status_code == 422
    assert stored_pdf.get(f"{PAGE}/9?size=thumb").status_code == 404


# --- passages of the per-value walkthrough ---

PDF_TEXT = "".join(f"page {i} " + "x" * 90 + "\n" for i in range(1, 13))
PAGE_STARTS = [len("page 1 " + "x" * 90 + "\n") * i for i in range(12)]  # twelve equal pages, the first at 0
PAGE_LEN = PAGE_STARTS[1]


@pytest.fixture
def walk(tmp_path, pg):
    """A run whose one field has a trace passage; `put(...)` registers a document and returns the walkthrough body."""
    store, content = RunStore(pg, tmp_path / "runs"), DocumentContentStore(tmp_path / "docstore", dsn=pg_dsn())
    docs = tmp_path / "docs"
    settings = Settings(anthropic_api_key="unused", documents_dir=docs)

    def put(*, filename="r.pdf", file_inside=True, text=PDF_TEXT, breaks=PAGE_STARTS, span=(0, 10), pages=None):
        folder = (docs if file_inside else tmp_path / "outside") / "c1" / "sustainability_report"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / filename).write_bytes(b"%PDF-1.4")
        content.store("k1", key_kind="file", parser_version="p1", source_suffix=".txt", byte_size=len(text), text=text, page_breaks=breaks)
        content.register_document(doc_id="d1", company_id="c1", doc_type="sustainability_report", content_key="k1", title="Report",
                                  local_path=str(folder / filename), source_url=None)
        passage = {"doc_id": "d1", "char_start": span[0], "char_end": span[1], "section": None, **(pages or {})}
        store.save_manifest(RunManifest(run_id="r1", run_type="extraction"))
        store.append_result("r1", {"company_id": "c1", "name": "Acme", "schema_id": "s", "run_id": "r1",
                                   "fields": [{"field_id": "f1", "field_name": "F1", "value": 5, "period_end": "2025-12-31"}],
                                   "documents": [{"doc_id": "d1", "title": "Report", "content_key": "k1", "parser_version": "p1"}]})
        trace.write_trace(store, "r1", "c1", {"fields": {"f1": trace.field_entry("f1", passages=[passage])}})
        app.dependency_overrides[get_run_store] = lambda: store
        app.dependency_overrides[get_document_content_store] = lambda: content
        app.dependency_overrides[settings_dep] = lambda: settings
        r = TestClient(app).get("/api/walkthrough/runs/r1/companies/c1", params={"item": "f1", "period_end": "2025-12-31"})
        assert r.status_code == 200, r.text
        return r.json()["passages"][0]

    yield put
    for dep in (get_run_store, get_document_content_store, settings_dep):
        app.dependency_overrides.pop(dep, None)


def test_passage_pages_come_from_the_trace_and_pdf_from_the_registry(walk):  # AC-7
    p = walk(pages={"page_start": 7, "page_end": 8})
    assert (p["page_start"], p["page_end"]) == (7, 8)
    assert p["pdf"] == {"company_id": "c1", "doc_type": "sustainability_report", "filename": "r.pdf", "pages": 12}


def test_an_older_trace_gets_its_pages_from_the_stored_text(walk):  # AC-8
    p = walk(span=(2 * PAGE_LEN + 5, 3 * PAGE_LEN - 1))
    assert (p["page_start"], p["page_end"]) == (3, 3)


def test_html_text_is_paged_by_size_and_has_no_pdf(walk):  # AC-9
    p = walk(filename="r.html", text="y" * 9000, breaks=[], span=(6100, 6300))
    assert (p["pdf"], p["page_start"], p["page_end"]) == (None, 3, 3)


def test_a_pdf_outside_documents_dir_has_no_pdf_address(walk):  # AC-9b
    assert walk(file_inside=False)["pdf"] is None


# --- the whole-run roll-up ---


def _field(field_id, value=1, route="auto_accept", **over):
    return {"field_id": field_id, "field_name": field_id, "value": value, "period_end": "2025-12-31", "route": route, **over}


def _decision(company, field_id, decision, value=None, **over):
    return {"item_key": f"{company}:{field_id}", "decision": decision, "step": "first", "decided_at": "t", "user_id": "u1",
            **({"corrected_value": {"value": value}} if value is not None else {}), **over}


@pytest.fixture
def roll(tmp_path, pg):
    store = RunStore(pg, tmp_path / "runs")
    store.save_manifest(RunManifest(run_id="r1", run_type="extraction"))
    app.dependency_overrides[get_run_store] = lambda: store
    app.dependency_overrides[current_user] = lambda: Principal(user_id="a", name="A", role="analyst")
    client = TestClient(app)

    def get(**params) -> dict:
        r = client.get("/api/argus/runs/r1/walkthrough", params=params)
        assert r.status_code == 200, r.text
        return r.json()

    yield store, get, client
    app.dependency_overrides.pop(get_run_store, None)
    app.dependency_overrides.pop(current_user, None)


def _review_run(store):
    store.append_result("r1", {"company_id": "A", "name": "Alpha", "fields": [
        _field("F1", route="review"), _field("F2"), _field("F3", value=None),
        _field("F4", value=None, route="review")]})
    store.append_result("r1", {"company_id": "B", "name": "Beta", "fields": [
        _field("F1", route="review"), _field("F2", route="review"), _field("F3", route="hold"), _field("F4", route="review")]})
    for decision in (_decision("A", "F4", "correct", "42"), _decision("B", "F1", "reject"), _decision("B", "F2", "approve"),
                     _decision("B", "F3", "correct", 7), _decision("B", "F4", "approve", second_required=True)):
        store.append_decision_row("r1", decision)
    for company, f in (("A", "F1"), ("A", "F4"), ("B", "F1"), ("B", "F2"), ("B", "F3"), ("B", "F4")):
        store.append_review_item("r1", {"item_key": f"{company}:{f}"})


def _ids(body):
    return [(c["company_id"], c["field_id"]) for c in body["cells"]]


def test_every_cell_has_a_status(roll):  # AC-14
    store, get, _ = roll
    _review_run(store)
    body = get()
    assert {(c["company_id"], c["field_id"]): c["status"] for c in body["cells"]} == {
        ("A", "F1"): "needs_you", ("A", "F2"): "accepted", ("A", "F3"): "not_found", ("A", "F4"): "accepted",
        ("B", "F1"): "rejected", ("B", "F2"): "accepted", ("B", "F3"): "accepted", ("B", "F4"): "needs_you"}
    assert (body["matching"], body["truncated"]) == (8, False)


def test_filters_narrow_cells_not_tiles_or_options(roll):  # AC-15, AC-15b, AC-16
    store, get, _ = roll
    _review_run(store)
    body = get(status="needs_you")
    assert _ids(body) == [("A", "F1"), ("B", "F4")] and (body["values"], body["matching"]) == (8, 2)
    assert [c["company_id"] for c in body["companies"]] == ["A", "B"]
    assert [f["field_id"] for f in body["fields"]] == ["F1", "F2", "F3", "F4"]
    assert _ids(get(company="B", field="F2")) == [("B", "F2")]


def test_cost_is_the_sum_of_the_steps_that_report_one(roll):  # AC-17, AC-18, AC-21
    store, get, _ = roll
    store.append_result("r1", {"company_id": "A", "name": "Alpha", "fields": [_field("F1"), _field("F2")]})
    entry = trace.field_entry("F1", grouped=True, extractor={"cost_usd": 0.002}, gate={"cost_usd": 0.0005},
                              verifier={"cost_usd": 0.001}, adjudicator=None, vision=None)
    trace.write_trace(store, "r1", "A", {"fields": {"F1": entry, "F2": trace.field_entry("F2", extractor={"model": "m"})}})
    body = get()
    assert [(c["cost_usd"], c["grouped"]) for c in body["cells"]] == [(0.0035, True), (None, False)]
    assert _ids(get(min_cost=0.003)) == [("A", "F1")]


def test_bad_filters_are_422(roll):  # AC-19a, AC-19b
    _, _, client = roll
    assert client.get("/api/argus/runs/r1/walkthrough?status=open").status_code == 422
    assert client.get("/api/argus/runs/r1/walkthrough?min_cost=-1").status_code == 422


def test_cells_are_capped(roll):  # AC-20
    store, get, _ = roll
    store.append_result("r1", {"company_id": "A", "name": "Alpha", "fields": [_field(f"F{i}") for i in range(MAX_CELLS + 1)]})
    body = get()
    assert (len(body["cells"]), body["matching"], body["truncated"], body["cells"][0]["field_id"]) == (MAX_CELLS, MAX_CELLS + 1, True, "F0")


def test_a_prompt_chunk_knows_the_pages_of_its_context_window():  # G1 for the extraction path
    from arp.extraction.field_graph import _prompt_chunk
    from arp.retrieval.evidence import Passage, Scores

    passage = Passage(chunk_id="c", doc_id="d1", doc_type="other", section_id="s", role="body", heading_path=[], page=1,
                      char_start=110, char_end=150, text="", context_char_start=90, context_char_end=210, scores=Scores())
    chunk = _prompt_chunk(passage, _doc())
    assert (chunk.page_start, chunk.page_end) == (1, 3)
    assert trace.passage(chunk)["page_end"] == 3
