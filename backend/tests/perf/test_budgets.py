"""The SQL budgets of backend/tests/perf/budgets.json hold, and the check notices when they do not.

`perf_budget.py check` seeds 100 and then 300 synthetic companies, calls every budgeted route and compares the statement
counts with the budgets (spec perf-harness, AC-21 to AC-23). It runs in a subprocess because it isolates the environment
(no ARP_* settings, empty data folders) so the counts are the same on every machine.
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
from pathlib import Path

import yaml

BACKEND = Path(__file__).resolve().parents[2]
BUDGETS = Path(__file__).with_name("budgets.json")
NIGHTLY = BACKEND / "scripts" / "perf_nightly.sh"
WORKFLOW = BACKEND.parent / ".github" / "workflows" / "perf-nightly.yml"


def run_check(dsn: str, *extra: str) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if not k.startswith("ARP_")}
    cmd = [sys.executable, str(BACKEND / "scripts" / "perf_budget.py"), "check", "--dsn", dsn, *extra]
    return subprocess.run(cmd, cwd=BACKEND, env=env, capture_output=True, text=True, timeout=600)


def fails(done: subprocess.CompletedProcess) -> str:
    """What to read when a check run went wrong: its FAIL lines and the end of stderr."""
    return "\n".join(line for line in done.stdout.splitlines() if line.startswith(("FAIL", "fail"))) + "\n" + done.stderr[-1500:]


def test_every_route_stays_within_its_sql_budget(fresh_db):  # AC-21
    done = run_check(fresh_db)
    assert done.returncode == 0, fails(done)
    assert done.stdout.splitlines()[-1] == "perf budgets: 0 problems"


def test_check_fails_over_budget_and_on_a_new_n_plus_one_or_a_route_without_budget(fresh_db, tmp_path):  # AC-21c, AC-22, AC-23
    """One run for three signals: GET /api/companies has a budget one too low, mandate names are read one by one, and a route has no entry."""
    budgets = json.loads(BUDGETS.read_text())
    over = budgets["GET /api/companies"]["max_sql"] - 1
    budgets["GET /api/companies"]["max_sql"] = over
    copy = tmp_path / "budgets.json"
    copy.write_text(json.dumps(budgets))

    done = run_check(fresh_db, "--budgets", str(copy), "--app", "tests.perf.mutated_app:app")

    assert done.returncode == 1, fails(done)
    out = done.stdout
    assert f"FAIL GET /api/companies: sql={over + 1} over max={over}" in out
    assert "FAIL GET /api/stewardship/mandates" in out
    assert "FAIL missing budget: GET /api/perf-probe" in out


def test_workflow_runs_nightly_on_main_and_reports_even_when_the_script_fails():  # AC-37
    wf = yaml.safe_load(WORKFLOW.read_text())
    job = wf["jobs"]["perf"]
    assert set(wf[True]) == {"schedule", "workflow_dispatch"}  # YAML reads the key `on` as True
    assert wf[True]["schedule"] == [{"cron": "17 2 * * *"}]
    assert job["if"] == "github.ref == 'refs/heads/main'" and job["timeout-minutes"] == 90
    assert job["services"]["postgres"]["image"] == "pgvector/pgvector:pg16"
    assert wf["permissions"] == {"contents": "read", "issues": "write"}
    steps = job["steps"]
    script = next(s for s in steps if s.get("run") == 'bash scripts/perf_nightly.sh "$DSN" perf-report')
    assert "continue-on-error" not in script and job["defaults"]["run"]["working-directory"] == "backend"
    after = steps[steps.index(script) + 1 :]
    assert len(after) == 4 and all(s["if"] == "always()" for s in after)
    assert "$GITHUB_STEP_SUMMARY" in after[0]["run"]
    assert after[1]["with"]["name"] == "perf-report" and after[1]["with"]["retention-days"] == 30
    assert "GH_TOKEN" not in job["env"] and all("GH_TOKEN" in s["env"] for s in after[2:])  # the token only where gh runs
    assert "perf-nightly" in after[2]["run"] and "Nightly performance report" in after[3]["run"]


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_nightly_defaults_to_1000_4000_10000_with_20_calls(tmp_path):  # AC-37b
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    (scripts / "perf_nightly.sh").write_text(NIGHTLY.read_text())
    stub = (
        "import http.server, os, sys\n"
        "open(os.environ['PERF_STUB_LOG'], 'a').write(os.path.basename(sys.argv[0]) + ' ' + ' '.join(sys.argv[1:]) + '\\n')\n"
        "if sys.argv[1:2] == ['serve']:  # answers like a server that is up\n"
        "    http.server.HTTPServer(('127.0.0.1', int(sys.argv[-1])), http.server.BaseHTTPRequestHandler).serve_forever()\n"
    )
    for name in ("perf_seed.py", "perf_budget.py"):
        (scripts / name).write_text(stub)
    log = tmp_path / "log.txt"
    env = {k: v for k, v in os.environ.items() if not k.startswith("PERF_")} | {"PERF_STUB_LOG": str(log), "PERF_PORT": str(_free_port())}

    done = subprocess.run(["bash", str(scripts / "perf_nightly.sh"), "dsn", str(tmp_path / "out")], env=env, capture_output=True, text=True, timeout=120)

    assert done.returncode == 0, done.stderr
    calls = [line.split() for line in log.read_text().splitlines()]
    seeds = [c[c.index("--companies") + 1] for c in calls if c[0] == "perf_seed.py"]
    timed = [(c[c.index("--companies") + 1], c[c.index("--calls") + 1]) for c in calls if c[:2] == ["perf_budget.py", "time"]]
    assert seeds == ["1000", "4000", "10000"]
    assert timed == [("1000", "20"), ("4000", "20"), ("10000", "20")]
    text = WORKFLOW.read_text()
    assert "PERF_SIZES" not in text and "PERF_CALLS" not in text
