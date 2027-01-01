"""Calculations, slice 7 (spec calculation-workbench, "In the chat"): Ask ARP prepares a formula, a case or a run and stores or starts nothing until
the button. Project P is the spec's, as in test_calculations_api; the model is a stand-in."""

# ruff: noqa: F811 - the fixtures are imported
from __future__ import annotations

import pytest
from sqlalchemy import text

from arp.agent.router import TurnRouting
from arp.api.auth import Principal, current_user
from arp.api.deps import get_llm_client
from arp.api.main import app
from arp.db.session import transaction
from arp.domains.argus.calculations.words import CalculationWords, NewField, Reading, Unclear
from arp.extraction.formula_draft import FormulaDraft
from arp.platform.llm.base import LLMUsage
from arp.runtime.container import wire
from tests.test_argus_project_setup import ESG
from tests.test_argus_projects_api import client, run_store, settings  # noqa: F401 - fixtures
from tests.test_calculation_cases_api import _approved, _decide, _stored
from tests.test_calculations_api import CALC, W1, E, _fid, p  # noqa: F401 - fixture

PROJECT = ESG.rsplit("/", 1)[1]
ESG_URL = ESG
ANN = Principal(user_id="ann", name="Ann", role="analyst", approves_own=True)
VIEWER = Principal(user_id="eve", name="Eve", role="viewer")
HALF = "[Renewable energy] / [Total energy use] * 50"
GAMMA = ("For Gamma use 100 MWh renewable and 400 MWh total energy use for 2025, both from the annual report, page 12, "
         "because the table was not read")
VALUES = [{"field": "Renewable energy", "number": 100, "unit": "MWh", "source": "Annual report, page 12"},
          {"field": "Total energy use", "number": 400, "unit": "MWh", "source": "Annual report, page 12"}]
NO_PROJECT = "Open the project in Argus and ask there. ARP calculates within one project."


class Model:
    """The router model and the step `Write the formula`: `steps` in order, the last repeating."""

    def __init__(self) -> None:
        self.steps: list[TurnRouting] = []
        self.asked = 0
        self.drafted = 0
        self.formula = W1
        self.prompts: list[str] = []
        self.said: list[CalculationWords] = []  # the answers of the step of "Described in words", the last one repeating
        self.words = 0
        self.word_prompts: list[str] = []

    async def complete_structured(self, *, system, prompt, output_model, **_kw):
        if output_model is CalculationWords:
            self.words += 1
            self.word_prompts.append(prompt)
            return self.said[min(self.words, len(self.said)) - 1], LLMUsage(provider="fake")
        if output_model is FormulaDraft:
            self.drafted += 1
            return FormulaDraft(formula=self.formula), LLMUsage(provider="fake")
        self.asked += 1
        self.prompts.append(prompt)
        return self.steps[min(self.asked, len(self.steps)) - 1], LLMUsage(input_tokens=1, output_tokens=1, provider="fake")


@pytest.fixture
def model(client):
    made = Model()
    app.dependency_overrides[get_llm_client] = lambda: made
    yield made
    app.dependency_overrides.pop(get_llm_client, None)


@pytest.fixture(autouse=True)
def one_person(client):
    app.dependency_overrides[current_user] = lambda: ANN
    wire()


@pytest.fixture
def w1(p):
    return p.release("Renewable share", W1)


def act(capability: str, **args) -> TurnRouting:
    return TurnRouting(route="act", capability=capability, args=args, standalone_question="s", reason="r")


def ask(client, model, routing: TurnRouting, question: str = "Please", thread_id: str | None = None, **context) -> dict:
    model.steps = [routing]
    model.asked = 0
    res = client.post("/api/agent/turns", json={"question": question, "context": {"workspace": "argus", "project_id": PROJECT, **context},
                                                **({"thread_id": thread_id} if thread_id else {})})
    assert res.status_code == 200, res.text
    return res.json()


def press(client, turn: dict, expect: int = 200):
    res = client.post(f"/api/agent/turns/{turn['turn_id']}/propose")
    assert res.status_code == expect, res.text
    return res.json()["proposal"] if expect == 200 else res.json()


def rows(card: dict) -> dict[str, tuple[str | None, str]]:
    return {c["label"]: (c["before"], c["after"]) for c in card["changes"]}


def calc_of(p, name: str) -> dict:
    return next(c for c in p.client.get(CALC).json()["calculations"] if c["name"] == name)


def case_routing(**more) -> TurnRouting:
    return act("propose_calculation_case", calculation="Renewable share", company="Gamma", year=2025, values=VALUES, reason="The table was not read", **more)


