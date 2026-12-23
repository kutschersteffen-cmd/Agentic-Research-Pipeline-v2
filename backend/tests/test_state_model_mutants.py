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
