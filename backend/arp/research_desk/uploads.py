"""Research Desk uploads (spec desk-uploads-ledger, slice 1): a report dropped into a chat is stored, read in the
background, matched to a registry company by its identifiers or name, and indexed for that chat only. An unsaved
upload is deleted after `retention_desk_uploads_days`; saving it to a company is the router's job (it files the
bytes with `arp.argus.documents.store_upload`, which this package may not import) and `mark_saved` here."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import io
import logging
import re
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

from sqlalchemy import delete, exists, func, select, text, update
from sqlalchemy.orm import defer

from arp.config import Settings, get_settings
from arp.db import models as m
from arp.db.companies import universe_key
from arp.db.postgres_models import ChunkEmbeddingModel, DocumentChunkModel, DocumentIndexStateModel, DocumentSectionModel
from arp.db.session import transaction
from arp.ingestion.intake import IntakeState, check_intake
from arp.ingestion.local_files import parse_file_to_text_with_pages, parser_version
from arp.job_runtime.jobs import ORPHAN_AFTER_MINUTES, no_job_names
from arp.retrieval.index import index_documents
from arp.retrieval.sections import CHAT_ONLY_PREFIX
from arp.schemas.common import DocType, SourceDocument

log = logging.getLogger(__name__)

MAX_UPLOADS = 20
SUFFIXES = (".pdf", ".docx", ".xlsx")
DOC_PREFIX = "desk_upload_"  # the index key of an upload; its company key is CHAT_ONLY_PREFIX + the chat id
MAX_STEM_CHARS = 120  # a longer file name would fail on the file system
READ_SLOTS = 2  # uploads read at once per process, so a batch of 20 cannot starve the turns
DETECT_PAGES, DETECT_CHARS = 3, 6000
MIN_NAME_CHARS = 4
_LEI = re.compile(r"\b[A-Z0-9]{18}[0-9]{2}\b")
_ISIN = re.compile(r"\b[A-Z]{2}[A-Z0-9]{9}[0-9]\b")
_READERS = ThreadPoolExecutor(READ_SLOTS, thread_name_prefix="desk-upload")  # its size is the cap; the rest wait in `reading`
# A read cannot be cancelled: after a job timeout or a lost lease it runs on in its slot (its writes are refused) until it ends.


class UploadError(Exception):
    """A refusal the router answers with `status` and `detail`."""

    def __init__(self, status: int, detail: str) -> None:
        super().__init__(detail)
        self.status, self.detail = status, detail


def last_part(filename: str) -> str:
    return filename.replace("\\", "/").rsplit("/", 1)[-1]


def check_file(filename: str, data: bytes, max_bytes: int) -> None:
    """Refuses a file by name, size and content, in the order of the spec; the chat's upload count is checked later."""
    name = last_part(filename)
    if name.startswith("."):
        raise UploadError(400, "File names cannot start with a dot.")
    suffix = Path(name).suffix.lower()
    if suffix not in SUFFIXES:
        raise UploadError(415, "Only PDF, Word (.docx) or Excel (.xlsx) files can be uploaded.")
    if len(data) > max_bytes:
        raise UploadError(413, f"File is larger than the {max_bytes // 1_000_000} MB upload limit.")
    if not data:
        raise UploadError(400, "The file is empty.")
    looks_right = data.startswith(b"%PDF-") if suffix == ".pdf" else zipfile.is_zipfile(io.BytesIO(data))
    if not looks_right:
        raise UploadError(415, "The file content does not match its type.")


