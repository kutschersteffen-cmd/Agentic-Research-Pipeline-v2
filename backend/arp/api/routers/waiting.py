from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from arp.api.auth import Principal, current_user
from arp.api.deps import get_run_store, get_stream_store, settings_dep
from arp.config import Settings
from arp.db.runs import RunStore
from arp.db.session import require_dsn, transaction
from arp.domains.stewardiq.vote_store import ballots_waiting
from arp.review.waiting import WaitingCounts, waiting_counts
from arp.stewardship.config_store import StreamStore
from arp.stewardship.drafting import DraftStore, waits_for_approval

router = APIRouter(prefix="/api", tags=["review"])


@router.get("/waiting")
def get_waiting(
    run_store: RunStore = Depends(get_run_store),
    principal: Principal = Depends(current_user),
    streams: StreamStore = Depends(get_stream_store),
    settings: Settings = Depends(settings_dep),
) -> WaitingCounts:
    try:
        pending_drafts = sum(1 for d in DraftStore(require_dsn(settings)).list() if waits_for_approval(d))
    except Exception as exc:
        raise HTTPException(503, "Stewardship decisions could not be counted") from exc
    try:
        with transaction(require_dsn(settings)) as session:
            ballots, _ = ballots_waiting(session)
    except Exception as exc:
        raise HTTPException(503, "Vote recommendations could not be counted") from exc
    return waiting_counts(run_store, principal, pending_drafts, ballots)