def test_a_typed_formula_stands_on_the_card_and_is_stored_by_the_button(p, w1, client, model):  # AC-132, AC-133, AC-134
    turn = ask(client, model, act("propose_calculation", calculation="Renewable share", text=HALF), "Use 50", calculation_id=w1["calculation_id"])
    card = turn["proposal"]
    assert (card["kind"], card["title"], card["subject"].endswith(": Renewable share"), card["state"]) == ("suggestion", "Suggest a formula", True, None)
    assert rows(card) == {"Formula": (W1, HALF)}
    assert (model.drafted, calc_of(p, "Renewable share")["has_suggestion"]) == (0, False)
    first = press(client, turn)
    assert first["state"] == "SAVED" and first["link"] == f"#/argus/projects/{PROJECT}/calculations/{w1['calculation_id']}"
    shown = p.client.get(f"{CALC}/{w1['calculation_id']}").json()
    assert (shown["suggestion"]["ways"], shown["released"]["ways"]) == ([HALF], [W1])
    p.client.post(f"{CALC}/{w1['calculation_id']}/suggestion", json={"rev": shown["rev"], "take": False})
    assert press(client, turn)["link"] == first["link"] and calc_of(p, "Renewable share")["has_suggestion"] is False  # a second press stores nothing


def test_a_formula_with_an_unknown_field_ends_the_turn(p, w1, client, model):  # AC-135
    refused = ask(client, model, act("propose_calculation", calculation="Renewable share", text="[Hydro power] * 2"))
    assert (refused["status"], refused["error"], refused["proposal"]) == ("failed", "No field “Hydro power” in this schema.", None)
    assert (model.words, model.drafted) == (0, 0)


def test_a_formula_typed_in_several_lines_is_stored_as_typed_even_when_the_model_joins_the_lines(p, w1, client, model):  # AC-132
    typed = "Part = [Renewable energy]\nAll = [Total energy use]\n[Part] / [All] * 50"
    joined = " ".join(typed.split())
    turn = ask(client, model, act("propose_calculation", calculation="Renewable share", text=joined), f"Use this for the calculation Renewable share:\n{typed}")
    assert (turn["status"], rows(turn["proposal"])["Formula"][1], turn["proposal"]["command"]["formula"]) == ("done", typed, typed)
    assert press(client, turn)["state"] == "SAVED"
    assert p.client.get(f"{CALC}/{w1['calculation_id']}").json()["suggestion"]["ways"] == [typed]


def test_a_field_the_extraction_calculates_gets_no_card_and_no_model_step(p, client, model, monkeypatch):  # AC-155
    from types import SimpleNamespace

    from arp.domains.argus.calculations import service

    monkeypatch.setattr(service, "_definition", lambda *_: SimpleNamespace(name="Emissions change", computed_from={"formula": "x"}, derived_rule=None))
    turn = ask(client, model, act("propose_calculation", calculation="Emissions change", text="the change of emissions"))
    assert (turn["status"], turn["error"], turn["proposal"], model.drafted) == ("failed", "Emissions change is already calculated in the extraction.", None, 0)


def test_the_router_model_is_told_the_calculations_of_the_project_and_what_they_read(p, w1, client, model):  # AC-137
    ask(client, model, act("propose_calculation", calculation="Renewable share", text=HALF))
    assert "Calculations of the open project: Renewable share reads Renewable energy, Total energy use" in model.prompts[0]


def test_a_case_card_shows_what_it_changes_and_stores_nothing_until_the_button(p, w1, client, model):  # AC-137, AC-138, AC-153
    p.step()
    turn = ask(client, model, case_routing(), GAMMA)
    card = turn["proposal"]
    assert (card["title"], card["subject"].endswith(": Renewable share, Gamma, 2025")) == ("Suggest a case", True)
    shown = rows(card)
    assert shown["Renewable energy"] == (None, "100.0 MWh") and shown["Total energy use"] == (None, "400.0 MWh")
    assert shown["Source of Renewable energy"] == (None, "Annual report, page 12")
    assert shown["Result"] == ("Missing: Renewable energy, Total energy use", "25.0 %") and shown["Reason"] == (None, "The table was not read")
    assert p.client.get(f"{CALC}/{w1['calculation_id']}/cases").json() == {"cases": []}
    saved = press(client, turn)
    assert saved["state"] == "SAVED" and saved["link"].endswith(f"/{w1['calculation_id']}/{p.g}?year=2025")
    (case,) = p.client.get(f"{CALC}/{w1['calculation_id']}/cases").json()["cases"]
    assert case["state"] == "suggested" and _stored(p, w1, p.g)["state"] == "missing"
    _decide(p, w1, case, "take")
    _decide(p, w1, case, "approve")
    p.step()
    assert (_stored(p, w1, p.g)["state"], _stored(p, w1, p.g)["value"]) == ("calculated", 25)


