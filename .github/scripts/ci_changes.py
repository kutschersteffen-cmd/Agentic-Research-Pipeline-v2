"""Which CI jobs a pull request needs, from the files its merge commit changes (`git diff HEAD^1 HEAD`; in a merge-queue
run `git diff $CI_DIFF_BASE HEAD`, the group's base sha, so earlier queue entries count too).

Prints `backend=`, `frontend=`, `app=` (either of the two: E2E), `images=` (the container scan: a Dockerfile, the
dependency manifests an image installs, nginx.conf, the Trivy allow-list or ci.yml changed) and `sandbox_node=` (the
"Sandbox (node backend)" job: a file under sandbox/ or backend/scripts/e2e_stack.sh changed) and `pyversions=` (the
backend tests on Python 3.12 and 3.14: backend/pyproject.toml or ci.yml changed) and `journeys=` (the "Journeys (demo pack)"
job: the frontend sources, the API routers, the journey tests, the demo pack importer, the stack script or ci.yml changed) lines for $GITHUB_OUTPUT.
The first matching rule wins. A file no rule matches, or an empty list, runs everything, so a new folder is
safe by default. A path counts for a job when that job's build or tests read it. `--selftest` checks fixed cases.
"""
import os
import subprocess
import sys
import tempfile
from fnmatch import fnmatch

B, F, BF, NONE = {"backend"}, {"frontend"}, {"backend", "frontend"}, set()
RULES = [
    (".github/*", BF),
    ("frontend/src/api/openapi.json", BF),  # the API contract: backend's `export_openapi.py --check` reads it
    ("backend/arp/schemas/review.py", BF),  # frontend/tests/argusShowcaseFixesPr3.test.ts reads these two
    ("backend/arp/extraction/routing.py", BF),
    ("backend/tests/fixtures/rule_sentences.json", BF),  # frontend/tests/ruleSentence.test.ts
    ("backend/*", B),
    ("frontend/src/features/stewardiq/*", BF),  # backend job runs test_stewardiq_slicing_guards.py on every slice PR
    ("frontend/*", F),
    ("DESIGN.md", F),  # frontend/tests/designDoc.test.ts, workspaceCard.test.ts
    ("docs/transition_barrier/*", B),
    ("docs/INSTALLATION.md", B),
    ("docs/*", NONE),
    (".claude/*", NONE),
    ("openwiki/*", NONE),
    ("notes/*", NONE),
    ("README.md", NONE),
    ("GLOSSARY.md", NONE),
]


IMAGE_FILES = (
    "*Dockerfile*", "docker-compose.yml", ".dockerignore", "frontend/nginx.conf", "frontend/package*.json",
    "backend/pyproject.toml", "sandbox/package*.json", ".github/allowlists/trivy.ignore", ".github/workflows/ci.yml",
)

# What the user journeys walk: the screens, the routers behind them, the tests and the data and stack they run on.
JOURNEY_FILES = (
    "frontend/src/*", "frontend/package*.json", "frontend/index.html", "frontend/vite.config.*", "backend/arp/api/routers/*", "backend/tests/e2e/journeys/*", "backend/scripts/demo_pack.py",
    "backend/scripts/e2e_stack.sh", ".github/workflows/ci.yml",
    # the backend packages behind the journeys' screens (the "Area" column of the journey catalog)
    "backend/arp/review/*", "backend/arp/core/review_state.py", "backend/arp/job_runtime/*", "backend/arp/company_data/*",
    "backend/arp/argus/*", "backend/arp/extraction/*", "backend/arp/agent/*", "backend/arp/rd_lab/*",
)


def changed_files(cwd=None):
    # --no-renames: a move lists its old path too, so `git mv backend/x.py docs/` still runs the backend job.
    # CI_DIFF_BASE (a merge-queue run: the sha of main the group is built on) widens the diff to every entry ahead plus
    # this one, whatever the queue's merge method; without it, HEAD^1 is the base of a PR's merge commit.
    cmd = ["git", "diff", "--no-renames", "--name-only", os.environ.get("CI_DIFF_BASE") or "HEAD^1", "HEAD"]
    return subprocess.run(cmd, cwd=cwd, check=True, capture_output=True, text=True).stdout.splitlines()


