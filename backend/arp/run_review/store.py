"""The stored run review: one JSON document per run (`app_documents`, namespace `run_review_suggestions`)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Literal

from pydantic import BaseModel

from arp.db.json_document_repo import JsonDocumentRepo
from arp.job_runtime.jobs import ORPHAN_AFTER_MINUTES, has_active_job
from arp.schemas.common import now_iso

NAMESPACE = "run_review_suggestions"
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


class ReviewStore:
    def __init__(self, dsn: str) -> None:
        self._repo = JsonDocumentRepo(dsn, NAMESPACE)

    def read(self, run_id: str) -> StoredReview:
        """The stored review; `status` `none` when there is none."""
        payload = self._repo.get(run_id)
        return StoredReview.model_validate(payload) if payload else StoredReview(run_id=run_id)

    def start(self, run_id: str) -> tuple[StoredReview, bool]:
        """Stores a new `running` review unless one is running; True when it did (the caller enqueues the job)."""
        started = False

        def apply(current: dict | None) -> dict:
            nonlocal started
            if current is not None and StoredReview.model_validate(current).status == "running":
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

    def fail_running(self, run_id: str) -> bool:
        """The review's job ended without recording it (timeout, lost worker): a still `running` review fails."""
        failed = False
        if self._repo.get(run_id) is None:
            return False

        def apply(current: dict | None) -> dict:
            nonlocal failed
            if current is None or (cur := StoredReview.model_validate(current)).status != "running":
                return current or {}
            failed = True
            return cur.model_copy(update={"status": "failed", "error": INTERRUPTED, "finished_at": now_iso()}).model_dump(mode="json")

        self._repo.update(run_id, apply)
        return failed

    def sweep(self) -> int:
        """`running` reviews started more than `ORPHAN_AFTER_MINUTES` ago that no `run_review` job names: failed."""
        cutoff = (datetime.now(UTC) - timedelta(minutes=ORPHAN_AFTER_MINUTES)).isoformat()
        return sum(self.fail_running(key) for key, doc in self._repo.list_items()
                   if doc.get("status") == "running" and (doc.get("started_at") or "") < cutoff
                   and not has_active_job(self._repo.dsn, "run_review", "run_id", key))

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