def create_upload(owner_id: str, chat_id: int, filename: str, data: bytes) -> dict:
    """Stores the file and its row (status `reading`) and adds it to the chat's scope; returns the record."""
    settings = get_settings()
    check_file(filename, data, settings.max_upload_bytes)
    with transaction() as s:
        s.execute(select(m.DeskChat.id).where(m.DeskChat.id == chat_id).with_for_update())  # two uploads at once cannot pass 20
        if s.scalar(select(func.count(m.DeskUpload.id)).where(m.DeskUpload.chat_id == chat_id)) >= MAX_UPLOADS:
            raise UploadError(409, f"A chat holds at most {MAX_UPLOADS} uploads.")
        row = m.DeskUpload(chat_id=chat_id, owner_id=owner_id, filename=last_part(filename), stored_path="",
                           size_bytes=len(data), sha256=hashlib.sha256(data).hexdigest())
        s.add(row)
        s.flush()
        safe = Path(re.sub(r"[^\w.-]", "_", row.filename))
        path = settings.desk_uploads_dir / str(chat_id) / str(row.id) / (safe.stem[:MAX_STEM_CHARS] + safe.suffix)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        row.stored_path = str(path)
        s.add(m.DeskScope(chat_id=chat_id, kind="upload", ref=str(row.id), label=row.filename))
        s.execute(update(m.DeskChat).where(m.DeskChat.id == chat_id).values(updated_at=func.now()))
        s.flush()
        s.refresh(row)
        return record(row, {})


def registry_entities() -> dict[str, tuple[UUID, str, str]]:
    """Upper-cased company key -> (company id, the key in its stored spelling, the name); a company's key is its active
    UNIVERSE identifier's value (the earliest one), else its id."""
    with transaction() as s:
        rows = s.execute(select(m.Company.id, m.Company.name, m.CompanyIdentifier.value).outerjoin(
            m.CompanyIdentifier, (m.CompanyIdentifier.company_id == m.Company.id)
            & (m.CompanyIdentifier.scheme == str(m.IdScheme.UNIVERSE)) & m.CompanyIdentifier.valid_to.is_(None)
        ).order_by(m.CompanyIdentifier.id.desc().nulls_first()))  # the dict keeps the last row: the earliest identifier, as universe_key
        return {(value or str(cid)).upper(): (cid, value or str(cid), name) for cid, name, value in rows}


def registry_keys() -> dict[str, tuple[str, str]]:
    """Upper-cased company key -> (the key in its stored spelling, the name)."""
    return {key: (stored, name) for key, (_, stored, name) in registry_entities().items()}


def _company(keys: dict[str, tuple[str, str]], key: str | None) -> dict:
    found = keys.get(key.upper()) if key else None
    return {"company_id": found[0] if found else key, "company_name": found[1] if found else None}


def record(row: m.DeskUpload, keys: dict[str, tuple[str, str]]) -> dict:
    """The API record of an upload; `keys` is `registry_keys()` (it names the detected and the saved company)."""
    return {"id": row.id, "filename": row.filename, "size_bytes": row.size_bytes, "status": row.status,
            "error": row.error, "detected_company_id": row.detected_company_id,
            "detected_company_name": _company(keys, row.detected_company_id)["company_name"], "detection": row.detection,
            "saved_company_id": row.saved_company_id, "saved_company_name": _company(keys, row.saved_company_id)["company_name"],
            "saved_at": row.saved_at, "created_at": row.created_at}


def _records(*where) -> list[dict]:
    with transaction() as s:
        rows = s.scalars(select(m.DeskUpload).options(defer(m.DeskUpload.full_text), defer(m.DeskUpload.page_breaks))
                         .where(*where).order_by(m.DeskUpload.id)).all()  # the poll needs neither the text nor its pages
        named = any(r.detected_company_id or r.saved_company_id for r in rows)
        keys = registry_keys() if named else {}
        return [record(r, keys) for r in rows]


def list_records(chat_id: int) -> list[dict]:
    return _records(m.DeskUpload.chat_id == chat_id)


def chat_filenames(s, chat_id: int) -> dict[str, str]:
    """upload id (as the scope's `ref`) -> file name of every upload of the chat."""
    return {str(i): n for i, n in s.execute(select(m.DeskUpload.id, m.DeskUpload.filename).where(m.DeskUpload.chat_id == chat_id))}


