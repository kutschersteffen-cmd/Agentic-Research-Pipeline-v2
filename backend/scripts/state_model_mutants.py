#!/usr/bin/env python3
"""Plants one bug at a time in a copy of backend/ and checks that the state-model tests catch it (spec state-model-tests).

A rule counts only once it has caught a bug. The bugs are listed in BUGS below and per model in
tests/state_models/mutants/<model>.py. For each of them the script copies backend/ to a temporary
folder (the working tree is never touched), applies the one text edit there, and runs the named test file against
the copy. Prints one line per bug: `<id>: caught`, `<id>: missed`, `<id>: skipped (known broken)` or `<id>: bad find`.

Usage (from backend/, with ARP_TEST_POSTGRES_DSN set): python scripts/state_model_mutants.py [--only B2]
Exit code: 0 when nothing is missed, 1 when a bug is missed, 2 when a `find` does not occur exactly once.
`--only <id>` plants only the bugs of one rule (`B2`) or one bug (`B2-1`): what a builder runs after adding a rule.
`--part 2/4` plants every 4th bug starting with the 2nd: the nightly runs the four parts as parallel jobs, each on its own database.
`--stale` plants nothing: it prints `<model>: stale (<files>)` for each model whose COVERS files changed since its
SYNC commit (exit 1), else `<model>: in sync`.
"""

import argparse
import ast
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
BATCH, REVIEW, PLAN = (f"tests/state_models/test_{name}.py" for name in ("batch_runs", "review_item", "plan_steps"))
JOB_MANAGER, JOBS = "arp/job_runtime/job_manager.py", "arp/job_runtime/jobs.py"
JOBM = "tests/state_models/test_jobs.py"
REVIEW_STATE, DECIDE, EXECUTOR = "arp/core/review_state.py", "arp/review/decide.py", "arp/orchestration/plan_executor.py"