def test_the_year_of_the_tab_is_taken_when_nobody_says_one(p, w1, client, model):  # AC-153
    p.step()
    routing = act("propose_calculation_case", calculation="Renewable share", company="Gamma", values=VALUES, reason="The table was not read")
    assert ask(client, model, routing, GAMMA)["proposal"]["subject"].endswith(", Gamma, 2025")


@pytest.mark.parametrize("number, unit, question, expected", [
    (0.4, "GWh", "Gamma has 0,4 GWh total energy use", "400.0 MWh"),
    (0.4, "EUR", "Gamma has 0,4 EUR total energy use", "EUR does not fit Total energy use, which is in MWh."),
    (400, "MWh", "Gamma has total energy use", "Write the value of Total energy use as a number, for example 12,000."),
    (6, "million MWh", "Gamma has 6 million MWh total energy use", "6,000,000 MWh"),
    (12000, "MWh", "Gamma has 12.000 MWh total energy use", "12,000 MWh"),
    (-5, "MWh", "Gamma has -5 MWh total energy use", "-5.0 MWh"),
    (-5, "MWh", "Gamma has \u22125 MWh total energy use", "-5.0 MWh"),
    (5, "MWh", "Gamma has -5 MWh total energy use", "Write the value of Total energy use as a number, for example 12,000."),
    (-2025, "MWh", "Gamma has 2024-2025 MWh total energy use", "Write the value of Total energy use as a number, for example 12,000."),
    (2025, "MWh", "Gamma has 2024-2025 MWh total energy use", "2,025 MWh"),
])
def test_an_own_value_is_checked_against_the_question_and_the_unit(p, w1, client, model, number, unit, question, expected):  # AC-139, AC-140
    value = {"field": "Total energy use", "number": number, "unit": unit, "source": "Annual report, page 12"}
    turn = ask(client, model, act("propose_calculation_case", calculation="Renewable share", company="Gamma", year=2025, values=[value], reason="r"), question)
    if turn["status"] == "failed":
        assert turn["error"] == expected and turn["proposal"] is None
    else:
        assert rows(turn["proposal"])["Total energy use"][1] == expected


@pytest.mark.parametrize("more, text", [
    ({"values": [{"field": "Total energy use", "number": 400, "unit": "MWh"}]}, "Say where the value of Total energy use comes from, for example the report and its page."),
    ({"reason": ""}, "Say why Gamma is different."),
    ({"company": None}, "Say which company you mean."),
    ({"calculation": None}, "Say which calculation you mean."),
    ({"calculation": "Nothing"}, "No calculation called “Nothing”."),
    ({"company": "Nobody"}, "Nobody is no company of this project."),
    ({"values": [], "formula": None}, "Say what is different for Gamma: a value of its own, an input to leave out, or a formula."),
    ({"values": [{"field": "Fossil energy", "number": 4, "source": "s"}]}, "Renewable share does not read “Fossil energy”."),
    ({"values": [{"field": "Total energy use", "source": "s"}]}, "Write the value of Total energy use as a number, for example 12,000."),
    ({"formula": "[Hydro power] * 2"}, "No field “Hydro power” in this schema."),
])
def test_what_is_missing_is_asked_for_in_the_words_of_the_spec(p, w1, client, model, more, text):  # AC-141, AC-152
    args = {"calculation": "Renewable share", "company": "Gamma", "year": 2025, "values": VALUES, "reason": "The table was not read", **more}
    turn = ask(client, model, TurnRouting(route="act", capability="propose_calculation_case", args=args, standalone_question="s", reason="r"), GAMMA)
    assert (turn["status"], turn["error"], turn["proposal"]) == ("failed", text, None)
    assert p.client.get(f"{CALC}/{w1['calculation_id']}/cases").json() == {"cases": []}


def test_a_case_that_has_no_released_formula_and_other_asks_are_refused(p, client, model):  # AC-152
    p.create("Renewable share")
    assert "no released formula" in ask(client, model, case_routing(), GAMMA)["error"]
    other = ask(client, model, act("release_calculation", calculation="Renewable share"))
    assert other["error"] == "ARP can suggest a formula or a case and run the calculations. Release and approve in the tab Calculations."


