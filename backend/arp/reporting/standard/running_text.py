"""A report that is mostly text (`ReportContent.running_text`): an A4 PDF whose text runs on over the pages, and the text
divided so that it fits the slides of the shared deck. Nothing is cut in either."""

from __future__ import annotations

from base64 import b64encode
from collections.abc import Iterator
from dataclasses import replace
from html import escape
from math import ceil
from textwrap import wrap

from arp.reporting.browser import print_a4_pdf
from arp.reporting.house_style import load_tokens
from arp.reporting.standard.blocks import Block, blocks, clean, grid, shown
from arp.reporting.standard.content import Quoted, ReportContent, Section, Sentence, sentence_text
from arp.reporting.standard.deck import SENTENCES_PER_SLIDE, _px
from arp.reporting.standard.release_check import Miss, _logical, _squash

# Measured on the bullets slide of the house layout: ten lines fit, a line is 1200 px by the generous widths of `_px`.
_LINE_PX, _LINES = 1200, 10
_PIECE = 600  # characters of one bullet: at most eight lines, also in capitals
_HEADLINE = 60  # characters of a headline, also in capitals

_CSS = """
@page { size: A4; margin: 20mm }
body { margin: 0; font: 10pt/1.45 %(font)s; color: %(ink)s; overflow-wrap: anywhere }
h1 { margin: 0 0 1.5mm; font-size: 20pt; line-height: 1.2; font-weight: 600 }
h2 { margin: 7mm 0 1.5mm; font-size: 12pt; font-weight: 600; break-after: avoid }
h3 { margin: 3.5mm 0 1mm; font-size: 10pt; font-weight: 600; break-after: avoid }
p { margin: 0 0 1.5mm }
table { width: 100%%; border-collapse: collapse; font-size: 8.5pt }
thead { display: table-row-group } /* said once, as in the other files, not again on every page */
td, th { padding: 1mm 2mm 1mm 0; border-bottom: .2mm solid %(line)s; text-align: left; vertical-align: top; overflow-wrap: break-word }
tr { break-inside: avoid }
th { font-weight: 600 }
img { display: block; max-width: 100%%; margin: 0 0 1.5mm; break-inside: avoid }
thead, thead tr, p:has(+ img), p:has(+ table) { break-after: avoid }
"""
_TAG = {"title": "h1", "heading": "h2", "part": "h3", "text": "p"}


def _html(block: Block) -> str:
    if p := block.picture:
        return f'<img src="data:image/png;base64,{b64encode(p.png).decode()}" alt="{escape(clean(p.text))}" style="width: {p.width}in">'
    if block.kind != "table":
        return f"<{_TAG[block.kind]}>{escape(clean(block.text))}</{_TAG[block.kind]}>"
    head, *rows = [[escape(clean(shown(c))) for c in row] for row in grid(block.table)]
    body = "".join(f"<tr>{''.join(f'<td>{c}</td>' for c in row)}</tr>" for row in rows)
    return f"<table><thead><tr>{''.join(f'<th>{c}</th>' for c in head)}</tr></thead><tbody>{body}</tbody></table>"


def render_pdf(content: ReportContent) -> bytes:
    """Call from a worker thread: the browser runs in its own event loop."""
    tokens = load_tokens()
    colors = tokens.colors("light")
    css = _CSS % {"font": tokens.fonts.body, "ink": colors.ink, "line": colors.neutral}
    return print_a4_pdf(f"<!DOCTYPE html><html><head><meta charset='utf-8'><style>{css}</style></head><body>{''.join(map(_html, blocks(content)))}</body></html>")


def _expected(content: ReportContent) -> Iterator[str]:
    for block in blocks(content):
        yield from [clean(shown(c)) for row in grid(block.table) for c in row] if block.table else [clean(block.text)]


def check_pdf(data: bytes, content: ReportContent) -> list[Miss]:
    """The whole text of the file must be the text of the content, in its order."""
    import pymupdf

    with pymupdf.open(stream=data, filetype="pdf") as pdf:
        found = _squash("".join(_logical(line) for page in pdf for line in page.get_text(sort=False).split("\n")))
    expected = _squash("".join(_expected(content)))
    if found == expected:
        return []
    at = next((i for i, (a, b) in enumerate(zip(found, expected, strict=False)) if a != b), min(len(found), len(expected)))
    return [Miss("text", found[at : at + 40], expected[at : at + 40], "different")]


def _pieces(sentences: tuple[Sentence, ...]) -> Iterator[Sentence]:
    for sentence in sentences:
        text = sentence_text(sentence)
        yield from [sentence] if len(text) <= _PIECE else ((Quoted(piece, "stored text"),) for piece in wrap(text, _PIECE))


def _slides(section: Section) -> Iterator[Section]:
    """The section as sections of one slide each; the table keeps its own slides."""
    heading = section.heading if len(section.heading) <= _HEADLINE else section.heading[: _HEADLINE - 1] + "…"
    page: list[Sentence] = []
    lines = 0
    for sentence in _pieces(section.sentences):
        need = ceil(_px(sentence_text(sentence)) / _LINE_PX)
        if page and (lines + need > _LINES or len(page) == SENTENCES_PER_SLIDE):
            yield Section(heading, tuple(page))
            page, lines = [], 0
        page.append(sentence)
        lines += need
    if page or section.table:
        yield Section(heading, tuple(page), table=section.table)


def for_slides(content: ReportContent) -> ReportContent:
    return replace(content, sections=tuple(s for section in content.sections for s in _slides(section)))
