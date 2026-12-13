"""Spec parser-routing: the `tables` routing preset, route counts in the parse report and the bench, model download retries."""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

import pymupdf
import pytest
import requests
from typer.testing import CliRunner

from arp import compute_client
from arp.argus_bench import bench
from arp.cli import app
from arp.config import Settings, get_settings
from arp.ingestion.local_files import _remote_parser_version, parse_file_with_report, parser_version
from arp.ingestion.pdf_router import (
    FAST_READER_VERSION,
    checkpoint_config_hash,
    classify_pdf_page,
    extract_fast_pages,
    preset_config,
)
from tests.test_hybrid_pdf_parser import _install_stub_docling

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
import jupyter_models  # noqa: E402

runner = CliRunner()
PROSE = [f"The committee reviews governance and supplier engagement topic number {n} each quarter." for n in range(12)]


@pytest.fixture(autouse=True)
def _reset_settings_cache():
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _write(page, lines: list[list[tuple[float, str]]], top: float = 60.0, step: float = 14.0) -> None:
    for i, words in enumerate(lines):
        for x, word in words:
            page.insert_text((x, top + i * step), word, fontname="cour", fontsize=11)


def _number_line(label="Revenue") -> list[tuple[float, str]]:
    return [(72, label), (200, "1,234"), (400, "5,678")]


def _prose(n: int = 12) -> list[list[tuple[float, str]]]:
    return [[(72, line)] for line in PROSE[:n]]


def _page(lines) -> pymupdf.Page:
    doc = pymupdf.open()
    page = doc.new_page()
    _write(page, lines)
    return page


def _route(page, preset="tables"):
    return classify_pdf_page(page, preset_config(preset))


def test_three_number_lines_make_a_table_page():  # AC-1
    r = _route(_page([_number_line() for _ in range(3)]))
    assert (r.route, r.numeric_rows) == ("table_heavy", 3)


def test_two_number_lines_among_prose_stay_text():  # AC-2
    r = _route(_page([_number_line(), _number_line(), *_prose()]))
    assert (r.route, r.numeric_rows) == ("text_only", 2)


def test_drawn_lines_alone_are_no_table_in_tables_but_are_in_high_recall():  # AC-3
    doc = pymupdf.open()
    page = doc.new_page()
    _write(page, _prose(30), step=10.0)
    for i in range(40):
        page.draw_line((50, 20 + i * 4), (550, 20 + i * 4))
    assert (_route(page).route, _route(page, "high_recall").route) == ("text_only", "table_heavy")


def test_six_rows_of_widely_spaced_words_are_a_table_page():  # AC-4
    lines = []
    for i in range(6):
        x, words = 72.0, []
        for w in (f"alpha{'x' * i}", "beta", "gamma"):
            words.append((x, w))
            x += pymupdf.get_text_length(w, fontname="cour", fontsize=11) + 40
        lines.append(words)
    r = _route(_page(lines))
    assert (r.route, r.numeric_rows) == ("table_heavy", 0)


def test_defaults_keep_the_switch_off_and_the_parser_version(monkeypatch):  # AC-6
    for name in ("ARP_PDF_HYBRID_ROUTING_ENABLED", "ARP_PDF_HYBRID_PRESET"):
        monkeypatch.delenv(name, raising=False)
    s = Settings()
    assert (s.pdf_hybrid_preset, s.pdf_hybrid_routing_enabled) == ("high_recall", False)
    assert parser_version() == _remote_parser_version()


def test_the_tables_preset_is_part_of_the_parser_version(monkeypatch):  # AC-7
    monkeypatch.setenv("ARP_PDF_HYBRID_ROUTING_ENABLED", "true")
    monkeypatch.setenv("ARP_PDF_HYBRID_PRESET", "tables")
    assert "|hybrid=tables|tf=" in parser_version()


