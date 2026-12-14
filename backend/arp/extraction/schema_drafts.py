"""Stored drafts of a schema made from a document and the run that makes them (spec schema-from-document).

A draft is one `app_documents` record (namespace `schema_drafts`); its status moves `running` -> `done` or `failed`, and
`done` -> `saved`, never back. The `schema_draft` run mirrors it: completed when the draft is done, failed otherwise."""

from __future__ import annotations

import asyncio
import hashlib
import re
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

from arp.config import Settings
from arp.core.errors import ClientInputError
from arp.db.json_document_repo import JsonDocumentRepo
from arp.extraction.schema_from_document import draft_fields
from arp.ingestion.local_files import parse_file_to_text_with_pages
from arp.job_runtime.job_manager import JobManager
from arp.job_runtime.jobs import ORPHAN_AFTER_MINUTES, has_active_job
from arp.llm.factory import build_llm_client
from arp.platform.storage.document_blob_store import blob_store_for, upload_or_fail
from arp.platform.storage.indexing_config import IndexingConfig
from arp.schemas.common import new_id
from arp.schemas.datapoints import DataPointSchema
from arp.storage.run_store import RunStore

NAMESPACE = "schema_drafts"
LIFETIME = timedelta(days=30)
INTERRUPTED = "Drafting was interrupted. Start it again."
NO_TEXT = "No text could be read from this file."
NEEDS_PARSING = "Reading DOCX needs the parsing extra: pip install 'arp[parsing]'."
# status -> the statuses it may move to
_MOVES = {"running": {"done", "failed"}, "done": {"saved"}}


class DraftStateError(ClientInputError):
    """A draft was asked to move to a status it cannot reach from its own."""


def schema_id_of(name: str) -> str:
    """`sch_` and the name lower-cased, every run of other characters one `_`, trimmed of `_` (as `newSchemaId`)."""
    return "sch_" + re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def _young(record: dict, now: datetime | None) -> bool:
    return datetime.fromisoformat(record["created_at"]) + LIFETIME > (now or datetime.now(UTC))


class DraftStore:
    def __init__(self, dsn: str) -> None:
        self.repo = JsonDocumentRepo(dsn, NAMESPACE)

    def create(self, record: dict) -> dict:
        draft_id = new_id("sdr")
        record = {"draft_id": draft_id, "status": "running", "message": None, "saved_schema_id": None, "progress": None,
                  "report": None, "schema": None, "created_at": datetime.now(UTC).isoformat(), **record}
        self.repo.put(draft_id, record)
        return record

    def get(self, draft_id: str, now: datetime | None = None) -> dict | None:
        """The draft, or None when unknown or older than 30 days."""
        record = self.repo.get(draft_id)
        return record if record and _young(record, now) else None

    def items(self) -> list[dict]:
        """Every draft younger than 30 days, newest first."""
        return sorted((r for _, r in self.repo.list_items() if _young(r, None)), key=lambda r: r["created_at"], reverse=True)

    def update(self, draft_id: str, **changes) -> None:
        self.repo.update(draft_id, lambda r: {**(r or {}), **changes})

    def move(self, draft_id: str, to: str, **changes) -> dict:
        """The one place a draft's status changes. Raises DraftStateError when `to` cannot follow its current status."""

        def apply(record: dict | None) -> dict:
            if record is None or to not in _MOVES.get(record["status"], set()):
                raise DraftStateError(f"A draft cannot move from {record['status'] if record else 'nothing'} to {to}.")
            return {**record, **changes, "status": to}

        return self.repo.update(draft_id, apply)

    def holds_schema_id(self, schema_id: str) -> bool:
        """An open draft (running or done, under 30 days old) is for this schema id."""
        return any(r["schema_id"] == schema_id and r["status"] in ("running", "done") for r in self.items())


def store_document(settings: Settings, data: bytes, file_name: str, pages: int | None) -> dict:
    """Saves the uploaded bytes under their SHA-256; the document record a draft keeps."""
    sha = hashlib.sha256(data).hexdigest()
    upload_or_fail(blob_store_for(IndexingConfig.from_settings(settings)), sha, data)
    path = Path(file_name)
    return {"document_id": f"srcdoc_{sha[:12]}", "title": path.stem, "pages": pages, "content_key": sha, "suffix": path.suffix.lower()}


