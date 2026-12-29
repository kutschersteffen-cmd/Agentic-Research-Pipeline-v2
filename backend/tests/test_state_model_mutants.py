import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "state_model_mutants.py"
spec = importlib.util.spec_from_file_location("state_model_mutants", SCRIPT)
state_model_mutants = importlib.util.module_from_spec(spec)
spec.loader.exec_module(state_model_mutants)

BACKEND = SCRIPT.parent.parent


@pytest.mark.parametrize("bug", state_model_mutants.BUGS, ids=lambda b: f"{b['id']}-{Path(b['file']).name}")
def test_every_planted_bug_still_matches_the_code_exactly_once(bug):
    """The nightly `State-model mutants` job exits 2 on a find text that no longer matches (code moved on), which
    checks nothing; this catches it on the PR that moves the code."""
    assert (BACKEND / bug["file"]).read_text().count(bug["find"]) == 1


def test_the_parts_of_a_nightly_run_hold_every_bug_once():
    """The nightly job runs four parts side by side: a bug in two of them costs time, one in none is never planted."""
    parts = [state_model_mutants.part_of(state_model_mutants.BUGS, f"{k}/4") for k in range(1, 5)]
    ids = sorted(b["id"] + b["file"] for part in parts for b in part)
    assert ids == sorted(b["id"] + b["file"] for b in state_model_mutants.BUGS)
