"""A profile's stored test (spec argus-bench PT1..PT5): the real ProfileTestStore on Postgres, with a clock the model moves.
A POST is `start`; the job of a POST is `finish` with that POST's `started_at`; a job that is given up (a lost worker, the
two-hour timeout) finishes its test failed (`The test was interrupted.`). `delete` is what deleting the profile does to it."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule, run_state_machine_as_test

from arp.argus_bench import profile_test
from arp.argus_bench.bench import BenchReport
from arp.argus_bench.profile_test import INTERRUPTED as GIVE_UP_ERROR
from arp.argus_bench.profile_test import ProfileTestStore

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

# The production files this model checks (from backend/) and the commit they were last read against.
# `python scripts/state_model_mutants.py --stale` names the models whose files changed since SYNC: read the change,
# add a rule for any new transition, then set SYNC to that commit.
COVERS = ("arp/argus_bench/profile_test.py",)
SYNC = "b3c6effa6"

NAME = "Few"
REPORT = BenchReport(profile=NAME, settings={}, documents=0, pages=0, parse_seconds=None, seconds_per_page=None, gold_spans=0,
                     lost_spans=0, k=1, recall_at_5=None, recall_at_k=None, median_seconds_per_field=None, extraction=None)
INTERRUPTED = "The test was interrupted."


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 12, 12, 9, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


class ProfileTestMachine(RuleBasedStateMachine):
    def __init__(self, dsn: str, clock: Clock) -> None:
        super().__init__()
        self.store, self.clock = ProfileTestStore(dsn), clock
        self.store.delete(NAME)
        self.threads: list[str] = []  # the started_at of every POST that started a test: one thread each
        self.deleted = True  # no test document since the last delete

    def raw_running(self) -> bool:
        doc = self.store._repo.get(NAME)
        return doc is not None and doc["status"] == "running"

    def tick(self) -> None:
        self.clock.now += timedelta(seconds=1)  # so two POSTs never share a started_at

    @rule()
    def post(self):
        self.tick()
        before, running = self.store.read(NAME), self.raw_running()
        test, started = self.store.start(NAME)
        if running:
            assert (test, started) == (before, False) or "PT2" in KNOWN_BROKEN, "PT2: a POST while the test was running changed it"
        else:
            assert started and test.status == "running" and test.started_at == self.clock.now.isoformat() or "PT4" in KNOWN_BROKEN, (
                "PT4: a POST after a finished or interrupted test did not start a new one")
            self.threads.append(test.started_at)
        self.deleted = False

    @rule(which=st.integers(min_value=0, max_value=5))
    def a_job_is_given_up(self, which):
        self.tick()
        if not self.threads:
            return
        started_at = self.threads[which % len(self.threads)]
        before, raw = self.store.read(NAME), self.store._repo.get(NAME)
        self.store.finish(NAME, started_at, error=GIVE_UP_ERROR)  # what `on_fail` of the `profile_test` kind does
        after = self.store.read(NAME)
        if raw is not None and raw["status"] == "running" and started_at == raw["started_at"]:
            assert (after.status, after.error) == ("failed", INTERRUPTED) or "PT4" in KNOWN_BROKEN, f"PT4: a given-up test reads {after.status}"
        else:
            assert after == before or "PT5" in KNOWN_BROKEN, "PT5: a job that does not own the test wrote it"

    @rule(failed=st.booleans())
    def the_latest_thread_finishes_twice(self, failed):
        self.a_thread_finishes(len(self.threads) - 1, failed)
        self.a_thread_finishes(len(self.threads) - 1, not failed)

    @rule(which=st.integers(min_value=0, max_value=5), failed=st.booleans())
    def a_thread_finishes(self, which, failed):
        self.tick()
        if not self.threads:
            return
        started_at = self.threads[which % len(self.threads)]
        before, raw = self.store.read(NAME), self.store._repo.get(NAME)
        self.store.finish(NAME, started_at, report=None if failed else REPORT, error="boom" if failed else None)
        after = self.store.read(NAME)
        if raw is None:
            assert after is None or "PT3" in KNOWN_BROKEN, "PT3: a thread wrote a test after its profile was deleted"
        elif raw["status"] != "running":
            assert after == before or "PT1" in KNOWN_BROKEN, "PT1: a finished test changed without a new POST"
        elif started_at == raw["started_at"]:
            assert after.status == ("failed" if failed else "done"), "PT5: the job of the current POST did not finish its test"
        else:
            assert after == before or "PT5" in KNOWN_BROKEN, f"PT5: a job that does not own the test wrote it ({before} -> {after})"

    @rule()
    def delete_the_profile(self):
        self.tick()
        self.store.delete(NAME)
        self.deleted = True

    @invariant()
    def pt1_a_finished_test_does_not_change_on_its_own(self):
        before = self.store.read(NAME)
        self.clock.now += timedelta(milliseconds=1)
        assert self.store.read(NAME) == before or "PT1" in KNOWN_BROKEN, "PT1: a test changed by itself"

    @invariant()
    def pt3_no_test_after_the_profile_is_deleted(self):
        assert not self.deleted or self.store.read(NAME) is None or "PT3" in KNOWN_BROKEN, "PT3: a test exists after its profile was deleted"

    @invariant()
    def pt4_a_running_test_reads_running_until_its_job_ends(self):
        doc = self.store._repo.get(NAME)
        if doc is not None and doc["status"] == "running":
            assert self.store.read(NAME).status == "running" or "PT4" in KNOWN_BROKEN, "PT4: a running test reads as ended with no job ending it"


def test_profile_tests(pg):
    clock = Clock()
    with patch.object(profile_test, "_now", clock):
        run_state_machine_as_test(lambda: ProfileTestMachine(pg, clock), settings=settings.get_profile("state-models"))
