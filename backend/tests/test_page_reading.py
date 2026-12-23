"""Slice 2 of the spec page-reading-fact-vocabulary: `evidence_reading` "pages" sends whole pages as text and image."""

import asyncio
from pathlib import Path

import pytest

from arp.config import Settings
from arp.extraction import field_graph, page_evidence, pipeline
from arp.extraction.evidence_gate import gate_run
from arp.extraction.extractor_agent import ExtractionDraft, FieldDraft, GroupDraft, PeriodValue
from arp.extraction.field_graph import extract_one_field, field_evidence, reading_evidence
from arp.extraction.page_evidence import PageChunk, ranked_pages
from arp.extraction.pipeline import _extract_company, input_settings
from arp.extraction.plan_extraction import plan_evidence
from arp.extraction.verifier_agent import VerifierOutput
from arp.ingestion.registry import DocumentSourceRegistry
from arp.retrieval import evidence
from arp.schemas.common import Citation, CompanyRef, DocType, DocumentChunk, SourceDocument
from arp.schemas.datapoints import DataPointSchema, FieldDataType, FieldDefinition
from arp.schemas.review import ReasonCode
from tests.pdf_fixtures import FILLER, make_pdf
from tests.test_doc_routing import _doc as reuse_doc
from tests.test_doc_routing import _run_docs, _script
from tests.test_extraction_pipeline import _FixedDocSource, _settings

pytestmark = pytest.mark.usefixtures("pg")  # the search reads the stored document index

_TOPICS = ["spills", "fines", "water", "waste", "steam", "noise", "dust", "paper"]
_AGREE = VerifierOutput(agrees=True, confidence=0.9, notes="ok")
_COMPANY = CompanyRef(company_id="c1", name="Acme Corp", ticker="ACME")


def _page_text(i: int) -> str:
    """Page i+1 has its own figure; every page also mentions spills, so the search ranks more pages than are wanted."""
    figure = f"Total {_TOPICS[i]} in FY2024: {100 + i} units."
    filler = "\n".join([FILLER] * 5)  # around the figure, so that the passage holding it starts on its page
    return f"Chapter {i + 1} about {_TOPICS[i]}.\n{filler}\n{figure}\nThe site also reports on spills elsewhere.\n{filler}\n"


@pytest.fixture
def pdf_doc(tmp_path) -> SourceDocument:
    pages = [_page_text(i) for i in range(8)]
    starts = [sum(map(len, pages[:i])) for i in range(8)]
    return SourceDocument(
        doc_id="r1", company_id="c1", doc_type=DocType.SUSTAINABILITY_REPORT, title="ESG", full_text="".join(pages),
        local_path=str(make_pdf(tmp_path / "report.pdf", pages, n_pages=8)), page_breaks=starts,
    )


def _field(topic: str = "steam", **kw) -> FieldDefinition:
    return FieldDefinition(
        field_id=topic, name=topic, description=f"Total {topic}", data_type=FieldDataType.NUMBER,
        extraction_instructions=topic, seed_keywords=[topic, "spills"], **kw)


def _draft(topic: str = "steam", quote: str | None = None) -> ExtractionDraft:
    i = _TOPICS.index(topic)
    quote = quote or f"Total {topic} in FY2024: {100 + i} units."
    return ExtractionDraft(values=[PeriodValue(
        value=100 + i, raw_value_text=str(100 + i), period_text="FY2024",
        citations=[Citation(doc_id="r1", doc_type=DocType.SUSTAINABILITY_REPORT, quote=quote, passage_id=f"page:r1:{i + 1}")],
    )], confidence=0.9)


def _pages(**kw) -> Settings:
    return Settings(**{"evidence_reading": "pages", "evidence_max_pages": 3, "evidence_profile": "fulltext", **kw})


async def _extract(llm, docs, settings, field=None):
    rows, needs_review, _ = await extract_one_field(
        "Acme", field or _field(), documents=docs, documents_by_id={d.doc_id: d for d in docs}, llm=llm, verifier_llm=llm,
        settings=settings, fuzzy_threshold=0.92, confidence_review_threshold=0.6)
    return rows[0], needs_review


