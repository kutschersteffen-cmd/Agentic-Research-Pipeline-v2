"""The analysis of one ballot item (spec voting-rules-engine, slice 5): the questions per kind and the document an analysis keeps.
`answers`, `model` and `finished_at` belong together: the run that wrote the answers. A later run that is queued, running or
failed leaves them as they were.
The model calls live in `arp.domains.stewardiq.vote_analysis`.

An analysis is `queued`, then `running`, then `done` or `failed`; an item has at most one that is `queued` or `running`. It never
changes a recommendation."""

from __future__ import annotations

from datetime import UTC, datetime

from arp.db.json_document_repo import JsonDocumentRepo
from arp.stewardship.style import load

NAMESPACE = "vote_analyses"
ACTIVE = ("queued", "running")


class AlreadyRunning(Exception):
    """An analysis of this item is queued or running."""


def questions(kind: str, contested: bool = False) -> list[dict]:
    """The questions for an item of this kind (`id`, `question`); none for a kind the file does not list."""
    key = "contested_director_election" if kind == "director_election" and contested else kind
    return load("vote_dossier_questions.json").get(key, [])


def repo(dsn: str) -> JsonDocumentRepo:
    return JsonDocumentRepo(dsn, NAMESPACE)


def queue(dsn: str, item_id: str, meeting_id: str, actor: str) -> None:
    """A `queued` analysis of the item; AlreadyRunning when one is going. The earlier answers, model and time stay until a new one is done."""

    def update(doc: dict | None) -> dict:
        if doc is not None and doc["status"] in ACTIVE:
            raise AlreadyRunning
        last = doc or {}
        return {"item_id": item_id, "meeting_id": meeting_id, "status": "queued", "started_by": actor, "queued_at": datetime.now(UTC).isoformat(),
                "error": None, "answers": last.get("answers", []), "model": last.get("model"), "finished_at": last.get("finished_at")}  # fmt: skip

    repo(dsn).update(item_id, update)


def _move(dsn: str, item_id: str, allowed: tuple[str, ...], patch: dict) -> bool:
    applied = []

    def update(doc: dict | None) -> dict:
        if doc is None:
            raise KeyError(item_id)  # nothing is written for an item without an analysis
        if doc["status"] not in allowed:
            return doc
        applied.append(True)
        return {**doc, **patch}

    repo(dsn).update(item_id, update)
    return bool(applied)


def start(dsn: str, item_id: str) -> bool:
    return _move(dsn, item_id, ACTIVE, {"status": "running"})


def finish(dsn: str, item_id: str, answers: list[dict], model: str) -> bool:
    return _move(
        dsn,
        item_id,
        ("running",),
        {"status": "done", "answers": answers, "model": model, "finished_at": datetime.now(UTC).isoformat()},
    )


def fail(dsn: str, item_id: str, error: str) -> bool:
    return _move(dsn, item_id, ACTIVE, {"status": "failed", "error": error})


def get(dsn: str, item_id: str) -> dict | None:
    return repo(dsn).get(item_id)
