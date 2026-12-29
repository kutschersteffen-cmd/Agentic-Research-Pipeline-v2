"""An uploaded report is read and indexed by a job, so that the first run finds both (arp/domains/argus/report_reading.py)."""

from __future__ import annotations

import asyncio
import threading
import time

import numpy as np
import pytest
from sqlalchemy import func, select, text

from arp.config import Settings
from arp.db.engine import get_engine
from arp.db.postgres_models import ChunkEmbeddingModel, DocumentChunkModel
from arp.db.session import transaction
from arp.domains.argus import report_reading
from arp.ingestion import local_files
from arp.job_runtime.jobs import run_now
from arp.retrieval import embeddings
from arp.retrieval.content_store_factory import content_store_for
from arp.retrieval.index import index_documents
from arp.retrieval.registry_factory import build_registry
from arp.runtime.container import wire
from arp.schemas.common import CompanyRef
from tests.test_argus_upload_kept import client, flow, pdf, settings, up  # noqa: F401  (fixtures)


def _jobs(dsn):
    with get_engine(dsn).connect() as conn:
        return conn.execute(text("SELECT id, status, error, params FROM jobs WHERE kind = 'report_read' ORDER BY id")).all()


def _run_jobs(settings):  # noqa: F811
    wire()
    for job in _jobs(settings.postgres_dsn):
        asyncio.run(run_now(settings, [job.id]))


def _fetch(settings: Settings, company_id: str):  # noqa: F811
    registry = build_registry(settings.model_copy(update={"esef_enabled": False}), content_store_for(settings))
    return asyncio.run(registry.fetch_all(CompanyRef(company_id=company_id, name="Apple")))


def test_the_run_after_an_upload_neither_parses_nor_embeds(client, flow, settings, tmp_path, monkeypatch):  # noqa: F811
    fid, key = flow
    up(client, fid, key, "ar.pdf", pdf(tmp_path, "Apple Annual Report 2025"))
    monkeypatch.setattr(embeddings, "embed_texts", lambda texts: np.full((len(texts), 384), 0.1, dtype=np.float32))
    _run_jobs(settings)
    assert [(j.status, j.error) for j in _jobs(settings.postgres_dsn)] == [("done", None)]

    monkeypatch.setattr(local_files, "parse_file_with_report", lambda *_a, **_k: pytest.fail("parsed again"))
    monkeypatch.setattr(embeddings, "embed_texts", lambda _texts: pytest.fail("embedded again"))
    (doc,) = _fetch(settings, key)
    counts = index_documents([doc], settings, embed=True)
    assert (counts.unchanged, counts.documents) == (1, 0) and doc.family_id and doc.version == 1
    with transaction(settings.postgres_dsn) as s:
        chunks = s.scalar(select(func.count()).where(DocumentChunkModel.doc_id == doc.doc_id))
        assert chunks and s.scalar(select(func.count()).select_from(ChunkEmbeddingModel)) == chunks


def test_a_file_that_is_gone_or_refused_ends_the_job_quietly(client, flow, settings, tmp_path):  # noqa: F811
    fid, key = flow
    up(client, fid, key, "ar.pdf", pdf(tmp_path, "Apple Annual Report 2025"))
    up(client, fid, key, "broken.pdf", b"no pdf at all")
    (settings.documents_dir / key / "10-K" / "ar.pdf").unlink()
    _run_jobs(settings)
    assert [j.status for j in _jobs(settings.postgres_dsn)] == ["done", "done"]
    with transaction(settings.postgres_dsn) as s:
        assert s.scalar(select(func.count()).select_from(DocumentChunkModel)) == 0


def test_reports_are_read_one_after_the_other(settings, monkeypatch):  # noqa: F811
    wire()
    running, most = [], []

    def read(path, _settings):
        running.append(path)
        most.append(len(running))
        time.sleep(0.05)
        running.remove(path)

    monkeypatch.setattr(report_reading, "read", read)
    for i in range(6):  # within one second
        report_reading.queue(settings.documents_dir / f"{i}.pdf", settings)
    jobs = _jobs(settings.postgres_dsn)

    async def all_at_once():
        for _ in jobs:
            await asyncio.gather(*(run_now(settings, [job.id]) for job in jobs))

    asyncio.run(all_at_once())
    assert most == [1] * 6 and {j.status for j in _jobs(settings.postgres_dsn)} == {"done"}


def test_an_upload_stands_when_its_reading_cannot_be_queued(client, flow, settings, tmp_path, monkeypatch):  # noqa: F811
    fid, key = flow
    monkeypatch.setattr(report_reading, "enqueue", lambda *_a, **_k: (_ for _ in ()).throw(RuntimeError("no database")))
    kept = up(client, fid, key, "ar.pdf", pdf(tmp_path, "Apple Annual Report 2025"))
    assert [(f["filename"], f["state"]) for f in kept["files"]] == [("ar.pdf", "kept")]


def test_two_readers_of_one_file_parse_it_once(settings, tmp_path):  # noqa: F811
    path = tmp_path / "ar.pdf"
    path.write_bytes(pdf(tmp_path, "Apple Annual Report 2025"))
    store, parses = content_store_for(settings), []

    def slow(_path):
        parses.append(1)
        time.sleep(0.3)
        return "text", [0], [], {}

    threads = [threading.Thread(target=local_files.cached_parse, args=(store, path, slow, settings)) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(parses) == 1
