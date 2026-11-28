from __future__ import annotations

import threading
import time

from fastapi import APIRouter, Depends, HTTPException

from arp.api.auth import Principal, current_user
from arp.api.deps import get_run_store, get_stream_store, settings_dep
from arp.config import Settings
from arp.db.runs import RunStore
from arp.review.waiting import WaitingCounts, waiting_counts
from arp.stewardship.config_store import StreamStore
from arp.stewardship.drafting import DraftStore

router = APIRouter(prefix="/api", tags=["review"])

_WAITING_TTL_S = 30.0
_waiting_lock = threading.Lock()
_waiting_cache: dict[tuple[str, str, tuple[str, ...]], tuple[float, WaitingCounts]] = {}


def invalidate_waiting_cache() -> None:
    """Evict all cached /api/waiting entries after any decision/triage/VOICE mutation (Feature F34)."""
    with _waiting_lock:
        _waiting_cache.clear()


def _pending_stewardiq_checkpoints(settings: Settings) -> int:
    """Count pending StewardIQ Postgres governance checkpoints (VOICE Pending Review, Broken commitments, open triggers, draft E6)."""
    if not settings.postgres_dsn:
        return 0
    try:
        from sqlalchemy import text

        from arp.db.session import transaction

        with transaction(settings.postgres_dsn) as session:
            voice_pending = int(
                session.execute(
                    text(
                        "SELECT COUNT(*) FROM stw_evidence_assessments "
                        "WHERE influence_level >= 3 AND validation_status = 'Pending Review'"
                    )
                ).scalar()
                or 0
            )
            broken_cmts = int(
                session.execute(
                    text("SELECT COUNT(*) FROM stw_commitments WHERE lower(COALESCE(status, '')) = 'broken'")
                ).scalar()
                or 0
            )
            open_triggers = int(
                session.execute(
                    text("SELECT COUNT(*) FROM stw_triggers WHERE status = 'open'")
                ).scalar()
                or 0
            )
            draft_acts = int(
                session.execute(
                    text("SELECT COUNT(*) FROM stw_activities WHERE workflow_status = 'draft'")
                ).scalar()
                or 0
            )
        return voice_pending + broken_cmts + open_triggers + draft_acts
    except Exception:
        return 0


def flow(streams_root) -> int:
    """Count pending stewardship outreach drafts (cache-instrumented entrypoint for /api/waiting)."""
    return sum(1 for d in DraftStore(streams_root).list() if d.get("status") == "draft")


@router.get("/waiting")
def get_waiting(
    run_store: RunStore = Depends(get_run_store),
    principal: Principal = Depends(current_user),
    streams: StreamStore = Depends(get_stream_store),
    settings: Settings = Depends(settings_dep),
) -> WaitingCounts:
    cache_key = (principal.user_id, principal.role, tuple(sorted(principal.roles)))
    now = time.monotonic()
    with _waiting_lock:
        cached = _waiting_cache.get(cache_key)
        if cached is not None and (now - cached[0]) < _WAITING_TTL_S:
            return cached[1]
    try:
        pending_drafts = flow(streams.root)
    except Exception as exc:
        raise HTTPException(503, "Stewardship decisions could not be counted") from exc
    counts = waiting_counts(run_store, principal, pending_drafts)
    stw_pending = _pending_stewardiq_checkpoints(settings)
    if stw_pending:
        counts = WaitingCounts(
            review=counts.review,
            decisions=counts.decisions + stw_pending,
            ballots=counts.ballots,
            total=counts.total + stw_pending,
        )
    with _waiting_lock:
        _waiting_cache[cache_key] = (now, counts)
    return counts
