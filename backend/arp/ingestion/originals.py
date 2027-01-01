"""The stored original of a document, whatever names it: its web address, or its bytes. Nothing is fetched here."""

from __future__ import annotations

import hashlib
import re
from html import escape
from pathlib import Path
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from arp.db.models import Document
from arp.ingestion.html_page import page_html, with_quote
from arp.ingestion.pdf_page import find_page, page_count
from arp.platform.storage.document_blob_store import LocalBlobStore

_NOT_TEXT = re.compile(rb"[\x00-\x08\x0e-\x1f]")
_EDGAR_FILE = re.compile(r"/Archives/edgar/data/\d+/(\w+)/([^/?#]+)$")


class OriginalPlace(BaseModel):
    """Which page of the original to open. `other` is a file without pages to show, such as an Excel file or a locked PDF."""

    kind: Literal["pdf", "html", "other"]
    page: int | None = None
    pages: int | None = None
    found: bool = False


def edgar_content_key(url: str) -> str | None:
    """The content key of an EDGAR filing, from the accession number and the file name in its address."""
    found = _EDGAR_FILE.search(url.split("#")[0].replace("/ix?doc=", ""))
    return hashlib.sha256(f"edgar:{found[1]}/{found[2]}".encode()).hexdigest() if found else None


def stored_original(session: Session, url: str, blobs: LocalBlobStore) -> bytes | None:
    """The bytes of the newest document registered for a web address; None when ARP does not hold them."""
    address = url.split("#")[0]
    names = [Document.source_url == address]
    if key := edgar_content_key(address):
        names.append(Document.content_key == key)
    rows = session.scalars(select(Document).where(or_(*names)).order_by(Document.last_seen_at.desc())).all()
    return next((data for doc in rows if (data := file_of(doc, blobs)) is not None), None)


def file_of(doc: Document, blobs: LocalBlobStore) -> bytes | None:
    """The bytes of a registered document; None when ARP does not hold them."""
    for blob in ((doc.storage_uri or "").rsplit("/", 1)[-1], doc.content_key):
        if re.fullmatch(r"[0-9a-f]{64}", blob) and blobs.exists(blob):
            return blobs.get(blob)
    return Path(doc.local_path).read_bytes() if doc.local_path and Path(doc.local_path).is_file() else None


def kind_of(data: bytes) -> Literal["pdf", "html", "other"]:
    head = data[:5000].lstrip()
    if head.startswith(b"%PDF"):
        return "pdf"
    return "other" if _NOT_TEXT.search(head) else "html"


def html_of(data: bytes) -> tuple[str, int]:
    """An HTML original, or a plain text one set as a page, and its number of pages."""
    if b"<html" not in data[:5000].lower():
        data = f"<html><body><pre style='white-space:pre-wrap'>{escape(data.decode(errors='replace'))}</pre></body></html>".encode()
    return page_html(data)


def place_of(data: bytes, quote: str | None, cited: int | None) -> OriginalPlace:
    """The page to open: where the quote stands, else the cited page, else the first."""
    kind = kind_of(data)
    if kind == "html":
        html, pages = html_of(data)
        return OriginalPlace(kind=kind, pages=pages, found=bool(quote) and with_quote(html, quote) != html)
    if kind == "other":
        return OriginalPlace(kind=kind)
    from pypdfium2 import PdfiumError  # docling's own PDF backend, an extra

    try:
        pages = page_count(data)
    except PdfiumError:  # damaged, or locked with a password
        return OriginalPlace(kind="other")
    at = find_page(data, quote, cited) if quote else None
    fallback = cited if cited is not None and 1 <= cited <= pages else 1
    return OriginalPlace(kind=kind, page=at or fallback, pages=pages, found=at is not None)