def test_the_case_starts_from_the_approved_one_and_drops_what_the_new_formula_no_longer_reads(p, w1, client, model):  # AC-142, AC-158, AC-160
    _approved(p, w1, p.b, {"values": {_fid("Renewable energy"): {"leave_out": True}}, "accepted": "A check."})
    turn = ask(client, model, act("propose_calculation_case", calculation="Renewable share", company="Beta", year=2025, reason="The table is wrong", values=[
        {"field": "Total energy use", "number": 6000000, "unit": "MWh", "source": "Annual report, page 12"}]), "Beta has 6,000,000 MWh total energy use")
    shown = rows(turn["proposal"])
    assert (shown["Renewable energy"][1], shown["Total energy use"][1], shown["Accepted check"][1]) == ("Left out", "6,000,000 MWh", "A check.")
    press(client, turn)
    (suggested,) = (c for c in p.client.get(f"{CALC}/{w1['calculation_id']}/cases").json()["cases"] if c["state"] == "suggested")
    assert set(suggested["body"]["values"]) == {_fid("Renewable energy"), _fid("Total energy use")}
    only = ask(client, model, act("propose_calculation_case", calculation="Renewable share", company="Beta", year=2025, reason="Why not",
                                  formula="[Total energy use] / [Total energy use] * 100"))
    assert "Renewable energy" not in rows(only["proposal"]) and "Formula for Beta" in rows(only["proposal"])
    press(client, only)
    (newest,) = (c for c in p.client.get(f"{CALC}/{w1['calculation_id']}/cases").json()["cases"] if c["state"] == "suggested")
    assert newest["body"] == {"formula": "[Total energy use] / [Total energy use] * 100", "accepted": ["A check."]}


def _nothing_waits() -> None:
    """A release queues the step; this clears it."""
    with transaction() as s:
        s.execute(text("DELETE FROM jobs"))


def test_a_run_waits_for_its_button_and_a_second_call_does_not_queue_again(p, w1, client, model):  # AC-143, AC-156
    _nothing_waits()
    before = p.client.get(CALC).json()["last_run_at"]
    turn = ask(client, model, act("run_calculations"), "Run the calculations")
    card = turn["proposal"]
    assert (card["kind"], card["title"], rows(card), p.client.get(CALC).json()["last_run_at"]) == ("run", "Run the calculations", {"Released calculations": (None, "1")}, before)
    assert press(client, turn)["state"] == "STARTED"
    again = ask(client, model, act("run_calculations"), "Run the calculations")
    waiting = press(client, again)
    assert (waiting["state"], waiting["link"]) == ("ALREADY_WAITING", f"#/argus/projects/{PROJECT}/calculations")
    assert client.get(f"/api/agent/turns/{again['turn_id']}").json()["proposal"]["state"] == "ALREADY_WAITING"


def test_a_run_without_a_released_formula_and_without_a_project_fails(p, client, model):  # AC-144
    assert ask(client, model, act("run_calculations"))["error"] == "This project has no released formula to run yet."
    res = client.post("/api/agent/turns", json={"question": "Run", "context": {"workspace": "argus"}})
    assert res.json()["error"] == NO_PROJECT


def test_the_reads_take_the_project_of_the_page(p, w1, client, model):  # AC-145
    model.steps = [TurnRouting(route="read", capability="list_calculations", args={"project_id": "other"}, standalone_question="s", reason="r")]
    turn = client.post("/api/agent/turns", json={"question": "Which?", "context": {"workspace": "argus", "project_id": PROJECT}}).json()
    assert [c["name"] for c in turn["result"]["calculations"]] == ["Renewable share"]
    none = client.post("/api/agent/turns", json={"question": "Which?", "context": {"workspace": "argus"}}).json()
    assert none["error"] == NO_PROJECT


def test_the_reads_fill_in_what_the_model_left_out_from_the_tab(p, w1, client, model):
    p.step()
    model.steps = [TurnRouting(route="read", capability="explain_calculation", args={}, standalone_question="s", reason="r")]
    turn = client.post("/api/agent/turns", json={"question": "Why?", "context": {
        "workspace": "argus", "project_id": PROJECT, "calculation_id": w1["calculation_id"], "company_id": p.b, "year": 2025}}).json()
    assert (turn["status"], turn["result"]["company"], turn["result"]["state"]) == ("done", "Beta", "calculated")


def test_a_viewer_prepares_nothing_and_cannot_press_a_card(p, w1, client, model):  # AC-147
    turn = ask(client, model, act("propose_calculation", calculation="Renewable share", text=HALF))
    app.dependency_overrides[current_user] = lambda: VIEWER
    assert ask(client, model, act("propose_calculation", calculation="Renewable share", text=HALF))["error"] == "Your role can read but not change records."
    app.dependency_overrides[current_user] = lambda: Principal(user_id="ann", name="Ann", role="viewer")  # the asker, now a viewer
    assert press(client, turn, 403)["detail"] == "Your role can read but not change records."
    assert calc_of(p, "Renewable share")["has_suggestion"] is False


def test_the_chat_waits_until_the_button_and_the_audit_trail_says_what_happened(p, w1, client, model):  # AC-148
    turn = ask(client, model, act("propose_calculation", calculation="Renewable share", text=HALF))
    assert [t["status"] for t in client.get("/api/agent/turn-threads").json()] == ["waiting"]
    sentence = lambda: [s["text"] for s in client.get(f"/api/agent/turns/{turn['turn_id']}/audit").json()["trail"]["steps"]]  # noqa: E731
    assert "ARP prepared this. Nothing was stored or started." in sentence()
    press(client, turn)
    assert [t["status"] for t in client.get("/api/agent/turn-threads").json()] == ["done"]
    assert client.get("/api/agent/inbox").json() == []
    assert "ARP prepared this. It was stored as a suggestion when Ann pressed the button." in sentence()


