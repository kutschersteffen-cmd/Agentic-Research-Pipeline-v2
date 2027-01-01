"""The original page behind a citation, whatever names the document (`/api/originals/{kind}/{ref}`)."""

import base64
import hashlib
import io
from datetime import date

import pytest
from fastapi.testclient import TestClient
from reportlab.pdfgen import canvas

from arp.api.auth import Principal, current_user
from arp.api.deps import blob_store_dep, settings_dep
from arp.api.main import app
from arp.config import get_settings
from arp.db.models import RfpReferenceDocument
from arp.db.postgres_models import VoteDocumentModel
from arp.db.session import transaction
from arp.ingestion.originals import edgar_content_key, place_of
from arp.ingestion.pdf_page import find_page
from arp.platform.storage.document_blob_store import LocalBlobStore
from arp.storage.document_store import DocumentContentStore, derive_doc_id
from tests.postgres_helpers import pg_dsn

SEC = "https://www.sec.gov/Archives/edgar/data/320193/000032019325000079/acme-10k.htm"
FILING = b"""<html><head><script>alert(1)</script></head><body><p>Item 1A. Risk factors</p>
<p style="break-before:page">Tariffs cost us   $90 million in 2025.</p></body></html>"""


def _report() -> bytes:
    out = io.BytesIO()
    c = canvas.Canvas(out)
    for lines in (["Contents", "Net zero 4"], ["We want to reach net zero across all of our", "operations by 2045, five years earlier."],
                  ["Of our investments, 38 percent went into"], ["grids, storage and heat pumps."]):  # fmt: skip
        for i, line in enumerate(lines):
            c.drawString(72, 720 - 16 * i, line)
        c.showPage()
    c.save()
    return out.getvalue()


REPORT = _report()


def _ref(name: str) -> str:
    return base64.urlsafe_b64encode(name.encode()).decode().rstrip("=")


def test_the_page_is_found_by_its_quote():
    assert find_page(REPORT, "reach net zero across all of our operations by 2045") == 2  # over a line break
    assert find_page(REPORT, "38 percent went into grids, storage") == 3  # over a page break: where it starts
    assert find_page(REPORT, "not in this report at all") is None
    assert find_page(REPORT, "Net zero") is None  # too short to be sure
    assert find_page(REPORT, "Net zero", 1) == 1  # but not on the cited page
    assert find_page(REPORT, "Net zero", 3) is None


def test_the_cited_page_wins_when_it_has_the_quote_and_loses_when_it_has_not():
    assert place_of(REPORT, "five years earlier", 2).model_dump() == {"kind": "pdf", "page": 2, "pages": 4, "found": True}
    assert place_of(REPORT, "five years earlier", 1).page == 2
    assert place_of(REPORT, "nowhere to be found", 3).model_dump() == {"kind": "pdf", "page": 3, "pages": 4, "found": False}
    assert place_of(REPORT, None, 99).page == 1


def test_an_edgar_address_names_its_filing_in_either_form():
    assert edgar_content_key(SEC) == hashlib.sha256(b"edgar:000032019325000079/acme-10k.htm").hexdigest()
    assert edgar_content_key(SEC.replace("/Archives", "/ix?doc=/Archives") + "#item1a") == edgar_content_key(SEC)
    assert edgar_content_key("https://example.org/report.pdf") is None


@pytest.fixture
def client(pg, tmp_path):
    folder = tmp_path / "docs" / "ACME" / "sustainability_report"
    folder.mkdir(parents=True)
    (folder / "report.pdf").write_bytes(REPORT)
    (folder / "table.xlsx").write_bytes(b"PK\x03\x04")
    (folder / "damaged.pdf").write_bytes(b"%PDF-1.7 and nothing after it")
    (folder / "proxy.txt").write_bytes(b"<PAGE>\nEach member attended at least\n75% of the meetings.")
    (tmp_path / "docs" / "green-bonds").mkdir()
    (tmp_path / "docs" / "green-bonds" / "bond.pdf").write_bytes(REPORT)
    blobs = LocalBlobStore(tmp_path / "blobs")
    store = DocumentContentStore(tmp_path / "store", dsn=pg_dsn())
    for url, key, data in ((SEC, edgar_content_key(SEC), FILING), ("https://example.org/report.pdf", hashlib.sha256(REPORT).hexdigest(), REPORT)):
        doc_id = derive_doc_id("ACME", "10-K", key)
        store.register_document(doc_id=doc_id, company_id="ACME", doc_type="10-K", content_key=key, title="Filing", local_path=None, source_url=url)
        store.set_storage_uri(doc_id, blobs.put(hashlib.sha256(data).hexdigest(), data))
    settings = get_settings().model_copy(update={"documents_dir": tmp_path / "docs", "postgres_dsn": pg_dsn()})
    app.dependency_overrides |= {settings_dep: lambda: settings, blob_store_dep: lambda: blobs}
    yield TestClient(app)
    app.dependency_overrides.pop(settings_dep)
    app.dependency_overrides.pop(blob_store_dep)


@pytest.mark.parametrize(("kind", "name"), [("file", "ACME/sustainability_report/report.pdf"), ("web", "https://example.org/report.pdf#page=9")])
def test_a_pdf_shows_its_page_by_file_and_by_web_address(client, kind, name):
    base = f"/api/originals/{kind}/{_ref(name)}"
    assert client.get(f"{base}/place", params={"q": "five years earlier"}).json() == {"kind": "pdf", "page": 2, "pages": 4, "found": True}
    assert client.get(f"{base}/pages/2").content[:4] == b"\x89PNG"
    assert client.get(f"{base}/pages/9").status_code == 404
    assert len(client.get(f"{base}/pages/2/boxes", params={"q": "five years earlier"}).json()["boxes"]) == 1


