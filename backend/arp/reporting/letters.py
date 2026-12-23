"""Letters as files (spec `engagement-desk`, slice 6): Word or PDF, each letter from a new page. ARP sends none of them."""

from __future__ import annotations

import io
from dataclasses import dataclass
from datetime import date
from html import escape
from typing import Literal

from docx import Document

from arp.reporting.browser import print_a4_pdfs
from arp.reporting.house_style import load_tokens
from arp.reporting.standard.blocks import clean

LetterFormat = Literal["docx", "pdf"]

_CSS = """
@page { size: A4; margin: 25mm }
body { margin: 0; font: 10.5pt/1.5 %(font)s; color: %(ink)s; overflow-wrap: anywhere }
section + section { break-before: page }
h1 { margin: 10mm 0 5mm; font-size: 12pt; font-weight: 600 }
p { margin: 0 0 3mm; white-space: pre-line }
"""


@dataclass(frozen=True)
class Letter:
    company: str
    recipient: str | None
    day: str  # as it is printed
    subject: str
    text: str  # paragraphs are divided by an empty line
    draft: bool  # not approved yet, and the file says so


def long_day(day: date) -> str:
    return f"{day.day} {day:%B %Y}"


def _head(letter: Letter) -> list[str]:
    return [*(["Draft"] if letter.draft else []), "\n".join(filter(None, (letter.recipient, letter.company))), letter.day]


def _paragraphs(text: str) -> list[str]:
    return [clean(part.strip()) for part in text.split("\n\n") if part.strip()]


def _docx(letters: list[Letter]) -> bytes:
    doc = Document()
    for n, letter in enumerate(letters):
        if n:
            doc.add_page_break()
        for line in _head(letter):
            doc.add_paragraph(clean(line))
        doc.add_heading(clean(letter.subject), level=1)
        for paragraph in _paragraphs(letter.text):
            doc.add_paragraph(paragraph)
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def _html(letters: list[Letter]) -> str:
    tokens = load_tokens()
    css = _CSS % {"font": tokens.fonts.body, "ink": tokens.colors("light").ink}
    sections = "".join(
        f"<section>{''.join(f'<p>{escape(clean(line))}</p>' for line in _head(letter))}<h1>{escape(clean(letter.subject))}</h1>"
        f"{''.join(f'<p>{escape(p)}</p>' for p in _paragraphs(letter.text))}</section>"
        for letter in letters)
    return f"<!DOCTYPE html><html><head><meta charset='utf-8'><style>{css}</style></head><body>{sections}</body></html>"


def letter_files(files: list[list[Letter]], fmt: LetterFormat) -> list[bytes]:
    """One file per list of letters. Call from a worker thread: the browser runs in its own event loop."""
    if fmt == "docx":
        return [_docx(letters) for letters in files]
    return print_a4_pdfs([_html(letters) for letters in files])