# One bug per line. `id` is "<rule id>-<n>": the rule that has to notice it. Only the first four models are listed here;
# every other model keeps its bugs in tests/state_models/mutants/<model>.py (see load_mutant_files), so two PRs that
# add rules to different models do not touch the same lines.
# fmt: off
BUGS: list[dict] = [
    {"id": "B1-1", "file": JOBS, "find": "AND b.status IN ('queued', 'running')))", "replace": "AND b.status IN ('queued')))", "test": BATCH},
    {"id": "B2-1", "file": JOB_MANAGER, "find": "if manifest.cancel_requested:", "replace": "if False:", "test": BATCH},
    {"id": "B2-2", "file": JOB_MANAGER, "find": "if manifest.status == JobStatus.PENDING:", "replace": "if False:", "test": BATCH},
    {"id": "B3-1", "file": JOBS, "find": "(b.batch_index, b.id) < (j.batch_index, j.id)", "replace": "(b.batch_index, b.id) > (j.batch_index, j.id)", "test": BATCH},
    {"id": "B4-1", "file": JOB_MANAGER, "find": "if manifest.status == JobStatus.PENDING:", "replace": "if True:", "test": BATCH},
    {"id": "B5-1", "file": JOB_MANAGER, "find": "if manifest.cancel_requested:\n                manifest.status = JobStatus.CANCELLED", "replace": "if manifest.cancel_requested:\n                return", "test": BATCH},
    {"id": "B7-1", "file": "arp/job_runtime/batches.py", "find": "            jobs.finish_run(m.run_id)  # would ever read the request", "replace": "            pass", "test": BATCH},
    {"id": "B6-1", "file": JOB_MANAGER, "find": "elif manifest.cancel_requested and manifest.completed_count + manifest.failed_count < manifest.company_count:", "replace": "elif False:", "test": BATCH},
    {"id": "J1-1", "file": JOBS, "find": "WHERE j.status = 'queued' AND j.kind", "replace": "WHERE j.status IN ('queued', 'running') AND j.kind", "test": JOBM},
    {"id": "J2-1", "file": JOBS, "find": 'if run_id is not None and "uq_jobs_active_run" in str(exc):', "replace": "if False:", "test": JOBM},
    {"id": "J3-1", "file": JOBS, "find": "WHERE run_id = :run_id AND status = 'queued'\"),", "replace": "WHERE run_id = :run_id\"),", "test": JOBM},
    {"id": "J4-1", "file": JOBS, "find": "AND attempts < max_attempts", "replace": "AND attempts <= max_attempts", "test": JOBM},
    {"id": "J5-1", "file": JOBS, "find": "(b.batch_index, b.id) < (j.batch_index, j.id)", "replace": "false", "test": JOBM},
    {"id": "J6-1", "file": JOBS, "find": "WHERE j.status = 'queued' AND j.kind", "replace": "WHERE j.status NOT IN ('running', 'done', 'failed') AND j.kind", "test": JOBM},
    {"id": "J7-1", "file": JOBS, "find": "WHERE id = :id AND lease_owner = :owner AND status = 'running' RETURNING id", "replace": "WHERE id = :id AND status = 'running' RETURNING id", "test": JOBM},
    {"id": "J8-1", "file": JOBS, "find": "if kind.sweep is not None] + [sweep_runs]:", "replace": "if kind.sweep is not None] + []:", "test": JOBM},
    {"id": "R1-1", "file": REVIEW_STATE, "find": 's.state, s.effective, s.escalated = "final", row, False', "replace": 's.state, s.effective, s.escalated = "finalised", row, False', "test": REVIEW},
    {"id": "R2-1", "file": DECIDE, "find": 'raise DecisionError(409, "second review must be a different person")', "replace": "pass", "test": REVIEW},
    {"id": "R3-1", "file": REVIEW_STATE, "find": "ok = s.first is not None and agrees(s.first, row)", "replace": "ok = s.first is not None", "test": REVIEW},
    {"id": "R4-1", "file": REVIEW_STATE, "find": '("disagreed", None, row)', "replace": '("disagreed", s.first, row)', "test": REVIEW},
    {"id": "R5-1", "file": DECIDE, "find": "if not approver:", "replace": "if False:", "test": REVIEW},
    {"id": "R6-1", "file": DECIDE, "find": 'if s.state == "pending" and s.escalated and not approver:', "replace": "if False:", "test": REVIEW},
    {"id": "R7-1", "file": DECIDE, "find": 'return "second"', "replace": 's.second = {}; return "second"', "test": REVIEW},
    {"id": "R8-1", "file": REVIEW_STATE, "find": "            live.pop()", "replace": "            live.pop(0)", "test": REVIEW},
    {"id": "P1-1", "file": EXECUTOR, "find": 'store.set_status(plan_id, "done")', "replace": 'store.set_status(plan_id, "finished")', "test": PLAN},
    {"id": "P2-1", "file": EXECUTOR, "find": 'if same and old["status"] == "done":', "replace": "if False:", "test": PLAN},
    {"id": "P3-1", "file": EXECUTOR, "find": 'if same and old["status"] == "awaiting_review":', "replace": "if False:", "test": PLAN},
    {"id": "P4-1", "file": EXECUTOR, "find": '_STARTABLE = {"approved", "failed"}', "replace": '_STARTABLE = {"approved", "failed", "cancelled"}', "test": PLAN},
    {"id": "P5-1", "file": EXECUTOR, "find": 'if c["status"] == "awaiting_review":', "replace": "if False:", "test": PLAN},
    {"id": "P7-1", "file": JOBS, "find": 'if "uq_jobs_active_plan" in str(exc):', "replace": "if False:", "test": PLAN},
    {"id": "P6-1", "file": EXECUTOR, "find": "    except _AwaitingReview:\n        return \"awaiting_review\"", "replace": "    except _AwaitingReview:\n        store.set_status(plan_id, \"done\")\n        return \"awaiting_review\"", "test": PLAN},
]
# fmt: on
MUTANT_FILES = Path(__file__).resolve().parent.parent / "tests" / "state_models" / "mutants"


def constant(test_file: str, name: str, default=None):
    """A module-level constant of the test file (KNOWN_BROKEN, COVERS, SYNC), read without importing it."""
    for node in ast.parse((BACKEND / test_file).read_text()).body:
        target = node.target if isinstance(node, ast.AnnAssign) else node.targets[0] if isinstance(node, ast.Assign) else None
        if getattr(target, "id", None) == name:
            return ast.literal_eval(node.value)
    return default


