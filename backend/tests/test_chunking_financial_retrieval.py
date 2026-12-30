"""Unit tests for Slice 2 (PR 2): Chunking Hygiene, Financial Tokenization, ESRS/Ontology Retrieval & MiniLM Reranker.

Covers AC-8a..AC-13b, AC-26a, AC-26b, AC-37, AC-38a from docs/superpowers/specs/2026-12-12-transition-pipeline-v2.md.
"""

from __future__ import annotations

import math
from types import SimpleNamespace

import pytest

from arp import compute_client
from arp.config import Settings
from arp.grounding import ground_citations
from arp.ingestion.local_files import table_spans_from_docling
from arp.ingestion.outline import outline
from arp.ingestion.parsing import chunk_document
from arp.retrieval import rerank
from arp.retrieval.evidence import EvidenceRequest, find_evidence
from arp.retrieval.financial_tokens import financial_tokenize
from arp.retrieval.index import index_documents
from arp.retrieval.index_cache import BM25Index
from arp.retrieval.index_text import index_texts
from arp.retrieval.keywords_de import with_german
from arp.retrieval.sections import CHUNKER_VERSION, chunks_of, extract_esrs_refs, sections_of
from arp.schemas.common import Citation, DocType, DocumentChunk, SourceDocument
from arp.transition_data.presets.plan import build_transition_plan_schema


def _doc(text: str, *, doc_id: str = "d1", page_breaks: list[int] | None = None, table_spans: list | None = None) -> SourceDocument:
    return SourceDocument(
        doc_id=doc_id,
        company_id="c1",
        doc_type=DocType.SUSTAINABILITY_REPORT,
        title="FY2025 Sustainability Statement",
        full_text=text,
        page_breaks=page_breaks or [],
        table_spans=table_spans or [],
    )


# ---------------------------------------------------------------------------
# AC-8a & AC-8b: DAX-40 heading hygiene
# ---------------------------------------------------------------------------


def test_heading_hygiene_rejects_kpis_sentences_and_pipes():  # AC-8a, AC-8b
    long_sentence = "The company continues to execute its global climate roadmap across all manufacturing facilities in Europe."
    assert len(long_sentence) >= 80 and long_sentence.endswith(".")
    md = (
        "# 37 %\n"
        "KPI callout body.\n\n"
        "# €59.7 bn\n"
        "Revenue highlight.\n\n"
        f"# {long_sentence}\n"
        "Paragraph text.\n\n"
        "# <u>Sustainability</u> | <u>E1</u>\n"
        "Running header text.\n\n"
        "## ESRS E1-4 Targets\n"
        "Scope 1 and Scope 2 absolute reduction target of 25% by 2030.\n"
    )
    doc = _doc(md)

    entries = outline(doc)
    assert len(entries) == 1
    assert entries[0].title == "ESRS E1-4 Targets"

    secs = sections_of(doc)
    headings = {s.heading for s in secs}
    assert "37 %" not in headings
    assert "€59.7 bn" not in headings
    assert "Sustainability | E1" not in headings
    assert "ESRS E1-4 Targets" in headings


# ---------------------------------------------------------------------------
# AC-9a, AC-9b, AC-9c: Multi-page table stitching, footnote binding & exact offsets
# ---------------------------------------------------------------------------


class _Cell:
    def __init__(self, r: int, c: int, text: str, *, rh: bool = False, ch: bool = False) -> None:
        self.start_row_offset_idx = r
        self.start_col_offset_idx = c
        self.text = text
        self.row_header = rh
        self.column_header = ch


class _FakeTable:
    def __init__(self, md: str, cells: list[_Cell], caption: str = "") -> None:
        self._md = md
        self._caption = caption
        self.data = SimpleNamespace(table_cells=cells)

    def export_to_markdown(self, _doc) -> str:
        return self._md

    def caption_text(self, _doc) -> str:
        return self._caption


