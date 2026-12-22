"""Spec argus-annual-report: the `annual_report` kind in discovery (AC-5a/b) and in document routing (AC-6a/b)."""

from arp.config import Settings
from arp.discovery import pipeline as pipeline_module
from arp.discovery.change_detector import ChangeDetector
from arp.discovery.crawler import CandidateDocumentLink
from arp.discovery.pipeline import _discover_for_company
from arp.discovery.site_finder import WebSearchClient
from arp.planning.doc_routing import route_documents
from arp.schemas.common import CompanyRef, DocType, SourceDocument
from arp.schemas.datapoints import DocumentRouting, FieldDataType, FieldDefinition
from arp.schemas.discovery import DiscoveredDocument


class _NoSearch(WebSearchClient):
    async def search(self, query: str, max_results: int = 5) -> list:
        return []


def _setup(tmp_path):
    settings = Settings(documents_dir=tmp_path / "documents", discovery_state_dir=tmp_path / "state")
    detector = ChangeDetector(state_dir=settings.discovery_state_dir, global_events_path=settings.documents_dir / "_events.jsonl")
    return settings, detector


async def test_annual_report_request_downloads_the_crawled_annual_report(tmp_path, monkeypatch):  # AC-5a
    pdf = CandidateDocumentLink(url="https://acme.example/Annual report 2025.pdf", doc_type=DocType.ANNUAL_REPORT_10K, link_text="Annual report 2025")
    downloaded: list[list[CandidateDocumentLink]] = []

    async def _crawl(*a, **k):
        return [pdf]

    async def _download(company, candidates, *a, **k):
        downloaded.append(candidates)
        return [DiscoveredDocument(company_id=company.company_id, doc_type=c.doc_type, url=c.url, sha256="x") for c in candidates]

    monkeypatch.setattr(pipeline_module, "crawl_for_documents", _crawl)
    monkeypatch.setattr(pipeline_module, "download_documents", _download)
    settings, detector = _setup(tmp_path)
    company = CompanyRef(company_id="acme", name="Acme", website="https://acme.example")
    result = await _discover_for_company(company, settings=settings, search_client=_NoSearch(), change_detector=detector,
                                         doc_types=[DocType.ANNUAL_REPORT])
    assert [(d.url, d.doc_type) for d in result.documents_found] == [(pdf.url, DocType.ANNUAL_REPORT_10K)]
    assert downloaded == [[pdf]]


async def test_annual_report_request_still_asks_edgar_for_the_10k(tmp_path, monkeypatch):  # AC-5b
    class _Edgar:
        async def fetch(self, company, doc_types):
            if DocType.ANNUAL_REPORT_10K not in doc_types:
                return []
            return [SourceDocument(company_id=company.company_id, doc_type=DocType.ANNUAL_REPORT_10K, title="10-K", full_text="x",
                                   source_url="https://sec.example/10k", sha256="s")]

    settings, detector = _setup(tmp_path)
    company = CompanyRef(company_id="aapl", name="Apple", cik="0000320193")
    result = await _discover_for_company(company, settings=settings, search_client=_NoSearch(), change_detector=detector,
                                         doc_types=[DocType.ANNUAL_REPORT], edgar=_Edgar(), web=False)
    assert [d.url for d in result.documents_found] == ["https://sec.example/10k"]


def _field(**kw) -> FieldDefinition:
    return FieldDefinition(field_id="f", name="f", description="d", data_type=FieldDataType.NUMBER, extraction_instructions="x", **kw)


def _doc(doc_type: DocType, doc_id: str) -> SourceDocument:
    return SourceDocument(company_id="c", doc_type=doc_type, title=doc_id, full_text="t", doc_id=doc_id)


def test_annual_report_and_10k_are_one_kind_for_source_doc_types():  # AC-6a
    docs = [_doc(DocType.ANNUAL_REPORT, "ar"), _doc(DocType.ANNUAL_REPORT_10K, "k")]
    both = ["ar", "k"]
    assert [d.doc_id for d in route_documents(_field(source_doc_types=[DocType.ANNUAL_REPORT_10K]), docs)] == both
    assert [d.doc_id for d in route_documents(_field(source_doc_types=[DocType.ANNUAL_REPORT]), docs)] == both
    assert route_documents(_field(source_doc_types=[DocType.SUSTAINABILITY_REPORT]), docs) == []


def test_annual_report_and_10k_are_one_kind_for_document_routing():  # AC-6b
    docs = [_doc(DocType.ANNUAL_REPORT, "ar"), _doc(DocType.ANNUAL_REPORT_10K, "k")]
    routed = route_documents(_field(document_routing=DocumentRouting(doc_types=[DocType.ANNUAL_REPORT_10K], fallback=False)), docs)
    assert [d.doc_id for d in routed] == ["ar", "k"]


def test_annual_report_and_10k_show_as_one_annual_word():  # AC-7, the row's words
    from arp.argus.rows import document_words

    assert document_words(["annual_report"]) == ["annual"]
    assert document_words(["sustainability_report", "10-K", "annual_report"]) == ["annual", "sustainability"]
