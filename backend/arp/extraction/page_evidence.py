"""Whole pages as evidence (`evidence_reading` "pages"): the search still ranks passages, the model reads the pages they
stand on, each as text and image. Quotes are checked against the page's text, as a passage's are against the passage."""

from __future__ import annotations

import logging
import re
from functools import lru_cache
from pathlib import Path

from pydantic import Field

from arp.config import Settings
from arp.ingestion.outline import page_starts
from arp.ingestion.pdf_page import render_page
from arp.schemas.common import DocumentChunk, SourceDocument

logger = logging.getLogger(__name__)

PASSAGES_PER_PAGE = 4  # passages the search is asked for per page wanted: several of them often share a page
MAX_PASSAGES = 50
MAX_PICTURE_PAGES = 6  # per document and object type
SPARSE_CHARS = 300  # of text on a page: a heading and a footnote
PICTURE_SHARE = 0.2  # of the page's area
CHART_STROKES = 100
FIGURE_PAGES = 10  # per document
MAX_UNITS = 5  # units on a page beyond which more of them say nothing new
MIN_NUMBERS = 3  # on a page worth reading
MAX_WORDED_PAGES = 60  # per document; only an annual report has more pages with units, words and numbers
_FIGURE = re.compile(r"\d[\d.,]{2,}")
_NUMBER = re.compile(r"\d[\d.,]*")
_UNIT = re.compile(r"CO2|CO₂|tonnes|avoided|\b[kMG]Wh?\b|TWh|[€$£]|\b(?:EUR|USD|GBP)\b|million|\bmn\b", re.I)


class PageChunk(DocumentChunk):
    """One page of a document as an evidence block; `image` is set only for the prompt (`with_images`)."""

    image: bytes | None = Field(default=None, exclude=True, repr=False)
    passage_ids: list[str] = Field(default_factory=list, exclude=True)  # the ranked passages that stand on it, best first

    @property
    def index_ids(self) -> list[str]:
        return self.passage_ids


def passages_wanted(settings: Settings) -> int:
    """Never fewer than a run with passages asks for: documents without pages keep theirs."""
    return max(settings.evidence_max_chunks, min(MAX_PASSAGES, PASSAGES_PER_PAGE * settings.evidence_max_pages))


def ranked_pages(passages: list[DocumentChunk], documents: list[SourceDocument], settings: Settings) -> list[DocumentChunk]:
    """The first `evidence_max_pages` pages in the order of their best passage, then the passages of documents without
    pages that are among the first `evidence_max_chunks` of the ranking."""
    by_id = {d.doc_id: d for d in documents}
    pages: dict[tuple[str, int], PageChunk] = {}
    unpaged: list[DocumentChunk] = []
    for rank, passage in enumerate(passages):
        doc = by_id[passage.doc_id]
        if not doc.page_breaks:
            if rank < settings.evidence_max_chunks:
                unpaged.append(passage)
        elif passage.page:
            key = doc.doc_id, passage.page
            if key not in pages and len(pages) < settings.evidence_max_pages:
                pages[key] = _page(doc, passage.page)
            if key in pages:
                pages[key].passage_ids.append(passage.chunk_id)
    return [*pages.values(), *unpaged]


def _page(doc: SourceDocument, page: int) -> PageChunk:
    bounds = [0, *page_starts(doc), len(doc.full_text)]
    start, end = bounds[page - 1], bounds[page]
    return PageChunk(
        chunk_id=f"page:{doc.doc_id}:{page}", doc_id=doc.doc_id, company_id=doc.company_id, doc_type=doc.doc_type,
        page=page, page_start=page, page_end=page, text=doc.full_text[start:end], char_start=start, char_end=end)


def with_wide_reading(found: list[DocumentChunk], documents: list[SourceDocument]) -> list[DocumentChunk]:
    """`found` plus the pages a search by words misses: the page before and after each page found, since a table often runs on
    or stands beside the text that names it, and the pages of each document with the most figures."""
    taken = {(c.doc_id, c.page) for c in found if isinstance(c, PageChunk)}
    extra = []
    for doc in documents:
        near = {p + step for doc_id, p in taken if doc_id == doc.doc_id for step in (-1, 1)}
        if near:
            extra += [_page(doc, p) for p in sorted(near | _figure_pages(doc)) if (doc.doc_id, p) not in taken and 1 <= p <= len(page_starts(doc)) + 1]
    return [*found, *extra]


def with_worded_pages(found: list[DocumentChunk], documents: list[SourceDocument], units: list[str], words: list[str]) -> list[DocumentChunk]:
    """`found` plus every page that prints one of the units, one of the words and some numbers. No search has to rank such a
    page high, so a table under an unusual title is read as well."""
    taken = {(c.doc_id, c.page) for c in found if isinstance(c, PageChunk)}
    pages = ((doc, page) for doc in documents for page in worded_pages(_page_texts(doc), units, words))
    return [*found, *(_page(doc, page) for doc, page in pages if (doc.doc_id, page) not in taken)]


def worded_pages(texts: list[str], units: list[str], words: list[str]) -> list[int]:
    """The numbers of those pages, in order; of a long document the ones with the most figures, units and different words."""
    word = _any_of(words, whole=False)
    weight: dict[int, tuple[int, int]] = {}
    for page, text in enumerate(texts, 1):
        figures = _figures_with_units(text, tuple(units))
        if figures is not None and (said := {m.casefold() for m in word.findall(text)}):
            weight[page] = figures, len(said)

    def behind(page: int) -> int:  # how many pages have more figures and units, and how many more words
        return sum(sum(other[i] > weight[page][i] for other in weight.values()) for i in (0, 1))

    return sorted(sorted(weight, key=behind)[:MAX_WORDED_PAGES])