def test_multipage_table_stitching_footnotes_and_chunk_offsets():  # AC-9a, AC-9b, AC-9c
    t1_md = (
        "| Segment | 2024 | 2025 | Change |\n"
        "| --- | --- | --- | --- |\n"
        "| Chemicals | 12.4 | 11.2 | -9.7% |"
    )
    t2_md = (
        "| Segment | 2024 | 2025 | Change |\n"
        "| --- | --- | --- | --- |\n"
        "| Materials | 5.6 | 5.1 | -8.9% |"
    )
    p1 = f"## GHG CapEx (in EUR million)\n\n{t1_md}\n1) Excludes divested assets."
    p2 = f"{t2_md}\n\nSummary prose on page two."
    full_text = p1 + "\n\n" + p2
    page_breaks = [0, len(p1) + 2]

    t1_cells = [
        _Cell(0, 0, "Segment", ch=True), _Cell(0, 1, "2024", ch=True),
        _Cell(0, 2, "2025", ch=True), _Cell(0, 3, "Change", ch=True),
        _Cell(1, 0, "Chemicals", rh=True), _Cell(1, 1, "12.4"),
        _Cell(1, 2, "11.2"), _Cell(1, 3, "-9.7%"),
    ]
    t2_cells = [
        _Cell(0, 0, "Segment", ch=True), _Cell(0, 1, "2024", ch=True),
        _Cell(0, 2, "2025", ch=True), _Cell(0, 3, "Change", ch=True),
        _Cell(1, 0, "Materials", rh=True), _Cell(1, 1, "5.6"),
        _Cell(1, 2, "5.1"), _Cell(1, 3, "-8.9%"),
    ]
    fake_doc = SimpleNamespace(tables=[
        _FakeTable(t1_md, t1_cells, caption="GHG CapEx (in EUR million)"),
        _FakeTable(t2_md, t2_cells, caption=""),
    ])

    spans = table_spans_from_docling(fake_doc, full_text, page_breaks)
    assert len(spans) == 1
    assert spans[0].caption == "GHG CapEx (in EUR million)"
    assert spans[0].unit_note == "in EUR million"
    assert {c.col_label for c in spans[0].cells} == {"2024", "2025", "Change"}
    assert len(spans[0].cells) == 6

    doc = _doc(full_text, page_breaks=page_breaks, table_spans=spans)
    table_chunk = DocumentChunk(
        chunk_id="chk_tbl",
        doc_id=doc.doc_id,
        company_id=doc.company_id,
        doc_type=doc.doc_type,
        table_id=spans[0].table_id,
        text=full_text[spans[0].char_start : spans[0].char_end],
        char_start=spans[0].char_start,
        char_end=spans[0].char_end,
    )
    settings = Settings(context_headers_enabled=True)
    [idx_txt] = index_texts([table_chunk], doc, settings)
    assert "1) Excludes divested assets." in idx_txt

    # AC-9c: chunk_document and chunks_of preserve exact verbatim slices
    for c in chunk_document(doc):
        assert doc.full_text[c.char_start : c.char_end] == c.text
    for c in chunks_of(doc, sections_of(doc)):
        assert doc.full_text[c.char_start : c.char_end] == c.text


# ---------------------------------------------------------------------------
# AC-10a, AC-10b, AC-11a: ESRS refs, financial_tokenize, BM25 UK<->US
# ---------------------------------------------------------------------------


def test_extract_esrs_refs_and_financial_tokenize():  # AC-10a, AC-10b
    refs = extract_esrs_refs("Under ESRS E1-4 and E1-6 plus EU Taxonomy reporting")
    assert refs == ["ESRS E1-4", "ESRS E1-6", "EU Taxonomy"]

    toks = financial_tokenize("In 10-K filing, E1-4 dropped -12.4% vs (450) at 1.5°C")
    for expected in ("10-k", "e1-4", "-12.4%", "(450)", "1.5°c"):
        assert expected in toks


def test_bm25_uk_us_normalization():  # AC-11a
    idx = BM25Index(
        ["c1", "c2"],
        ["Our European decarbonisation programme accelerates electrification.", "General governance note on dividends."],
    )
    ranked = idx.retrieve("decarbonization program")
    assert ranked[0][0] == "c1"
    assert ranked[0][1] > 0.0


# ---------------------------------------------------------------------------
# AC-11b, AC-12a, AC-12b, AC-26a, AC-26b, AC-38a: Postgres find_evidence
# ---------------------------------------------------------------------------


