"""The stored run review: one JSON document per run (`app_documents`, namespace `run_review_suggestions`)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Literal

from pydantic import BaseModel

from arp.db.json_document_repo import JsonDocumentRepo
from arp.schemas.common import now_iso

NAMESPACE = "run_review_suggestions"
STALE_AFTER = timedelta(minutes=15)  # a review still "running" after this lost its task (a restart)
INTERRUPTED = "The review was interrupted."


class Evidence(BaseModel):
    id: str
    text: str
    href: str | None = None


class Action(BaseModel):
    label: str
    method: Literal["POST", "LINK"]
    path: str
    body: dict | None = None


class Suggestion(BaseModel):
    id: str
    kind: Literal["fields", "settings", "definition", "documents"]
    title: str
    why: str
    expected_effect: str
    evidence: list[Evidence]
    action: Action
    state: Literal["open", "applied", "dismissed"] = "open"
    state_by: str | None = None
    state_at: str | None = None


class StoredReview(BaseModel):
    run_id: str
    status: Literal["none", "running", "done", "failed"] = "none"
    started_at: str | None = None
    finished_at: str | None = None
    error: str | None = None
    suggestions: list[Suggestion] = []
    dropped: int = 0
    looked_at_counts: list[int] = [0] * 6


class SuggestionStateError(Exception):
    """A PATCH the stored review refuses; `status` is the HTTP status and the text its detail."""

    def __init__(self, status: int, detail: str) -> None:
        super().__init__(detail)
        self.status = status


def _stale(review: StoredReview, now: datetime) -> bool:
    if review.status != "running" or review.started_at is None:
        return False
    started = datetime.fromisoformat(review.started_at)
    return now - (started if started.tzinfo else started.replace(tzinfo=UTC)) > STALE_AFTER


def as_read(review: StoredReview, now: datetime | None = None) -> StoredReview:
    """A review still running after STALE_AFTER reads as failed."""
    if _stale(review, now or datetime.now(UTC)):
        return review.model_copy(update={"status": "failed", "error": INTERRUPTED})
    return review


class ReviewStore:
    def __init__(self, dsn: str) -> None:
        self._repo = JsonDocumentRepo(dsn, NAMESPACE)

    def read(self, run_id: str) -> StoredReview:
        """The stored review as a reader sees it; `status` `none` when there is none."""
        payload = self._repo.get(run_id)
        return as_read(StoredReview.model_validate(payload)) if payload else StoredReview(run_id=run_id)

    def start(self, run_id: str) -> tuple[StoredReview, bool]:
        """Stores a new `running` review unless one is running and not stale; True when it did (the caller starts the task)."""
        started = False

        def apply(current: dict | None) -> dict:
            nonlocal started
            if current is not None and (cur := StoredReview.model_validate(current)).status == "running" and not _stale(cur, datetime.now(UTC)):
                return current
            started = True
            return StoredReview(run_id=run_id, status="running", started_at=now_iso()).model_dump(mode="json")

        return StoredReview.model_validate(self._repo.update(run_id, apply)), started

    def finish(self, review: StoredReview) -> None:
        """Replaces the `running` review that has this `started_at`; a review that was replaced meanwhile stays."""
        def apply(current: dict | None) -> dict:
            if current is None or (cur := StoredReview.model_validate(current)).status != "running" or cur.started_at != review.started_at:
                return current or review.model_dump(mode="json")
            return review.model_dump(mode="json")

        self._repo.update(review.run_id, apply)

    def set_state(self, run_id: str, suggestion_id: str, state: str, by: str) -> Suggestion:
        """Records what the person did with an `open` suggestion; raises SuggestionStateError (404, 409)."""
        done: list[Suggestion] = []

        def apply(current: dict | None) -> dict:
            if current is None:
                raise SuggestionStateError(404, "No review for this run")
            review = StoredReview.model_validate(current)
            hit = next((s for s in review.suggestions if s.id == suggestion_id), None)
            if hit is None:
                raise SuggestionStateError(404, "Suggestion not found")
            if hit.state != "open":
                raise SuggestionStateError(409, f"This suggestion was already {hit.state}.")
            hit.state, hit.state_by, hit.state_at = state, by, now_iso()
            done.append(hit)
            return review.model_dump(mode="json")

        self._repo.update(run_id, apply)  # an exception in `apply` rolls the transaction back and writes no row
        return done[0]