def _blocks(prompt: str) -> list[str]:
    return [line.split("passage_id=")[1].split(" |")[0] for line in prompt.splitlines() if line.startswith("[doc_id=")]


async def test_every_reader_gets_the_same_pages_and_images(fake_llm, pdf_doc):  # AC-12, AC-13
    llm = fake_llm({"ExtractionDraft": [_draft()], "VerifierOutput": [_AGREE]})
    row, needs_review = await _extract(llm, [pdf_doc], _pages())
    assert llm.calls == ["ExtractionDraft", "VerifierOutput"]
    blocks = _blocks(llm.prompts[0])
    assert len(blocks) == 3 and "page:r1:5" in blocks and blocks == sorted(blocks)
    assert _blocks(llm.prompts[1]) == blocks
    assert [len(i) for i in llm.images] == [3, 3] and llm.images[0] == llm.images[1]
    assert all(png.startswith(b"\x89PNG") for png in llm.images[0])
    assert [f"image={n}]" in llm.prompts[0] for n in (1, 2, 3, 4)] == [True, True, True, False]
    assert _page_text(4) in llm.prompts[0]  # the page's whole text
    assert (row.value, row.grounded, row.citations[0].page, needs_review) == (104, True, 5, False)


async def test_blind_reader_and_adjudicator_see_the_images_too(fake_llm, pdf_doc):
    from arp.extraction.adjudicator import AdjudicatorOutput

    other = _draft("steam").model_copy(deep=True)
    other.values[0].value, other.values[0].raw_value_text = 777, "777"
    llm = fake_llm({"ExtractionDraft": [_draft(), other],
                    "AdjudicatorOutput": [AdjudicatorOutput(settled=False, notes="unclear")]})
    await _extract(llm, [pdf_doc], _pages(), _field(high_risk=True))
    assert llm.calls == ["ExtractionDraft", "ExtractionDraft", "AdjudicatorOutput"]
    assert [len(i) for i in llm.images] == [3, 3, 3]


async def test_a_missing_pdf_leaves_the_pages_as_text(fake_llm, pdf_doc):  # AC-14
    Path(pdf_doc.local_path).unlink()
    llm = fake_llm({"ExtractionDraft": [_draft()], "VerifierOutput": [_AGREE]})
    row, _ = await _extract(llm, [pdf_doc], _pages())
    assert len(_blocks(llm.prompts[0])) == 3 and "image=" not in llm.prompts[0]
    assert llm.images == [None, None]
    assert (row.value, row.grounded) == (104, True)


async def test_a_page_that_does_not_render_is_sent_as_text(fake_llm, pdf_doc, monkeypatch):
    real = page_evidence.render_page

    def render(path, page):
        if page == 5:
            raise RuntimeError("broken page")
        return real(path, page)

    monkeypatch.setattr(page_evidence, "render_page", render)
    llm = fake_llm({"ExtractionDraft": [_draft()], "VerifierOutput": [_AGREE]})
    await _extract(llm, [pdf_doc], _pages())
    headers = [line for line in llm.prompts[0].splitlines() if line.startswith("[doc_id=")]
    assert len(headers) == 3 and len(llm.images[0]) == 2
    assert [("image=" in h) for h in headers if "page:r1:5" in h] == [False]


async def test_documents_without_pages_keep_their_passages(fake_llm, pdf_doc):  # AC-15
    html = SourceDocument(doc_id="h1", company_id="c1", doc_type=DocType.SUSTAINABILITY_REPORT, title="Web page",
                          full_text="Total steam in FY2024: 104 units, and no spills.", local_path="page.html")
    llm = fake_llm({"ExtractionDraft": [_draft()], "VerifierOutput": [_AGREE]})
    await _extract(llm, [pdf_doc, html], _pages())
    blocks = _blocks(llm.prompts[0])
    assert [b.startswith("page:r1:") for b in blocks] == [True, True, True, False]
    assert "no spills." in llm.prompts[0] and len(llm.images[0]) == 3