def _four_page_pdf(path: Path, tmp_path: Path) -> Path:
    """Prose, a number table, a blank page and a grayscale scan."""
    doc = pymupdf.open()
    _write(doc.new_page(), _prose())
    _write(doc.new_page(), [_number_line() for _ in range(3)])
    doc.new_page()
    scan = doc.new_page()
    pix = pymupdf.Pixmap(pymupdf.csGRAY, pymupdf.IRect(0, 0, 40, 60), False)
    pix.set_rect(pix.irect, (235,))
    scan.insert_image(scan.rect, pixmap=pix)
    doc.save(path)
    return path


def _hybrid(monkeypatch, tmp_path, *, on=True):
    _install_stub_docling(monkeypatch)
    monkeypatch.setenv("ARP_PDF_HYBRID_ROUTING_ENABLED", "true" if on else "false")
    monkeypatch.setenv("ARP_PDF_HYBRID_PRESET", "tables")
    monkeypatch.setenv("ARP_DOCLING_PAGE_CHECKPOINT_DIR", str(tmp_path / "cp"))
    get_settings.cache_clear()


def test_the_parse_report_counts_pages_per_route_and_keeps_one_page_break_per_page(monkeypatch, tmp_path):  # AC-8, AC-15
    _hybrid(monkeypatch, tmp_path)
    text, page_breaks, _, report = parse_file_with_report(_four_page_pdf(tmp_path / "r.pdf", tmp_path))
    routing = report["routing"]
    assert [routing[k] for k in ("text_only", "table_heavy", "scanned", "empty", "docling_pages")] == [1, 1, 1, 1, 2]
    assert len(page_breaks) == 4 and page_breaks[0] == 0 and page_breaks == sorted(set(page_breaks))
    assert text[page_breaks[1]:].startswith("Revenue") or "Revenue" in text[page_breaks[1]:page_breaks[2]]


@pytest.fixture
def pdf_set(pg, tmp_path, monkeypatch):
    monkeypatch.setenv("ARP_HYBRID_RETRIEVAL_ENABLED", "false")
    monkeypatch.setenv("ARP_RERANK_ENABLED", "false")
    monkeypatch.setattr(bench, "_warm_parser", lambda: None)
    monkeypatch.setattr(bench, "_warm_embedder", lambda: None)
    docs = tmp_path / "set" / "documents" / "acme"
    docs.mkdir(parents=True)
    _four_page_pdf(docs / "report.pdf", tmp_path)
    cases = tmp_path / "set" / "cases.json"
    cases.write_text(json.dumps([{
        "case_id": "c1", "schema_id": "transition_plan_indicators", "field_id": "tp_a_headline_1", "company_id": "acme",
        "document": "report.pdf", "gold": [{"span_text": PROSE[0]}]}]))
    return cases


def _bench(cases, tmp_path):
    out = tmp_path / "r.json"
    result = runner.invoke(app, ["argus", "bench", "--cases", str(cases), "--out", str(out)])
    assert result.exit_code == 0, result.output
    return result.stdout, json.loads(out.read_text())[0]


def test_bench_reports_the_pages_sent_to_docling(pdf_set, monkeypatch, tmp_path):  # AC-9
    _hybrid(monkeypatch, tmp_path)
    stdout, report = _bench(pdf_set, tmp_path)
    assert report["routing"] == {"text_only": 1, "table_heavy": 1, "scanned": 1, "empty": 1, "docling_pages": 2}
    assert ", 2/4 pages to Docling" in stdout


def test_bench_without_the_hybrid_parse_has_no_routing(pdf_set, monkeypatch, tmp_path):  # AC-10
    _hybrid(monkeypatch, tmp_path, on=False)
    stdout, report = _bench(pdf_set, tmp_path)
    assert report["routing"] is None and "pages to Docling" not in stdout


class _Status(Exception):
    def __init__(self, code: int) -> None:
        super().__init__(f"HTTP {code}\nsecond line")
        self.response = requests.Response()
        self.response.status_code = code


