"""voting-rules-engine slice 5 (AC-63): the golden command counts an answer as correct only with the expected value and a quote that is in the document.
The model is replaced by a stand-in; the real-model run needs a key."""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from arp.cli.voting import voting_app
from arp.domains.stewardiq.vote_analysis import Answer

CASES = Path(__file__).parent / "golden" / "vote_analysis" / "cases.json"


class Llm:
    """Answers each case as the file expects, with the first sentence of its document as the quote; `wrong` ids get `yes` or `no` swapped."""

    def __init__(self, wrong=()):
        self.cases = {c["document"][:40]: c for c in json.loads(CASES.read_text())["cases"]}
        self.wrong = set(wrong)

    async def complete_structured(self, *, system, prompt, output_model, **kwargs):
        case = next(c for key, c in self.cases.items() if key in prompt)
        value = case["expected"]
        if case["id"] in self.wrong:
            value = {"yes": "no", "no": "yes", "not_found": "yes"}[value]
        quote = case["document"].split(". ")[0] if value != "not_found" else None
        return Answer(value=value, document_id=case["id"], quote=quote), None


def run(monkeypatch, llm, *extra):
    monkeypatch.setattr("arp.llm.factory.build_llm_client", lambda settings: llm)
    return CliRunner().invoke(voting_app, ["analysis-golden", "--cases", str(CASES), *extra])


def test_the_golden_file_has_ten_items_of_three_kinds():
    cases = json.loads(CASES.read_text())["cases"]
    assert len(cases) == 10 and {c["expected"] for c in cases} <= {"yes", "no", "not_found"}
    assert sorted(c["kind"] for c in cases).count("merger_acquisition") == 3 and sum(c["kind"] == "say_on_pay" for c in cases) == 4


def test_the_command_passes_with_nine_of_ten_and_fails_with_eight(monkeypatch):  # AC-63
    ok = run(monkeypatch, Llm(wrong=["pay-1"]), "--min-correct", "0.9")
    assert ok.exit_code == 0 and "90% correct" in ok.output and "pay-1: expected yes, got no  <- wrong" in ok.output
    bad = run(monkeypatch, Llm(wrong=["pay-1", "deal-1"]), "--min-correct", "0.9")
    assert bad.exit_code == 1 and "80% correct" in bad.output
    assert run(monkeypatch, Llm(), "--min-correct", "1").exit_code == 0
