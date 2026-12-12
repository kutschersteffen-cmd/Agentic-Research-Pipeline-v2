"""The 16-case BASF / Heidelberg Materials golden set runs offline (spec transition-pipeline-v2, AC-17a)."""
from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from arp.cli.golden_set import golden_set_app

CASES = Path(__file__).parent / "golden" / "transition_plan" / "basf_hm_2025_cases.json"


def test_golden_set_passes_its_thresholds_and_fails_an_impossible_one():
    ok = CliRunner().invoke(golden_set_app, ["transition-plan", "--cases", str(CASES)])
    assert ok.exit_code == 0, ok.output
    summary = json.loads(ok.output)
    assert summary["total_cases"] == 16
    assert summary["accuracy"] >= 0.9375 and summary["recall_at_3"] >= 0.90 and summary["grounding"] >= 0.90
    bad = CliRunner().invoke(golden_set_app, ["transition-plan", "--cases", str(CASES), "--min-accuracy", "1.01"])
    assert bad.exit_code == 1