@pytest.mark.parametrize("pages, passages", [(1, 1), (1, 12), (3, 1)])
async def test_the_smallest_settings_still_reach_the_page_with_the_figure(fake_llm, pdf_doc, pages, passages):
    llm = fake_llm({"ExtractionDraft": [_draft()], "VerifierOutput": [_AGREE]})
    row, _ = await _extract(llm, [pdf_doc], _pages(evidence_max_pages=pages, evidence_max_chunks=passages))
    blocks = _blocks(llm.prompts[0])
    assert "page:r1:5" in blocks and len(blocks) == pages and (row.value, row.grounded) == (104, True)


async def test_a_figure_only_in_the_image_goes_to_review(fake_llm, pdf_doc):  # AC-16
    llm = fake_llm({"ExtractionDraft": [_draft(quote="Steam as drawn in the chart: 104")], "VerifierOutput": [_AGREE]})
    row, needs_review = await _extract(llm, [pdf_doc], _pages(vision_fallback_enabled=False))
    assert needs_review and ReasonCode.NOT_GROUNDED in row.review_reasons and "PageReading" not in llm.calls


async def test_a_group_call_sends_twice_the_pages(fake_llm, pdf_doc, tmp_path):  # AC-17
    topics = ("spills", "waste", "dust")
    group = GroupDraft(fields=[FieldDraft(field_id=t, draft=_draft(t)) for t in topics])
    llm = fake_llm({"GroupDraft": [group], "VerifierOutput": [_AGREE] * 3})
    settings = _settings(tmp_path).model_copy(update={
        "extraction_group_size": 3, "max_concurrent_llm_calls": 1, "evidence_reading": "pages", "evidence_max_pages": 2})
    fields = [_field(t).model_copy(update={"seed_keywords": [t, other]}) for t, other in zip(topics, ("fines", "steam", "paper"), strict=True)]
    await _extract_company(_COMPANY, DataPointSchema(name="S", fields=fields),
                           registry=DocumentSourceRegistry([_FixedDocSource([pdf_doc])]), llm=llm, settings=settings)
    assert llm.calls[0] == "GroupDraft"
    blocks = _blocks(llm.prompts[0])
    assert len(blocks) == 4 and blocks == sorted(blocks) and all(b.startswith("page:") for b in blocks)
    assert [len(i) for i in llm.images] == [4] * 4  # the group call, then every field's check


async def test_the_evidence_gate_does_not_run_on_pages(fake_llm, pdf_doc):  # AC-18
    llm = fake_llm({"ExtractionDraft": [_draft()], "VerifierOutput": [_AGREE]})
    gate_llm = fake_llm({})
    with gate_run(_pages(), llm=gate_llm, enabled=True):
        await _extract(llm, [pdf_doc], _pages(evidence_max_pages=8))
    assert gate_llm.calls == []


async def test_passages_stay_the_default(fake_llm, pdf_doc):  # AC-19
    llm = fake_llm({"ExtractionDraft": [_draft()], "VerifierOutput": [_AGREE]})
    await _extract(llm, [pdf_doc], Settings(evidence_profile="fulltext"))
    assert not any(b.startswith("page:") for b in _blocks(llm.prompts[0]))
    assert llm.images == [None, None] and "image" not in llm.prompts[0]


async def test_a_run_with_passages_never_reaches_the_page_reading(fake_llm, pdf_doc, monkeypatch):  # AC-19
    def fail(*_):
        raise AssertionError("page reading is switched off")

    for module, name in ((field_graph, "ranked_pages"), (field_graph, "with_images"), (pipeline, "with_images"),
                         (page_evidence, "render_page")):
        monkeypatch.setattr(module, name, fail)
    llm = fake_llm({"ExtractionDraft": [_draft()], "VerifierOutput": [_AGREE]})
    row, _ = await _extract(llm, [pdf_doc], Settings(evidence_profile="fulltext"))
    assert row.value == 104 and llm.calls == ["ExtractionDraft", "VerifierOutput"]