@lru_cache(maxsize=4096)  # the calibration tries many words on the same pages
def _figures_with_units(text: str, units: tuple[str, ...]) -> int | None:
    """How much a page has to read: its figures times its units; None for a page without a unit or with hardly a number."""
    printed = len(_any_of(units, whole=True).findall(text))
    if not printed or len(_NUMBER.findall(text)) < MIN_NUMBERS:
        return None
    return len(_FIGURE.findall(text)) * min(MAX_UNITS, printed)


def _any_of(terms: list[str], *, whole: bool) -> re.Pattern:
    """A unit counts inside a longer one (tCO2 in ktCO2e), unless it has two letters; a word counts by its beginning."""
    def pattern(term: str) -> str:
        short = whole and len(term) < 3
        start = r"(?<![^\W\d_])" if term[0].isalpha() and (short or not whole) else ""
        return start + re.escape(term) + (r"(?![^\W\d_])" if short and term[-1].isalpha() else "")

    return re.compile("|".join(map(pattern, terms)), re.IGNORECASE)


def _page_texts(doc: SourceDocument) -> list[str]:
    bounds = [0, *page_starts(doc), len(doc.full_text)]
    return [doc.full_text[start:end] for start, end in zip(bounds, bounds[1:], strict=False)]


def page_text(doc: SourceDocument, page: int) -> str:
    """What the parser read on the 1-indexed page; empty without pages."""
    texts = _page_texts(doc) if doc.page_breaks else []
    return texts[page - 1] if 1 <= page <= len(texts) else ""


def _figure_pages(doc: SourceDocument) -> set[int]:
    bounds = [0, *page_starts(doc), len(doc.full_text)]
    texts = {p: doc.full_text[bounds[p - 1]:bounds[p]] for p in range(1, len(bounds))}
    weight = {p: len(_FIGURE.findall(t)) * min(MAX_UNITS, len(_UNIT.findall(t))) for p, t in texts.items()}
    return set(sorted((p for p in weight if weight[p]), key=lambda p: -weight[p])[:FIGURE_PAGES])


def with_picture_pages(found: list[DocumentChunk], documents: list[SourceDocument]) -> list[DocumentChunk]:
    """`found` plus the pages whose content is a picture or a drawing: they hold too little text for any search to find
    them, so the `MAX_PICTURE_PAGES` of each document that stand nearest to a page found are read as images. Blocking."""
    taken: dict[str, list[int]] = {}
    for c in found:
        if isinstance(c, PageChunk):
            taken.setdefault(c.doc_id, []).append(c.page)
    extra = []
    for doc in documents:
        near = taken.get(doc.doc_id, [])
        pages = [p for p in _picture_pages(doc) if p not in near] if near else []
        extra += [_page(doc, p) for p in sorted(pages, key=lambda p: min(abs(p - n) for n in near))[:MAX_PICTURE_PAGES]]
    return [*found, *extra]


def _picture_pages(doc: SourceDocument) -> list[int]:
    """The pages after the cover with little text of their own and a large picture, or a chart drawn in many strokes."""
    bounds = [0, *page_starts(doc), len(doc.full_text)]
    sparse = [p for p in range(2, len(bounds)) if len(doc.full_text[bounds[p - 1]:bounds[p]].strip()) < SPARSE_CHARS]
    path = doc.local_path
    if not sparse or not path or not path.lower().endswith(".pdf") or not Path(path).is_file():
        return []
    try:
        import pymupdf

        with pymupdf.open(path) as pdf:
            return [p for p in sparse if p <= len(pdf) and _is_picture(pdf[p - 1])]
    except Exception:  # noqa: BLE001 -- without the extra or with a broken file the search's pages are all there is
        logger.warning("the picture pages of %s are not known", path, exc_info=True)
        return []


def _is_picture(page) -> bool:
    shown = sum(abs((x1 - x0) * (y1 - y0)) for x0, y0, x1, y1 in (i["bbox"] for i in page.get_image_info()))
    return shown >= PICTURE_SHARE * abs(page.rect.width * page.rect.height) or len(page.get_drawings()) >= CHART_STROKES


def with_images(evidence: list[DocumentChunk], documents: list[SourceDocument]) -> list[DocumentChunk]:
    """The evidence as a prompt shows it: pages by document and page number, each with its image, then the passages.
    Evidence without pages comes back unchanged. Blocking: renders the pages."""
    paths = {d.doc_id: d.local_path for d in documents}
    order = {doc_id: i for i, doc_id in enumerate(dict.fromkeys(c.doc_id for c in evidence))}
    pages = sorted((c for c in evidence if isinstance(c, PageChunk)), key=lambda c: (order[c.doc_id], c.page))
    # shortcut: fields that share a page render it again (about 0.1 s); keep the last pages if that shows in a run's time
    return [*(c.model_copy(update={"image": _render(paths.get(c.doc_id), c.page)}) for c in pages),
            *(c for c in evidence if not isinstance(c, PageChunk))]


def _render(path: str | None, page: int) -> bytes | None:
    if not path or not path.lower().endswith(".pdf") or not Path(path).is_file():
        return None
    try:
        return render_page(path, page)
    except Exception:  # noqa: BLE001 -- a page that does not render is read as text only
        logger.warning("page %d of %s does not render, sending its text only", page, path, exc_info=True)
        return None


def image_option(evidence: list[DocumentChunk]) -> dict[str, list[bytes]]:
    """The `images` argument of the model call that shows this evidence, in the order `format_evidence` numbers them;
    empty when no block has an image."""
    images = [c.image for c in evidence if isinstance(c, PageChunk) and c.image]
    return {"images": images} if images else {}