def load_mutant_files() -> list[dict]:
    """The bugs of `tests/state_models/mutants/<model>.py` (its literal MUTANTS list), each for the test file
    `tests/state_models/test_<model>.py`. A file without that list stops the script: its bugs would otherwise
    go missing without a sound."""
    found: list[dict] = []
    for path in sorted(MUTANT_FILES.glob("*.py")):
        relative = str(path.relative_to(BACKEND))
        bugs = constant(relative, "MUTANTS")
        if bugs is None:
            sys.exit(f"{relative}: no literal MUTANTS list")
        found += [{**bug, "test": f"tests/state_models/test_{path.stem}.py"} for bug in bugs]
    return found


BUGS += load_mutant_files()


def known_broken(test_file: str) -> dict[str, str]:
    return constant(test_file, "KNOWN_BROKEN", {})


def models_with_sync() -> list[str]:
    tests = sorted((BACKEND / "tests" / "state_models").glob("test_*.py"))
    return [f"tests/state_models/{p.name}" for p in tests if constant(f"tests/state_models/{p.name}", "SYNC")]


def stale() -> int:
    found = unknown = False
    for model in models_with_sync():
        sync, covers = constant(model, "SYNC"), constant(model, "COVERS", ())
        log = ["git", "log", "--name-only", "--format=", f"{sync}..HEAD", "--", *covers]
        run = subprocess.run(log, cwd=BACKEND, capture_output=True, text=True)
        if run.returncode:
            print(f"{Path(model).stem}: SYNC {sync} is not in this clone's history (fetch with full depth)")
            unknown = True
            continue
        changed = sorted(set(run.stdout.split()))
        found |= bool(changed)
        print(f"{Path(model).stem}: " + (f"stale ({', '.join(changed)})" if changed else "in sync"))
    return 2 if unknown else 1 if found else 0


def edits(bug: dict) -> list[tuple[str, str]]:
    """The bug's edits of its file: `find` -> `replace`, and those in `also` where the code guards a rule twice."""
    return [(bug["find"], bug["replace"]), *bug.get("also", [])]


def check_finds() -> bool:
    ok = True
    for bug in BUGS:
        code = (BACKEND / bug["file"]).read_text()
        if any(code.count(find) != 1 for find, _ in edits(bug)):
            print(f"{bug['id']}: bad find")
            ok = False
    return ok


def run_bug(bug: dict) -> str:
    rule_id = bug["id"].split("-")[0]
    if rule_id in known_broken(bug["test"]):
        return "skipped (known broken)"
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "backend"
        shutil.copytree(BACKEND, copy, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", "*.egg-info"))
        target = copy / bug["file"]
        code = target.read_text()
        for find, replace in edits(bug):
            code = code.replace(find, replace)
        target.write_text(code)
        env = {**os.environ, "PYTHONPATH": str(copy), "PYTHONDONTWRITEBYTECODE": "1", "PYTHONHASHSEED": "0"}
        run = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", bug["test"]],
            cwd=copy, env=env, capture_output=True, text=True,
        )
    return "caught" if run.returncode != 0 and f"AssertionError: {rule_id}:" in run.stdout + run.stderr else "missed"


def part_of(bugs: list[dict], part: str) -> list[dict]:
    """Part `k/n`: every n-th bug from the k-th. The parts together hold each bug once, and each gets a mix of slow and quick models."""
    k, n = (int(x) for x in part.split("/"))
    return bugs[k - 1 :: n]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", help="a rule id (B2) or bug id (B2-1)")
    parser.add_argument("--part", help="`k/n`: every n-th bug from the k-th, so n jobs share the run")
    parser.add_argument("--stale", action="store_true")
    args = parser.parse_args()
    if args.stale:
        return stale()
    if not check_finds():
        return 2
    bugs = [b for b in BUGS if not args.only or args.only in (b["id"], b["id"].split("-")[0])]
    if not bugs:
        print(f"{args.only}: no such bug")
        return 2
    if args.part:
        bugs = part_of(bugs, args.part)
    results = []
    for bug in bugs:
        results.append(run_bug(bug))
        print(f"{bug['id']}: {results[-1]}", flush=True)
    return 1 if "missed" in results else 0


if __name__ == "__main__":
    sys.exit(main())
