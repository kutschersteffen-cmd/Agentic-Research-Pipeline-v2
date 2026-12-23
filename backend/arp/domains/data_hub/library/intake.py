"""Adding a document to the Data Library: check the file, propose company, kind and year from its first pages, store and
register it, and read it as a job. A file ARP cannot read is refused before anything is stored."""

from __future__ import annotations

import hashlib
import logging
import re
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path, PurePosixPath
from typing import Literal
from urllib.parse import unquote, urlsplit
from uuid import UUID

import httpx
from pydantic import BaseModel
from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from arp.config import Settings
from arp.core.safe_path import UnsafeIdentifierError, safe_filename, safe_id
from arp.db import models as m
from arp.db.companies import lookup, normalise_identifier, universe_key
from arp.db.doc_identity import family_id_for, published_at_for, reporting_year
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.session import require_dsn, transaction
from arp.ingestion.intake import TEXT_CHECK_PAGES, IntakeState, check_intake
from arp.ingestion.local_files import cached_parse, page_progress, parse_file_to_text, parse_file_with_report
from arp.job_runtime.jobs import ORPHAN_AFTER_MINUTES, has_active_job
from arp.net_safety import UnsafeURLError, ssrf_guard_request_hook
from arp.retrieval.index import drop_document, index_rows
from arp.schemas.common import DocType
from arp.storage.document_store import DocumentContentStore, derive_doc_id

log = logging.getLogger(__name__)

SUFFIXES = (".pdf", ".docx", ".xlsx", ".html", ".htm")
ALREADY_HERE = "Same file is already here"
READ_STOPPED = "Reading stopped. Add the file again."
NOT_READ = "ARP could not read this file. If other files fail too, the reader of this installation needs repair."
READS = "data_hub_document_reads"
JOB = "library_read"
FIRST_CHARS = 6000
FETCH_TIMEOUT_S = 60.0
_SUFFIX_OF = {"application/pdf": ".pdf", "text/html": ".html", "application/xhtml+xml": ".html",
              "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
              "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx"}
_REASONS = {"password protected": "This file is protected with a password.", "no text layer": "This file is a scan without readable text.",
            "empty": "This file is empty.", "truncated": "This file is damaged or not complete.",
            "corrupt archive": "This file is damaged or not complete."}
_KIND_WORDS: list[tuple[DocType, str]] = [  # the first that the title or the first pages hold
    (DocType.ANNUAL_REPORT_10K, r"form 10-k\b|\b10-k\b"), (DocType.PROXY_DEF14A, r"def 14a|proxy statement"),
    (DocType.TRANSITION_PLAN, r"transition plan"),
    (DocType.SUSTAINABILITY_REPORT, r"(sustainability|esg|climate|non-?financial) (report|statement)"),
    (DocType.EARNINGS_TRANSCRIPT, r"earnings call|call transcript"), (DocType.INVESTOR_PRESENTATION, r"investor presentation|capital markets day"),
    (DocType.ANNUAL_REPORT, r"annual report|integrated report"),
]


class RefusedFile(Exception):
    """The file cannot be added; the message is the sentence the person reads."""


class ExistingDocument(BaseModel):
    doc_id: str
    title: str


class DocumentCheck(BaseModel):
    """What the first pages say. `problem` set: the file cannot be added, and why."""

    name: str
    size: int
    problem: str | None = None
    existing: ExistingDocument | None = None
    company_id: str | None = None  # None: the person chooses
    company: str | None = None
    kind: DocType | None = None
    year: int | None = None


class DocumentReading(BaseModel):
    doc_id: str
    title: str
    status: Literal["reading", "ready", "failed"]
    pages: int | None = None  # None: not counted yet, or a file without pages
    pages_read: int = 0
    error: str | None = None


class _Record(DocumentReading):
    """The stored reading: `added_file` is the file this upload created, which goes again when it cannot be read."""

    added_file: str | None = None


class _Ended(Exception):
    """The reading was given up while its thread still worked (the job ran out of time)."""


@dataclass(frozen=True)
class Incoming:
    name: str
    data: bytes

    @property
    def content_key(self) -> str:
        return hashlib.sha256(self.data).hexdigest()


# --- getting the file ----------------------------------------------------------------------------------------------