def test_a_filing_shows_its_page_with_the_quote_marked_and_nothing_that_runs(client):
    base = f"/api/originals/web/{_ref(SEC)}"
    assert client.get(f"{base}/place", params={"q": "Tariffs cost us $90 million"}).json() == {"kind": "html", "page": None, "pages": 2, "found": True}
    page = client.get(f"{base}/html", params={"q": "Tariffs cost us $90 million"})
    assert '<mark id="quote">' in page.text and 'id="page-2"' in page.text and "<script" not in page.text
    assert page.headers["Content-Security-Policy"] == "sandbox"
    assert client.get(f"{base}/pages/1").status_code == 400


def test_a_text_file_is_set_as_a_page_with_the_quote_marked(client):
    base = f"/api/originals/file/{_ref('ACME/sustainability_report/proxy.txt')}"
    assert client.get(f"{base}/place", params={"q": "at least 75% of"}).json() == {"kind": "html", "page": None, "pages": 1, "found": True}
    page = client.get(f"{base}/html", params={"q": "at least 75% of"}).text
    assert "&lt;PAGE&gt;" in page and '<mark id="quote">at least\n75% of</mark>' in page


def test_a_bond_report_needs_the_grant_of_the_green_bond_pages(client, monkeypatch):
    for roles, status in (([], 403), (["holdings_reader"], 200)):
        monkeypatch.setitem(app.dependency_overrides, current_user, lambda roles=roles: Principal(user_id="v", name="v", role="viewer", roles=roles))
        for path in ("place", "pages/1", "pages/1/boxes?q=Contents"):
            assert client.get(f"/api/originals/bond/{_ref('bond.pdf')}/{path}").status_code == status, (roles, path)


def test_an_rfp_document_shows_its_page_and_opens_as_the_uploaded_file(client, tmp_path):
    key = hashlib.sha256(REPORT).hexdigest()
    with transaction(pg_dsn()) as session:
        row = RfpReferenceDocument(title="Statement", filename="statement.pdf", content_key=key, full_text="", document_date=date(2025, 12, 31), review_by=date(2026, 12, 31), uploaded_by="bob")
        session.add(row)
        session.flush()
        document_id = row.id
    assert client.get(f"/api/originals/rfp/{_ref(str(document_id))}/place", params={"q": "five years earlier"}).json()["page"] == 2
    assert client.get(f"/api/rfp/documents/{document_id}/file").content == REPORT
    assert client.get(f"/api/originals/rfp/{_ref('0')}/place").status_code == 404
    next(p for p in (tmp_path / "blobs").rglob(f"*{key}*") if p.is_file()).unlink()
    assert client.get(f"/api/rfp/documents/{document_id}/file").status_code == 404


def test_a_proxy_filing_shows_its_page_by_the_id_of_its_document(client):
    digest = hashlib.sha256(FILING).hexdigest()
    with transaction(pg_dsn()) as session:
        for document_id, key in (("kept", digest), ("not-kept", "0" * 64)):
            session.add(VoteDocumentModel(document_id=document_id, title="Proxy", sha256=key, text="t"))
    place = client.get(f"/api/originals/vote/{_ref('kept')}/place", params={"q": "Tariffs cost us $90 million"}).json()
    assert (place["kind"], place["found"]) == ("html", True)
    assert [client.get(f"/api/originals/vote/{_ref(name)}/place").status_code for name in ("not-kept", "unknown")] == [404, 404]


def test_a_document_of_the_library_shows_its_page_by_its_id_and_opens_as_the_file(client, tmp_path):
    doc_id = derive_doc_id("ACME", "10-K", hashlib.sha256(REPORT).hexdigest())
    assert client.get(f"/api/originals/library/{_ref(doc_id)}/place", params={"q": "five years earlier"}).json()["page"] == 2
    file = client.get(f"/api/data-hub/library/documents/{doc_id}/file")
    assert (file.content, file.headers["content-type"]) == (REPORT, "application/pdf")
    DocumentContentStore(tmp_path / "store", dsn=pg_dsn()).register_document(doc_id="lost", company_id="ACME", doc_type="10-K", content_key="0" * 64, title="Lost", local_path=None, source_url=None)
    for doc_id in ("lost", "unknown"):
        assert client.get(f"/api/originals/library/{_ref(doc_id)}/place").status_code == 404, doc_id
        assert client.get(f"/api/data-hub/library/documents/{doc_id}/file").status_code == 404, doc_id


def test_what_has_no_page_or_is_not_held_says_so(client):
    assert client.get(f"/api/originals/file/{_ref('ACME/sustainability_report/damaged.pdf')}/place").json()["kind"] == "other"
    assert client.get(f"/api/originals/file/{_ref('ACME/sustainability_report/table.xlsx')}/place").json()["kind"] == "other"
    for path, status in ((f"web/{_ref('https://example.org/other.pdf')}", 404), (f"barrier/{_ref('x')}", 404), ("web/_w", 400),
                         (f"file/{_ref('ACME/sustainability_report/../../secret.pdf')}", 400), (f"file/{_ref('ACME')}", 400)):  # fmt: skip
        assert client.get(f"/api/originals/{path}/place").status_code == status, path
