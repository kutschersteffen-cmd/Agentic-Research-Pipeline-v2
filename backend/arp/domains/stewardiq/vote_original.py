"""The original SEC filing behind a vote document (spec proxy-desk, slice 1): the stored HTML, made safe to show, with
an anchor per page and the quote of a fact marked. It is never fetched here."""

from __future__ import annotations

import hashlib
import re
from functools import lru_cache
from html import escape, unescape

import lxml.html
from sqlalchemy.orm import Session

from arp.db.postgres_models import VoteDocumentModel, VoteGovernanceFactModel
from arp.domains.stewardiq.vote_store import NotFound
from arp.platform.storage.document_blob_store import LocalBlobStore
from arp.storage.document_store import DocumentContentStore

NOT_STORED = "The original document is not stored"
_DROPPED = ("script", "noscript", "iframe", "frame", "frameset", "object", "embed", "applet", "form", "input", "button", "select",
            "textarea", "link", "meta", "base", "svg", "math", "audio", "video", "source", "template")  # fmt: skip
_BREAK_BEFORE = re.compile(r"break-before\s*:\s*(always|page)", re.I)
_BREAK_AFTER = re.compile(r"break-after\s*:\s*(always|page)", re.I)
_LOADING_CSS = re.compile(r"\b(url|src|image|(-webkit-)?image-set|expression)\s*\([^)]*\)?|@import[^;]*;?", re.I)
_LOADING_ATTRIBUTES = ("srcset", "lowsrc", "dynsrc", "background", "poster", "data", "manifest", "action", "formaction", "ping")
# What still slips through the cleaning loads nothing: the page carries its own policy, wherever it is shown.
_POLICY = "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'; img-src data:\">"
_TAG = re.compile(r"(<[^>]*>)")
_PAGE = '<a data-page=""></a>'


def raw_filing(s: Session, document_id: str, blobs: LocalBlobStore, contents: DocumentContentStore) -> bytes:
    """The stored bytes of a document: under its own hash, or under the hash the document registry names for its URL."""
    doc = s.get(VoteDocumentModel, document_id)
    if doc is None:
        raise NotFound(f"Unknown document {document_id}")
    key = doc.sha256 if blobs.exists(doc.sha256) else _registered_key(doc.source_url, contents)
    if key is None or not blobs.exists(key):
        raise NotFound(NOT_STORED)
    raw = blobs.get(key)
    if b"<html" not in raw[:5000].lower():
        raise NotFound(NOT_STORED)
    return raw


def _registered_key(source_url: str | None, contents: DocumentContentStore) -> str | None:
    """The blob key of an EDGAR filing, by the content key its accession number and file name give."""
    found = re.search(r"/Archives/edgar/data/\d+/(\w+)/([^/?#]+)$", source_url or "")
    if found is None:
        return None
    content_key = hashlib.sha256(f"edgar:{found[1]}/{found[2]}".encode()).hexdigest()
    ref = contents.list_documents_by_content_keys([content_key]).get(content_key)
    return ref.storage_uri.rsplit("/", 1)[-1] if ref and ref.storage_uri else None


def quote_of(s: Session, fact_id: str) -> str | None:
    fact = s.get(VoteGovernanceFactModel, fact_id)
    if fact is None:
        raise NotFound(f"Unknown fact {fact_id}")
    return fact.quote


# --- Making it safe ----------------------------------------------------------------------------------------------


@lru_cache(maxsize=4)  # picking the next fact shows the same filing again
def page_html(raw: bytes) -> tuple[str, int]:
    """The filing without anything that runs or loads something, and its number of pages."""
    root = lxml.html.document_fromstring(raw, parser=lxml.html.HTMLParser(encoding=_encoding(raw)))
    lxml.etree.strip_elements(root, *_DROPPED, with_tail=False)
    lxml.etree.strip_tags(root, lxml.etree.Comment, lxml.etree.ProcessingInstruction)
    for element in list(root.iter()):
        _clean(element)
        _mark_break(element)
    html, pages = _numbered(lxml.html.tostring(root, encoding="unicode", doctype="<!DOCTYPE html>"))
    return re.sub(r"(<html\b[^>]*>(?:\s*<head\b[^>]*>)?)", lambda m: m[1] + _POLICY, html, count=1), pages