async def fetch(url: str, settings: Settings, *, transport: httpx.AsyncBaseTransport | None = None) -> Incoming:
    """The file behind a web address, at most `max_upload_bytes`. The guard refuses addresses inside our own network."""
    body = bytearray()
    try:
        async with (httpx.AsyncClient(timeout=FETCH_TIMEOUT_S, follow_redirects=True, transport=transport,
                                      event_hooks={"request": [ssrf_guard_request_hook]}) as client,
                    client.stream("GET", url) as response):
            if not response.is_success:
                raise RefusedFile(f"The web address answered with error {response.status_code}.")
            async for chunk in response.aiter_bytes():
                body += chunk
                if len(body) > settings.max_upload_bytes:
                    raise RefusedFile(_too_large(settings))
    except UnsafeURLError as exc:
        raise RefusedFile("This web address cannot be used.") from exc
    except (httpx.HTTPError, httpx.InvalidURL) as exc:
        raise RefusedFile("The web address could not be opened.") from exc
    return Incoming(_name_of(url, response.headers.get("content-type", "")), bytes(body))


def _name_of(url: str, content_type: str) -> str:
    parts = urlsplit(url)
    name = re.sub(r'[\x00-\x1f\x7f"/\\]', "", unquote(PurePosixPath(parts.path).name)).lstrip(".") or parts.hostname or "document"
    suffix = _SUFFIX_OF.get(content_type.split(";")[0].strip().lower())
    return name if suffix is None or name.lower().endswith((suffix, ".htm" if suffix == ".html" else suffix)) else name + suffix


def _too_large(settings: Settings) -> str:
    return f"This file is larger than {settings.max_upload_bytes // 1_000_000} MB."


# --- checking it ---------------------------------------------------------------------------------------------------


def _refuse_unreadable(file: Incoming, settings: Settings) -> str:
    """The text of the first pages; `RefusedFile` for a file ARP cannot read."""
    suffix = Path(file.name).suffix.lower()
    try:
        safe_filename(file.name)
    except UnsafeIdentifierError as exc:
        raise RefusedFile("This file name cannot be used.") from exc
    if file.name.startswith(".") or suffix not in SUFFIXES:
        raise RefusedFile("Only PDF, Word (.docx), Excel (.xlsx) and HTML files can be added.")
    if len(file.data) > settings.max_upload_bytes:
        raise RefusedFile(_too_large(settings))
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / f"file{suffix}"
        path.write_bytes(file.data)
        result = check_intake(path, file.content_key, seen={})
        if result.state != IntakeState.ACCEPTED:
            raise RefusedFile(_REASONS.get(result.reason, "This file cannot be read."))
        try:
            text = _first_pdf_pages(path) if suffix == ".pdf" else parse_file_to_text(path)[:FIRST_CHARS]
        except Exception as exc:  # noqa: BLE001 - whatever a parser raises, the person reads one sentence
            raise RefusedFile("This file cannot be read.") from exc
    if not text.strip():
        raise RefusedFile("This file holds no text.")
    return text


def _first_pdf_pages(path: Path) -> str:
    from pypdf import PdfReader

    return "\n".join(p.extract_text() or "" for p in PdfReader(path).pages[:TEXT_CHECK_PAGES])


def existing_document(dsn: str, content_key: str) -> ExistingDocument | None:
    with transaction(dsn) as session:
        row = session.scalars(select(m.Document).where(m.Document.content_key == content_key).order_by(m.Document.first_seen_at).limit(1)).first()
        return ExistingDocument(doc_id=row.doc_id, title=row.title) if row else None


def _kind(title: str, head: str) -> DocType | None:
    for place in (re.sub(r"[_-]+", " ", title), title, head):
        found = next((kind for kind, words in _KIND_WORDS if re.search(words, place, re.IGNORECASE)), None)
        if found:
            return found
    return None


def check(file: Incoming, settings: Settings, detect: Callable[[str], tuple[str, str] | None]) -> DocumentCheck:
    """`detect` gives (company key, name) for the one company the text names exactly, by identifier or name."""
    out = DocumentCheck(name=file.name, size=len(file.data))
    try:
        head = _refuse_unreadable(file, settings)
    except RefusedFile as exc:
        return out.model_copy(update={"problem": str(exc)})
    existing = existing_document(require_dsn(settings), file.content_key)
    if existing:
        return out.model_copy(update={"problem": ALREADY_HERE, "existing": existing})
    company_id, company = detect(head) or (None, None)
    return out.model_copy(update={"company_id": company_id, "company": company, "kind": _kind(file.name, head),
                                  "year": reporting_year(file.name, head)})