def test_input_settings_name_the_reading_only_for_pages():  # AC-19, AC-20
    default = input_settings(Settings())
    assert not {"evidence_reading", "evidence_max_pages"} & default.keys()
    assert input_settings(Settings(evidence_max_pages=9)) == default
    passages = input_settings(_pages(evidence_reading="passages"))  # the search profile counts for both readings
    assert input_settings(_pages()) == passages | {"evidence_reading": "pages", "evidence_max_pages": 3}


async def test_a_run_with_pages_does_not_reuse_one_with_passages(fake_llm, tmp_path):  # AC-20
    await _run_docs(tmp_path, [reuse_doc()], fake_llm, _script())
    _, row, llm = await _run_docs(tmp_path, [reuse_doc()], fake_llm, _script(), evidence_reading="pages")
    assert llm.calls and row["reused_from_run"] is None


def test_list_fields_of_the_plan_preset_read_passages(pdf_doc):  # AC-22a
    assert plan_evidence([_field()], pdf_doc, _pages()) == plan_evidence([_field()], pdf_doc, _pages(evidence_reading="passages"))


async def test_a_theme_run_reads_passages(pdf_doc):  # AC-22a
    from arp.research.stock_inference.profile import profile_stock
    from arp.research.stock_inference.schemas import InferStock

    seen = []

    async def extract(*_, settings, **__):
        seen.append(settings.evidence_reading)
        raise RuntimeError("enough")

    await profile_stock(InferStock(company_id="c1", name="Acme"), documents=[pdf_doc], registry=None, llm=None,
                        verifier_llm=None, settings=_pages(), field_limit=asyncio.Semaphore(1), extract=extract)
    assert seen == ["passages"]


def _passage(doc_id: str, page: int, start: int) -> DocumentChunk:
    return DocumentChunk(doc_id=doc_id, company_id="c1", doc_type=DocType.OTHER, page=page, text="x", char_start=start, char_end=start + 1)


def test_pages_are_taken_in_the_order_of_their_best_passage():
    doc = SourceDocument(doc_id="d", company_id="c1", doc_type=DocType.OTHER, title="", full_text="aabbccdd", page_breaks=[0, 2, 4, 6])
    web = SourceDocument(doc_id="w", company_id="c1", doc_type=DocType.OTHER, title="", full_text="x" * 9)
    ranking = [_passage("d", 4, 6), _passage("w", 1, 0), _passage("d", 4, 7), _passage("d", 2, 2), _passage("w", 1, 4), _passage("d", 1, 0)]
    got = ranked_pages(ranking, [doc, web], Settings(evidence_reading="pages", evidence_max_pages=2, evidence_max_chunks=4))
    assert [(c.page, c.text) for c in got if isinstance(c, PageChunk)] == [(4, "dd"), (2, "bb")]
    assert [c for c in got if not isinstance(c, PageChunk)] == [ranking[1]]  # the other web passage ranks below the first 4


def test_the_search_is_asked_for_four_passages_per_page(pdf_doc, monkeypatch):
    asked = []
    monkeypatch.setattr(field_graph, "field_evidence", lambda f, d, s, *a, **_: asked.append(s.evidence_max_chunks) or [])
    for pages in (1, 6, 20):
        reading_evidence(_field(), [pdf_doc], _pages(evidence_max_pages=pages, evidence_max_chunks=1))
    assert asked == [4, 24, 50]


def test_the_search_is_never_asked_for_fewer_passages_than_without_pages(pdf_doc, monkeypatch):
    asked = []
    monkeypatch.setattr(field_graph, "field_evidence", lambda f, d, s, *a, **_: asked.append(s.evidence_max_chunks) or [])
    for pages, passages in ((1, 12), (3, 20), (6, 30), (20, 60)):
        reading_evidence(_field(), [pdf_doc], _pages(evidence_max_pages=pages, evidence_max_chunks=passages))
    assert asked == [12, 20, 30, 60]