def test_a_formula_for_a_field_without_a_calculation_creates_it_with_the_button(p, client, model):  # AC-155
    turn = ask(client, model, act("propose_calculation", calculation="Emissions change", text=E))
    assert all(c["name"] != "Emissions change" for c in p.client.get(CALC).json()["calculations"])
    assert rows(turn["proposal"]) == {"Formula": (None, E)} and turn["proposal"]["subject"].endswith(": Emissions change")
    press(client, turn)
    made = calc_of(p, "Emissions change")
    assert (made["has_suggestion"], made["released_version"]) == (True, None)


def test_a_card_that_no_longer_fits_answers_the_error_and_keeps_its_button(p, w1, client, model, monkeypatch):  # AC-154
    turn = ask(client, model, act("propose_calculation", calculation="Renewable share", text="[Fossil energy] / [Total energy use] * 100"))
    from arp.core.rule_formula import FormulaError
    from arp.domains.argus.calculations import compute

    def gone(*_a, **_k):
        raise FormulaError("No field “Fossil energy” in this schema.")

    monkeypatch.setattr(compute, "parse_ways", gone)
    res = press(client, turn, 422)
    assert res["detail"] == "No field “Fossil energy” in this schema."
    assert client.get(f"/api/agent/turns/{turn['turn_id']}").json()["proposal"]["state"] is None and calc_of(p, "Renewable share")["has_suggestion"] is False


def test_a_second_project_cannot_be_reached_through_a_card(p, w1, client, model):
    """The card names the project it was prepared for, so a changed context cannot send it elsewhere."""
    turn = ask(client, model, act("propose_calculation", calculation="Renewable share", text=HALF))
    assert turn["proposal"]["command"]["project_id"] == PROJECT


def test_mcp_lists_only_the_two_reads_of_calculations(client):  # AC-151
    headers = {"MCP-Protocol-Version": "2026-07-28", "Mcp-Method": "tools/list"}
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {"_meta": {"io.modelcontextprotocol/protocolVersion": "2026-07-28"}}}
    names = {t["name"] for t in client.post("/api/mcp", json=body, headers=headers).json()["result"]["tools"]}
    assert {n for n in names if "calculation" in n} == {"explain_calculation", "list_calculations"}
    assert "run_calculations" not in names


# --- slice 8: described in words -----------------------------------------------------------------------------------------

QUESTION = "How green is the energy Beta uses?"
GREEN = CalculationWords(target="Renewable share", formula=W1, reading=[Reading(words="green", meaning="Renewable energy"),
                                                                         Reading(words="the energy Beta uses", meaning="Total energy use")])
FOSSIL = CalculationWords(new_field=NewField(name="Fossil share", unit="%", description="Fossil energy as a share of total energy use."),
                          formula="[Fossil energy] / [Total energy use] * 100")
TOO_VAGUE = "ARP could not translate this. Describe it differently, or type the formula."
NAME_IT = "Name the number for this calculation. ARP does not choose one."


def ask_words(client, model, *answers: CalculationWords, question: str = QUESTION, thread_id: str | None = None, page: str | None = None,
              calculation: str | None = None) -> dict:
    """The router answers `propose_calculation` with the question as `text`; the step of the words answers `answers`, the last one repeating.
    `page`: the calculation the tab shows."""
    model.said, model.words = list(answers), 0
    args = {"calculation": calculation} if calculation else {}
    return ask(client, model, act("propose_calculation", text=question, **args), question, thread_id, **({"calculation_id": page} if page else {}))


def test_a_description_becomes_a_card_that_says_how_each_phrase_was_understood(p, client, model):  # AC-161, AC-162
    turn = ask_words(client, model, GREEN)
    card = turn["proposal"]
    assert (card["kind"], card["title"], card["subject"].endswith(": Renewable share"), model.words) == ("suggestion", "Suggest a formula", True, 1)
    assert rows(card) == {"Formula": (None, W1), "Understood as": (None, "“green” = Renewable energy\n“the energy Beta uses” = Total energy use"),
                          "Gives": (None, "1 of 3 companies in 2025, for example Beta 24.0 %")}
    assert list(rows(card)) == ["Formula", "Understood as", "Gives"] and p.client.get(CALC).json()["calculations"] == []
    saved = press(client, turn)
    made = calc_of(p, "Renewable share")
    assert saved["state"] == "SAVED" and saved["link"].endswith(f"/calculations/{made['calculation_id']}") and made["has_suggestion"] is True
    assert p.client.get(f"{CALC}/{made['calculation_id']}").json()["suggestion"]["ways"] == [W1]