# --- storing and reading it ----------------------------------------------------------------------------------------


def filing_key(session: Session, company_id: UUID) -> str:
    """The key the company's documents are filed under, safe as a folder name. A company without such a key is filed under its
    central id, which then becomes one of its keys: registering a document under an unknown key would create a new company."""
    key, central = universe_key(session, company_id), str(company_id)
    try:
        safe_id(key)
    except UnsafeIdentifierError:  # a provisional key such as ARP:<id>
        key = central
    if key == central and lookup(session, m.IdScheme.UNIVERSE, central) is None:
        session.add(m.CompanyIdentifier(company_id=company_id, scheme=str(m.IdScheme.UNIVERSE),
                                        value=normalise_identifier(m.IdScheme.UNIVERSE, central)))
    return key


def add(file: Incoming, *, company_key: str, kind: DocType, year: int | None, source_url: str | None, settings: Settings,
        content: DocumentContentStore, store: Callable[[Path, str, str, str, bytes], tuple[Path, str | None]]) -> DocumentReading:
    """Stores the file with the company's others, registers it and records that reading starts; the caller queues the job.
    `RefusedFile` for an unreadable file and for bytes ARP already has (`store` is Argus's `store_upload`)."""
    dsn = require_dsn(settings)
    _refuse_unreadable(file, settings)
    with transaction(dsn) as session:  # two people adding the same file at once: the second finds the first's row
        session.execute(text("SELECT pg_advisory_xact_lock(hashtext('library_add'), hashtext(:key))"), {"key": file.content_key})
        if existing_document(dsn, file.content_key):
            raise RefusedFile(ALREADY_HERE)
        path, duplicate = store(settings.documents_dir, company_key, kind.value, file.name, file.data)
        reading = _Record(doc_id=derive_doc_id(company_key, kind.value, file.content_key), title=file.name, status="reading",
                          added_file=None if duplicate else str(path))
        _save(dsn, reading)  # before the document: if adding breaks off below, `sweep` still finds what to take out again
        try:
            doc_id = content.register_document(
                doc_id=reading.doc_id, company_id=company_key, doc_type=kind.value, content_key=file.content_key, title=file.name,
                local_path=str(path), source_url=source_url)
            if doc_id != reading.doc_id:  # the id was taken: the document got a fresh one
                JsonDocumentRepo(dsn, READS).delete(reading.doc_id)
                reading = reading.model_copy(update={"doc_id": doc_id})
                _save(dsn, reading)
            _set_identity(content, doc_id, company_key, kind, year, path)
        except Exception:
            fail(dsn, reading.doc_id, READ_STOPPED)
            raise
    return reading


def _set_identity(content: DocumentContentStore, doc_id: str, company_key: str, kind: DocType, year: int | None, path: Path) -> None:
    """The reporting year the person confirmed decides the document's family; without one it is a family of its own."""
    family = family_id_for(company_key, kind.value, year) if year else f"fam_{doc_id[4:]}"
    before = [d for d in content.list_family(family) if d.doc_id != doc_id]
    content.set_identity(doc_id, family_id=family, version=max((d.version or 1 for d in before), default=0) + 1,
                         supersedes=before[-1].doc_id if before else None, published_at=published_at_for(path, None),
                         confidence=1.0 if year else 0.3, needs_review=False)


def _save(dsn: str, reading: _Record) -> None:
    JsonDocumentRepo(dsn, READS).put(reading.doc_id, {**reading.model_dump(), "at": datetime.now(UTC).isoformat()})


def reading_of(dsn: str, doc_id: str) -> _Record | None:
    record = JsonDocumentRepo(dsn, READS).get(doc_id)
    return _Record.model_validate(record) if record else None


def _still_reading(dsn: str, doc_id: str) -> None:
    now = reading_of(dsn, doc_id)
    if now is None or now.status != "reading":
        raise _Ended


