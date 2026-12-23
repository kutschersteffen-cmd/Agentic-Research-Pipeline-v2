"""`Write the formula` (spec rule-formulas, slice 2): one sentence in, a formula the parser accepts out."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from arp.api.auth import Principal, current_user
from arp.api.main import app
from arp.api.routers import rule_formulas
from arp.extraction.formula_draft import FormulaDraft
from tests.test_rule_formulas import _schema

URL = "/api/extraction/rules/formula/draft"
GOOD = FormulaDraft(formula="[Green capex] <= 3 * [Taxonomy-aligned capex]")
BAD = FormulaDraft(formula="[Nope] > 1")


@pytest.fixture
def ask(pg, monkeypatch, fake_llm):
    """ask(text, *answers of the model) -> the response and the model stand-in"""
    def _ask(text: str, *answers: FormulaDraft):
        llm = fake_llm({"FormulaDraft": list(answers)})
        monkeypatch.setattr(rule_formulas, "get_llm_client", lambda: llm)
        return TestClient(app).post(URL, json={"schema": _schema().model_dump(mode="json"), "text": text}), llm
    yield _ask
    app.dependency_overrides.clear()


def test_the_first_usable_answer_is_taken(ask):  # AC-55
    draft = GOOD.model_copy(update={"only_if": " [Claims progress] = yes ", "sectors": ["351", "utilities"]})
    r, llm = ask(" Green capex is at most three times the taxonomy figure ", draft)
    assert r.json() == {"formula": GOOD.formula, "only_if": "[Claims progress] = yes", "sectors": ["351"]}
    [prompt] = llm.prompts
    assert "- [Green capex]: number, in EUR\n" in prompt and "- [Claims progress]: yes or no\n" in prompt


def test_a_refused_answer_gets_one_more_try_with_the_reason(ask):
    r, llm = ask("x", BAD, GOOD)
    assert r.json()["formula"] == GOOD.formula
    assert "Reason: No field “Nope” in this schema." in llm.prompts[1]


@pytest.mark.parametrize("bad", [BAD, GOOD.model_copy(update={"only_if": "[Nope] = yes"})])
def test_two_refused_answers_end_it(ask, bad):  # AC-56
    r, llm = ask("x", bad, bad)
    assert (r.status_code, r.json()["detail"]) == (422, "ARP could not write a formula for this. Write it yourself or describe it differently.")
    assert len(llm.calls) == 2


@pytest.mark.parametrize("text, message", [("  ", "Write a sentence first."), ("x" * 1001, "The sentence is limited to 1000 characters.")])
def test_an_unusable_sentence_asks_no_model(ask, text, message):
    r, llm = ask(text)
    assert (r.status_code, r.json()["detail"], llm.calls) == (422, message, [])


def test_a_viewer_cannot_ask(ask):
    app.dependency_overrides[current_user] = lambda: Principal(user_id="v", name="V", role="viewer")
    assert ask("x")[0].status_code == 403
