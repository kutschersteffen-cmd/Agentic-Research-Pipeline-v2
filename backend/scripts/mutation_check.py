#!/usr/bin/env python3
"""Mutation testing (mutmut) on changed backend modules, to check that the tests would catch a bug.

For each changed `arp/**/*.py` file, mutmut makes small deliberate bugs in it and runs only the tests
that run it (or, without a test map, import it). A mutant the tests don't catch ("survived") marks a spot where the tests are
weak; the script reports a score per file (killed / (killed + survived)) and shows the survivors.

Usage (from backend/):
    python scripts/mutation_check.py --base origin/main        files this branch changed
    python scripts/mutation_check.py --since "24 hours"        files main changed recently (nightly)
    options: --test-map FILE (tests per module from coverage contexts, built by scripts/mutation_test_map.py), --min-score 60 (exit 1 below it; default 0 = report only), --summary FILE (markdown),
             --part K/N (only every Nth changed file, from the Kth: the nightly job runs the parts side by side),
             --budget-minutes M (start no new file after M minutes and list the rest as not run, so the report always lands)
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

CFG = Path("setup.cfg")  # mutmut's fallback config; written per file, removed afterwards
SHOW_SURVIVORS = 5
FILE_TIMEOUT_MINUTES = 10  # a file that needs longer is judged on the mutants it got to; at 30 min a few such files used up the whole nightly budget
# mutmut 3.8 stops with exit 1 when no test runs a mutant: an empty __init__.py, or a file with only models.
_NOTHING_COVERED = ("could not find any test case for any mutant", "Unable to force test failures")
MAX_LEFT_OUT = 3  # tests that fail in mutmut's copy without any mutant, left out one by one
# Inside mutmut's backend/mutants/ copy, config.py's REPO_ROOT resolves to backend/, so every
# selected test that reads repo files (docs/, schemas/, ...) fails before a mutant runs.
SKIP = {
    "arp/config.py": "skipped: in mutmut's copy REPO_ROOT points at backend/",
    "arp/db/models.py": "skipped: models only; mutmut can't force a failure",
    "arp/db/postgres_models.py": "skipped: models only; mutmut can't force a failure",
    "arp/schemas/common.py": "skipped: shared enums; its 180+ importing tests include browser-only ones",
}


def git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout


def changed_files(base: str | None, since: str | None) -> list[str]:
    if base:
        out = git("diff", "--name-only", f"{base}...HEAD", "--", "arp/")
    else:
        out = git("log", f"--since={since}", "--name-only", "--format=", "--", "arp/")
    files = {f.removeprefix("backend/") for f in out.split()}
    return sorted(f for f in files if f.endswith(".py") and Path(f).exists())


def take_part(files: list[str], part: str | None) -> list[str]:
    """`K/N`: every Nth file from the Kth, so each part gets a mix of big and small modules; no part: all files."""
    k, n = (int(x) for x in (part or "1/1").split("/"))
    return files[k - 1 :: n]


def not_mutated(path: str, started: float, minutes: float) -> str | None:
    """Why a file gets no mutants: out of time budget (0 = no limit), or in SKIP."""
    if minutes and time.monotonic() - started > minutes * 60:
        return f"**not run**: the {minutes:g}-minute budget is used up"
    return SKIP.get(path)


TEST_MAP: dict[str, list[str]] = {}  # `--test-map`: module -> the test files that ran its lines (mutation_test_map.py)


def tests_for(path: str) -> list[str]:
    """The test files that ran a line of the module, when `--test-map` has it; else the ones that import it, as
    `arp.x.y` or `from arp.x import y`. Importing alone misses a module reached through a router, a facade or the app,
    and lists every test of a module only imported."""
    if mapped := [t for t in TEST_MAP.get(path, []) if Path(t).exists()]:
        return sorted(mapped)
    module = path[:-3].replace("/", ".").removesuffix(".__init__")
    package, _, name = module.rpartition(".")
    pattern = re.compile(rf"\b{re.escape(module)}\b|from {re.escape(package)} import [^\n]*\b{re.escape(name)}\b")
    return sorted(str(t) for t in Path("tests").rglob("test_*.py") if pattern.search(t.read_text(errors="ignore")))


def mutate(path: str, tests: list[str], left_out: tuple[str, ...] = ()) -> dict[str, list[str]]:
    """Run mutmut on one file; return mutant names grouped by outcome ("error": mutmut's last output lines,
    "out_of_time": present when the time ran out, beside the mutants judged until then; "timeout" is a single mutant that ran too long). A test that fails before any mutant runs, for
    example because it needs the real repo layout, is left out (`left_out`) and the file runs again."""
    selection = "".join(f"\n    {t}" for t in tests)
    CFG.write_text(
        f"[mutmut]\nsource_paths = arp/\nonly_mutate = {path}\nmutate_only_covered_lines = true\n"
        "also_copy =\n    scripts/\n    alembic.ini\n    migrations/\n"  # tests run inside mutants/: test_mutation_check.py reads scripts/, test_alembic_pg.py alembic.ini
        f"pytest_add_cli_args_test_selection ={selection}\n"
        + ("pytest_add_cli_args =" + "".join(f"\n    --deselect={t}" for t in left_out) + "\n" if left_out else "")
    )
    shutil.rmtree("mutants", ignore_errors=True)
    # Same REPO_ROOT problem as SKIP: tests that start the API check the rule book, so point at the real one.
    env = {
        **os.environ,
        "ARP_TRANSITION_BARRIER_DATA_DIR": str(Path("arp/transition_data/data/barrier").resolve()),
        "ARP_TRANSITION_ALIGNMENT_DATA_DIR": str(Path("arp/transition_data/data/alignment").resolve()),
    }
    groups: dict[str, list[str]] = {"left_out": list(left_out)} if left_out else {}
    run = None
    try:
        run = subprocess.run(["mutmut", "run"], capture_output=True, text=True, timeout=FILE_TIMEOUT_MINUTES * 60, env=env)
    except subprocess.TimeoutExpired:  # a module many slow tests run
        groups["out_of_time"] = []
        # run() kills mutmut only. Its forks would go on and write into the database the next file's tests use.
        # A fork that judges a mutant is called "mutmut: <mutant>", the pool's workers keep the name "mutmut run".
        subprocess.run(["pkill", "-9", "-f", "^mutmut: |mutmut run"])
    out = subprocess.run(["mutmut", "results", "--all", "true"], capture_output=True, text=True).stdout
    if run and run.returncode != 0 and any(words in run.stdout for words in _NOTHING_COVERED):
        groups["uncovered"] = []
    elif run and run.returncode != 0:
        failing = re.search(r"^FAILED (tests/\S+::\S+)", run.stdout, re.MULTILINE)
        if failing and failing[1] not in left_out and len(left_out) < MAX_LEFT_OUT:
            return mutate(path, tests, (*left_out, failing[1]))
        groups["error"] = (run.stdout + run.stderr).strip().splitlines()[-3:]
    for line in out.splitlines():
        name, sep, outcome = line.strip().rpartition(": ")
        if sep and "__mutmut_" in name:
            groups.setdefault(outcome, []).append(name)
    return groups


def link_repo_root(src: Path = Path(".."), dst: Path = Path(".")) -> list[Path]:
    """In mutmut's backend/mutants/ copy, code and tests resolve the repo root to backend/. Link each repo entry
    missing from backend/ (backend itself included, folders present in both merged entry by entry) so that
    REPO_ROOT / "docs" or REPO / "scripts" / "x.js" resolve. Returns the links made, for removal."""
    made = []
    for entry in sorted(src.iterdir()):
        target = dst / entry.name
        if entry.name == ".git" or target.is_symlink():
            continue
        if not target.exists():
            target.symlink_to(os.path.relpath(entry, dst))
            made.append(target)
        elif entry.is_dir() and target.is_dir() and entry.resolve() != target.resolve():
            made += link_repo_root(entry, target)
    return made


def score_of(groups: dict[str, list[str]]) -> str:
    killed, survived = len(groups.get("killed", [])), len(groups.get("survived", []))
    if not killed + survived:
        return "–"
    score = f"{100 * killed / (killed + survived):.0f}%"
    if "out_of_time" in groups:
        score += f" of those judged in {FILE_TIMEOUT_MINUTES} min, {len(groups.get('not checked', []))} left"
    return score


def left_out_of(groups: dict[str, list[str]]) -> str:
    return f"; without {', '.join(groups['left_out'])}, which fails without a mutant" if groups.get("left_out") else ""


def main() -> int:
    ap = argparse.ArgumentParser()
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--base")
    src.add_argument("--since")
    ap.add_argument("--min-score", type=float, default=0)
    ap.add_argument("--summary")
    ap.add_argument("--test-map", help="JSON from mutation_test_map.py: pick each module's tests from coverage, not only from imports")
    ap.add_argument("--part", help="K/N: run only every Nth changed file, starting with the Kth")
    ap.add_argument("--budget-minutes", type=float, default=0, help="start no new file after this long (0 = no limit)")
    args = ap.parse_args()
    if args.test_map:
        TEST_MAP.update(json.loads(Path(args.test_map).read_text()))

    files = changed_files(args.base, args.since)
    files = take_part(files, args.part)
    started = time.monotonic()
    lines = ["## Mutation check", ""]
    if not files:
        lines.append("No changed backend modules.")
    else:
        lines += ["| File | Tests used | Killed | Survived | Score |", "|---|---|---|---|---|"]
    total_killed = total_survived = 0
    failed = False
    details: list[str] = []
    links = link_repo_root()
    try:
        for f in files:
            if reason := not_mutated(f, started, args.budget_minutes):
                lines.append(f"| `{f}` | – | – | – | {reason} |")
                continue
            tests = tests_for(f)
            if not tests:
                lines.append(f"| `{f}` | none import it | – | – | **no tests** |")
                continue
            g = mutate(f, tests)
            if "uncovered" in g:
                lines.append(f"| `{f}` | {len(tests)} | – | – | no mutant is covered by these tests |")
                continue
            killed, survived = len(g.get("killed", [])), len(g.get("survived", []))
            if "out_of_time" in g and not killed + survived:
                lines.append(f"| `{f}` | {len(tests)} | – | – | **timed out** after {FILE_TIMEOUT_MINUTES} min, before the first mutant was judged |")
                continue
            if "error" in g:
                lines.append(f"| `{f}` | {len(tests)} | – | – | **mutmut failed**: {' / '.join(g['error'])[-160:]} |")
                failed = True
                continue
            total_killed += killed
            total_survived += survived
            lines.append(f"| `{f}` | {len(tests)} | {killed} | {survived} | {score_of(g)}{left_out_of(g)} |")
            for name in g.get("survived", [])[:SHOW_SURVIVORS]:
                diff = subprocess.run(["mutmut", "show", name], capture_output=True, text=True).stdout.strip()
                details += [f"<details><summary>{name}</summary>", "", "```diff", diff, "```", "</details>", ""]
    finally:
        for link in links:
            link.unlink()
        CFG.unlink(missing_ok=True)
        shutil.rmtree("mutants", ignore_errors=True)

    overall = 100 * total_killed / (total_killed + total_survived) if total_killed + total_survived else 100.0
    if files:
        lines += ["", f"Overall: {total_killed} killed, {total_survived} survived, score {overall:.0f}%."]
        if failed:
            lines.append("mutmut failed on at least one file (see the table), so the score is incomplete.")
    if details:
        lines += ["", f"### Surviving mutants (first {SHOW_SURVIVORS} per file): the tests miss these bugs", ""] + details
    report = "\n".join(lines) + "\n"
    print(report)
    if args.summary:
        with open(args.summary, "a") as fh:
            fh.write(report)
    return 1 if failed or overall < args.min_score else 0


if __name__ == "__main__":
    sys.exit(main())
