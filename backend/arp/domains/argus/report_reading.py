"""Reads an uploaded report before anybody asks for it: its text and its search index, as an extraction run needs them.

A run does the same work itself for a file that is not read yet, so a failed or late job costs time, never a value."""

from __future__ import annotations

import time
from pathlib import Path

from arp.config import Settings
from arp.db.session import require_dsn
from arp.ingestion.local_files import LocalFileDocumentSource
from arp.job_runtime.jobs import enqueue, settings_patch
from arp.platform.storage.indexing_config import IndexingConfig
from arp.retrieval.content_store_factory import content_store_for
from arp.retrieval.index import index_documents

JOB = "report_read"


def queue(path: Path, settings: Settings) -> None:
    """Reports are read one after the other (jobs of one batch run in the order of their index; those of one second may
    overlap), so that many uploads at once leave the worker's other slots free for runs."""
    enqueue(require_dsn(settings), JOB, {"path": str(path), "settings": settings_patch(settings)}, batch_id=JOB, batch_index=int(time.time()))


def read(path: Path, settings: Settings) -> None:
    """The job. A file that was taken away meanwhile, or that the intake refuses, is left alone."""
    if not path.is_file():
        return
    source = LocalFileDocumentSource(
        settings.documents_dir, content_store=content_store_for(settings), indexing_config=IndexingConfig.from_settings(settings), settings=settings)
    doc = source.read_ahead(path)
    if doc is not None:
        index_documents([doc], settings, embed=settings.evidence_profile != "fulltext")