@pytest.mark.parametrize(("failures", "code", "waits", "calls", "ok"), [
    (2, 429, [2, 4], 3, True),
    (99, 404, [], 1, False),
    (99, 503, [2, 4, 8, 16], 5, False),
])
def test_fetch_retries_only_rate_limits_and_server_errors(monkeypatch, capsys, failures, code, waits, calls, ok):  # AC-11, 12, 14
    seen, slept = [], []

    def load(key, *, offline):
        seen.append(key)
        if len(seen) <= failures:
            raise _Status(code)

    monkeypatch.setattr(jupyter_models, "load", load)
    monkeypatch.setattr(jupyter_models.time, "sleep", slept.append)
    monkeypatch.setenv("ARP_LAUNCH_MODELS", "embed")
    assert jupyter_models.main("fetch") == (0 if ok else 1)
    assert (slept, len(seen)) == (waits, calls)
    assert capsys.readouterr().out.strip() == ("ok model cache embed" if ok else f"FAIL model cache embed: HTTP {code}")


def test_a_hybrid_parse_key_names_the_parse_service_only_while_it_answers(monkeypatch, tmp_path):
    key = tmp_path / "key.json"
    key.write_text("{}")
    monkeypatch.setenv("ARP_PDF_HYBRID_ROUTING_ENABLED", "true")
    local = parser_version()
    monkeypatch.setenv("ARP_COMPUTE_PARSE_URL", "https://parse.test")
    monkeypatch.setenv("ARP_COMPUTE_BUCKET", "b")
    monkeypatch.setenv("ARP_COMPUTE_CREDENTIALS_FILE", str(key))
    get_settings.cache_clear()
    assert parser_version() == f"{local}|compute=https://parse.test" and "|hybrid=" in local
    monkeypatch.setattr(compute_client, "_cooldown_until", {})
    compute_client._fail("parse", "503")  # the service failed during a parse: the local hybrid parse is what got stored
    assert parser_version() == local
    monkeypatch.setattr(compute_client, "_cooldown_until", {})
    monkeypatch.setenv("ARP_PDF_HYBRID_ROUTING_ENABLED", "false")
    get_settings.cache_clear()
    assert parser_version() == _remote_parser_version()  # the default key does not change for a service user


def test_a_docling_upgrade_orphans_the_page_checkpoints():
    assert checkpoint_config_hash("tables", "fast", False, "docling=2.140.0") != checkpoint_config_hash(
        "tables", "fast", False, "docling=2.141.0")


def test_fast_reader_text_has_no_bold_markers_so_a_quote_over_bold_lines_matches():
    doc = pymupdf.open()
    page = doc.new_page()
    for i, line in enumerate(("In allen aktiven Abbaustaetten soll bis 2030", "jeweils 15 % der Flaeche vorbehalten", "sein")):
        page.insert_text((72, 72 + i * 14), line, fontname="cobo", fontsize=11)  # Courier-Bold
    pdf = Path(tempfile.mkdtemp()) / "bold.pdf"
    doc.save(pdf)
    text = extract_fast_pages(pdf, [1])[1]
    assert "**" not in text and "In allen aktiven Abbaustaetten soll bis 2030\njeweils 15 % der Flaeche vorbehalten\nsein" in text


def test_the_fast_reader_version_is_part_of_the_hybrid_parser_version(monkeypatch):
    monkeypatch.setenv("ARP_PDF_HYBRID_ROUTING_ENABLED", "true")
    assert f"|fast={FAST_READER_VERSION}" in parser_version()


def test_a_lone_bold_line_becomes_a_heading_and_underline_tags_go():
    from arp.ingestion.pdf_router import _clean_fast_text

    text = "**Maßnahmen**\n\nBody <u>text</u> here.\n\n**one bold**\n**block of two**\n\n**Last heading**"
    assert _clean_fast_text(text) == "## Maßnahmen\n\nBody text here.\n\none bold\nblock of two\n\n## Last heading"