def test_an_input_the_project_lacks_ends_the_turn_and_is_never_replaced_by_a_similar_one(p, client, model):  # AC-163
    said = GREEN.model_copy(update={"missing": ["water per head"]})
    turn = ask_words(client, model, said, question="How much water per head does Beta use?")
    assert (turn["status"], turn["proposal"], model.words) == ("failed", None, 1)
    assert turn["error"] == "This project has no input for “water per head”. Add it in the tab Calculations, then ask again."


def test_words_that_fit_several_inputs_are_a_choice(p, client, model):  # AC-164
    said = GREEN.model_copy(update={"unclear": Unclear(words="the energy", fields=["Total energy use", "Grid power"])})
    turn = ask_words(client, model, said, question="What share of the energy is renewable?")
    assert (turn["status"], turn["error"], turn["choice"]) == ("failed", "Which one do you mean by “the energy”? Total energy use, Grid power",
                                                              {"typed": "the energy", "names": ["Total energy use", "Grid power"]})
    assert ask_words(client, model, GREEN, question="What share of Grid power is renewable?")["status"] == "done"


def test_a_number_nobody_gave_is_not_chosen_by_the_model(p, client, model):  # AC-165
    eighty = GREEN.model_copy(update={"formula": "[Renewable energy] / [Total energy use] * 80"})
    turn = ask_words(client, model, eighty)
    assert (turn["status"], turn["error"], model.words) == ("failed", NAME_IT, 2)
    turn = ask_words(client, model, eighty, question=f"{QUESTION} Take 80 as the factor.")
    assert (turn["status"], model.words, rows(turn["proposal"])["Formula"][1]) == ("done", 1, "[Renewable energy] / [Total energy use] * 80")


def test_a_formula_with_an_error_goes_back_to_the_model_once(p, client, model):  # AC-166
    bad = GREEN.model_copy(update={"formula": "[Hydro power] * 2"})
    turn = ask_words(client, model, bad)
    assert (turn["status"], turn["error"], model.words) == ("failed", "No field “Hydro power” in this schema.", 2)
    assert "No field “Hydro power” in this schema." in model.word_prompts[1] and bad.model_dump_json() in model.word_prompts[1]
    turn = ask_words(client, model, bad, GREEN)
    assert (turn["status"], rows(turn["proposal"])["Formula"][1], model.words) == ("done", W1, 2)


def test_readings_of_words_the_person_did_not_say_are_left_out_and_unnamed_inputs_are_added_by_arp(p, client, model):  # AC-167
    said = GREEN.model_copy(update={"reading": [Reading(words="green", meaning="Renewable energy"), Reading(words="solar roofs", meaning="on top")]})
    turn = ask_words(client, model, said)
    assert rows(turn["proposal"])["Understood as"][1] == "“green” = Renewable energy\nTotal energy use, added by ARP"


def test_a_new_calculated_value_adds_its_field_only_with_the_button_and_never_twice(p, w1, client, model, monkeypatch):  # AC-168, AC-169
    from arp.db.fields import SchemaRegistry
    from arp.domains.argus.calculations import service
    from arp.domains.argus.projects.store import ProjectError

    def main_fields() -> list[str]:
        ref = p.client.get(ESG_URL).json()["schema_ref"]
        return [f.name for f in SchemaRegistry(p.settings.postgres_dsn).get(ref["schema_id"], ref["version"]).fields]

    before = main_fields()
    turn = ask_words(client, model, FOSSIL, question="Which part of the energy is fossil?")
    card = turn["proposal"]
    assert (card["kind"], card["title"], card["subject"].endswith(": Fossil share")) == ("new_field", "Suggest a new calculated value", True)
    assert rows(card) == {"New field": (None, "Fossil share, %"), "Formula": (None, FOSSIL.formula),
                          "Understood as": (None, "Fossil energy, added by ARP\nTotal energy use, added by ARP"), "Gives": (None, "0 of 3 companies in 2025")}
    assert main_fields() == before
    real, failing = service.propose_formula, {"once": True}

    def fails_once(*args, **kw):
        if failing.pop("once", False):
            raise ProjectError("The store is busy.")
        return real(*args, **kw)

    monkeypatch.setattr(service, "propose_formula", fails_once)
    assert press(client, turn, 400)["detail"] == "The store is busy."
    assert client.get(f"/api/agent/turns/{turn['turn_id']}").json()["proposal"]["state"] is None
    done = press(client, turn)
    assert done["state"] == "SAVED" and main_fields().count("Fossil share") == 1 and len(main_fields()) == len(before) + 1
    made = [c for c in p.client.get(CALC).json()["calculations"] if c["name"] == "Fossil share"]
    assert len(made) == 1 and made[0]["has_suggestion"] is True and done["link"].endswith(made[0]["calculation_id"])
    assert press(client, turn)["link"] == done["link"] and main_fields().count("Fossil share") == 1