def _encoding(raw: bytes) -> str | None:
    """UTF-8 when the bytes are; else what the page declares (None)."""
    try:
        raw.decode("utf-8")
    except UnicodeDecodeError:
        return None
    return "utf-8"


def _quiet_css(css: str) -> str:
    """CSS that loads nothing; escapes go first, since they can spell `url`."""
    return _LOADING_CSS.sub("none", css.replace("\\", ""))


def _clean(element) -> None:
    if element.tag == "style":
        element.text = _quiet_css(element.text or "")
    for name, value in list(element.attrib.items()):
        if name == "style":
            element.set(name, _quiet_css(value))
        elif _runs_or_loads(name, value):
            del element.attrib[name]


def _runs_or_loads(name: str, value: str) -> bool:
    if name.endswith("href"):
        return not value.startswith("#")
    if name == "src":
        return not value.startswith("data:image/")
    return name.startswith("on") or name in _LOADING_ATTRIBUTES


def _mark_break(element) -> None:
    style = element.get("style") or ""
    if element.getparent() is None:
        return
    if _BREAK_BEFORE.search(style):
        element.addprevious(lxml.html.fragment_fromstring(_PAGE))
    if _BREAK_AFTER.search(style):
        marker = lxml.html.fragment_fromstring(_PAGE)
        marker.tail, element.tail = element.tail, None
        element.addnext(marker)


def _numbered(html: str) -> tuple[str, int]:
    """Number the page marks; one with no text since the last (a break after, then a break before) is dropped."""
    out, page, text_seen, in_body, in_style = [], 1, False, False, False
    for part in _TAG.split(html):
        if part == '<a data-page="">':
            if text_seen:
                page, text_seen = page + 1, False
                out.append(f'<a id="page-{page}">')
            else:
                out.append("<a>")
            continue
        out.append(part)
        if part.startswith("<body"):
            in_body = True
            out.append('<a id="page-1"></a>')
        elif part.startswith(("<style", "</style")):
            in_style = part.startswith("<style")
        elif in_body and not in_style and not part.startswith("<") and part.strip():
            text_seen = True
    return "".join(out), page


# --- Marking the quote -------------------------------------------------------------------------------------------


def _solid(text: str) -> str:
    return "".join(text.split())


def with_quote(html: str, quote: str | None) -> str:
    """The first place that reads like `quote`, white space aside, wrapped in `<mark>`; the first mark has the id `quote`."""
    wanted = _solid(quote or "")
    head, body_tag, body = html.partition("<body")
    if not wanted or not body_tag:
        return html
    parts = _TAG.split(body)
    texts = {i: unescape(p) for i, p in enumerate(parts) if i > 0 and p and not p.startswith("<")}
    start = "".join(_solid(t) for t in texts.values()).find(wanted)
    if start < 0:
        return html
    end, position, first = start + len(wanted), 0, True
    for i, text in texts.items():
        length = len(_solid(text))
        a, b = max(start - position, 0), min(end - position, length)
        if a < b:
            parts[i] = _marked(text, a, b, ' id="quote"' if first else "")
            first = False
        position += length
    return head + body_tag + "".join(parts)


def _marked(text: str, a: int, b: int, attribute: str) -> str:
    """`text` with its non-space characters `a` to `b` in a mark."""
    solid = [i for i, char in enumerate(text) if not char.isspace()]
    left, right = solid[a], solid[b - 1] + 1
    return f"{escape(text[:left], False)}<mark{attribute}>{escape(text[left:right], False)}</mark>{escape(text[right:], False)}"
