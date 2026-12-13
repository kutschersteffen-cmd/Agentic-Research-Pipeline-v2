"""Testing a profile from the app: the bench for one profile, run in the background and stored (spec `argus-bench`, slice 2).

One document per profile in `app_documents` (`argus_profile_tests`). It says `running` from a POST until its own thread
stores the report or the error. A test still `running` two hours after it started reads as failed: its thread was lost
to a restart."""

from __future__ import annotations

import asyncio
import logging
import threading
from datetime import UTC, datetime, timedelta
from typing import Literal

from pydantic import BaseModel

from arp.argus.profiles import ProfileSettings
from arp.argus_bench.bench import DEFAULT_CASES, BenchReport, run_bench
from arp.config import Settings
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.session import require_dsn
from arp.golden_set.precision import load_record_cases

logger = logging.getLogger(__name__)
NAMESPACE = "argus_profile_tests"
STALE_AFTER = timedelta(hours=2)


class ProfileTest(BaseModel):
    profile: str
    status: Literal["running", "done", "failed"]
    started_at: str
    finished_at: str | None = None
    report: BenchReport | None = None
    error: str | None = None


class ProfileTestView(BaseModel):
    profile: ProfileTest | None
    standard: ProfileTest | None


class _Dropped(Exception):
    """The result no longer belongs to the stored test; the write is rolled back."""


def _now() -> datetime:
    return datetime.now(UTC)


def _age(test: ProfileTest) -> timedelta:
    return _now() - datetime.fromisoformat(test.started_at)


def _is_live(test: ProfileTest) -> bool:
    return test.status == "running" and _age(test) < STALE_AFTER


def _as_read(test: ProfileTest) -> ProfileTest:
    if test.status == "running" and not _is_live(test):
        return test.model_copy(update={"status": "failed", "error": "The test was interrupted."})
    return test


class ProfileTestStore:
    def __init__(self, dsn: str) -> None:
        self._repo = JsonDocumentRepo(dsn, NAMESPACE)

    def read(self, name: str) -> ProfileTest | None:
        doc = self._repo.get(name)
        return None if doc is None else _as_read(ProfileTest.model_validate(doc))

    def start(self, name: str) -> tuple[ProfileTest, bool]:
        """Marks the profile's test running with a new `started_at`. A test that is running and under two hours old
        is returned as it is, and False says no thread is to be started for it."""
        started = False

        def change(cur: dict | None) -> dict:
            nonlocal started
            if cur is not None and _is_live(ProfileTest.model_validate(cur)):
                return cur
            started = True
            return ProfileTest(profile=name, status="running", started_at=_now().isoformat()).model_dump(mode="json")

        return ProfileTest.model_validate(self._repo.update(name, change)), started

    def finish(self, name: str, started_at: str, *, report: BenchReport | None = None, error: str | None = None) -> bool:
        """Stores a result, only for the test the calling thread started and only while it is running and fresh."""

        def change(cur: dict | None) -> dict:
            if cur is None:
                raise _Dropped
            test = ProfileTest.model_validate(cur)
            if test.status != "running":
                raise _Dropped
            if test.started_at != started_at:
                raise _Dropped
            if _age(test) >= STALE_AFTER:
                raise _Dropped
            done = test.model_copy(update={"status": "failed" if error else "done", "finished_at": _now().isoformat(),
                                           "report": report, "error": error})
            return done.model_dump(mode="json")

        try:
            self._repo.update(name, change)
        except _Dropped:
            return False
        return True

    def delete(self, name: str) -> None:
        self._repo.delete(name)


_ONE_AT_A_TIME = threading.Lock()  # a parse waiting on the process-wide Docling lock would be timed with its wait


def run_profile_test(name: str, profile: ProfileSettings, started_at: str, settings: Settings) -> None:
    """The thread's work: the bench for one profile with a stored parse, then its result stored. Never raises."""
    tests = ProfileTestStore(require_dsn(settings))
    try:
        with _ONE_AT_A_TIME:
            report = _bench_one(name, profile, settings)
    except Exception as exc:  # noqa: BLE001 - shown on the profile; nobody awaits this thread
        logger.exception("profile test of %s failed", name)
        tests.finish(name, started_at, error=f"{type(exc).__name__}: {exc}")
        return
    tests.finish(name, started_at, report=report)


def _bench_one(name: str, profile: ProfileSettings, settings: Settings) -> BenchReport:
    cases = settings.argus_bench_cases or DEFAULT_CASES
    labels = load_record_cases(settings.argus_bench_labels) if settings.argus_bench_labels else None
    return asyncio.run(run_bench(
        [(name, profile)], cases_file=cases, documents_dir=settings.argus_bench_documents_dir or cases.parent / "documents",
        app_settings=settings, reuse_parse=True, labels=labels))[0]


def start_thread(name: str, profile: ProfileSettings, started_at: str, settings: Settings) -> None:
    threading.Thread(target=run_profile_test, args=(name, profile, started_at, settings), daemon=True, name=f"profile-test-{name}").start()