# --- reading -------------------------------------------------------------------------------------------------


def _step(upload_id: int, **values) -> bool:
    """Writes onto a `reading` upload only (one failed meanwhile stays failed); False when it was not."""
    with transaction() as s:
        return s.execute(update(m.DeskUpload).where(m.DeskUpload.id == upload_id, m.DeskUpload.status == "reading")
                         .values(**values)).rowcount == 1


async def read_upload(upload_id: int) -> None:
    """Background task: parse, detect the company, index for the chat, then `ready`; any failure ends it `failed`."""
    try:
        await asyncio.get_running_loop().run_in_executor(_READERS, _read, upload_id)
    except Exception:  # noqa: BLE001 -- nobody awaits the task: the row records that it failed
        log.exception("Reading upload %s failed", upload_id)
        await asyncio.to_thread(_step, upload_id, status="failed", error="The file could not be read.")


def _read(upload_id: int) -> None:
    with transaction() as s:
        row = s.get(m.DeskUpload, upload_id)
        if row is None or row.status != "reading":
            return
        path, sha256 = Path(row.stored_path), row.sha256
    intake = check_intake(path, sha256, seen={})
    if intake.state in (IntakeState.QUARANTINED, IntakeState.OCR_NEEDED):
        _step(upload_id, status="failed", error=intake.reason)
        return
    text, page_breaks, spans = parse_file_to_text_with_pages(path)
    text = text.replace("\x00", " ")  # Postgres text cannot hold NUL
    label = parser_version()  # read after the parse (a failed docling run falls back to pypdf) and kept: the index is keyed by it
    key, how = detect_company(text, page_breaks)
    if not _step(upload_id, full_text=text, page_breaks=page_breaks, detected_company_id=key, detection=how, parser_version=label):
        return
    try:
        settings = get_settings()
        with transaction() as s:
            doc = _source_doc(s.get(m.DeskUpload, upload_id), spans)
        index_documents([doc], settings, embed=settings.evidence_profile != "fulltext")
    except Exception:  # noqa: BLE001 -- say what failed, not which line
        log.exception("Indexing upload %s failed", upload_id)
        _step(upload_id, status="failed", error="The file could not be indexed.")
        return
    _step(upload_id, status="ready")


def _source_doc(row: m.DeskUpload, spans=()) -> SourceDocument:
    """The upload as an indexable document: a chat's own key as its company, so no company search finds it. It keeps the
    parser label it was read with; a row from before the label was stored takes the current one, which is then stored."""
    row.parser_version = row.parser_version or parser_version()
    return SourceDocument(
        doc_id=f"{DOC_PREFIX}{row.id}", company_id=f"{CHAT_ONLY_PREFIX}{row.chat_id}", doc_type=DocType.OTHER,
        title=row.filename, full_text=row.full_text or "", page_breaks=row.page_breaks or [], table_spans=list(spans),
        content_key=row.sha256, parser_version=row.parser_version)


READ_STOPPED = "Reading stopped. Upload the file again."


def fail_reading(upload_id: int) -> None:
    """The upload's job ended without recording it (timeout, lost worker): a still `reading` upload fails."""
    _step(upload_id, status="failed", error=READ_STOPPED)


def sweep(dsn: str) -> int:
    """`reading` uploads started more than `ORPHAN_AFTER_MINUTES` ago that no `desk_upload` job names: failed."""
    del dsn  # the session below is the app's
    with transaction() as s:
        return s.execute(update(m.DeskUpload).where(
            m.DeskUpload.status == "reading", m.DeskUpload.created_at < func.now() - timedelta(minutes=ORPHAN_AFTER_MINUTES),
            text(no_job_names("desk_upload", "upload_id", "desk_uploads.id"))).values(status="failed", error=READ_STOPPED)).rowcount


# --- company detection -----------------------------------------------------------------------------------------


