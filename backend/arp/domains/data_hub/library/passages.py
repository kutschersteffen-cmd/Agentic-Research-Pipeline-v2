"""The passages of a Data Library search: the places in the reports themselves that hold the words."""

from __future__ import annotations

import re
from html import unescape
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from arp.db import models as m
from arp.domains.data_hub.library.document import page_texts
from arp.domains.data_hub.library.hidden import hidden_ids
from arp.domains.data_hub.library.search import names_of
from arp.retrieval.section_search import SearchSectionsRequest, search_sections
from arp.storage.document_store import DocumentContentStore

MAX_PASSAGES = 10
CANDIDATES = 50  # read more than are shown, then those with most of the typed words come first
_DECIMAL = re.compile(r"\d[.,]\d")
_CUT_SIGN = re.compile(r"^(amp|lt|gt);\s*")  # a passage can start inside a sign stored as `&amp;`
PAGE_START_CHARS = 40  # enough of a page's first words to recognise where it starts inside a passage


class LibraryPassage(BaseModel):
    doc_id: str
    document: str
    company: str
    page: int
    text: str


def _index_query(q: str) -> str:
    """`q` as the index can answer it. The index search reads 10.6 as the word 10 and would then leave out the very sentence that
    says 10.6: such a figure is left to the order, and searched as a phrase when there is nothing else."""
    if '"' in q:
        return q
    without = [w for w in q.split() if not _DECIMAL.search(w)]
    return " ".join(without) if without else f'"{q}"'


def _held(text: str, words: list[str]) -> int:
    """How many of the words the text holds; a figure only as a whole one, so that 3 is not found in 13% or 2030."""
    lowered = text.lower()
    return sum(bool(re.search(rf"(?<![\w.,]){re.escape(w)}(?!\d|[.,]\d)", lowered)) if w[0].isdigit() else w in lowered for w in words)


def part_on_one_page(text: str, first_page: int, pages: list[str], words: list[str]) -> tuple[int, str]:
    """(page, text) of the part of an indexed passage that holds most of the words. A passage starts on `first_page` and may
    run on over the next pages, while a person opens one page and looks for the text there."""
    flat, parts, begin, page = " ".join(text.split()), [], 0, first_page
    for number in range(first_page + 1, len(pages) + 1):
        start = " ".join(pages[number - 1].split())[:PAGE_START_CHARS]
        at = flat.find(start, begin) if start else -1
        if start and at < 0:
            break
        if start:
            parts.append((page, flat[begin:at].strip()))
            begin, page = at, number
    parts.append((page, flat[begin:]))
    return max(parts, key=lambda part: _held(part[1], words))  # the first of equals


def passages(session: Session, store: DocumentContentStore, q: str, *, company: UUID | None) -> list[LibraryPassage]:
    """The best passages of the visible documents that hold the words of `q`, those with most of them first."""
    words = [w for raw in q.lower().split() if (w := raw.strip(".,;:!?()\"'"))]
    hits = search_sections(SearchSectionsRequest(query=_index_query(q), company_ids=[str(company)] if company else None, limit=CANDIDATES),
                           without_docs=hidden_ids()).hits
    hits = sorted(hits, key=lambda h: _held(h.text, words), reverse=True)[:MAX_PASSAGES]
    found = {d.doc_id: d for d in session.scalars(select(m.Document).where(m.Document.doc_id.in_({h.doc_id for h in hits})))}
    names = names_of(session, (d.company_id for d in found.values()))
    pages = {doc_id: page_texts(session, store, row) for doc_id, row in found.items()}
    out = []
    for h in hits:
        if row := found.get(h.doc_id):
            page, text = part_on_one_page(unescape(_CUT_SIGN.sub("", h.text)), h.page, pages[h.doc_id], words)
            out.append(LibraryPassage(doc_id=h.doc_id, document=row.title, company=names[row.company_id], page=page, text=text))
    return out
