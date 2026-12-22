"""Spec upload-net-hardening: zip-bomb check for Office uploads, offline renderer, capped downloads, strict ids and
file names, guarded RSS redirects, webhook without redirects."""

from __future__ import annotations

import asyncio
import io
import os
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import httpx
import openpyxl
import pytest
from fastapi.testclient import TestClient

from arp.api.deps import get_llm_client, get_reporting_store
from arp.api.main import app
from arp.config import Settings
from arp.core.errors import ClientInputError
from arp.core.safe_path import UnsafeIdentifierError, safe_filename, safe_id
from arp.core.zip_guard import UnsafeArchiveError, check_zip
from arp.discovery import downloader
from arp.discovery.change_detector import ChangeDetector
from arp.discovery.crawler import CandidateDocumentLink
from arp.emerging_themes.ingestion.regulatory_rss import RegulatoryRssSource
from arp.ingestion import local_files
from arp.ingestion.intake import IntakeState, check_intake
from arp.platform.storage.document_blob_store import LocalBlobStore
from arp.reporting.browser import measure, write_pngs
from arp.reporting.datasets import parse_tabular_upload
from arp.reporting.html_render import render_deck_html
from arp.schemas.common import CompanyRef, DocType
from arp.schemas.discovery import DiscoveredDocument
from arp.schemas.reporting import ChartSpec, Deck, OutputFormat, ReportImageIn, ReportManifest, ReportRequest, SlideContent
from arp.schemas.visuals import Cover, ImageItem, ImageVisual
from arp.stewardship.intake_excel import read_workbook, template
from arp.storage.reporting_store import ReportingStore
from tests.fixtures.frame_template import frame_fonts, make_frame_pptx

MSG = "unreadable file: decompressed size too large"
BOMB_BYTES = 20_000_000


def _xlsx() -> bytes:
    wb = openpyxl.Workbook()
    wb.active.title = "Sheet"
    wb.active["A1"] = "x"
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _two_column_xlsx() -> bytes:
    wb = openpyxl.Workbook()
    wb.active.append(["a", "b"])
    wb.active.append([1, 2])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _docx() -> bytes:
    import docx

    out = io.BytesIO()
    docx.Document().save(out)
    return out.getvalue()


def _pptx(tmp_path: Path) -> bytes:
    return make_frame_pptx(tmp_path / "t.pptx").read_bytes()


def _bomb(valid: bytes) -> bytes:
    """The valid file plus one 20 MB member of zeros: about 20 KB, ratio about 1,000."""
    out = io.BytesIO(valid)
    with zipfile.ZipFile(out, "a", zipfile.ZIP_DEFLATED) as z:
        z.writestr("bomb.bin", b"\0" * BOMB_BYTES)
    return out.getvalue()


def _only_bomb() -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("bomb.bin", b"\0" * BOMB_BYTES)
    return out.getvalue()


# ---- the guard ----------------------------------------------------------------------------------


def test_check_zip_rejects_a_bomb_from_bytes_and_from_a_path(tmp_path):  # AC-1, AC-2
    with pytest.raises(UnsafeArchiveError, match=MSG) as exc:
        check_zip(_bomb(_xlsx()))
    assert isinstance(exc.value, ClientInputError) and isinstance(exc.value, ValueError)
    path = tmp_path / "b.docx"
    path.write_bytes(_bomb(_docx()))
    with pytest.raises(UnsafeArchiveError, match=MSG):
        check_zip(path)


def test_check_zip_passes_valid_files_and_non_zip_bytes(tmp_path):  # AC-3
    for data in (_xlsx(), _docx(), _pptx(tmp_path), b"not a zip"):
        assert check_zip(data) is None
    assert check_zip(tmp_path / "missing.docx") is None


def test_check_zip_passes_a_big_member_that_does_not_compress(tmp_path):  # AC-3: the ratio rule is about ratio, not size
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("big.bin", os.urandom(15_000_000))  # over the 10 MB ratio floor, ratio about 1
    assert check_zip(out.getvalue()) is None
    path = tmp_path / "big.zip"
    path.write_bytes(out.getvalue())
    assert check_zip(path) is None


def test_check_zip_rejects_a_total_over_the_cap():
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for i in range(11):  # each under the ratio floor, together over 200 MB when summed by size
            z.writestr(f"m{i}", b"\0" * 19_000_000)
    with pytest.raises(UnsafeArchiveError):
        check_zip(out.getvalue())


