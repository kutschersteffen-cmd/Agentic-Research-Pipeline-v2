import time

import pytest
import trafilatura

from arp.ingestion.html_text import _BEFORE_MARK, extract_html_text

_PARA = "Capital expenditures for the steel mills segment were reviewed by the board during the year."


def _filing(pages: int) -> str:
    body = "".join(
        '<div style="position:relative">' +"".join(f"<div><span>Page {i}: {_PARA}</span></div>" for _ in range(6)) + "</div>"
        for i in range(pages)
    )
    return f"<html><body>{body}</body></html>"


def test_a_large_document_cut_to_its_cover_falls_back_to_the_full_text(monkeypatch):
    # Filing-agent 10-Ks wrap each printed page in its own block; trafilatura then keeps only the cover page.
    monkeypatch.setattr(trafilatura, "extract", lambda *a, **k: "FORM 10-K Nucor Corporation cover page")
    text = extract_html_text(_filing(pages=150))
    assert "Page 149:" in text
    assert len(text.split()) > 10_000


def test_a_short_web_page_keeps_trafilaturas_main_content(monkeypatch):
    # On ordinary pages trafilatura is right to drop navigation, even when that removes most of the words.
    page = "<html><body><nav>" + "Home About Investors Careers " * 200 + "</nav><p>" + _PARA + "</p></body></html>"
    monkeypatch.setattr(trafilatura, "extract", lambda *a, **k: _PARA)
    assert extract_html_text(page) == _PARA


def test_a_document_trafilatura_reads_in_full_is_unchanged():
    raw = _filing(pages=60)
    assert extract_html_text(raw) == trafilatura.extract(raw, favor_recall=True)


def test_a_document_trafilatura_declines_falls_back_to_the_full_text(monkeypatch):
    monkeypatch.setattr(trafilatura, "extract", lambda *a, **k: None)
    assert "Page 0:" in extract_html_text(_filing(pages=2))


@pytest.mark.parametrize("ixbrl", ["", ' xmlns:ix="http://www.xbrl.org/2013/inlineXBRL"'])  # an SEC filing, or any web page
@pytest.mark.parametrize("line,expected", [
    ("A penalty of USD 100<sup>114</sup> per tonne", "USD 100  114 per tonne"),
    ("A penalty of USD 100 <sup>114</sup> per tonne", "USD 100   114 per tonne"),
    ("World total <sup>7</sup>3,700 tonnes", "World total 7  3,700 tonnes"),
    ("A penalty of USD 100&#160;<sup>114</sup> per tonne", "USD 100   114 per tonne"),
    ("A penalty of USD 100<!-- note --><sup>114</sup> per tonne", "USD 100  114 per tonne"),
    ('Notes due <b>June 2029</b><span style="font-size:6.5pt;position:relative;top:-3.5pt">1</span>, unsecured', "June 2029  1, unsecured"),
    ('Notes due June 2029<span style="font-size:6pt;vertical-align:super">1</span>, unsecured', "June 2029  1, unsecured"),
    ("Sold 100<b>200</b> units at 5 m<sup>3</sup> each", "Sold 100200 units at 5 m3 each"),  # nothing raised beside a number
])
def test_a_raised_digit_never_joins_the_number_beside_it(ixbrl, line, expected):
    text = extract_html_text(f"<html{ixbrl}><body>{f'<p>{_PARA}</p>' * 5}<p>{line}</p></body></html>")
    assert expected in text.replace("\u00a0", " ")
    assert "100\u00a0114" not in text  # the number check reads that as one number


def test_the_full_text_fallback_keeps_marks_apart_too(monkeypatch):
    monkeypatch.setattr(trafilatura, "extract", lambda *a, **k: None)
    text = extract_html_text("<html><body><p>USD 100<sup>114</sup> per tonne</p></body></html>")
    assert "100114" not in text and "\ufffc" not in text


def test_a_page_of_unclosed_tags_is_read_in_time():
    page = "<html><body><p>" + "1<b " * 20_000 + "</p></body></html>"  # 23 s with a pattern that runs past the next "<"
    start = time.perf_counter()
    assert _BEFORE_MARK.sub("", page) == page
    assert time.perf_counter() - start < 2