def read(doc_id: str, settings: Settings, content: DocumentContentStore) -> None:
    """The job: parse, index for the search, `ready`. A document that turns out unreadable is taken out again; any other error
    (database, embeddings) also ends the reading, with a reason that does not blame the file."""
    dsn = require_dsn(settings)
    reading = reading_of(dsn, doc_id)
    with transaction(dsn) as session:
        row = session.get(m.Document, doc_id)
        if row is not None:
            session.expunge(row)  # read below, outside the transaction
    if row is None or reading is None or reading.status != "reading":
        return
    try:
        pages = _parse(row, reading, settings, content, dsn)
        _still_reading(dsn, doc_id)
        index_rows(settings, content, [row], embed=settings.evidence_profile != "fulltext")
        _still_reading(dsn, doc_id)
    except _Ended:
        _leave_the_index(dsn, doc_id)
        return
    except RefusedFile as exc:
        fail(dsn, doc_id, str(exc))
        return
    except Exception:  # noqa: BLE001 - nobody awaits the job: the record says what happened
        log.exception("Reading library document %s stopped", doc_id)
        fail(dsn, doc_id, READ_STOPPED)
        _leave_the_index(dsn, doc_id)  # `fail` does nothing when the reading was given up before
        return
    _save(dsn, reading.model_copy(update={"status": "ready", "pages": pages or None, "pages_read": pages}))


def _parse(row: m.Document, reading: _Record, settings: Settings, content: DocumentContentStore, dsn: str) -> int:
    """Parses the file into the content store and returns its number of pages."""
    try:
        with page_progress(_progress(dsn, reading)):
            parsed = cached_parse(content, Path(row.local_path), lambda path: parse_file_with_report(path, settings=settings), settings)
    except (_Ended, SQLAlchemyError):
        raise
    except Exception as exc:  # noqa: BLE001 - the first pages were read before, so the file or the installed reader can be at fault
        log.exception("Library document %s cannot be read", row.doc_id)
        raise RefusedFile(NOT_READ) from exc
    if not parsed.full_text.strip():
        raise RefusedFile("This file holds no text.")
    return len(parsed.page_breaks)


def _progress(dsn: str, reading: _Record) -> Callable[[int, int], None]:
    """Writes the pages read so far, at most once a second."""
    last = 0.0

    def report(done: int, total: int) -> None:
        nonlocal last
        if time.monotonic() - last >= 1:
            last = time.monotonic()
            _still_reading(dsn, reading.doc_id)
            _save(dsn, reading.model_copy(update={"pages": total, "pages_read": done}))

    return report


def _leave_the_index(dsn: str, doc_id: str) -> None:
    """A document that was taken out while its thread still worked: what the thread indexed since goes too."""
    with transaction(dsn) as session:
        if session.get(m.Document, doc_id) is None:
            drop_document(session, doc_id)


def fail(dsn: str, doc_id: str, reason: str) -> None:
    """Reading ended without a text: the reason stays, the document that was just added goes. One that a run already took
    a value from stays."""
    reading = reading_of(dsn, doc_id)
    if reading is None or reading.status != "reading":
        return
    _save(dsn, reading.model_copy(update={"status": "failed", "error": reason}))
    d = m.Document
    quoted = select(m.ValueCitation.id).where(m.ValueCitation.doc_id == doc_id).exists()
    followed = select(func.count()).select_from(d).where(d.supersedes == doc_id).scalar_subquery()
    with transaction(dsn) as session:
        session.execute(delete(d).where(d.doc_id == doc_id, ~quoted, followed == 0))
        kept = session.get(d, doc_id) is not None
        if not kept:
            drop_document(session, doc_id)
    if reading.added_file and not kept:
        Path(reading.added_file).unlink(missing_ok=True)


def sweep(dsn: str) -> int:
    """Readings that no job is working on any more (a lost worker): failed."""
    old, ended = datetime.now(UTC) - timedelta(minutes=ORPHAN_AFTER_MINUTES), 0
    for doc_id, record in JsonDocumentRepo(dsn, READS).list_items(status="reading"):
        if datetime.fromisoformat(record["at"]) < old and not has_active_job(dsn, JOB, "doc_id", doc_id):
            fail(dsn, doc_id, READ_STOPPED)
            ended += 1
    return ended