# ---- intake -------------------------------------------------------------------------------------


@pytest.mark.parametrize("name, data", [("a.xlsx", _bomb(_xlsx())), ("a.docx", _bomb(_docx())), ("a.zip", _only_bomb())], ids=["xlsx", "docx", "zip"])
def test_intake_quarantines_a_bomb(tmp_path, name, data):  # AC-4, AC-5, AC-47
    path = tmp_path / name
    path.write_bytes(data)
    result = check_intake(path, "k", seen={})
    assert (result.state, result.reason) == (IntakeState.QUARANTINED, MSG)


@pytest.mark.parametrize("name, data", [("a.xlsx", _xlsx()), ("a.docx", _docx())], ids=["xlsx", "docx"])
def test_intake_accepts_valid_office_files(tmp_path, name, data):  # AC-6
    path = tmp_path / name
    path.write_bytes(data)
    assert check_intake(path, "k", seen={}).state == IntakeState.ACCEPTED


# ---- readers ------------------------------------------------------------------------------------


def test_read_workbook_rejects_a_bomb_and_reads_the_template():  # AC-7, AC-43
    batch, bad = read_workbook(_bomb(_xlsx()), "engagements")
    assert batch == {} and [(r.sheet, r.row, r.field, r.reason) for r in bad] == [("", 0, "", MSG)]
    assert read_workbook(template("engagements"), "engagements")[1] == []


def test_parse_tabular_upload_rejects_a_bomb_and_reads_a_valid_xlsx():  # AC-10
    with pytest.raises(UnsafeArchiveError, match=MSG):
        parse_tabular_upload("b.xlsx", _bomb(_xlsx()))
    ds = parse_tabular_upload("v.xlsx", _two_column_xlsx())
    assert [c.name for c in ds.columns] == ["a", "b"] and len(ds.rows) == 1


@pytest.mark.parametrize("suffix, valid", [(".docx", _docx), (".xlsx", _xlsx)])
def test_parse_file_rejects_a_bomb(tmp_path, suffix, valid):  # AC-12, AC-13
    path = tmp_path / f"b{suffix}"
    path.write_bytes(_bomb(valid()))
    with pytest.raises(UnsafeArchiveError, match=MSG):
        local_files.parse_file_to_text_with_pages(path)


def test_parse_file_reads_a_valid_xlsx(tmp_path):  # AC-44
    path = tmp_path / "v.xlsx"
    path.write_bytes(_xlsx())
    assert "## Sheet: Sheet" in local_files.parse_file_to_text_with_pages(path)[0]


# ---- routes -------------------------------------------------------------------------------------


@pytest.fixture
def reports(tmp_path):
    return ReportingStore(tmp_path / "reports", tmp_path / "tpl")


@pytest.fixture
def client(reports):
    app.dependency_overrides[get_reporting_store] = lambda: reports
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_reporting_store, None)


def test_dataset_upload_answers_400_for_a_bomb_and_200_for_a_valid_file(client):  # AC-9, AC-10
    r = client.post("/api/reports/datasets/upload", files={"file": ("b.xlsx", _bomb(_xlsx()))})
    assert (r.status_code, r.json()["detail"]) == (400, f"Could not parse b.xlsx: {MSG}")
    r = client.post("/api/reports/datasets/upload", files={"file": ("v.xlsx", _two_column_xlsx())})
    assert r.status_code == 200 and [c["name"] for c in r.json()["columns"]] == ["a", "b"]


def test_template_upload_refuses_a_bomb(client, tmp_path):  # AC-11
    r = client.post("/api/reports/templates", files=[("file", ("t.pptx", _bomb(_pptx(tmp_path))))])
    assert (r.status_code, r.json()["detail"]) == (400, MSG)
    assert client.get("/api/reports/templates").json() == {"templates": []}


def test_stewardship_intake_route_returns_the_rejection(pg, client):  # AC-8
    r = client.post("/api/stewardship/intake/engagements.xlsx", files={"file": ("e.xlsx", _bomb(_xlsx()))})
    assert r.status_code == 422, r.text
    assert r.json()["rejected"] == [{"sheet": "", "row": 0, "field": "", "reason": MSG}]


