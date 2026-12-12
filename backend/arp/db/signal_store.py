"""Postgres-backed signal store over `app_documents` (`JsonDocumentRepo`, zero Alembic migrations).

Registered by `arp.runtime.container.wire()` as the process-wide `SignalSink` and queried by
`arp diagnose-runs` to cluster recurring extraction, parser, check, and barrier issues.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from arp.config import get_settings
from arp.db.json_document_repo import JsonDocumentRepo
from arp.platform.signals import PipelineSignal

logger = logging.getLogger(__name__)

SIGNAL_NAMESPACE = "pipeline_signals"
MAX_SIGNALS_PER_BUCKET = 5000


class PostgresSignalStore:
    """Append-only per-run signal repository backed by Postgres `app_documents`."""

    def __init__(self, dsn: str | None = None, *, max_per_bucket: int = MAX_SIGNALS_PER_BUCKET) -> None:
        self._explicit_dsn = dsn
        self._max_per_bucket = max_per_bucket

    def _resolve_repo(self) -> JsonDocumentRepo | None:
        dsn = self._explicit_dsn
        if not dsn:
            try:
                dsn = get_settings().postgres_dsn
            except Exception:  # noqa: BLE001
                return None
        if not dsn:
            return None
        return JsonDocumentRepo(dsn, SIGNAL_NAMESPACE)

    def record(self, signal: PipelineSignal) -> None:
        repo = self._resolve_repo()
        if repo is None:
            return
        bucket_key = signal.run_id or f"adhoc:{signal.created_at[:10]}"
        entry = signal.model_dump(mode="json")

        def _append(current: dict[str, Any] | None) -> dict[str, Any]:
            doc = dict(current) if current else {"run_id": bucket_key, "signals": []}
            items = list(doc.get("signals") or [])
            if len(items) >= self._max_per_bucket:
                items = items[-(self._max_per_bucket - 1) :]
            items.append(entry)
            doc["signals"] = items
            doc["count"] = len(items)
            doc["updated_at"] = datetime.now(UTC).isoformat()
            return doc

        repo.update(bucket_key, _append)

    def list_signals(self, *, run_id: str | None = None, last_runs: int = 20) -> list[PipelineSignal]:
        repo = self._resolve_repo()
        if repo is None:
            return []
        if run_id:
            payload = repo.get(run_id)
            if not payload:
                return []
            return [PipelineSignal.model_validate(item) for item in payload.get("signals") or []]

        items = repo.list_items()
        items.sort(key=lambda pair: str(pair[1].get("updated_at") or ""), reverse=True)
        selected = items[: max(1, last_runs)]
        out: list[PipelineSignal] = []
        for _, payload in selected:
            for raw in payload.get("signals") or []:
                out.append(PipelineSignal.model_validate(raw))
        return out
