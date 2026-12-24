"""Review Queue route (spec stewardiq-stewardos, slice 8): what waits for a second person. Lists only; each item is
decided through the route that already decides it."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from arp.api.deps import get_stream_store, settings_dep
from arp.config import Settings
from arp.db.session import require_dsn, transaction
from arp.domains.stewardiq import overlay, review_queue
from arp.stewardship.config_store import PolicyStore, StreamStore
from arp.stewardship.drafting import DraftStore
from arp.storage.portfolio_store_factory import build_portfolio_store

router = APIRouter(prefix="/api/stewardship", tags=["stewardship"])


class ReviewItem(BaseModel):
    kind: Literal["outreach_draft", "vote_override", "guideline_version", "client_exception", "triage_item"]
    ref: str
    title: str
    company: str | None
    staged_by: str | None
    staged_at: datetime | None
    authors: list[str]
    mandate_id: str | None  # client exceptions only
    engagement_id: str | None = None  # outreach drafts only
    category_label: str | None  # triage items only


class ReviewQueue(BaseModel):
    items: list[ReviewItem]
    ballots: int
    to_decide: int = 0  # of `ballots`: the policy gives no direction


@router.get("/review-queue", response_model=ReviewQueue)
def get_review_queue(settings: Settings = Depends(settings_dep), streams: StreamStore = Depends(get_stream_store)) -> dict:
    dsn = require_dsn(settings)
    exceptions = overlay.pending_exceptions(build_portfolio_store(settings), dsn)
    with transaction(dsn) as session:
        return review_queue.review_queue(
            session, drafts=DraftStore(dsn).list(), guidelines=PolicyStore(dsn), exceptions=exceptions
        )
