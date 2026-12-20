"""`arp runs import-files`: copies the run files that older versions wrote into the run tables (spec postgres-job-engine,
slice 4) and the run inputs (spec run-inputs-in-postgres, slice 1). The only module that still names the old file names.
The files are left where they are.

A stream, snapshot, trace or input that already has rows for its run is skipped, so a second import copies nothing."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select

from arp.core.atomic_io import read_text_utf8
from arp.core.jsonl_io import read_jsonl
from arp.db.models import Run
from arp.db.run_files import _jsonb_safe
from arp.db.session import transaction
from arp.db.trace_models import RUN_INPUT_NAMES, RunInput, RunLog, RunSnapshot, RunTrace

_STREAM_FILES = {"events": "events.jsonl", "live_log": "live_log.jsonl", "restatements": "restatement_candidates.jsonl"}
_SCREENING_FILE = "screening.jsonl"  # a stream of its own: its rows are counted apart from the log rows
_BLANK_LIVE_LINE = {"at": "", "company": "", "text": ""}  # keeps the numbering of an undecodable live-log line


@dataclass
class ImportCounts:
    runs: int = 0
    log_rows: int = 0
    snapshots: int = 0
    traces: int = 0
    inputs: int = 0
    screening_rows: int = 0

    def summary(self) -> str:
        return (f"imported {self.runs} runs: {self.log_rows} log rows, {self.snapshots} snapshots, {self.traces} traces, "
                f"{self.inputs} run inputs, {self.screening_rows} screening rows")


def _log_rows(path: Path, stream: str) -> list[dict]:
    if stream != "live_log":
        return read_jsonl(path)
    rows = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.strip():
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                rows.append(_BLANK_LIVE_LINE)
    return rows


def _json_files(folder: Path) -> dict[str, dict]:
    out = {}
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        try:
            out[path.stem] = json.loads(read_text_utf8(path))
        except (OSError, ValueError):
            continue
    return out


def _import_run(s, run_dir: Path, counts: ImportCounts) -> bool:
    run_id = run_dir.name
    copied = False
    for stream, name in _STREAM_FILES.items():
        path = run_dir / name
        if not path.is_file() or s.scalar(select(RunLog.id).where(RunLog.run_id == run_id, RunLog.stream == stream).limit(1)):
            continue
        rows = _log_rows(path, stream)
        s.add_all(RunLog(run_id=run_id, stream=stream, body=_jsonb_safe(row)) for row in rows)
        counts.log_rows += len(rows)
        copied |= bool(rows)
    screening = run_dir / _SCREENING_FILE
    if screening.is_file() and not s.scalar(select(RunLog.id).where(RunLog.run_id == run_id, RunLog.stream == "screening").limit(1)):
        rows = read_jsonl(screening)
        s.add_all(RunLog(run_id=run_id, stream="screening", body=_jsonb_safe(row)) for row in rows)
        counts.screening_rows += len(rows)
        copied |= bool(rows)
    for name in RUN_INPUT_NAMES:
        path = run_dir / f"{name}.json"
        if not path.is_file() or s.get(RunInput, (run_id, name)) is not None:
            continue
        try:
            body = json.loads(read_text_utf8(path))
        except (OSError, ValueError):
            continue
        s.add(RunInput(run_id=run_id, name=name, body=_jsonb_safe(body)))
        counts.inputs += 1
        copied = True
    for snapshot_id, data in _json_files(run_dir / "snapshots").items():
        if s.get(RunSnapshot, (run_id, snapshot_id)) is None:
            s.add(RunSnapshot(run_id=run_id, snapshot_id=snapshot_id, data=_jsonb_safe(data)))
            counts.snapshots += 1
            copied = True
    for company_key, trace in _json_files(run_dir / "traces").items():
        if s.get(RunTrace, (run_id, company_key)) is None:
            s.add(RunTrace(run_id=run_id, company_key=company_key, trace=_jsonb_safe(trace)))
            counts.traces += 1
            copied = True
    return copied


def import_run_files(dsn: str, runs_dir: Path) -> ImportCounts:
    """Every folder of `runs_dir` that has a run row; folders without one are left alone."""
    counts = ImportCounts()
    folders = sorted(d for d in runs_dir.iterdir() if d.is_dir()) if runs_dir.is_dir() else []
    for folder in folders:
        with transaction(dsn) as s:
            if s.get(Run, folder.name) is None:
                continue
            counts.runs += _import_run(s, folder, counts)
    return counts
