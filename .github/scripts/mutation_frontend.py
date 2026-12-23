#!/usr/bin/env python3
"""Mutation testing (Stryker) on changed frontend files that a test imports.

Frontend twin of backend/scripts/mutation_check.py: plants small bugs in each changed
`frontend/src/**/*.ts(x)` file some `frontend/tests/*.test.ts(x)` imports, runs only those tests per mutant
(`node --test` for `.test.ts`, `vitest run` for `.test.tsx`), and reports a score per file plus the surviving
mutants (bugs the tests miss). Each file gets its own Stryker run, so one crash costs one file, not the report.
Files no test imports are listed as "no tests" rather than mutated, since every mutant there would survive;
type-only and generated files are listed as skipped, since there is nothing to run.

Usage (from the repo root):
    python3 .github/scripts/mutation_frontend.py --base=origin/main | --since="26 hours"
    options: --min-score 60 (exit 1 below it; default 0 = report only), --summary FILE,
             --budget-minutes M (start no new file after M minutes and list the rest as not run, so the report always lands)
"""

import argparse
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

FRONTEND = Path("frontend")
REPORT = FRONTEND / "reports" / "mutation" / "mutation.json"
STRYKER = ["npx", "--yes", "-p", "@stryker-mutator/core@10.0.0", "-p", "typescript@~6.0.2", "stryker", "run"]
SHOW_SURVIVORS = 5
# Stryker copies only frontend/ into <tempDirName>/sandbox-*/, so a test's "../../DESIGN.md" lands in the
# temp dir instead of the repo root. A copy there keeps those tests passing on the sandbox's initial run.
TEMP_DIR = FRONTEND / json.loads((FRONTEND / "stryker.config.json").read_text())["tempDirName"]


def git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout


def changed_files(base: str | None, since: str | None) -> list[str]:
    if base:
        out = git("diff", "--name-only", f"{base}...HEAD", "--", "frontend/src")
    else:
        out = git("log", f"--since={since}", "--name-only", "--format=", "--", "frontend/src")
    return sorted({f for f in out.split() if re.search(r"\.tsx?$", f) and Path(f).exists()})


def tests_for(path: str) -> list[str]:
    """Test files (`*.test.ts` and `*.test.tsx`, relative to frontend/) that import the file
    (`from "../src/lib/jobs.ts"` or without extension)."""
    stem = re.escape(str(Path(path).relative_to(FRONTEND).with_suffix("")))
    pattern = re.compile(rf"""from\s+["']\.\./{stem}(\.tsx?)?["']""")
    tests = sorted((FRONTEND / "tests").glob("*.test.ts*"))
    return [str(t.relative_to(FRONTEND)) for t in tests if t.suffix in (".ts", ".tsx") and pattern.search(t.read_text())]


_RUNTIME_EXPORT = re.compile(r"^\s*export\s+(default\b|async\b|function\b|const\b|let\b|var\b|class\b|enum\b|\{|\*)", re.M)


def skip_reason(path: str) -> str | None:
    """Why a file has nothing to mutate: generated, or only types (Stryker crashes on a file with no runtime code)."""
    if ".gen." in path:
        return "generated"
    if not _RUNTIME_EXPORT.search(Path(path).read_text()):
        return "types only"
    return None


def test_command(tests: list[str]) -> str:
    """One command for the tests that import the file: the node ones, then the vitest ones."""
    node = [t for t in tests if t.endswith(".test.ts")]
    vitest = [t for t in tests if t.endswith(".test.tsx")]
    parts = []
    if node:
        parts.append("node --test --experimental-strip-types " + " ".join(node))
    if vitest:
        parts.append("npx vitest run " + " ".join(vitest))
    return " && ".join(parts)


def ensure_local_stryker() -> None:
    """Stryker in the npx cache cannot import typescript: npx finds the app's own typescript (`~6.0.2`) in frontend/node_modules,
    skips installing it, and Stryker, living in the cache, then fails with ERR_MODULE_NOT_FOUND on every file. With Stryker
    in frontend/node_modules too (not saved to package.json), npx runs that one and finds typescript beside it."""
    if not (FRONTEND / "node_modules" / ".bin" / "stryker").exists():
        subprocess.run(["npm", "install", "--no-save", "--no-audit", "--no-fund", STRYKER[3]], cwd=FRONTEND, check=True)


