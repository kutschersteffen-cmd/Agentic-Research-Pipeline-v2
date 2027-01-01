"""The original page behind any citation (`/api/originals/{kind}/{ref}`): a stored file, a web address ARP has read, a barrier
document, a green bond report, a document of a transition project, an RFP reference document, a filing of a shareholder
meeting or a document of the Data Library by its id. `ref` is base64url, since a web address and a file name can hold a slash. ARP shows what it holds and never fetches a
page here."""

from __future__ import annotations

import base64
import binascii
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.responses import HTMLResponse

from arp.api.auth import Principal, current_user
from arp.api.deps import blob_store_dep, settings_dep
from arp.api.inline_file import inline_headers
from arp.api.routers.documents import _filing_key, _safe_document_path
from arp.config import Settings
from arp.core.safe_path import UnsafeIdentifierError, safe_id
from arp.db.models import Document, RfpReferenceDocument
from arp.db.session import require_dsn, transaction
from arp.domains.argus.green_bonds.checking import report_path
from arp.domains.stewardiq import vote_original
from arp.domains.transition import public as transition
from arp.domains.transition.barrier import store as barriers
from arp.ingestion.html_page import with_quote
from arp.ingestion.originals import OriginalPlace, file_of, html_of, kind_of, place_of, stored_original
from arp.ingestion.pdf_page import FULL_SCALE, THUMB_SCALE, find_boxes, render_page
from arp.retrieval.content_store_factory import content_store_for
from arp.schemas.common import DocType

router = APIRouter(prefix="/api/originals", tags=["documents"])

Kind = Literal["file", "web", "barrier", "bond", "research", "rfp", "vote", "library"]
Quote = Annotated[str | None, Query(max_length=4000)]


def _stored_file(settings: Settings, name: str) -> bytes:
    try:
        company, doc_type, filename = name.split("/", 2)
        folder = safe_id(_filing_key(company, settings), label="company_id")
        kind = DocType(doc_type).value
    except (ValueError, UnsafeIdentifierError) as exc:
        raise HTTPException(400, "Not a stored file") from exc
    return _safe_document_path(settings.documents_dir, folder, kind, filename).read_bytes()


def _web(name: str, settings: Settings, blobs) -> bytes | None:
    with transaction(require_dsn(settings)) as session:
        return stored_original(session, name, blobs)


def _barrier(name: str, _: Settings, blobs) -> bytes | None:
    found = barriers.document(int(name), blobs) if name.isdecimal() else None
    return found[1] if found else None


def _bond(name: str, settings: Settings, _) -> bytes | None:
    path = report_path(settings.documents_dir / "green-bonds", name)
    return path.read_bytes() if path else None


def _research(name: str, _settings: Settings, _blobs) -> bytes | None:
    project, _, doc_id = name.partition("/")
    return transition.document(project, doc_id)[0]


def _rfp(name: str, settings: Settings, blobs) -> bytes | None:
    with transaction(require_dsn(settings)) as session:
        found = session.get(RfpReferenceDocument, int(name)) if name.isdecimal() else None
        return blobs.get(found.content_key) if found and blobs.exists(found.content_key) else None


def _vote(name: str, settings: Settings, blobs) -> bytes | None:
    try:
        with transaction(require_dsn(settings)) as session:
            return vote_original.raw_filing(session, name, blobs, content_store_for(settings))
    except vote_original.NotFound:
        return None


def _library(name: str, settings: Settings, blobs) -> bytes | None:
    with transaction(require_dsn(settings)) as session:
        found = session.get(Document, name)
        return file_of(found, blobs) if found else None


_READERS = {"file": lambda name, settings, _: _stored_file(settings, name), "web": _web, "barrier": _barrier, "bond": _bond, "research": _research, "rfp": _rfp, "vote": _vote, "library": _library}


def _original(kind: Kind, ref: str, settings: Settings = Depends(settings_dep), blobs=Depends(blob_store_dep), user: Principal = Depends(current_user)) -> bytes:
    if kind == "bond" and "holdings_reader" not in user.roles:
        raise HTTPException(403, "Requires role 'holdings_reader'")  # as on every green bond page: a report shows what a portfolio holds
    try:
        name = base64.urlsafe_b64decode(ref + "=" * (-len(ref) % 4)).decode()
    except (binascii.Error, UnicodeDecodeError, ValueError) as exc:
        raise HTTPException(400, "Not a reference to a document") from exc
    data = _READERS[kind](name, settings, blobs)
    if data is None:
        raise HTTPException(404, "ARP does not hold this document")
    return data


Original = Annotated[bytes, Depends(_original)]


def _pdf(data: Original) -> bytes:
    if kind_of(data) != "pdf":
        raise HTTPException(400, "Not a PDF")
    return data


Pdf = Annotated[bytes, Depends(_pdf)]


@router.get("/{kind}/{ref}/place")
def get_place(data: Original, q: Quote = None, page: Annotated[int | None, Query(ge=1)] = None) -> OriginalPlace:
    """What the original is and which page to open: the one the quote `q` stands on, else the cited `page`."""
    return place_of(data, q, page)


@router.get("/{kind}/{ref}/html", response_class=HTMLResponse)
def get_html(data: Original, q: Quote = None) -> Response:
    """An HTML original with an anchor per page (`page-<n>`) and the quote marked (`quote`); nothing in it runs or loads."""
    if kind_of(data) != "html":
        raise HTTPException(400, "Not an HTML document")
    return HTMLResponse(with_quote(html_of(data)[0], q), headers=inline_headers("text/html"))


@router.get("/{kind}/{ref}/pages/{page}", response_class=Response)
def get_page(data: Pdf, page: int, size: Literal["full", "thumb"] = "full") -> Response:
    """One page of a PDF original as a PNG. A stored page never changes, so the browser may keep it for a day."""
    png = render_page(data, page, THUMB_SCALE if size == "thumb" else FULL_SCALE)
    if png is None:
        raise HTTPException(404, "Page not found")
    return Response(png, media_type="image/png", headers={"Cache-Control": "private, max-age=86400"})


@router.get("/{kind}/{ref}/pages/{page}/boxes")
def get_boxes(data: Pdf, page: int, q: str = Query(min_length=1, max_length=4000)) -> dict:
    """Where `q` sits on the page, as fractions of the page size."""
    return {"boxes": find_boxes(data, page, q)}
