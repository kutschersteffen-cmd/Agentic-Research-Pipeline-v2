"""A run's live log: one `run_log` row (stream `live_log`) per event, shown on Argus step 4.

A log line must never fail a run, so a write that cannot be made is dropped."""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from arp.storage.run_store import RunStore

logger = logging.getLogger(__name__)
_STREAM = "live_log"


def log_event(run_store: RunStore, run_id: str, company: str, text: str) -> None:
    try:
        run_store.append_log(run_id, _STREAM, {"at": datetime.now(UTC).isoformat(), "company": company, "text": text})
    except Exception as exc:
        logger.warning("run %s: log line dropped: %s", run_id, exc)


def outcome_text(row: dict) -> str:
    """`done · n of m values` for an extraction row (n with a value, m all its fields), else `done`."""
    fields = row.get("fields")
    if not isinstance(fields, list):
        return "done"
    found = sum(1 for f in fields if isinstance(f, dict) and f.get("value") is not None)
    return f"done · {found} of {len(fields)} values"


def read_events(run_store: RunStore, run_id: str, after: int = 0) -> tuple[list[dict], int]:
    """The events after the first `after` rows, in order, and the count of rows now (the next `after`)."""
    return run_store.read_log(run_id, _STREAM, after)
