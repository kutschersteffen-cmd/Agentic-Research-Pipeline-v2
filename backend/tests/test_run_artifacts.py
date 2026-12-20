"""Spec postgres-job-engine slice 4: a run's log, snapshots and traces are rows (`run_log`, `run_snapshots`, `run_traces`)."""

from __future__ import annotations

import json

from sqlalchemy import func, select
from typer.testing import CliRunner

from arp.cli import runs as runs_cli
from arp.db.run_files_import import import_run_files
from arp.db.session import transaction
from arp.db.trace_models import RunLog
from arp.job_runtime.run_events import log_event, read_events
from arp.research.stock_inference.run import dump
from arp.research.stock_inference.schemas import InferRun, Selection
from arp.research.theme_trend import find_run
from arp.review.quality import _recent_timings
from arp.schemas.common import RunManifest


def _infer(run_id: str, taxonomy_id: str) -> dict:
    return dump(InferRun(run_id=run_id, stage="drafted", name="f", extractor_model="m", verifier_model="v",
                         taxonomy_id=taxonomy_id, mapping=[], selection=Selection(method="sample", cutoff_reason="all")))


def test_live_log_rows_are_counted_per_stream(run_store):
    log_event(run_store, "r1", "c1", "one")
    log_event(run_store, "r1", "c1", "two")
    run_store.append_event("r1", {"type": "run_failed"})  # another stream: not in the live log
    events, count = read_events(run_store, "r1")
    assert [e["text"] for e in events] == ["one", "two"] and count == 2
    after, count = read_events(run_store, "r1", after=1)
    assert [e["text"] for e in after] == ["two"] and count == 2
    assert read_events(run_store, "nobody") == ([], 0)


def test_restatements_events_and_snapshots_round_trip(run_store):
    run_store.append_restatement("r1", {"k": 1})
    run_store.append_event("r1", {"type": "x"})
    run_store.save_snapshot("r1", "s", {"a": 1})
    run_store.save_snapshot("r1", "s", {"a": 2})  # a second save replaces
    assert (run_store.read_restatements("r1"), run_store.read_events("r1"), run_store.read_snapshot("r1", "s")) == (
        [{"k": 1}], [{"type": "x"}], {"a": 2})


def test_find_run_reads_snapshots_of_runs_without_a_manifest(run_store):  # AC-89
    run_store.save_snapshot("run_b", "infer", _infer("run_b", "t2"))
    run_store.save_snapshot("run_a", "infer", _infer("run_a", "t1"))
    assert find_run(run_store, "t2").run_id == "run_b"
    assert find_run(run_store, "t3") is None


def test_recent_timings_read_the_run_traces(run_store):  # AC-89c
    run_store.save_manifest(RunManifest(run_id="r1", run_type="extraction"))
    field = {"seconds": {"extract": 3.0}, "extractor": {"input_tokens": 100}, "verifier": {"input_tokens": 50}}
    run_store.save_trace("r1", "c1", {"fields": {"f1": field, "f2": {"seconds": {}}}})
    assert _recent_timings(run_store) == [{"seconds": {"extract": 3.0}, "extractor": {"input_tokens": 100}, "verifier": {"input_tokens": 50}}]


def _old_run_folder(root, run_id):
    folder = root / run_id
    (folder / "snapshots").mkdir(parents=True)
    (folder / "traces").mkdir()
    (folder / "events.jsonl").write_text('{"type":"a"}\n{"type":"b"}\n')
    (folder / "live_log.jsonl").write_text('{"text":"1"}\nnot json\n{"text":"3"}\n')
    (folder / "restatement_candidates.jsonl").write_text('{"k":1}\n')
    (folder / "snapshots" / "state.json").write_text('{"a":1}')
    (folder / "traces" / "c1.json").write_text('{"fields":{}}')


def test_import_copies_the_files_once_and_leaves_them(run_store, tmp_path):  # AC-85, AC-86
    root = tmp_path / "old"
    _old_run_folder(root, "r_old")
    _old_run_folder(root, "r_no_row")  # a folder without a run row is left alone
    run_store.save_manifest(RunManifest(run_id="r_old", run_type="extraction"))
    counts = import_run_files(run_store.dsn, root)
    assert counts.summary() == "imported 1 runs: 6 log rows, 1 snapshots, 1 traces, 0 run inputs, 0 screening rows"
    assert (root / "r_old" / "events.jsonl").is_file()
    assert read_events(run_store, "r_old")[0][1] == {"at": "", "company": "", "text": ""}  # keeps the line numbering
    assert run_store.read_trace("r_old", "c1") == {"fields": {}} and run_store.read_snapshot("r_old", "state") == {"a": 1}
    assert import_run_files(run_store.dsn, root).summary() == "imported 0 runs: 0 log rows, 0 snapshots, 0 traces, 0 run inputs, 0 screening rows"
    with transaction(run_store.dsn) as s:
        assert s.scalar(select(func.count()).select_from(RunLog)) == 6


def test_import_files_command(run_store, tmp_path, monkeypatch):
    _old_run_folder(tmp_path / "old", "r1")
    run_store.save_manifest(RunManifest(run_id="r1", run_type="extraction"))
    monkeypatch.setattr(runs_cli, "get_settings", lambda: type("S", (), {"runs_dir": tmp_path / "unused", "postgres_dsn": run_store.dsn})())
    res = CliRunner().invoke(runs_cli.runs_app, ["import-files", "--runs-dir", str(tmp_path / "old")])
    assert res.exit_code == 0, res.output
    assert res.stdout.strip() == "imported 1 runs: 6 log rows, 1 snapshots, 1 traces, 0 run inputs, 0 screening rows"
    assert json.loads((tmp_path / "old" / "r1" / "traces" / "c1.json").read_text()) == {"fields": {}}
