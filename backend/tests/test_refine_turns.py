"""refine-chat: the turn log table, manifest fields and turn store."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from arp.db import models as m
from arp.db.session import transaction
from arp.job_runtime.jobs import enqueue
from arp.refine import turns


def test_second_running_turn_raises_busy(pg):
    turns.start_turn("rfp", "7", "alice", "shorten A2")
    with pytest.raises(turns.TurnBusy):
        turns.start_turn("rfp", "7", "bob", "again")
    assert turns.start_turn("rfp", "8", "bob", "other doc")
    assert turns.start_turn("deck", "7", "bob", "other kind")


def _age(tid, minutes=6):
    with transaction() as s:
        s.get(m.RefineTurn, tid).created_at = datetime.now(UTC) - timedelta(minutes=minutes)


def test_sweep_marks_interrupted(pg):
    tid = turns.start_turn("rfp", "7", "alice", "shorten A2")
    turns.save_progress(tid, done=1, total=3, result={"reply": "r", "changed": ["A2"]})
    _age(tid)
    assert turns.sweep(pg) == 1
    out = turns.turn_out(tid)
    assert (out["status"], out["error"], out["changed"], out["done"], out["total"]) == ("failed", "interrupted", ["A2"], 1, 3)
    assert turns.start_turn("rfp", "7", "alice", "retry")


def test_sweep_only_takes_old_turns_no_job_names(pg):
    young = turns.start_turn("rfp", "7", "alice", "m")
    queued = turns.start_turn("rfp", "8", "alice", "m")
    old = turns.start_turn("rfp", "9", "alice", "m")
    enqueue(pg, "refine_turn", {"turn_id": queued})
    for tid in (queued, old):
        _age(tid)
    assert turns.sweep(pg) == 1
    assert [turns.turn_out(t)["status"] for t in (young, queued, old)] == ["running", "running", "failed"]


def test_finish_frees_the_document_and_records_error(pg):
    tid = turns.start_turn("rfp", "7", "alice", "m")
    turns.finish_turn(tid, "failed", error="model down")
    out = turns.turn_out(tid)
    assert (out["status"], out["error"], out["reply"], out["check_figures"]) == ("failed", "model down", "", [])
    assert turns.start_turn("rfp", "7", "alice", "m2")


def test_a_swept_turn_stays_failed(pg):
    tid = turns.start_turn("rfp", "7", "alice", "m")
    _age(tid)
    assert turns.sweep(pg) == 1
    assert turns.finish_turn(tid, "done") is False
    assert turns.save_progress(tid, done=1, result={"reply": "late"}) is False
    out = turns.turn_out(tid)
    assert (out["status"], out["error"], out["done"], out["reply"]) == ("failed", "interrupted", 0, "")


def test_save_progress_merges_result(pg):
    tid = turns.start_turn("rfp", "7", "alice", "m")
    turns.save_progress(tid, result={"reply": "r"})
    turns.save_progress(tid, result={"changed": [1]})
    assert (turns.turn_out(tid)["reply"], turns.turn_out(tid)["changed"]) == ("r", [1])


def test_sweep_also_ends_the_refine_run_of_the_turn(pg, tmp_path):
    from arp.job_runtime.job_manager import JobManager
    from arp.schemas.common import JobStatus
    from arp.storage.run_store import RunStore

    store = RunStore(pg, tmp_path / "runs")
    tid, other = turns.start_turn("rfp", "7", "alice", "m"), turns.start_turn("rfp", "8", "alice", "m")
    runs = {t: JobManager(store).create_run("refine", {"turn_id": t, "kind": "rfp", "doc_id": str(t)}, 0).run_id for t in (tid, other)}
    _age(tid)
    assert turns.sweep(pg) == 1
    assert [store.load_manifest(runs[t]).status for t in (tid, other)] == [JobStatus.FAILED, JobStatus.RUNNING]