@pytest.mark.parametrize("profile", ["fulltext", "lean", "rerank"])
def test_the_page_of_the_best_passage_comes_first_also_from_outside_the_ranked_sections(pdf_doc, monkeypatch, profile):
    pdf_doc.full_text = pdf_doc.full_text.replace("Chapter ", "# Chapter ")  # one section per page
    pdf_doc.page_breaks = [pdf_doc.full_text.index(f"# Chapter {i + 1} ") for i in range(8)]
    asked = []
    find = evidence.find_evidence

    def confirmed_elsewhere(_dsn, _req, found):  # confirmed values name the sections of the two worst matches
        return {m.section_id for m in found[-2:]}

    monkeypatch.setattr(evidence, "_ranked_sections", confirmed_elsewhere)
    monkeypatch.setattr(field_graph, "find_evidence", lambda req, s: asked.append(find(req, s)) or asked[-1])
    monkeypatch.setattr(evidence.rerank, "rerank", _rerank_steam_first)
    settings = _pages(evidence_max_pages=1, evidence_profile=profile)
    plain = field_evidence(_field(), [pdf_doc], settings)
    [page] = reading_evidence(_field(), [pdf_doc], settings)
    assert plain[0].page != 5 and page.page == 5  # passages keep today's order, ranked sections first
    assert [p.page for p in asked[0].passages] == [c.page for c in plain]


def _rerank_steam_first(query, chunks, top_n, scores_out, **_):
    scores_out.update({c.chunk_id: float("Total steam" in c.text) for c in chunks})


def test_a_company_without_paged_documents_reads_what_it_reads_today(pdf_doc):  # AC-15
    web = pdf_doc.model_copy(update={"page_breaks": [], "local_path": None})
    settings = _pages(evidence_max_pages=1, evidence_max_chunks=5)
    assert reading_evidence(_field(), [web], settings) == field_evidence(_field(), [web], settings) != []


async def test_the_gate_still_runs_when_no_document_has_pages(fake_llm, pdf_doc):
    web = pdf_doc.model_copy(update={"page_breaks": [], "local_path": None})
    llm = fake_llm({"ExtractionDraft": [_draft()], "VerifierOutput": [_AGREE]})
    gate_llm = fake_llm({})
    with gate_run(_pages(), llm=gate_llm, enabled=True):
        await _extract(llm, [web], _pages())
    assert gate_llm.calls == ["GateAnswer"]


async def test_a_missing_value_asks_a_person_when_a_page_holds_an_excluded_keyword(fake_llm, pdf_doc):
    settings = _pages(evidence_max_chunks=1)
    pages = [c.page for c in reading_evidence(_field(), [pdf_doc], settings)]
    [passage] = field_evidence(_field(), [pdf_doc], settings)
    word = next(_TOPICS[p - 1] for p in pages if _TOPICS[p - 1] not in passage.text and _TOPICS[p - 1] != "spills")
    llm = fake_llm({"ExtractionDraft": [ExtractionDraft(confidence=0.9)], "VerifierOutput": [_AGREE]})
    row, needs_review = await _extract(llm, [pdf_doc], settings, _field(exclusion_keywords=[word]))
    assert (row.not_found_reason, needs_review) == ("some_excluded", True)


def test_a_page_stands_for_its_ranked_passages_in_the_trace(pdf_doc):
    explain = {}
    pages = reading_evidence(_field(), [pdf_doc], _pages(), None, explain)
    ranked = field_evidence(_field(), [pdf_doc], _pages(evidence_max_chunks=12), best_first=True)
    assert [p.index_ids for p in pages] == [[c.chunk_id for c in ranked if c.page == p.page] for p in pages]
    assert all(p.index_ids and explain["scores"][p.chunk_id] == explain["scores"][p.index_ids[0]] for p in pages)


@pytest.mark.parametrize("pages", [0, 21])
def test_pages_per_field_is_1_to_20(pages):
    with pytest.raises(ValueError):
        Settings(evidence_max_pages=pages)
