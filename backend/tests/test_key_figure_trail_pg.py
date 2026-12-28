"""What the audit trail of an answer says about a key figure (spec agent-audit-trail, AC-22): its formula and every stored value that went in."""
from __future__ import annotations

import asyncio
import io
import re

import pytest
from openpyxl import load_workbook

from arp.agent import loop
from arp.agent.audit_files import as_xlsx
from arp.agent.audit_trail import build, work_out
from arp.agent.known_questions import route
from arp.agent.router import TurnRouting
from arp.config import get_settings
from arp.platform.semantic.key_figures import BY_ID
from tests.test_key_figures import ALPHA, BEFORE, OPENING, WHO, A, _facts, store  # noqa: F401  (store is a fixture)
from tests.test_vote_scope_pg import client  # noqa: F401  (client is a fixture)


def _trail(question: str, routing: TurnRouting):
    ask = loop.Ask(question=question, context={"workspace": "home"}, trust_floor="accepted", who=WHO, settings=get_settings(), skill=None, llm=None, base_prompt="")
    outcome = asyncio.run(loop.run(routing, ask))
    assert outcome["status"] == "done", outcome
    return build({"turn_id": "t", "question": question, "standalone_question": question, "reason": "test", "route": "read", "error": None, **outcome}, ask.log,
                 user_id="a", context={}, trust_floor="accepted")


@pytest.fixture
def nucor(client, store, monkeypatch):  # noqa: F811
    store(_facts(A, ALPHA), _facts(A, OPENING, BEFORE))
    monkeypatch.setattr("arp.agent.known_questions.company_id", lambda name: {"nucor": A}[name.lower()])


@pytest.mark.parametrize(("question", "result", "place"), [
    ("What is the return on equity of Nucor?", "20%", "Value of the input"), ("Wie hoch ist die Eigenkapitalrendite von Nucor?", "20%", "Wert des Eingangs")])
def test_the_trail_shows_the_formula_and_each_input(nucor, question, result, place):
    trail = _trail(question, route(question, []))
    step = trail.steps[2]
    assert "Return on equity = Net income / average(Equity)" in step.text
    figures, inputs = step.tables
    assert [row[:5] for row in inputs.rows] == [["Nucor", "Return on equity", "Net income", 2025, 90], ["Nucor", "Return on equity", "Equity", 2025, 500], ["Nucor", "Return on equity", "Equity", 2024, 400]]
    assert "Stored value" not in figures.columns and "Gespeicherter Wert" not in figures.columns  # ARP worked it out
    assert [(n.number, n.found.split(", ", 1)[1]) for n in trail.numbers] == [
        (result, "row 1, Return on equity, %" if place.startswith("Value") else "Zeile 1, Return on equity, %"),
        *((n, f"{'row' if place.startswith('Value') else 'Zeile'} {row}, {place}: {name}") for n, row, name in (("90", 1, "Net income"), ("500", 2, "Equity"), ("400", 3, "Equity")))]


def test_a_list_of_values_shows_what_went_into_the_key_figures_among_them(nucor):
    trail = _trail("ROE and revenue of Nucor", TurnRouting(route="read", capability="query_facts", args={"field_ids": ["roe", "prov:sec:revenue"], "company_ids": [A]},
                                                          standalone_question="ROE and revenue of Nucor", reason="test"))
    listed, inputs = trail.steps[2].tables
    assert listed.total_rows == 2 and {row[2] for row in inputs.rows} == {"Net income", "Equity"}


def test_every_key_figure_is_calculated_again_and_in_excel(nucor):
    from tests.test_key_figures import WANT

    for figure, want in WANT.items():
        name = BY_ID[figure].name
        trail = _trail(f"{name} of Nucor", TurnRouting(route="read", capability="query_companies", args={"columns": [{"metric": name}], "company_ids": [A]},
                                                       standalone_question=name, reason="test"))
        inputs = trail.steps[2].tables[1]
        checked = inputs.figures[0]
        assert (checked.label, checked.agrees) == (f"Nucor: {name}, 2025", True) and checked.again == pytest.approx(want), name
        book = load_workbook(io.BytesIO(as_xlsx(trail)))
        formula = next(c.value for row in book["Figures"].iter_rows() for c in row if isinstance(c.value, str) and c.value.startswith("=") and "'!$" in c.value and "IF" not in c.value)
        values = re.sub(r"'([^']+)'!(\$\w+\$\d+)", lambda m, book=book: repr(book[m[1]][m[2].replace("$", "")].value), formula)
        assert eval(values[1:]) == pytest.approx(want), formula  # noqa: S307  (numbers and signs only)
        inputs.rows[0][inputs.columns.index("Value of the input")] = 7  # a changed input shows
        assert work_out(trail).steps[2].tables[1].figures[0].agrees is False, name


def test_the_calculation_is_written_out_in_words(nucor):
    question = "Wie hoch ist die Eigenkapitalrendite von Nucor?"
    assert _trail(question, route(question, [])).steps[2].tables[1].figures[0].how == "(Net income 2025 ÷ ((Equity 2025 + Equity 2024) ÷ 2)) × 100"