def detect_company(full_text: str, page_breaks: list[int]) -> tuple[str | None, str]:
    """(company key, how it was found) from the first 3 pages: an active LEI, else an active ISIN, else the longest
    registry name as whole words; (None, "none") when nothing or two companies match."""
    head = full_text[:page_breaks[DETECT_PAGES]] if len(page_breaks) > DETECT_PAGES else full_text[:DETECT_CHARS]
    for scheme, pattern in ((m.IdScheme.LEI, _LEI), (m.IdScheme.ISIN, _ISIN)):
        key = _key_by_identifier(str(scheme), list(dict.fromkeys(pattern.findall(head))))
        if key:
            return key, scheme.value.lower()
    key = _key_by_name(head)
    return (key, "name") if key else (None, "none")


def _key_by_identifier(scheme: str, candidates: list[str]) -> str | None:
    """The key of the company holding the first of `candidates` (text order) as an active identifier of `scheme`."""
    if not candidates:
        return None
    with transaction() as s:
        owner = dict(s.execute(select(m.CompanyIdentifier.value, m.CompanyIdentifier.company_id).where(
            m.CompanyIdentifier.scheme == scheme, m.CompanyIdentifier.valid_to.is_(None),
            m.CompanyIdentifier.value.in_(candidates))).all())
        company_id = next((owner[c] for c in candidates if c in owner), None)
        if company_id is None:
            return None
        return universe_key(s, company_id)


def _key_by_name(head: str) -> str | None:
    """The company whose name is found most often as whole words (the issuer repeats its name, a customer is named once).
    Longer names match first and text they cover does not count for a shorter one ("Acme Power" is not also "Acme").
    A tie goes to the longer name; two companies still tied give None."""
    lowered = head.lower()
    owners: dict[str, set[str]] = {}  # name -> keys of the companies with that name
    entities = registry_entities().values()
    key_of = {cid: key for cid, key, _ in entities}  # a company with several UNIVERSE ids counts once, under its earliest
    for cid, name in {cid: name for cid, _, name in entities}.items():
        n = name.lower()
        if len(n) >= MIN_NAME_CHARS and n in lowered:  # a cheap filter before the regex
            owners.setdefault(n, set()).add(key_of[cid])
    covered: list[tuple[int, int]] = []
    score: dict[str, tuple[int, int]] = {}  # key -> (matches, name length)
    for n in sorted(owners, key=len, reverse=True):
        for hit in re.finditer(rf"(?<!\w){re.escape(n)}(?!\w)", lowered):
            if any(hit.start() < end and start < hit.end() for start, end in covered):
                continue
            covered.append(hit.span())
            for key in owners[n]:
                score[key] = (score.get(key, (0, len(n)))[0] + 1, len(n))
    if not score:
        return None
    best = max(score.values())
    winners = [key for key, value in score.items() if value == best]
    return winners[0] if len(winners) == 1 else None


# --- saving, and use in a turn -----------------------------------------------------------------------------------


def save_target(row: m.DeskUpload, company_ref: str | None) -> str:
    """The registry key to file a `ready`, unsaved upload under: the given company, else the detected one."""
    if row.status != "ready":
        raise UploadError(409, "The upload is still being read.")
    if row.saved_at is not None:
        raise UploadError(409, "Already saved.")
    ref = company_ref or row.detected_company_id
    if not ref:
        raise UploadError(422, "Pick the company to save this report under.")
    found = registry_keys().get(ref.upper())
    if found is None:
        raise UploadError(422, f"Unknown company: {ref}")
    return found[0]


def mark_saved(upload_id: int, company_key: str, doc_type: str) -> dict:
    with transaction() as s:
        done = s.execute(update(m.DeskUpload).where(m.DeskUpload.id == upload_id, m.DeskUpload.saved_at.is_(None))
                         .values(saved_company_id=company_key, saved_doc_type=doc_type, saved_at=func.now())).rowcount
        if not done:
            raise UploadError(409, "Already saved.")
    return _records(m.DeskUpload.id == upload_id)[0]


