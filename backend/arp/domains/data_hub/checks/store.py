"""What the Data Checks keep in `app_documents`: the last result with the one before it, the number of the rule a running check
is at, and the gaps a person accepted (one document each)."""

from __future__ import annotations

from datetime import UTC, datetime

from arp.db.json_document_repo import JsonDocumentRepo

NAMESPACE, ACCEPTED_NAMESPACE = "data_checks", "data_check_accepted"
RESULT, PROGRESS = "result", "progress"


def _repo(dsn: str) -> JsonDocumentRepo:
    return JsonDocumentRepo(dsn, NAMESPACE)


def read_result(dsn: str) -> dict | None:
    """`{"last": {at, took_s, rules: {id: {count, of}}}, "before": the same or None}`, None before the first check."""
    return _repo(dsn).get(RESULT)


def keep_result(dsn: str, last: dict) -> None:
    """The result stored so far becomes the one before; both sit in one document, so a failed write keeps the old pair."""
    repo = _repo(dsn)
    old = repo.get(RESULT)
    repo.put(RESULT, {"last": last, "before": old["last"] if old else None})


def keep_progress(dsn: str, job_id: int, rule: int) -> None:
    _repo(dsn).put(PROGRESS, {"job_id": job_id, "rule": rule})


def read_progress(dsn: str) -> dict | None:
    return _repo(dsn).get(PROGRESS)


# --- accepted gaps ---


def _accepted(dsn: str) -> JsonDocumentRepo:
    return JsonDocumentRepo(dsn, ACCEPTED_NAMESPACE)


def _doc_key(rule_id: str, key: str) -> str:
    return f"{rule_id}|{key}"


def accepted_gaps(dsn: str, rule_id: str) -> dict[str, dict]:
    """The accepted gaps of a rule by key: `{reason, by, at}`."""
    prefix = f"{rule_id}|"
    return {doc_key[len(prefix):]: doc for doc_key, doc in _accepted(dsn).list_items() if doc_key.startswith(prefix)}


def accept_gap(dsn: str, rule_id: str, key: str, reason: str, by: str) -> dict:
    entry = {"reason": reason, "by": by, "at": datetime.now(UTC).isoformat()}
    _accepted(dsn).put(_doc_key(rule_id, key), entry)
    return entry


def reopen_gap(dsn: str, rule_id: str, key: str) -> bool:
    return _accepted(dsn).delete(_doc_key(rule_id, key))