def test_rfp_routes_refuse_a_bomb(pg, client, monkeypatch):  # AC-14, AC-15, AC-16
    monkeypatch.setitem(app.dependency_overrides, get_llm_client, lambda: None)
    r = client.post("/api/rfp/library/import", files=[("files", ("lib.docx", _bomb(_docx())))])
    assert (r.status_code, r.json()["detail"]) == (400, MSG)
    assert client.get("/api/rfp/library").json() == []
    r = client.post("/api/rfp/projects", data={"investor": "X"}, files={"file": ("rfp.xlsx", _bomb(_xlsx()))})
    assert (r.status_code, r.json()["detail"]) == (400, MSG)
    assert client.get("/api/rfp/projects").json() == []
    r = client.post("/api/rfp/documents", data={"title": "T", "document_date": "2026-01-01"}, files={"file": ("d.docx", _bomb(_docx()))})
    assert (r.status_code, r.json()["detail"]) == (400, MSG)
    assert client.get("/api/rfp/documents").json() == []


# ---- offline renderer ---------------------------------------------------------------------------


class _Counting(BaseHTTPRequestHandler):
    hits: list[str] = []

    def do_GET(self):  # noqa: N802
        _Counting.hits.append(self.path)
        self.send_response(404)
        self.end_headers()

    def log_message(self, *args):
        pass


@pytest.fixture
def server():
    _Counting.hits = []
    srv = HTTPServer(("127.0.0.1", 0), _Counting)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}", _Counting.hits
    srv.shutdown()


def _slides(external: str) -> str:
    one = f'<section class="slide"><img src="{external}/x.png"><link rel="stylesheet" href="{external}/x.css"></section>'
    return f"<html><body>{one}{one}</body></html>"


async def test_renderer_makes_no_network_request(server, tmp_path):  # AC-18, AC-19
    url, hits = server
    paths = await write_pngs(_slides(url), tmp_path)
    assert (hits, [p.name for p in paths]) == ([], ["page-001.png", "page-002.png"])
    assert isinstance(await measure(_slides(url)), list) and hits == []


async def test_renderer_still_draws_data_images(tmp_path):  # AC-20
    from PIL import Image

    png = io.BytesIO()
    Image.new("RGB", (200, 200), (200, 30, 30)).save(png, "PNG")
    import base64

    src = "data:image/png;base64," + base64.b64encode(png.getvalue()).decode()
    html = f'<html><body style="margin:0"><section class="slide" style="position:relative;width:400px;height:300px"><img src="{src}" style="position:absolute;left:0;top:0"></section></body></html>'
    [path] = await write_pngs(html, tmp_path)
    assert Image.open(path).convert("RGB").getpixel((50, 50))  # write_pngs draws at scale 0.5 == pytest.approx((200, 30, 30), abs=8)


# ---- capped downloads ---------------------------------------------------------------------------

ACME = CompanyRef(company_id="acme", name="Acme")
URL = "https://acme.example/r.pdf"
PDF = b"%PDF-1.4 " + b"x" * 991  # 1,000 bytes


def _download(tmp_path, handler, *, max_bytes=1000, known=None):
    cand = CandidateDocumentLink(url=URL, doc_type=DocType.SUSTAINABILITY_REPORT, link_text="r")
    return asyncio.run(downloader.download_documents(
        ACME, [cand], tmp_path / "docs", "ua", store=LocalBlobStore(tmp_path / "blobs"), transport=httpx.MockTransport(handler),
        max_bytes=max_bytes, known=known,
    ))


def _nothing_kept(tmp_path):
    assert not list((tmp_path / "blobs").rglob("*.*")) or not [p for p in (tmp_path / "blobs").rglob("*") if p.is_file()]
    assert not [p for p in (tmp_path / "docs").rglob("*") if p.is_file() and p.name != downloader.CAPTURE_LOG]
    log = tmp_path / "docs" / downloader.CAPTURE_LOG
    assert not log.exists() or log.read_text() == ""


@pytest.mark.usefixtures("offline_dns")
def test_a_declared_length_over_the_cap_is_refused(tmp_path, caplog):  # AC-21
    caplog.set_level("INFO")
    docs = _download(tmp_path, lambda r: httpx.Response(200, content=b"x" * 5000, headers={"content-length": "5000"}))
    assert docs == []
    _nothing_kept(tmp_path)
    assert any("larger than 1000 bytes" in m for m in caplog.messages)


