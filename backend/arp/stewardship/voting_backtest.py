"""The document a backtest of a guideline version keeps (spec voting-rules-engine, slice 3): its statuses and the check
`PolicyStore.activate` makes. The evaluation lives in `arp.domains.stewardiq.vote_backtest`.

A backtest is `queued`, then `running`, then `done` or `failed`. A `done` or `failed` one never changes again, and a
retry of the job (a lost worker) finds it `running` and goes on. Comparisons of policies (`vote_compare`) keep the same
statuses in a namespace of their own."""

from __future__ import annotations

from datetime import UTC, datetime

from arp.db.json_document_repo import JsonDocumentRepo
from arp.schemas.common import new_id

NAMESPACE = "vote_backtests"
FINAL = ("done", "failed")
NOT_FINISHED = "Rules need a finished backtest without conflicts"
STILL_RUNNING = "The backtest of these rules is still running. Try again when it is done."


def repo(dsn: str, namespace: str = NAMESPACE) -> JsonDocumentRepo:
    return JsonDocumentRepo(dsn, namespace)


def create(dsn: str, params: dict, actor: str) -> str:
    """A `queued` backtest with its parameters (`version`, `baseline_version`, `seasons`, `vote_source`, `provider`)."""
    backtest_id = new_id("vbt")
    repo(dsn).put(backtest_id, {"backtest_id": backtest_id, "status": "queued", **params, "created_by": actor,
                                "created_at": datetime.now(UTC).isoformat(), "error": None})  # fmt: skip
    return backtest_id


def _move(dsn: str, backtest_id: str, allowed: tuple[str, ...], patch: dict, namespace: str) -> bool:
    """Apply `patch` when the backtest is in one of `allowed` statuses; True when it did."""
    applied = []

    def update(doc: dict | None) -> dict:
        if doc is None:
            raise KeyError(backtest_id)  # nothing is written for an unknown backtest
        if doc["status"] not in allowed:
            return doc
        applied.append(True)
        return {**doc, **patch}

    repo(dsn, namespace).update(backtest_id, update)
    return bool(applied)


def start(dsn: str, backtest_id: str, namespace: str = NAMESPACE) -> bool:
    """`queued` or `running` becomes `running`; a finished backtest is left alone (False)."""
    return _move(dsn, backtest_id, ("queued", "running"), {"status": "running"}, namespace)


def finish(dsn: str, backtest_id: str, result: dict, namespace: str = NAMESPACE) -> bool:
    return _move(dsn, backtest_id, ("running",), {"status": "done", "result": result}, namespace)


def fail(dsn: str, backtest_id: str, error: str, namespace: str = NAMESPACE) -> bool:
    return _move(dsn, backtest_id, ("queued", "running"), {"status": "failed", "error": error}, namespace)


def get(dsn: str, backtest_id: str) -> dict | None:
    return repo(dsn).get(backtest_id)


def listed(dsn: str, version: int | None) -> list[dict]:
    """The backtests (newest first), of `version` when given."""
    docs = [doc for _, doc in repo(dsn).list_items() if version is None or doc.get("version") == version]
    return sorted(docs, key=lambda d: d["created_at"], reverse=True)


def gate_message(dsn: str, version: int) -> str | None:
    """None when a `done` backtest of exactly this version has at least one item and no conflict, else the refusal."""
    docs = listed(dsn, version)
    for doc in docs:
        total = (doc.get("result") or {}).get("total") or {}
        if doc["status"] == "done" and total.get("items", 0) >= 1 and not total.get("conflicts"):
            return None
    return STILL_RUNNING if docs and docs[0]["status"] in ("queued", "running") else NOT_FINISHED