def upload_docs(ids: list[int]) -> tuple[dict[str, SourceDocument], dict[str, dict]]:
    """The `ready` uploads among `ids` as indexed documents (indexed again when the parser version moved on), and per
    doc_id the fields a turn's source shows: upload_id, company_id and company_name (saved, else detected, else None)."""
    if not ids:
        return {}, {}
    settings = get_settings()
    keys = registry_keys()
    with transaction() as s:
        rows = s.scalars(select(m.DeskUpload).where(m.DeskUpload.id.in_(ids), m.DeskUpload.status == "ready")).all()
        docs = {f"{DOC_PREFIX}{r.id}": _source_doc(r) for r in rows}
        labels = {f"{DOC_PREFIX}{r.id}": {"upload_id": r.id, **_company(keys, r.saved_company_id or r.detected_company_id)}
                  for r in rows}
    index_documents(list(docs.values()), settings, embed=settings.evidence_profile != "fulltext")
    return docs, labels


# --- retention -------------------------------------------------------------------------------------------------


def expire_uploads(settings: Settings, *, apply: bool, now: datetime | None = None) -> list[int]:
    """Ids of the unsaved uploads at least `retention_desk_uploads_days` old; with `apply` their chunks, row and file go."""
    cutoff = (now or datetime.now(UTC)) - timedelta(days=settings.retention_desk_uploads_days)
    with transaction() as s:
        ids = list(s.scalars(select(m.DeskUpload.id).where(m.DeskUpload.saved_at.is_(None), m.DeskUpload.created_at <= cutoff)
                             .order_by(m.DeskUpload.id)))
    if apply:
        for upload_id in ids:
            _delete_upload(settings, upload_id)
    return ids


def _delete_upload(settings: Settings, upload_id: int) -> None:
    """Rows first, in one transaction (the upload, its scope entry, its chunks, vectors and sections no other chunk uses),
    then the file and its emptied folders."""
    doc_id = f"{DOC_PREFIX}{upload_id}"
    with transaction() as s:
        gone = s.execute(delete(m.DeskUpload).where(m.DeskUpload.id == upload_id, m.DeskUpload.saved_at.is_(None))
                         .returning(m.DeskUpload.stored_path, m.DeskUpload.sha256)).first()
        if gone is None:  # saved in the meantime
            return
        stored_path, sha256 = gone
        s.execute(delete(m.DeskScope).where(m.DeskScope.kind == "upload", m.DeskScope.ref == str(upload_id)))
        chunks = select(DocumentChunkModel.chunk_id).where(DocumentChunkModel.doc_id == doc_id)
        s.execute(delete(ChunkEmbeddingModel).where(ChunkEmbeddingModel.chunk_id.in_(chunks)))
        s.execute(delete(DocumentChunkModel).where(DocumentChunkModel.doc_id == doc_id))
        s.execute(delete(DocumentIndexStateModel).where(DocumentIndexStateModel.doc_id == doc_id))
        used = exists().where(DocumentChunkModel.section_id == DocumentSectionModel.section_id)
        s.execute(delete(DocumentSectionModel).where(DocumentSectionModel.content_key == sha256, ~used))
    _remove_file(settings.desk_uploads_dir, Path(stored_path))


def _remove_file(base: Path, path: Path) -> None:
    """Unlinks the file (a link itself, never its target) and the then-empty `<chat>/<id>/` and `<chat>/` folders."""
    if not path.is_relative_to(base):
        return
    try:
        path.unlink(missing_ok=True)
    except OSError:
        log.warning("Could not delete the upload file %s", path, exc_info=True)
        return
    for folder in (path.parent, path.parent.parent):
        if folder != base:
            with contextlib.suppress(OSError):  # not empty
                folder.rmdir()