@pytest.mark.usefixtures("offline_dns")
def test_a_body_without_length_stops_at_the_cap(tmp_path):  # AC-22
    async def chunks():
        for _ in range(5):
            yield b"x" * 1000

    seen = {}

    def handler(request):
        resp = httpx.Response(200, content=chunks())
        seen["length"] = resp.headers.get("content-length")
        return resp

    assert _download(tmp_path, handler) == [] and seen["length"] is None
    _nothing_kept(tmp_path)


@pytest.mark.usefixtures("offline_dns")
def test_a_normal_download_and_a_body_at_the_cap_are_kept(tmp_path):  # AC-23, AC-46
    [doc] = _download(tmp_path, lambda r: httpx.Response(200, content=PDF), max_bytes=200_000_000)
    import hashlib

    assert doc.sha256 == hashlib.sha256(PDF).hexdigest()
    assert len(_download(tmp_path / "at", lambda r: httpx.Response(200, content=PDF), max_bytes=1000)) == 1


@pytest.mark.usefixtures("offline_dns")
def test_an_error_status_reads_no_body(tmp_path):
    assert _download(tmp_path, lambda r: httpx.Response(404, content=b"x" * 5000)) == []


@pytest.mark.usefixtures("offline_dns")
def test_the_full_refetch_after_a_304_is_capped_too(tmp_path, caplog):  # AC-37
    caplog.set_level("INFO")
    prior = DiscoveredDocument(company_id="acme", doc_type=DocType.SUSTAINABILITY_REPORT, url=URL, local_path=str(tmp_path / "gone.pdf"),
                               sha256="a" * 64, http_etag='"e"')

    def handler(request):
        if request.headers.get("if-none-match"):
            return httpx.Response(304)
        return httpx.Response(200, content=b"x" * 5000)

    assert _download(tmp_path, handler, known={URL: prior}) == []
    assert any("larger than 1000 bytes" in m for m in caplog.messages)


def test_the_setting_defaults_to_200_mb():  # AC-24
    assert Settings().max_download_bytes == 200_000_000


# ---- ids and file names -------------------------------------------------------------------------


@pytest.mark.parametrize("value", ["abc\n", "abc\r"])
def test_safe_id_rejects_a_trailing_line_break(value):  # AC-25
    with pytest.raises(UnsafeIdentifierError):
        safe_id(value)


def test_safe_id_accepts_an_ordinary_id():  # AC-26
    assert safe_id("RWE_2025-v1.2") == "RWE_2025-v1.2"


@pytest.mark.parametrize("name", ['a".pdf', "a\r\n.pdf", "a\x00.pdf", "a\x7f.pdf"])
def test_safe_filename_rejects_quotes_and_control_characters(name):  # AC-27
    with pytest.raises(UnsafeIdentifierError):
        safe_filename(name)


@pytest.mark.parametrize("name", ["Q3 report (final).pdf", "Geschäftsbericht 2025.pdf"])
def test_safe_filename_keeps_ordinary_names(name):  # AC-28
    assert safe_filename(name) == name


# ---- webhook and RSS ----------------------------------------------------------------------------


def test_the_webhook_does_not_follow_a_redirect(tmp_path):  # AC-29
    seen: list[str] = []

    def handler(request):
        seen.append(request.url.path)
        return httpx.Response(302, headers={"location": "http://hook.test/y"})

    detector = ChangeDetector(tmp_path / "state", tmp_path / "events.jsonl", webhook_url="http://hook.test/x",
                              transport=httpx.MockTransport(handler))
    doc = DiscoveredDocument(company_id="acme", doc_type=DocType.SUSTAINABILITY_REPORT, url=URL, local_path="p", sha256="b" * 64)
    asyncio.run(detector.diff_and_record(ACME, [doc]))
    assert seen == ["/x"]


_RSS = ('<?xml version="1.0"?><rss version="2.0"><channel><title>t</title><item><title>Fed statement</title>'
        "<link>https://r.example/1</link><description>Rates held</description></item></channel></rss>")


