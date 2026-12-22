"""The release check of a one-page file (spec engagement-case-studies, slice 2): the finished file is read back and compared with
the sheets it was made from, so a page that shows a figure that is not in the data is never sent.

`check(data, fmt, sheets, contents)` returns every miss. The three writers draw a page in one fixed order (`Sheet.drawn`), so the
whole text of each page is compared with the whole text of its sheet: a value in the wrong place, a sign, a unit or a word that
the sheet does not hold is a miss. Slots are estimated (Word, PowerPoint) or measured (PDF) to fit. The sums and changes of the
`contents` are checked with the total check of `release_check`."""

from __future__ import annotations

import io
import re
import zipfile
from functools import cache
from html import unescape

from arp.reporting.standard import one_page_docx, one_page_pdf, one_page_pptx
from arp.reporting.standard.content import ReportContent
from arp.reporting.standard.one_page import Sheet
from arp.reporting.standard.release_check import Miss, _squash, _totals

_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
_PDF_FIELDS = ("title", "author", "subject", "keywords")  # not the dates and the producer, which hold digits
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _properties(core) -> list[str]:
    return [
        str(v)
        for v in (core.title, core.author, core.subject, core.keywords, core.comments, core.category, core.last_modified_by)
        if v
    ]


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

        doc = Document(io.BytesIO(data))
        pages: list[list[str]] = [[]]
        for child in doc.element.body.iterchildren():
            if child.tag.endswith("}p") and child.find(f"{_W}pPr/{_W}pageBreakBefore") is not None:  # a page starts here
                pages.append([])
            # one line per paragraph (a name may start or end one), nested tables included
            pages[-1].append("\n".join("".join(t.text or "" for t in p.iter(f"{_W}t")) for p in child.iter(f"{_W}p")))
        return ["\n".join(p) for p in pages], _properties(doc.core_properties)
    import pymupdf

    with pymupdf.open(stream=data, filetype="pdf") as pdf:
        return [page.get_text() for page in pdf], [v for k in _PDF_FIELDS if (v := pdf.metadata.get(k))]


_TEXT_ATTRIBUTES = re.compile(r'\b(?:descr|title|name|alt|tooltip|text|value|author|initials|lastModifiedBy)="([^"]*)"')


@cache
def _blank(fmt: str) -> dict[str, bytes]:
    """The parts of an empty file of the library (its theme, styles and layouts): their words are the library's, not ours."""
    out = io.BytesIO()
    if fmt == "pptx":
        from pptx import Presentation

        Presentation().save(out)
    else:
        from docx import Document

        Document().save(out)
    with zipfile.ZipFile(out) as package:
        return {name: package.read(name) for name in package.namelist()}


def hidden_text(data: bytes, fmt: str, pages: list[int]) -> str:
    """What a PowerPoint or Word file holds outside the text of its pages: the attributes with text (alt texts, shape names) of the given slides, and every other part (headers, notes, properties). A PDF has only its properties, which `pages_of` reads."""
    if fmt == "pdf":
        return ""
    own = {f"ppt/slides/slide{n + 1}.xml" for n in pages} if fmt == "pptx" else set()
    body = "word/document.xml" if fmt == "docx" else None
    out, blank = [], _blank(fmt)
    with zipfile.ZipFile(io.BytesIO(data)) as package:
        for name in package.namelist():
            if blank.get(name) == package.read(name):
                continue
            is_slide = re.fullmatch(r"ppt/slides/slide\d+\.xml", name) is not None
            if name.endswith((".xml", ".rels")) and name != body and (name in own or not is_slide):
                raw = unescape(package.read(name).decode("utf-8", "replace"))
                out += [
                    *_TEXT_ATTRIBUTES.findall(raw),
                    re.sub(r"<[^>]+>", " ", raw),
                ]  # attributes that hold text, and the text itself
    return "\n".join(out)


def _digits(texts: list[str]) -> set[str]:
    return {run for t in texts for run in _NUMBER.findall(t)}


def _fits(fmt: str, sheets: list[Sheet]) -> list[Miss]:
    if fmt == "pdf":
        return [Miss("PDF", slot, "", "cut off") for slot in one_page_pdf.overflow(sheets)]
    module = one_page_pptx if fmt == "pptx" else one_page_docx
    where = "slide" if fmt == "pptx" else "page"
    return [Miss(f"{where} {n}", slot, "", "cut off") for n, sheet in enumerate(sheets, 1) for slot in module.too_large(sheet)]


def check(data: bytes, fmt: str, sheets: list[Sheet], contents: list[ReportContent]) -> list[Miss]:
    pages, outside = pages_of(data, fmt)
    where = "slide" if fmt == "pptx" else "page"
    if len(pages) != len(sheets):
        return [Miss("file", f"{len(pages)} {where}s", f"{len(sheets)} {where}s", "different")]
    misses = [m for content in contents for m in _totals(content)]
    for n, (sheet, text) in enumerate(zip(sheets, pages, strict=True), 1):
        found, expected = _squash(text), "".join(_squash(t) for t in sheet.drawn())
        if found != expected:
            misses.append(
                Miss(f"{where} {n}", _first_difference(found, expected), _first_difference(expected, found), "different")
            )
    allowed = _digits([p for s in sheets for p in s.drawn()])
    misses += [Miss("file properties", run, "", "not in data") for run in sorted(_digits(outside) - allowed)]
    return misses + _fits(fmt, sheets)


def _first_difference(text: str, other: str, width: int = 40) -> str:
    """`text` from where it stops being the same as `other`, shortened."""
    i = next((k for k, (a, b) in enumerate(zip(text, other, strict=False)) if a != b), min(len(text), len(other)))
    return text[i : i + width]
