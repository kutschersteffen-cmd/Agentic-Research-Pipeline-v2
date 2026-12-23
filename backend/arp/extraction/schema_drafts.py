"""Stored drafts of a schema made from a document (spec schema-from-document) or from a description (spec
schema-workbench-a) and the run that makes them.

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
from arp.db.runs import RunStore
from arp.extraction.schema_builder import draft_schema
from arp.extraction.schema_from_document import draft_fields, merge
from arp.ingestion.local_files import parse_file_to_text_with_pages
from arp.job_runtime.job_manager import JobManager
from arp.job_runtime.jobs import ORPHAN_AFTER_MINUTES, cancel_queued, has_active_job
from arp.llm.factory import build_llm_client
from arp.platform.llm.base import LLMClient
from arp.platform.storage.document_blob_store import blob_store_for, upload_or_fail
from arp.platform.storage.indexing_config import IndexingConfig
from arp.schemas.common import new_id
from arp.schemas.datapoints import DataPointSchema

NAMESPACE = "schema_drafts"
LIFETIME = timedelta(days=30)
INTERRUPTED = "Drafting was interrupted. Start it again."
STOPPED = "Stopped."
NO_TEXT = "No text could be read from this file."
NO_FIELDS = "No fields were found."
NEEDS_PARSING = "Reading DOCX needs the parsing extra: pip install 'arp[parsing]'."
# status -> the statuses it may move to
_MOVES = {"running": {"done", "failed"}, "done": {"saved"}}


class DraftStateError(ClientInputError):
    """A draft was asked to move to a status it cannot reach from its own."""


def schema_id_of(name: str) -> str:
    """`sch_` and the name lower-cased, every run of other characters one `_`, trimmed of `_` (as `newSchemaId`)."""
    return "sch_" + re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def field_prefix(schema_id: str) -> str:
    """What the ids of fields built from a schema's name start with: its id without `sch_`, `f_` in front unless that is a letter."""
    name = schema_id.removeprefix("sch_")
    return name if name[:1].isalpha() else f"f_{name}"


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

    def document_of(self, draft_id: str) -> dict | None:
        """The uploaded document of a draft, None for one from a description. A saved draft keeps it for good: its schema links to it.
        Raises KeyError when the draft is unknown, or unsaved and older than 30 days."""
        record = self.repo.get(draft_id)
        if not record or not (record["status"] == "saved" or _young(record, None)):
            raise KeyError(draft_id)
        return record["document"]

    def source_of(self, schema_id: str) -> dict | None:
        """The newest saved draft with a document that became this schema, however old it is."""
        saved = [r for _, r in self.repo.list_items() if r["saved_schema_id"] == schema_id and r["document"]]
        return max(saved, key=lambda r: r["created_at"], default=None)

    def items(self) -> list[dict]:
        """Every draft younger than 30 days, newest first."""
        return sorted((r for _, r in self.repo.list_items() if _young(r, None)), key=lambda r: r["created_at"], reverse=True)

    def progress(self, draft_id: str, done: int, total: int) -> None:
        """Counts the parts read. Raises DraftStateError when the draft is not running any more, so its other parts are not read."""

        def apply(record: dict | None) -> dict:
            if record is None or record["status"] != "running":
                raise DraftStateError("The draft is not running any more.")
            return {**record, "progress": {"windows_done": done, "windows_total": total}}

        self.repo.update(draft_id, apply)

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


async def _from_document(settings: Settings, store: DraftStore, record: dict, llm: LLMClient) -> tuple[DataPointSchema, dict]:
    """The fields of the draft's document and the report about them."""
    draft_id, document, total = record["draft_id"], record["document"], 0

    def windows_cut(n: int) -> None:
        nonlocal total
        total = n
        store.progress(draft_id, 0, n)

    text, page_offsets = await asyncio.to_thread(lambda: _parse(read_document(settings, document), document["suffix"]))
    if not text.strip():
        raise ClientInputError(NO_TEXT)
    fields, report = await draft_fields(
        text, page_offsets, "pdf" if document["suffix"] == ".pdf" else "text", kind=record["kind"], focus=record["focus"],
        document_id=document["document_id"], title=document["title"], llm=llm,
        on_windows=windows_cut, on_window_done=lambda k: store.progress(draft_id, k, total),
    )
    return DataPointSchema(schema_id=record["schema_id"], name=record["name"], description=f"Drafted from {document['title']}.", fields=fields), report


async def _from_description(record: dict, llm: LLMClient) -> DataPointSchema:
    schema, _usage = await draft_schema(record["text"], llm)
    return schema.model_copy(update={"schema_id": record["schema_id"], "name": record["name"], "fields": merge(schema.fields)[0]})


async def run_draft(settings: Settings, run_store: RunStore, draft_id: str) -> None:
    """The background part of a draft: read the document or the description and write the fields. Never raises; the
    outcome is on the draft and its run. A draft stopped meanwhile stays as it is, whatever the model answers."""
    store, jobs = DraftStore(settings.postgres_dsn), JobManager(run_store)
    record = store.repo.get(draft_id)
    if record["status"] != "running":
        return
    try:
        llm = build_llm_client(settings)
        if record["document"]:
            schema, report = await _from_document(settings, store, record, llm)
        else:
            schema, report = await _from_description(record, llm), None
        if not schema.fields:
            raise ClientInputError(NO_FIELDS)
        store.move(draft_id, "done", report=report, schema=schema.model_dump(mode="json"))
        jobs.finish_run(record["run_id"])
    except Exception as exc:  # noqa: BLE001 -- every failure is shown on the draft; one that was stopped or swept meanwhile stays as it is
        fail_if_running(settings, run_store, draft_id, str(exc))


def stop(settings: Settings, run_store: RunStore, draft_id: str) -> dict:
    """A person stops a running draft: it fails with `Stopped.` and its run is cancelled. Answers the draft; raises DraftStateError
    when it was not running."""
    record = DraftStore(settings.postgres_dsn).move(draft_id, "failed", message=STOPPED)
    cancel_queued(run_store.dsn, record["run_id"])
    JobManager(run_store).mark_cancelled(record["run_id"])
    return record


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