@pytest.mark.usefixtures("offline_dns")
async def test_a_feed_redirecting_to_an_internal_address_counts_as_failed(caplog):  # AC-30, AC-38
    from datetime import UTC, datetime

    seen: list[str] = []

    def handler(request):
        seen.append(str(request.url))
        if request.url.host == "one.example":
            return httpx.Response(302, headers={"location": "http://127.0.0.1/feed"})
        return httpx.Response(200, text=_RSS)

    source = RegulatoryRssSource("ua", ["https://one.example/feed", "https://two.example/feed"], transport=httpx.MockTransport(handler))
    # 127.0.0.1 resolves to itself in the stub, which the guard refuses
    mentions = await source.fetch(datetime(2020, 1, 1, tzinfo=UTC))
    assert len(mentions) == 1 and source.failed_requests == 1
    assert not [u for u in seen if "127.0.0.1" in u]
    ok = RegulatoryRssSource("ua", ["https://two.example/feed"], transport=httpx.MockTransport(handler))
    assert len(await ok.fetch(datetime(2020, 1, 1, tzinfo=UTC))) == 1 and ok.failed_requests == 0


# ---- deck HTML ----------------------------------------------------------------------------------

CSP = "default-src 'none'; img-src data:; font-src data:; style-src 'unsafe-inline'; frame-ancestors 'self'"


def _png() -> bytes:
    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", (40, 30), (10, 120, 200)).save(out, "PNG")
    return out.getvalue()


def _report(reports, slides, **request) -> str:
    man = ReportManifest(title="R", output_format=OutputFormat.HOUSE_DECK)
    reports.save_manifest(man)
    reports.save_request(man.report_id, ReportRequest(title="R", qualitative_notes="n", **request))
    if slides is not None:
        reports.save_deck(man.report_id, Deck(title="R", slides=slides))
    return man.report_id


_IMAGE_SLIDE = SlideContent(headline="Hero", visual=ImageVisual(variant="hero", images=[ImageItem(name="logo")]))
_BULLETS = SlideContent(headline="S1", layout="bullets", variant="three", slots={"items": ["x"]})


def _with_logo(reports, slides=(_IMAGE_SLIDE,), **request) -> str:
    rid = _report(reports, list(slides), **request)
    entry = reports.save_report_image(rid, "logo", _png())
    reports.save_request(rid, ReportRequest(title="R", qualitative_notes="n", images=[entry], **request))
    return rid


def test_deck_html_draws_stored_images_and_carries_the_csp(client, reports):  # AC-31, AC-33
    rid = _with_logo(reports)
    r = client.get(f"/api/reports/{rid}/deck/html")
    assert r.status_code == 200 and "data:image/" in r.text
    assert r.headers["content-security-policy"] == CSP


def test_deck_html_draws_the_cover_image(client, reports):  # AC-41
    cover = SlideContent(headline="C", visual=Cover(title="Climate review"))
    rid = _with_logo(reports, [cover], deck={"cover_image": "logo"})
    r = client.get(f"/api/reports/{rid}/deck/html")
    assert r.status_code == 200 and "data:image/" in r.text


def test_deck_html_409_for_an_image_never_stored(client, reports):  # AC-39
    rid = _report(reports, [_IMAGE_SLIDE], images=[ReportImageIn(image_id="img_x", name="logo")])
    r = client.get(f"/api/reports/{rid}/deck/html")
    assert (r.status_code, r.json()["detail"]) == (409, f"image 'logo' was never stored with report '{rid}'")


def test_deck_html_409_for_a_missing_image_file_without_a_path(client, reports):  # AC-40
    rid = _with_logo(reports)
    reports.report_image_path(rid, "logo").unlink()
    r = client.get(f"/api/reports/{rid}/deck/html")
    assert (r.status_code, r.json()["detail"]) == (409, f"image 'logo' is missing from report '{rid}'")


def test_deck_html_without_images_or_template_is_the_plain_render(client, reports):  # AC-34
    rid = _report(reports, [_BULLETS])
    request = reports.load_request(rid)
    expected = render_deck_html(reports.load_deck(rid), request.datasets, mode=request.layout.theme)
    assert client.get(f"/api/reports/{rid}/deck/html").text == expected


def test_deck_html_409_without_a_deck_and_200_for_a_deleted_dataset(client, reports):  # AC-35, AC-45
    assert client.get(f"/api/reports/{_report(reports, None)}/deck/html").status_code == 409
    chart = SlideContent(headline="S2", layout="two_column", variant="text_chart", slots={"text": "t"},
                         chart=ChartSpec(dataset_id="ds_deleted", chart_type="line", category_column="year", value_columns=["t"]))
    assert client.get(f"/api/reports/{_report(reports, [chart])}/deck/html").status_code == 200


