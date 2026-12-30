"""`arp agent calculation-words` (spec calculation-workbench, AC-177): the 24 descriptions of the golden file, answered by the stored answers (answered by
Claude, see the PR), pass; a call without an answer ends its case and is written out; the exit codes follow the minimum."""

# ruff: noqa: F811 - the fixtures are imported
from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from arp.cli import calculation_words_golden as golden
from arp.cli.agent import agent_app
from tests.test_argus_projects_api import run_store, settings  # noqa: F401 - fixtures

GOLDEN = Path(__file__).parent / "golden"
CASES = GOLDEN / "calculation_words.jsonl"
ANSWERS = json.loads((GOLDEN / "calculation_words_answers.json").read_text(encoding="utf-8"))


def test_the_golden_descriptions_pass_with_the_stored_answers(settings):
    cases = golden.load_cases(CASES)
    report = golden.run(cases, ANSWERS, settings)
    assert len(cases) == 24 and not report.waiting and not report.broke
    assert {c: why for c, why in report.results.items() if why} == {}


def test_a_call_without_an_answer_waits_and_a_wrong_formula_fails(settings):
    cases = [c for c in golden.load_cases(CASES) if c["id"] in ("f03", "m01", "f01")]
    wrong = json.loads(json.dumps({k: v for k, v in ANSWERS.items() if k in ("f03", "m01")}))
    wrong["f03"]["CalculationWords"][0]["formula"] = "[Revenue] / [Net income] * 100"
    report = golden.run(cases, wrong, settings)
    assert [w["case"] for w in report.waiting] == ["f01"] and report.waiting[0]["model"] == "TurnRouting"
    assert report.results["m01"] is None and "differs" in report.results["f03"]


def test_the_command_exits_by_the_minimum_and_by_waiting_calls(tmp_path, settings, monkeypatch):
    monkeypatch.setenv("ARP_POSTGRES_DSN", settings.postgres_dsn)
    answers = tmp_path / "answers.json"
    answers.write_text(json.dumps({k: v for k, v in ANSWERS.items() if k == "m01"}), encoding="utf-8")
    cases = tmp_path / "cases.jsonl"
    cases.write_text("\n".join(json.dumps(c) for c in golden.load_cases(CASES) if c["id"] == "m01") + "\n", encoding="utf-8")
    base = ["calculation-words", "--cases", str(cases), "--answers", str(answers)]
    ok = CliRunner().invoke(agent_app, [*base, "--min-pass", "1"])
    short = CliRunner().invoke(agent_app, [*base, "--min-pass", "2"])
    answers.write_text("{}", encoding="utf-8")
    out = tmp_path / "prompts.json"
    waits = CliRunner().invoke(agent_app, [*base, "--min-pass", "1", "--prompts-out", str(out)])
    assert (ok.exit_code, short.exit_code, waits.exit_code) == (0, 1, 2), (ok.output, short.output, waits.output)
    assert json.loads(out.read_text(encoding="utf-8"))[0]["case"] == "m01"