def test_a_correction_in_the_same_chat_makes_a_second_card_and_leaves_the_first(p, client, model):  # AC-170
    eighty = GREEN.model_copy(update={"formula": "[Renewable energy] / [Total energy use] * 80"})
    first = ask_words(client, model, eighty)
    assert first["status"] == "failed"
    second = ask_words(client, model, eighty, question=f"{QUESTION} Take 80 as the factor.", thread_id=first["thread_id"])
    fossil = CalculationWords(target="Renewable share", formula="[Fossil energy] / [Total energy use] * 80")
    third = ask_words(client, model, fossil, question=f"{QUESTION} Take 80 as the factor. Use fossil energy instead.", thread_id=first["thread_id"])
    assert (rows(third["proposal"])["Formula"][1], rows(second["proposal"])["Formula"][1]) == (fossil.formula, eighty.formula)
    assert client.get(f"/api/agent/turns/{second['turn_id']}").json()["proposal"] == second["proposal"]


def test_a_case_formula_in_words_is_written_for_the_calculation_of_the_case(p, w1, client, model):  # AC-171
    p.step()
    said = CalculationWords(target="Emissions change", formula="[Renewable energy] / [Grid power] * 100",
                            reading=[Reading(words="renewable", meaning="Renewable energy"), Reading(words="grid power", meaning="Grid power")])
    model.said, model.words = [said], 0
    question = "For Beta calculate renewable as a share of grid power for 2025, because it buys only from the grid"
    routing = act("propose_calculation_case", calculation="Renewable share", company="Beta", year=2025, formula="renewable as a share of grid power",
                  reason="it buys only from the grid")
    turn = ask(client, model, routing, question)
    card = turn["proposal"]
    assert (card["title"], card["subject"].endswith(": Renewable share, Beta, 2025")) == ("Suggest a case", True)
    shown = list(rows(card))
    assert shown[:2] == ["Formula for Beta", "Understood as"] and rows(card)["Understood as"][1] == "“renewable” = Renewable energy\n“grid power” = Grid power"
    assert rows(card)["Formula for Beta"] == (W1, "[Renewable energy] / [Grid power] * 100") and W1 in model.word_prompts[0]


def test_the_page_is_only_a_hint_for_a_description_but_names_the_calculation_of_a_typed_formula(p, client, model):  # AC-172
    page = p.create("Emissions change")["calculation_id"]
    typed = {"workspace": "argus", "project_id": PROJECT}
    model.steps = [act("propose_calculation", text=HALF)]
    res = client.post("/api/agent/turns", json={"question": HALF, "context": typed}).json()
    assert (res["status"], res["error"]) == ("failed", "Say which calculation you mean.")
    turn = ask_words(client, model, GREEN, page=page)
    assert turn["proposal"]["subject"].endswith(": Renewable share") and "may belong to Emissions change" in model.word_prompts[0]


def test_the_router_and_the_step_are_told_the_calculations_and_the_number_fields_of_the_project(p, w1, client, model):  # AC-173
    from arp.domains.argus import public as argus

    ask_words(client, model, GREEN, page=w1["calculation_id"])
    assert "Calculations of the open project: Renewable share reads Renewable energy, Total energy use" in model.prompts[0]
    assert "Number fields of the open project: Renewable energy; Fossil energy;" in model.prompts[0]
    assert "- [Renewable energy]: in MWh, d, 2 of 3 companies have a value" in model.word_prompts[0] and "may belong to Renewable share, whose released formula is:\n" + W1 in model.word_prompts[0]
    assert argus.calculation_names_line({}) == "" and argus.calculation_names_line({"workspace": "argus"}) == ""


def test_a_small_number_needs_a_reading_of_the_persons_own_words(p, client, model):  # AC-174
    average = CalculationWords(target="Renewable share", formula="([Renewable energy] + [Fossil energy]) / 2 / [Total energy use] * 100",
                               reading=[Reading(words="average", meaning="divided by 2")])
    question = "average of renewable energy and fossil energy, per cent of the total"
    turn = ask_words(client, model, average, question=question)
    assert turn["status"] == "done" and "“average” = divided by 2" in rows(turn["proposal"])["Understood as"][1].split("\n")
    plain = average.model_copy(update={"reading": []})
    turn = ask_words(client, model, plain, question=question)
    assert (turn["status"], turn["error"], model.words) == ("failed", NAME_IT, 2)