@pytest.mark.usefixtures("pg")
def test_postgres_uk_us_punctuation_safe_and_synonyms():  # AC-11b, AC-26a, AC-26b, AC-38a
    settings = Settings(evidence_profile="fulltext")
    text = (
        "# Strategy\n"
        "Our European decarbonisation programme targets industrial heat.\n\n"
        "# Financials\n"
        "Reported Scope 1 emissions -12.4% (450) in FY2025.\n\n"
        "# Taxonomy\n"
        "EU Taxonomy-aligned capital expenditure reached EUR 600m.\n\n"
        "# Bericht\n"
        "Umsatzerlöse und Treibhausgasemissionen wurden im Konzernbericht geprüft.\n"
    )
    doc = _doc(text, doc_id="doc_pg_1")
    index_documents([doc], settings, embed=False)

    # UK<->US bidirectional match
    p_uk = find_evidence(EvidenceRequest(doc_ids=[doc.doc_id], query="decarbonization program", profile="fulltext"), settings)
    assert p_uk.passages and "decarbonisation programme" in p_uk.passages[0].text

    # Financial punctuation query executes safely without SQL error
    p_fin = find_evidence(EvidenceRequest(doc_ids=[doc.doc_id], query="emissions -12.4% (450)", profile="fulltext"), settings)
    assert p_fin.passages and "-12.4% (450)" in p_fin.passages[0].text

    # Caller-supplied synonyms (AC-38a)
    p_syn = find_evidence(
        EvidenceRequest(
            doc_ids=[doc.doc_id],
            query="green CapEx",
            synonyms={"green CapEx": ["EU Taxonomy-aligned capital expenditure"]},
            profile="fulltext",
        ),
        settings,
    )
    assert p_syn.passages and "EU Taxonomy-aligned capital expenditure" in p_syn.passages[0].text

    # Must not change AC-26a: German keywords_de retrieval
    p_de = find_evidence(
        EvidenceRequest(
            doc_ids=[doc.doc_id],
            query="revenue emissions",
            keywords=with_german(["revenue", "emissions"]),
            profile="fulltext",
        ),
        settings,
    )
    assert p_de.passages and "Umsatzerlöse" in p_de.passages[0].text

    # Must not change AC-26b: grounding exact span match
    quote = "EU Taxonomy-aligned capital expenditure reached EUR 600m."
    [grounded] = ground_citations([Citation(doc_id=doc.doc_id, doc_type=doc.doc_type, quote=quote)], {doc.doc_id: doc})
    assert grounded.grounded is True
    assert doc.full_text[grounded.char_start : grounded.char_end] == grounded.span_text


@pytest.mark.usefixtures("pg")
def test_multiquery_rrf_and_esrs_additive_boost():  # AC-12a, AC-12b
    settings = Settings(evidence_profile="lean")
    text = (
        "# Carbon Pricing A\n"
        "The group applies an internal carbon price for investment screening.\n\n"
        "# Carbon Pricing B\n"
        "Capital allocation models use shadow carbon pricing EUR 85 per tonne.\n\n"
        "# Carbon Disclosures C\n"
        "Under ESRS E1-8 carbon disclosures cover European plants.\n"
    )
    doc = _doc(text, doc_id="doc_rrf_1")
    index_documents([doc], settings, embed=True)

    pkg_multi = find_evidence(
        EvidenceRequest(
            doc_ids=[doc.doc_id],
            query="carbon pricing",
            queries=["internal carbon price", "shadow carbon pricing EUR"],
            profile="lean",
            section_map=False,
            k=3,
        ),
        settings,
    )
    top2_texts = [p.text for p in pkg_multi.passages[:2]]
    assert len(pkg_multi.passages) >= 2
    assert all((p.scores.rrf or 0.0) > 0 for p in pkg_multi.passages[:2])
    assert any("internal carbon price" in t for t in top2_texts)
    assert any("shadow carbon pricing EUR" in t for t in top2_texts)

    # AC-12b: ESRS E1-8 additive boost of +0.015
    base_pkg = find_evidence(
        EvidenceRequest(doc_ids=[doc.doc_id], query="carbon pricing", esrs_refs=[], profile="lean", section_map=False, k=5),
        settings,
    )
    boost_pkg = find_evidence(
        EvidenceRequest(doc_ids=[doc.doc_id], query="carbon pricing", esrs_refs=["ESRS E1-8"], profile="lean", section_map=False, k=5),
        settings,
    )
    base_c = next(p for p in base_pkg.passages if "ESRS E1-8" in p.text)
    boost_c = next(p for p in boost_pkg.passages if "ESRS E1-8" in p.text)
    assert math.isclose((boost_c.scores.rrf or 0.0) - (base_c.scores.rrf or 0.0), 0.015, abs_tol=1e-6)


# ---------------------------------------------------------------------------
# AC-13a & AC-13b: MiniLM English CPU cross-encoder resolution
# ---------------------------------------------------------------------------