def jobs(files):
    files = [f for f in files if f]
    need = set() if files else BF
    for f in files:
        need |= next((areas for pattern, areas in RULES if fnmatch(f, pattern)), BF)
    sandbox_node = any(fnmatch(f, "sandbox/*") or f == "backend/scripts/e2e_stack.sh" for f in files)
    # An empty list runs everything; otherwise only a change an image is built from is scanned (a nightly scan covers the rest).
    images = not files or any(fnmatch(f, pattern) for f in files for pattern in IMAGE_FILES)
    pyversions = not files or any(f in ("backend/pyproject.toml", ".github/workflows/ci.yml") for f in files)
    journeys = not files or any(fnmatch(f, pattern) for f in files for pattern in JOURNEY_FILES)
    return {"backend": "backend" in need, "frontend": "frontend" in need, "app": bool(need), "images": images,
            "sandbox_node": sandbox_node, "pyversions": pyversions, "journeys": journeys}


CASES = [  # (name, changed files, jobs that run)
    ("frontend only", ["frontend/src/pages/Home.tsx", "frontend/tests/landing.test.ts"], "frontend app journeys"),
    ("backend only", ["backend/arp/api/main.py", "backend/tests/test_api.py"], "backend app"),
    ("transition research agents", ["backend/arp/domains/transition/research.py",
                                    "backend/tests/golden/transition_intel/cases.jsonl"], "backend app"),
    ("docs only", ["docs/superpowers/specs/2026-11-16-x-design.md", "README.md"], ""),
    (".claude only", [".claude/skills/steward/SKILL.md", ".claude/hooks/check.sh"], ""),
    ("mixed", ["backend/arp/api/main.py", "frontend/src/App.tsx", "docs/x.md"], "backend frontend app journeys"),
    (".github", [".github/scripts/test_guard.py", "docs/x.md"], "backend frontend app"),
    ("PRODUCT.md", ["PRODUCT.md"], "backend frontend app"),
    ("API contract", ["frontend/src/api/openapi.json"], "backend frontend app journeys"),
    ("review.py", ["backend/arp/schemas/review.py"], "backend frontend app"),
    ("routing.py", ["backend/arp/extraction/routing.py"], "backend frontend app journeys"),
    ("rule_sentences.json", ["backend/tests/fixtures/rule_sentences.json"], "backend frontend app"),
    ("docs/transition_barrier", ["docs/transition_barrier/RULE_BOOK.md"], "backend app"),
    ("docs/INSTALLATION.md", ["docs/INSTALLATION.md"], "backend app"),
    ("DESIGN.md", ["DESIGN.md"], "frontend app"),
    ("stewardiq frontend", ["frontend/src/features/stewardiq/x.tsx"], "backend frontend app journeys"),
    ("unknown top-level file", ["docker-compose.yml"], "backend frontend app images"),
    ("backend Dockerfile", ["backend/Dockerfile"], "backend app images"),
    ("backend dependencies", ["backend/pyproject.toml"], "backend app images pyversions"),
    ("ci.yml", [".github/workflows/ci.yml"], "backend frontend app images pyversions journeys"),
    ("frontend lockfile", ["frontend/package-lock.json"], "frontend app images journeys"),
    ("trivy allow-list", [".github/allowlists/trivy.ignore"], "backend frontend app images"),
    ("empty list", [], "backend frontend app images pyversions journeys"),
    ("sandbox", ["sandbox/py/runner.mjs"], "backend frontend app sandbox_node"),
    ("api router", ["backend/arp/api/routers/rd_lab.py"], "backend app journeys"),
    ("journey tests", ["backend/tests/e2e/journeys/test_journeys.py"], "backend app journeys"),
    ("e2e_stack.sh", ["backend/scripts/e2e_stack.sh"], "backend app sandbox_node journeys"),
]


def renamed_into_docs():
    """The files changed_files() sees after `git mv backend/x.py docs/x.py`, in a scratch repo."""
    with tempfile.TemporaryDirectory() as d:
        git = lambda *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=d, check=True, capture_output=True)
        git("init", "-q")
        subprocess.run(["mkdir", "backend", "docs"], cwd=d, check=True)
        open(f"{d}/backend/x.py", "w").write("x = 1\n" * 20)
        git("add", "-A")
        git("commit", "-qm", "base")
        git("mv", "backend/x.py", "docs/x.py")
        git("commit", "-qm", "move")
        return changed_files(d)


def selftest():
    bad = 0
    for name, files, want in CASES + [("move backend/ into docs/ (git)", renamed_into_docs(), "backend app")]:
        got = " ".join(job for job, run in jobs(files).items() if run)
        bad += got != want
        print(f"{'ok  ' if got == want else 'FAIL'} {name:31} runs: {got or '(none)'}" + ("" if got == want else f"  expected: {want}"))
    return 1 if bad else 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--selftest"]:
        sys.exit(selftest())
    for job, run in jobs(changed_files()).items():
        print(f"{job}={'true' if run else 'false'}")