@pytest.mark.parametrize("answer", [
    CalculationWords(formula=W1),
    GREEN.model_copy(update={"missing": ["water per head"]}),
    GREEN.model_copy(update={"reading": [Reading(words="green", meaning="Grid power")]}),
], ids=["no target", "missing words not said", "reading names an input the formula does not read"])
def test_an_answer_that_does_not_hold_together_ends_the_turn_after_two_calls(p, client, model, answer):  # AC-175
    turn = ask_words(client, model, answer)
    assert (turn["status"], turn["error"], turn["proposal"], model.words) == ("failed", TOO_VAGUE, None, 2)


def test_words_that_are_no_part_of_a_number_are_shown_as_left_out(p, w1, client, model):  # AC-176
    said = GREEN.model_copy(update={"left_out": ["more than 20 %"]})
    turn = ask_words(client, model, said, question="Does more than 20 % of Beta's energy come from renewables?")
    assert rows(turn["proposal"])["Not in the formula"] == (None, "“more than 20 %”")


def test_the_editor_and_a_typed_formula_in_the_chat_do_not_use_the_step_of_the_words(p, w1, client, model, monkeypatch, fake_llm):  # AC-179
    from arp.api.routers import argus_calculations

    llm = fake_llm({"FormulaDraft": [FormulaDraft(formula=W1)]})
    monkeypatch.setattr(argus_calculations, "get_llm_client", lambda: llm)
    res = p.client.post(f"{CALC}/{w1['calculation_id']}/formula-draft", json={"text": "renewable share"})
    assert (res.status_code, res.json()) == (200, {"ways": [W1]}) and len(llm.prompts) == 1
    model.words = 0
    turn = ask(client, model, act("propose_calculation", calculation="Renewable share", text=HALF))
    assert (turn["status"], model.words) == ("done", 0)


def test_a_name_nobody_knows_is_the_name_of_the_new_value_when_the_formula_is_in_words(p, client, model):  # AC-180
    other = FOSSIL.model_copy(update={"new_field": NewField(name="Share of fossil", unit="%", description="Fossil energy against total energy use.")})
    turn = ask_words(client, model, other, question="Add a value called Fossil mix: fossil energy against total", calculation="Fossil mix")
    card = turn["proposal"]
    assert (card["kind"], card["subject"].endswith(": Fossil mix"), rows(card)["New field"]) == ("new_field", True, (None, "Fossil mix, %"))
    assert card["command"]["field"]["name"] == "Fossil mix" and "The person calls the new value “Fossil mix”" in model.word_prompts[0]
    even_when_the_step_gives_a_target = CalculationWords(target="Renewable share", new_field=other.new_field, formula=FOSSIL.formula)
    again = ask_words(client, model, even_when_the_step_gives_a_target, question="Call it Fossil mix: fossil energy against total", calculation="Fossil mix")
    assert again["proposal"]["command"]["field"]["name"] == "Fossil mix"
    typed = ask(client, model, act("propose_calculation", calculation="Fossil mix", text=FOSSIL.formula), FOSSIL.formula)
    assert (typed["status"], typed["error"]) == ("failed", "No calculation or field called “Fossil mix”.")  # a typed formula keeps the refusal


def test_a_thousand_may_stand_in_a_reading(p, client, model):  # AC-181
    mille = CalculationWords(new_field=NewField(name="Share per mille", description="Renewable energy per thousand of total energy use."),
                             formula="[Renewable energy] / [Total energy use] * 1000", reading=[Reading(words="per thousand", meaning="times 1,000")])
    turn = ask_words(client, model, mille, question="Renewable energy per thousand of total energy use")
    assert (turn["status"], model.words, rows(turn["proposal"])["Formula"][1]) == ("done", 1, mille.formula)
    bare = mille.model_copy(update={"reading": []})
    refused = ask_words(client, model, bare, question="Renewable energy per thousand of total energy use")
    assert (refused["status"], refused["error"], model.words) == ("failed", NAME_IT, 2)


def test_the_step_is_told_the_unit_of_a_ratio_and_that_scales_convert_by_themselves():  # AC-168
    from arp.domains.argus.calculations.words import _SYSTEM

    assert "tCO2e/EUR million" in _SYSTEM and "never put a factor for them in the formula" in _SYSTEM


def test_an_input_inside_the_name_of_another_is_still_added_by_arp_and_a_step_name_holds_no_number():
    from arp.core.rule_formula import FormulaField
    from arp.domains.argus.calculations.words import _number_problem, _understood

    fields = [FormulaField("g", "Grid power", "number", "MWh", False), FormulaField("u", "Unverified grid power", "number", "MWh", False)]
    said = CalculationWords(reading=[Reading(words="unverified", meaning="[Unverified grid power]")])
    assert _understood(said, fields, ["the unverified part"], ["g", "u"]) == ["“unverified” = Unverified grid power", "Grid power, added by ARP"]
    stepped = CalculationWords(formula="Part 3 = [Grid power]\nPart 3 / [Unverified grid power] * 100")
    assert _number_problem(stepped, ["share"]) is None