def test_minilm_en_rerank_resolution_and_scoring(monkeypatch):  # AC-13a, AC-13b
    monkeypatch.setattr(compute_client, "models_configured", lambda: False)
    assert rerank.resolve_rerank_model("auto", language="en") == "minilm-en"
    assert rerank.resolve_rerank_model("auto", language="de") == "cross-encoder"

    monkeypatch.setattr(rerank, "_unavailable", False)
    monkeypatch.setattr(rerank, "_score_minilm_en", lambda q, ts: [float(i + 1) * 0.25 for i in range(len(ts))])
    chunks = [
        DocumentChunk(
            chunk_id=f"c{i}", doc_id="d1", company_id="c1", doc_type=DocType.SUSTAINABILITY_REPORT,
            text=f"English chunk {i}", char_start=i * 20, char_end=i * 20 + 15,
        )
        for i in range(5)
    ]
    scores_out: dict[str, float] = {}
    meta_out: dict = {}
    out = rerank.rerank("carbon price", chunks, top_n=5, scores_out=scores_out, model="auto", language="en", meta_out=meta_out)
    assert meta_out["model"] == "minilm-en"
    assert len(scores_out) == 5
    assert all(math.isfinite(v) for v in scores_out.values())
    assert [c.chunk_id for c in out] == ["c4", "c3", "c2", "c1", "c0"]


# ---------------------------------------------------------------------------
# AC-37: Chunker v2 & 64-indicator transition_ontology.yaml wiring
# ---------------------------------------------------------------------------


def test_chunker_v2_and_64_indicator_ontology():  # AC-37
    assert CHUNKER_VERSION == "2"
    schema = build_transition_plan_schema()
    indicator_fields = schema.fields[:64]
    assert len(indicator_fields) == 64
    for f in indicator_fields:
        assert len(f.search_queries) >= 1, f"{f.name} missing search_queries"
        assert len(f.esrs_refs) >= 1, f"{f.name} missing esrs_refs"


def test_esrs_2_bp_references_are_recognised():
    assert extract_esrs_refs("see ESRS BP-1 and BP-2") == ["ESRS BP-1", "ESRS BP-2"]


def test_a_failing_minilm_does_not_switch_the_cross_encoder_off(monkeypatch):
    from arp.retrieval import rerank

    monkeypatch.setattr(rerank, "_unavailable", False)
    monkeypatch.setattr(rerank, "_minilm_unavailable", False)

    def boom(query, texts):
        raise ValueError("model not supported")

    monkeypatch.setattr(rerank, "_score_minilm_en", boom)
    monkeypatch.setattr(rerank, "_score", lambda query, texts: [float(len(t)) for t in texts])
    assert rerank._local_scores("minilm-en", "q", ["a", "bb"]) is None
    assert rerank._local_scores("cross-encoder", "q", ["a", "bb"]) == [1.0, 2.0]


def test_footnote_markers_match_citations_not_digits_inside_numbers():
    from arp.retrieval.sections import _cites_marker

    assert not _cites_marker("Emissions fell 12% in 2021 to 1.5 tCO2e", "1)")
    assert not _cites_marker("2021", "1.")
    assert _cites_marker("Revenue (1) rose", "1)")
    assert _cites_marker("Revenue [2] rose", "2.")
    assert _cites_marker("see note 3) below", "3)")
    assert _cites_marker("Revenue¹ rose", "1)")
    assert _cites_marker("Restated*", "*")


def test_a_stated_exclusion_answers_an_exclusion_question_but_a_refusal_to_report_still_blocks():
    from arp.checks.modality import check_boolean_modality
    from arp.schemas.common import DocType
    from arp.schemas.datapoints import Citation, ExtractedField, FieldDataType, FieldDefinition, ValueState

    def negation(description, quote):
        spec = FieldDefinition(field_id="tp_a_x", name="A_x", description=description, extraction_instructions="x",
                               data_type=FieldDataType.BOOLEAN, indicator_kind="talk")
        field = ExtractedField(field_id=spec.field_id, field_name=spec.name, confidence=0.9, value=True,
                               value_state=ValueState.FOUND,
                               citations=[Citation(doc_id="d", doc_type=DocType.ANNUAL_REPORT_10K, quote=quote,
                                                   span_text=quote, grounded=True)])
        return {r.check_id: r.outcome.value for r in check_boolean_modality(spec, field, None)}["modality.negation_contradiction"]

    exclusion = "Does the company report the coverage of scope 3 categories, and reasons for the exclusion of categories?"
    assert negation(exclusion, "Category 11 is not applicable to the Group's business model.") == "pass"
    assert negation(exclusion, "We do not report Scope 3 categories.") == "fail"
    intensity = "If the company communicates GHG emission intensity targets, does it show them in line with absolute targets?"
    assert negation(intensity, "We have not been set intensity targets and do not report them.") == "fail"
    assert negation("Does the company report the coverage of scope 3 categories?", "Category 11 is not applicable.") == "fail"
