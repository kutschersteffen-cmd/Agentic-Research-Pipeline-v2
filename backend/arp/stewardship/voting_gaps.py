"""The log of a search for missing facts of one meeting (spec voting-rules-engine, slice 4): its statuses and what each fact
key and director gave. The search itself lives in `arp.domains.stewardiq.vote_gaps`.

A search is `queued`, then `running`, then `done` or `failed`; a meeting has at most one that is `queued` or `running`. A
new search keeps what the earlier ones found for keys it does not look for again."""

from __future__ import annotations

from datetime import UTC, datetime

from arp.db.json_document_repo import JsonDocumentRepo

NAMESPACE = "vote_gaps"
ACTIVE = ("queued", "running")
RESULTS = ("found", "not_found", "error")


class AlreadyRunning(Exception):
    """A search of this meeting is queued or running."""


def repo(dsn: str) -> JsonDocumentRepo:
    return JsonDocumentRepo(dsn, NAMESPACE)


def slot(fact_key: str, director: str | None) -> str:
    return f"{fact_key}|{(director or '').casefold()}"


def queue(dsn: str, meeting_id: str, actor: str) -> None:
    """A `queued` search of the meeting, with the results of the earlier ones kept; AlreadyRunning when one is going."""

    def update(doc: dict | None) -> dict:
        if doc is not None and doc["status"] in ACTIVE:
            raise AlreadyRunning
        old = doc or {}
        return {"meeting_id": meeting_id, "results": old.get("results", {}), "documents": [], "status": "queued", "started_by": actor,
                "queued_at": datetime.now(UTC).isoformat(), "finished_at": None, "error": None}  # fmt: skip

    repo(dsn).update(meeting_id, update)


def _move(dsn: str, meeting_id: str, allowed: tuple[str, ...], patch: dict) -> bool:
    applied = []

    def update(doc: dict | None) -> dict:
        if doc is None:
            raise KeyError(meeting_id)  # nothing is written for a meeting without a search
        if doc["status"] not in allowed:
            return doc
        applied.append(True)
        return {**doc, **patch}

    repo(dsn).update(meeting_id, update)
    return bool(applied)


def start(dsn: str, meeting_id: str) -> bool:
    """`queued` or `running` becomes `running`; a finished search is left alone (False)."""
    return _move(dsn, meeting_id, ACTIVE, {"status": "running"})


def record(dsn: str, meeting_id: str, results: dict[str, dict], documents: list[dict]) -> bool:
    """Merge the results of the keys this search looked for (slot -> `fact_key`, `director`, `status`, `documents`)."""
    changed = []

    def update(doc: dict | None) -> dict:
        if doc is None:
            raise KeyError(meeting_id)
        if doc["status"] != "running":
            return doc
        changed.append(True)
        return {**doc, "results": {**doc["results"], **results}, "documents": documents}

    repo(dsn).update(meeting_id, update)
    return bool(changed)


def finish(dsn: str, meeting_id: str) -> bool:
    return _move(dsn, meeting_id, ("running",), {"status": "done", "finished_at": datetime.now(UTC).isoformat()})


def fail(dsn: str, meeting_id: str, error: str) -> bool:
    return _move(dsn, meeting_id, ACTIVE, {"status": "failed", "error": error, "finished_at": datetime.now(UTC).isoformat()})


def get(dsn: str, meeting_id: str) -> dict | None:
    return repo(dsn).get(meeting_id)


def not_found_in(doc: dict | None) -> frozenset[tuple[str, str | None]]:
    """(fact key, director in lower case or None) of the facts a search read every source for and did not find."""
    results = (doc or {}).get("results", {}).values()
    return frozenset((r["fact_key"], (r["director"] or "").casefold() or None) for r in results if r["status"] == "not_found")