def read_document(settings: Settings, document: dict) -> bytes:
    return blob_store_for(IndexingConfig.from_settings(settings)).get(document["content_key"])


def start_draft(settings: Settings, run_store: RunStore, *, record: dict, started_by: tuple[str, str]) -> dict:
    """Creates the draft and its `schema_draft` run, both `running`."""
    jobs = JobManager(run_store)
    run_id = jobs.create_run("schema_draft", {"schema_id": record["schema_id"]}, 0).run_id
    jobs.set_started_by(run_id, *started_by)
    return DraftStore(settings.postgres_dsn).create({**record, "run_id": run_id})


def _parse(data: bytes, suffix: str) -> tuple[str, list[int]]:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / f"document{suffix}"
        path.write_bytes(data)
        try:
            text, page_offsets, _tables = parse_file_to_text_with_pages(path)
        except ImportError:
            if suffix != ".docx":
                raise
            raise ClientInputError(NEEDS_PARSING) from None
    return text, page_offsets


async def run_draft(settings: Settings, run_store: RunStore, draft_id: str) -> None:
    """The background part of a draft: model, parse, windows, fields. Never raises; the outcome is on the draft and
    its run."""
    store, jobs = DraftStore(settings.postgres_dsn), JobManager(run_store)
    record = store.repo.get(draft_id)
    total = 0

    def windows_cut(n: int) -> None:
        nonlocal total
        total = n
        store.update(draft_id, progress={"windows_done": 0, "windows_total": n})

    try:
        llm = build_llm_client(settings)
        document = record["document"]
        text, page_offsets = await asyncio.to_thread(lambda: _parse(read_document(settings, document), document["suffix"]))
        if not text.strip():
            raise ClientInputError(NO_TEXT)
        fields, report = await draft_fields(
            text, page_offsets, "pdf" if document["suffix"] == ".pdf" else "text", kind=record["kind"], focus=record["focus"],
            document_id=document["document_id"], title=document["title"], llm=llm,
            on_windows=windows_cut,
            on_window_done=lambda k: store.update(draft_id, progress={"windows_done": k, "windows_total": total}),
        )
        schema = DataPointSchema(schema_id=record["schema_id"], name=record["name"], description=f"Drafted from {document['title']}.", fields=fields)
        store.move(draft_id, "done", report=report, schema=schema.model_dump(mode="json"))
        jobs.finish_run(record["run_id"])
    except Exception as exc:  # noqa: BLE001 -- every failure is shown on the draft, whatever raised it
        store.move(draft_id, "failed", message=str(exc))
        jobs.finish_run(record["run_id"], error=str(exc))


def fail_if_running(settings: Settings, run_store: RunStore, draft_id: str, message: str = INTERRUPTED) -> bool:
    """The draft's job ended without recording it (timeout, lost worker, no job queued): a still `running` draft and its
    run fail with `message`. False when the draft was not running."""
    store = DraftStore(settings.postgres_dsn)
    record = store.repo.get(draft_id)
    if record is None or record["status"] != "running":
        return False
    try:
        store.move(draft_id, "failed", message=message)
    except DraftStateError:  # it finished since the read
        return False
    JobManager(run_store).finish_run(record["run_id"], error=message)
    return True


def sweep(settings: Settings, run_store: RunStore) -> int:
    """`running` drafts started more than `ORPHAN_AFTER_MINUTES` ago that no `schema_draft` job names: failed."""
    store, cutoff = DraftStore(settings.postgres_dsn), datetime.now(UTC) - timedelta(minutes=ORPHAN_AFTER_MINUTES)
    return sum(fail_if_running(settings, run_store, r["draft_id"]) for r in store.items()
               if r["status"] == "running" and datetime.fromisoformat(r["created_at"]) < cutoff
               and not has_active_job(settings.postgres_dsn, "schema_draft", "draft_id", r["draft_id"]))