def stryker(path: str, tests: list[str]) -> subprocess.CompletedProcess:
    config = json.loads((FRONTEND / "stryker.config.json").read_text())
    config["commandRunner"] = {"command": test_command(tests)}
    cfg = FRONTEND / "stryker.file.config.json"
    cfg.write_text(json.dumps(config))
    REPORT.unlink(missing_ok=True)
    try:
        return subprocess.run([*STRYKER, cfg.name, "--mutate", str(Path(path).relative_to(FRONTEND))], cwd=FRONTEND, capture_output=True, text=True)
    finally:
        cfg.unlink(missing_ok=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--base")
    src.add_argument("--since")
    ap.add_argument("--min-score", type=float, default=0)
    ap.add_argument("--summary")
    ap.add_argument("--budget-minutes", type=float, default=0, help="start no new file after this long (0 = no limit)")
    args = ap.parse_args()

    files = changed_files(args.base, args.since)
    lines = ["## Mutation check (frontend)", ""]
    if not files:
        lines.append("No changed frontend source files.")
    killed = survived = 0
    failed = ran = False
    details: list[str] = []
    if files:
        lines += ["| File | Tests used | Killed | Survived | Score |", "|---|---|---|---|---|"]
        ensure_local_stryker()
        TEMP_DIR.mkdir(exist_ok=True)
        shutil.copy("DESIGN.md", TEMP_DIR / "DESIGN.md")
    started = time.monotonic()
    for f in files:
        if args.budget_minutes and time.monotonic() - started > args.budget_minutes * 60:
            lines.append(f"| `{f}` | – | – | – | **not run**: the {args.budget_minutes:g}-minute budget is used up |")
            continue
        if reason := skip_reason(f):
            lines.append(f"| `{f}` | – | – | – | skipped: {reason} |")
            continue
        tests = tests_for(f)
        if not tests:
            lines.append(f"| `{f}` | none import it | – | – | **no tests** |")
            continue
        run = stryker(f, tests)
        if run.returncode != 0 or not REPORT.exists():
            failed = True
            tail = " / ".join((run.stdout + run.stderr).strip().splitlines()[-3:])[-200:]
            lines.append(f"| `{f}` | {len(tests)} | – | – | **Stryker failed**: {tail} |")
            continue
        ran = True
        report = json.loads(REPORT.read_text())
        for name, data in sorted(report["files"].items()):
            status = [m["status"] for m in data["mutants"]]
            k, s = status.count("Killed") + status.count("Timeout"), status.count("Survived") + status.count("NoCoverage")
            killed, survived = killed + k, survived + s
            lines.append(
                f"| `frontend/{name}` | {len(tests)} | {k} | {s} | {100 * k / (k + s):.0f}% |"
                if k + s
                else f"| `frontend/{name}` | {len(tests)} | 0 | 0 | – |"
            )
            source = data["source"].splitlines()
            missed = [m for m in data["mutants"] if m["status"] in ("Survived", "NoCoverage")]
            missed.sort(key=lambda m: m["mutatorName"] in ("StringLiteral", "ObjectLiteral"))  # logic first, labels last
            for m in missed[:SHOW_SURVIVORS]:
                line = m["location"]["start"]["line"]
                details += [
                    f"- `frontend/{name}:{line}` {m['mutatorName']}: `{source[line - 1].strip()[:100]}` → `{m.get('replacement', '')[:60]}`"
                ]
    overall = 100 * killed / (killed + survived) if killed + survived else 100.0
    if ran:
        lines += ["", f"Overall: {killed} killed, {survived} survived, score {overall:.0f}%."]
    if details:
        lines += ["", f"### Surviving mutants (first {SHOW_SURVIVORS} per file): the tests miss these bugs", ""] + details
    text = "\n".join(lines) + "\n"
    print(text)
    if args.summary:
        with open(args.summary, "a") as fh:
            fh.write(text)
    return 1 if failed or overall < args.min_score else 0


if __name__ == "__main__":
    sys.exit(main())
