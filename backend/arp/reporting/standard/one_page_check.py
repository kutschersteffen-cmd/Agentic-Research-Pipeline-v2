"""The release check of a one-page file (spec engagement-case-studies, slice 2): the finished file is read back and compared with
the sheets it was made from, so a page that shows a figure that is not in the data is never sent.

`check(data, fmt, sheets, contents)` returns every miss. It reads each page's text, finds every piece of the page's sheet in it,
refuses any number the sheet does not hold, and estimates (Word, PowerPoint) or measures (PDF) whether every slot fits.
The sums and changes of the `contents` are checked with the total check of `release_check`."""

from __future__ import annotations

import io
import re

from arp.reporting.standard import one_page_docx, one_page_pdf, one_page_pptx
from arp.reporting.standard.content import ReportContent
from arp.reporting.standard.one_page import BODY, Sheet, height_of, slot_paragraphs
from arp.reporting.standard.release_check import Miss, _squash, _totals

_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
_PDF_FIELDS = ("title", "author", "subject", "keywords")  # not the dates and the producer, which hold digits
_PAGE_BREAK = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}br"


def _properties(core) -> list[str]:
    return [str(v) for v in (core.title, core.author, core.subject, core.keywords, core.comments) if v]


def pages_of(data: bytes, fmt: str) -> tuple[list[str], list[str]]:
    """The text of each page, and the text outside the pages (document properties, speaker notes)."""
    if fmt == "pptx":
        from pptx import Presentation

        prs = Presentation(io.BytesIO(data))
        pages = ["\n".join(sh.text_frame.text for sh in slide.shapes if sh.has_text_frame) for slide in prs.slides]
        notes = [s.notes_slide.notes_text_frame.text for s in prs.slides if s.has_notes_slide]
        return pages, [*notes, *_properties(prs.core_properties)]
    if fmt == "docx":
        from docx import Document
        from docx.table import Table
        from docx.text.paragraph import Paragraph

        doc = Document(io.BytesIO(data))
        pages: list[list[str]] = [[]]
        for child in doc.element.body.iterchildren():
            if child.tag.endswith("}p"):
                paragraph = Paragraph(child, doc)
                pages[-1].append(paragraph.text)
                if any(br.get(f"{_PAGE_BREAK[:-2]}type") == "page" for br in child.iter(_PAGE_BREAK)):
                    pages.append([])
            elif child.tag.endswith("}tbl"):
                pages[-1] += [c.text for row in Table(child, doc).rows for c in row.cells]
        return ["\n".join(p) for p in pages], _properties(doc.core_properties)
    import pymupdf

    with pymupdf.open(stream=data, filetype="pdf") as pdf:
        return [page.get_text() for page in pdf], [v for k in _PDF_FIELDS if (v := pdf.metadata.get(k))]


def _digits(texts: list[str]) -> set[str]:
    return {run for t in texts for run in _NUMBER.findall(t)}


def _fits(fmt: str, sheets: list[Sheet]) -> list[Miss]:
    out: list[Miss] = []
    if fmt == "pdf":
        return [Miss("PDF", slot, "", "cut off") for slot in one_page_pdf.overflow(sheets)]
    for n, sheet in enumerate(sheets, 1):
        if sheet.kind != "case":
            continue
        slots = slot_paragraphs(sheet)
        if fmt == "pptx":
            for name, (_, _, w, h) in one_page_pptx.SLOTS.items():
                if height_of(slots[name], w, BODY) > h:
                    out.append(Miss(f"slide {n}", name, "", "cut off"))
        else:
            for names in (one_page_docx.LEFT_SLOTS, one_page_docx.RIGHT_SLOTS):
                if sum(height_of(slots[x], one_page_docx.COLUMN_WIDTH, BODY) + 8 for x in names) > one_page_docx.COLUMN_HEIGHT:
                    out.append(Miss(f"page {n}", names[0], "", "cut off"))
    return out


def check(data: bytes, fmt: str, sheets: list[Sheet], contents: list[ReportContent]) -> list[Miss]:
    pages, outside = pages_of(data, fmt)
    where = "slide" if fmt == "pptx" else "page"
    if len(pages) != len(sheets):
        return [Miss("file", f"{len(pages)} {where}s", f"{len(sheets)} {where}s", "different")]
    misses = [m for content in contents for m in _totals(content)]
    for n, (sheet, text) in enumerate(zip(sheets, pages, strict=True), 1):
        squashed = _squash(text)
        misses += [Miss(f"{where} {n}", "", piece, "missing") for piece in sheet.pieces() if _squash(piece) not in squashed]
        allowed = _digits(sheet.pieces())
        misses += [Miss(f"{where} {n}", run, "", "not in data") for run in sorted(_digits([text]) - allowed)]
    allowed_everywhere = _digits([p for s in sheets for p in s.pieces()])
    misses += [Miss("file properties", run, "", "not in data") for run in sorted(_digits(outside) - allowed_everywhere)]
    return misses + _fits(fmt, sheets)
