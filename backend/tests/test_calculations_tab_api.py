"""Calculations, slice 3 (spec calculation-workbench): `Write the formula` for a calculation and a field added to the project's own schema."""

# ruff: noqa: F811 - the fixtures are imported
from __future__ import annotations

import pytest

from arp.api.auth import Principal, current_user
from arp.api.main import app
from arp.api.routers import argus_calculations
from arp.db.fields import SchemaRegistry
from arp.extraction.formula_draft import FormulaDraft
from tests.test_argus_projects_api import PROJECTS, client, run_store, settings  # noqa: F401 - fixtures
from tests.test_calculations_api import CALC, ESG, W1, P, p  # noqa: F401 - fixtures

FIELDS = f"{ESG}/schema/fields"
GOOD = FormulaDraft(formula="[Renewable energy] / [Total energy use] * 100")
BAD = FormulaDraft(formula="[Nope] / 2")


@pytest.fixture
def ask(p, monkeypatch, fake_llm):
    """ask(text, *answers of the model) -> the response and the model stand-in"""
    calc = p.create("Renewable share")

    def _ask(text: str, *answers: FormulaDraft):
        llm = fake_llm({"FormulaDraft": list(answers)})
        monkeypatch.setattr(argus_calculations, "get_llm_client", lambda: llm)
        return p.client.post(f"{CALC}/{calc['calculation_id']}/formula-draft", json={"text": text}), llm, calc
    yield _ask
    app.dependency_overrides.clear()


def test_the_sentence_becomes_a_way_and_nothing_is_stored(ask, p):  # AC-53
    r, llm, calc = ask(" Renewable energy as a share of all energy used ", GOOD)
    assert (r.status_code, r.json()) == (200, {"ways": [W1]})
    [prompt] = llm.prompts
    assert "- [Renewable energy]: number, in MWh\n" in prompt and "The result is [Renewable share], in %." in prompt
    assert "- [Revenue by industry]" not in prompt  # a text field cannot be read
    assert p.client.get(f"{CALC}/{calc['calculation_id']}").json()["draft"] is None


def test_the_prompt_names_total_and_does_not_forbid_it():
    from arp.domains.argus.calculations.draft import _PROMPT

    assert "total([F])" in _PROMPT and "found, answer and shares are not allowed" in _PROMPT


def test_an_answer_the_parser_refuses_gets_one_more_try_with_the_reason(ask):
    r, llm, _ = ask("x", BAD, GOOD)
    assert r.json() == {"ways": [W1]}
    assert "Reason: No field “Nope” in this schema." in llm.prompts[1]


@pytest.mark.parametrize("bad", [BAD, FormulaDraft(formula="[Renewable energy] > 1")])
def test_two_refused_answers_end_it(ask, bad):
    r, llm, _ = ask("x", bad, bad)
    assert (r.status_code, r.json()["detail"]) == (422, "ARP could not write a formula for this. Write it yourself or describe it differently.")
    assert len(llm.calls) == 2


@pytest.mark.parametrize("text, message", [("  ", "Write a sentence first."), ("x" * 1001, "The sentence is limited to 1000 characters.")])
def test_an_unusable_sentence_asks_no_model(ask, text, message):
    r, llm, _ = ask(text)
    assert (r.status_code, r.json()["detail"], llm.calls) == (422, message, [])


def test_a_viewer_cannot_ask_for_a_formula(ask):
    app.dependency_overrides[current_user] = lambda: Principal(user_id="v", name="V", role="viewer")
    assert ask("x")[0].status_code == 403


def _field(**over) -> dict:
    return {"addon_id": None, "name": "Hydro power", "data_type": "number", "unit": "MWh", "description": "Power from water", **over}


def _version(p) -> int:
    ref = p.client.get(ESG).json()["schema_ref"]
    return ref["version"]


def test_a_new_field_is_the_next_released_version_and_a_formula_can_read_it(p):  # AC-51
    before = _version(p)
    r = p.client.post(FIELDS, json=_field())
    assert r.status_code == 201, r.text
    added = r.json()
    assert added["schema_ref"]["version"] == before + 1 and _version(p) == before + 1
    schema = SchemaRegistry(p.settings.postgres_dsn).get(added["schema_ref"]["schema_id"], added["schema_ref"]["version"])
    field = next(f for f in schema.fields if f.field_id == added["field_id"])
    assert (field.name, field.unit, field.description, field.required) == ("Hydro power", "MWh", "Power from water", False)
    assert schema.release_flag and field.status == "released" and "Never calculate" in field.extraction_instructions
    tried = p.try_("Renewable share", "[Hydro power] / [Total energy use] * 100")
    assert tried["errors"] == [None] and tried["rows"][p.b]["reason"] == "Missing: Hydro power"


@pytest.mark.parametrize("kind, unit, expect", [("percentage", None, "%"), ("amount", "EUR", "EUR"), ("text", None, None)])
def test_a_new_field_has_the_type_and_unit_asked_for(p, kind, unit, expect):
    r = p.client.post(FIELDS, json=_field(name="Another", data_type=kind, unit=unit))
    assert r.status_code == 201, r.text
    ref = r.json()["schema_ref"]
    field = next(f for f in SchemaRegistry(p.settings.postgres_dsn).get(ref["schema_id"], ref["version"]).fields if f.field_id == r.json()["field_id"])
    assert field.unit == expect
    assert (field.whose, field.value_kind, field.seed_keywords) == ("company", None if kind == "text" else "actual", ["Another"])  # schema-template AC-44


def test_a_name_the_schema_has_is_refused_and_the_version_stays(p):
    before = _version(p)
    r = p.client.post(FIELDS, json=_field(name=" total ENERGY use "))
    assert (r.status_code, r.json()["detail"]) == (409, "The schema already has a field “total ENERGY use”.")
    assert _version(p) == before


def test_a_field_can_join_an_add_on_and_not_a_missing_one(p):
    source = {"schema_id": p.client.get(ESG).json()["schema_ref"]["schema_id"], "version": _version(p)}
    assert p.client.post(f"{ESG}/addons", json={"label": "Extra", "from": source}).status_code == 200
    main = _version(p)
    r = p.client.post(FIELDS, json=_field(addon_id="a1"))
    assert r.status_code == 201 and r.json()["field_id"].startswith("esg__a1__") and _version(p) == main  # the main schema stays
    addon = next(a for a in p.client.get(ESG).json()["addons"] if a["addon_id"] == "a1")
    assert addon["schema_ref"] == r.json()["schema_ref"]
    assert p.client.post(FIELDS, json=_field(addon_id="a9")).status_code == 404
    assert p.client.post(FIELDS, json=_field(data_type="date")).status_code == 422


def test_a_viewer_cannot_add_a_field(p):
    app.dependency_overrides[current_user] = lambda: Principal(user_id="v", name="V", role="viewer")
    assert p.client.post(FIELDS, json=_field()).status_code == 403


def test_a_group_list_cannot_hold_an_empty_choice(p):
    made = p.create("Renewable share")
    body = {"ways": [W1], "group": {"name": "Industry", "choices": ["Steel", "Cement", ""]}}
    r = p.client.put(f"{CALC}/{made['calculation_id']}/draft", json={"rev": made["rev"], "body": body})
    assert r.status_code == 422 and "A choice cannot be empty." in r.text
    assert p.client.get(f"{CALC}/{made['calculation_id']}").json()["draft"] is None