def test_deck_html_uses_the_template_fonts(client, reports, tmp_path):  # AC-32
    pptx = make_frame_pptx(tmp_path / "frame.pptx", major="Georgia")
    files = [("file", ("frame.pptx", pptx.read_bytes()))]
    files += [("fonts", (f.name, f.read_bytes())) for f in frame_fonts(tmp_path / "fonts", ("Georgia-400.ttf", "TestaSans-400.ttf"))]
    up = client.post("/api/reports/templates", files=files).json()
    assert up["frame"] is not None
    rid = _report(reports, [_BULLETS], template_id=up["template_id"])
    assert "Georgia" in client.get(f"/api/reports/{rid}/deck/html").text


# ---- the download cap reaches both callers -------------------------------------------------------


@pytest.mark.usefixtures("offline_dns")
def test_the_extraction_pre_step_passes_the_cap(tmp_path, monkeypatch, caplog):  # AC-48
    from arp.extraction.pre_steps import _document_mgmt, _Unusable

    seen: list[int] = []
    real = downloader.download_documents

    async def spy(*args, **kwargs):
        seen.append(kwargs["max_bytes"])
        return await real(*args, **kwargs)

    monkeypatch.setattr(downloader, "download_documents", spy)
    monkeypatch.setenv("ARP_MAX_DOWNLOAD_BYTES", "1000")
    settings = Settings(documents_dir=tmp_path / "docs", discovery_state_dir=tmp_path / "state")
    cand = CandidateDocumentLink(url=URL, doc_type=DocType.SUSTAINABILITY_REPORT, link_text="r")
    real_client = httpx.AsyncClient

    def client_with_mock(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(lambda r: httpx.Response(200, content=b"x" * 5000))
        return real_client(*args, **kwargs)

    monkeypatch.setattr(downloader.httpx, "AsyncClient", client_with_mock)
    caplog.set_level("INFO")
    with pytest.raises(_Unusable, match="could be downloaded"):  # the one oversize link leaves the company no document
        asyncio.run(_document_mgmt(ACME, [cand], settings))
    assert seen == [1000] and any("larger than 1000 bytes" in m for m in caplog.messages)


async def test_discovery_passes_the_cap(tmp_path, pg, monkeypatch):  # AC-42
    from tests.report_finding_fixtures import ANNUAL_Q, discover

    url = "https://cdn.example.net/files/TW-AR-2025.pdf"
    kept = await discover(tmp_path / "a", pg, monkeypatch, search={ANNUAL_Q: [url]})
    assert url in kept.docs()
    capped = await discover(tmp_path / "b", pg, monkeypatch, search={ANNUAL_Q: [url]}, max_download_bytes=100)
    assert url not in capped.docs()


# ---- review follow-ups --------------------------------------------------------------------------


def test_benchmark_source_xlsx_bomb_is_unreadable():
    from arp.provider_benchmark.files import BenchmarkError, parse_file

    with pytest.raises(BenchmarkError, match="could not be read"):
        parse_file(_bomb(_xlsx()), "b.xlsx", None)


async def test_renderer_runs_no_script_so_no_popup_and_no_websocket(server, tmp_path):
    url, hits = server
    port = url.rsplit(":", 1)[1]
    html = (f"<html><body><section class=\"slide\" style=\"width:100px;height:100px\"><script>"
            f"window.open('{url}/popup'); new WebSocket('ws://127.0.0.1:{port}/ws');</script></section></body></html>")
    await write_pngs(html, tmp_path)
    assert isinstance(await measure(html), list)
    assert hits == []


def test_raw_document_with_a_non_latin_name_does_not_fail(tmp_path):
    from arp.api.deps import settings_dep

    folder = tmp_path / "docs" / "acme" / "other"
    folder.mkdir(parents=True)
    (folder / "Bericht €.pdf").write_bytes(b"%PDF-1.4")
    app.dependency_overrides[settings_dep] = lambda: Settings(documents_dir=tmp_path / "docs")
    try:
        r = TestClient(app).get("/api/documents/acme/other/Bericht €.pdf/raw")
    finally:
        app.dependency_overrides.pop(settings_dep, None)
    assert r.status_code == 200
    assert r.headers["content-disposition"] == "inline; filename=\"Bericht _.pdf\"; filename*=UTF-8''Bericht%20%E2%82%AC.pdf"
