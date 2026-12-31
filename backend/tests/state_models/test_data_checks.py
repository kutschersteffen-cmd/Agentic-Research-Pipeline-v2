"""Data Checks (spec data-checks DC1, DC2): a check of the ontology rules is queued by a request, a release or the worker's clock, and
runs, fails, times out or loses its worker. The real start code (`arp/domains/data_hub/checks/run.py`) and the real result store run
on Postgres; the six rules are a stand-in that counts, and a worker is a step that moves the job row."""

from __future__ import annotations

import contextlib
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule, run_state_machine_as_test
from sqlalchemy import text

from arp.db.engine import get_engine
from arp.domains.data_hub.checks import run, store
from arp.domains.data_hub.ontology.check import RuleResult
from arp.domains.data_hub.ontology.rules import RULES
from arp.domains.data_hub.states import steps
from arp.job_runtime.jobs import recover

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

# The production files this model checks (from backend/) and the commit they were last read against.
COVERS = ("arp/domains/data_hub/checks/run.py", "arp/domains/data_hub/checks/store.py")
SYNC = "0b611d4a"

ACTIVE = "status in ('queued', 'running')"
NOTHING = {"counter": 0, "fail": False, "barrier": None}


def _counting_rules(dsn, *, examples=5, accepted=None, on_rule=None):
    """The six rules as a stand-in: each counts how many checks were made. One of them can be made to fail half way."""
    NOTHING["counter"] += 1
    results = []
    for number, one in enumerate(RULES, 1):
        on_rule(number)
        if NOTHING["fail"] and number == 3:
            raise RuntimeError("the database went away")
        results.append(RuleResult(one, NOTHING["counter"], 10, []))
    return results


def _meet_the_other_request(real_enqueue):
    """Both requests of one step reach the queue at the same moment, when nothing keeps them apart."""
    def enqueue(*args, **kwargs):
        barrier = NOTHING["barrier"]
        if barrier is not None:
            with contextlib.suppress(threading.BrokenBarrierError):
                barrier.wait(timeout=0.2)
        return real_enqueue(*args, **kwargs)
    return enqueue


class ChecksMachine(RuleBasedStateMachine):
    def __init__(self, dsn) -> None:
        super().__init__()
        self.dsn = dsn
        with get_engine(dsn).begin() as conn:
            conn.execute(text("DELETE FROM jobs"))
            conn.execute(text("DELETE FROM app_documents WHERE namespace = 'data_checks'"))
        NOTHING.update(counter=0, fail=False, barrier=None)
        self.created: list[datetime] = []  # when this model queued a check
        self.expected = None  # what the store holds

    def active(self) -> list[int]:
        with get_engine(self.dsn).connect() as conn:
            return [r[0] for r in conn.execute(text(f"SELECT id FROM jobs WHERE kind = 'data_check' AND {ACTIVE} ORDER BY id"))]

    def queued_by(self, start) -> None:
        """`start` asked for a check; it queued one only if none was queued or running."""
        had = self.active()
        queued = start()
        assert queued == (not had), f"DC1: a request with {len(had)} active checks queued={queued}"
        if queued:
            self.created.append(datetime.now(UTC))

    @rule()
    def request(self):
        self.queued_by(lambda: run.start_check(self.dsn))

    @rule()
    def two_requests_at_once(self):
        had = self.active()
        NOTHING["barrier"] = threading.Barrier(2)
        try:
            with ThreadPoolExecutor(2) as pool:
                answers = list(pool.map(lambda _: run.start_check(self.dsn), range(2)))
        finally:
            NOTHING["barrier"] = None
        assert sum(answers) == (0 if had else 1), f"DC1: two requests at once queued {sum(answers)} checks with {len(had)} active"
        self.created.extend([datetime.now(UTC)] * sum(answers))

    @rule()
    def a_release(self):
        had = self.active()
        steps._check_the_new_data(self.dsn)
        if not had:
            self.created.append(datetime.now(UTC))

    @rule(days_ahead=st.sampled_from([0, 1]))
    def the_clock_turns(self, days_ahead):
        now = datetime.now(UTC) + timedelta(days=days_ahead)
        since = now.replace(hour=1, minute=0, second=0, microsecond=0)
        since = since - timedelta(days=1) if since > now else since
        had = self.active()
        started = run.start_nightly_check(self.dsn, now)
        due = not had and not any(at >= since for at in self.created)
        assert started == due, f"DC1: the clock started={started} with {len(had)} active and a last check before {since}"
        if started:
            self.created.append(datetime.now(UTC))

    def move(self, status: str) -> int | None:
        active = self.active()
        if not active:
            return None
        with get_engine(self.dsn).begin() as conn:
            conn.execute(text("UPDATE jobs SET status = :s, attempts = 1 WHERE id = :i"), {"s": status, "i": active[0]})
        return active[0]

    @rule()
    def a_worker_takes_it(self):
        self.move("running")

    @rule()
    def it_finishes(self):
        job = self.move("running")
        if job is None:
            return
        before = store.read_result(self.dsn)
        run.run_check(self.dsn, job)
        self.end(job, "done")
        stored = store.read_result(self.dsn)
        assert stored["before"] == (before["last"] if before else None), "DC2: the result before the last one was not kept"
        assert stored["last"] != (before["last"] if before else None), "DC2: a check that finished stored no result"
        self.expected = stored

    @rule()
    def it_fails(self):
        job = self.move("running")
        if job is None:
            return
        NOTHING["fail"] = True
        try:
            with contextlib.suppress(RuntimeError):
                run.run_check(self.dsn, job)
        finally:
            NOTHING["fail"] = False
        self.end(job, "failed")

    @rule()
    def it_times_out(self):
        if (job := self.move("running")) is not None:
            self.end(job, "failed")

    @rule()
    def its_worker_is_lost(self):
        if (job := self.move("running")) is None:
            return
        with get_engine(self.dsn).begin() as conn:
            conn.execute(text("UPDATE jobs SET lease_owner = 'gone', lease_expires_at = now() - interval '1 minute' WHERE id = :i"), {"i": job})
        recover(self.dsn)

    def end(self, job: int, status: str) -> None:
        with get_engine(self.dsn).begin() as conn:
            conn.execute(text("UPDATE jobs SET status = :s WHERE id = :i"), {"s": status, "i": job})

    @invariant()
    def rules_hold(self):
        assert len(self.active()) <= 1, "DC1: more than one data_check job is queued or running"
        assert store.read_result(self.dsn) == self.expected, "DC2: the stored results changed without a check that finished"


def test_data_checks(pg):
    with patch.object(run, "check_ontology", _counting_rules), patch.object(run, "enqueue", _meet_the_other_request(run.enqueue)):
        run_state_machine_as_test(lambda: ChecksMachine(pg), settings=settings.get_profile("state-models"))
