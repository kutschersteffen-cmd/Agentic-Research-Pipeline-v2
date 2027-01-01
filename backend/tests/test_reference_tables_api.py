"""Reference tables and `lookup` in calculations (spec rule-core, slice 3). The fields and values are those of the spec's project P."""

# ruff: noqa: F811 - the fixtures are imported
from __future__ import annotations

import pytest
from sqlalchemy import select

from arp.api.auth import Principal, current_user
from arp.api.main import app
from arp.core.rule_formula import Fact, FormulaField, FormulaTable, TableRow, Unit, calculate, parse_calculation
from arp.db.calculation_models import CalculationResult
from arp.db.session import transaction
from arp.domains.argus.projects.store import get_project
from tests.test_argus_project_setup import ESG
from tests.test_argus_projects_api import client, run_store, settings  # noqa: F401 - fixtures
from tests.test_calculation_kinds_api import Project, p  # noqa: F401 - fixture

URL = "/api/reference-tables"
SOURCE = "Factor list 2024, page 3"
G = {"name": "Grid factors", "key_name": "Country", "value_kind": "number", "unit": "tCO2e/MWh",
     "rows": [{"key": "Germany", "value": 0.4, "source": SOURCE}, {"key": "France", "value": 0.05, "source": SOURCE}]}
C = {"name": "Coal limit", "key_name": None, "value_kind": "number", "unit": "%", "rows": [{"key": None, "value": 25, "source": "House policy, section 4"}]}
FOOTPRINT = '[Electricity use] * lookup("Grid factors", [Country])'


def _with(body: dict, *values, **changed) -> dict:
    """`body` with other fields, and with other values of its first rows."""
    rows = [{**row, "value": value} for row, value in zip(body["rows"], values, strict=False)] + body["rows"][len(values):]
    return {**body, "rows": rows, **changed}


def _ok(response, status: int = 200):
    assert response.status_code == status, response.text
    return response.json()


def _table(client, body: dict) -> dict:
    made = _ok(client.post(URL, json=body), 201)
    return _ok(client.post(f"{URL}/{made['table_id']}/release", json={"rev": made["rev"]}))


def _release(client, table: dict, body: dict) -> dict:
    at = f"{URL}/{table['table_id']}"
    saved = _ok(client.put(f"{at}/draft", json={"rev": table["rev"], "body": body}))
    return _ok(client.post(f"{at}/release", json={"rev": saved["rev"]}))


def _refused(response) -> tuple[int, str]:
    return response.status_code, response.json()["detail"]


def test_a_table_is_a_draft_and_then_a_version(client):  # AC-36
    made = _ok(client.post(URL, json=G), 201)
    seen = _ok(client.get(f"{URL}/{made['table_id']}"))
    assert seen["released"] is None and len(seen["draft"]["rows"]) == 2 and seen["versions"] == []
    _ok(client.post(f"{URL}/{made['table_id']}/release", json={"rev": seen["rev"]}))
    seen = _ok(client.get(f"{URL}/{made['table_id']}"))
    [version] = seen["versions"]
    assert seen["draft"] is None and seen["released"]["rows"][0] == {"key": "Germany", "value": 0.4, "source": SOURCE}
    assert version["version"] == 1 and version["released_by"] and version["released_at"]
    assert _ok(client.get(URL))["tables"] == [
        {"table_id": made["table_id"], "name": "Grid factors", "key_name": "Country", "value_kind": "number", "unit": "tCO2e/MWh", "version": 1, "rows": 2, "has_draft": False}]


@pytest.mark.parametrize("rows, message", [
    ([{"key": "Germany", "value": 1}], "Row 1: a source is missing."),
    ([{"key": "Germany", "value": 1, "source": "s"}, {"key": "germany ", "value": 1, "source": "s"}], "Row 2: “germany” stands there twice."),
    ([{"key": "Germany", "value": "high", "source": "s"}], "Row 1: the value is not a number."),
    ([{"key": "Germany", "value": True, "source": "s"}], "Row 1: the value is not a number."),
    ([{"key": "Germany", "source": "s"}], "Row 1: the value is not a number."),
    ([{"key": "Germany", "value": 1, "source": "s"}, {"key": " ", "value": 1, "source": "s"}], "Row 2: a key is missing."),
])
def test_a_wrong_row_is_named(client, rows, message):  # AC-37
    assert _refused(client.post(URL, json={**G, "rows": rows})) == (422, message)
    assert _ok(client.get(URL))["tables"] == []


def test_the_form_of_a_table(client):
    assert client.post(URL, json={**G, "name": 'Grid "factors"'}).status_code == 422
    assert client.post(URL, json={**G, "name": "Grid\nfactors"}).status_code == 422
    assert client.post(URL, json={**G, "value_kind": "text"}).status_code == 422  # texts have no unit
    assert _refused(client.post(URL, json={**C, "rows": C["rows"] * 2})) == (422, "A table without a key name holds exactly one row.")
    assert _refused(client.post(URL, json={**G, "value_kind": "text", "unit": None})) == (422, "Row 1: the value is not a text.")
    assert client.get(f"{URL}/nothing").status_code == 404


def test_a_name_is_taken_once(client):  # AC-38
    table = _table(client, G)
    taken = (409, "There is already a table “grid factors”.")
    assert _refused(client.post(URL, json={**G, "name": "grid factors"})) == taken
    other = _table(client, C)
    assert _refused(client.put(f"{URL}/{other['table_id']}/draft", json={"rev": other["rev"], "body": {**C, "name": "grid factors"}})) == taken
    assert _release(client, table, {**G, "name": "Grid Factors"})["released"]["name"] == "Grid Factors"  # its own name is free to it


def test_what_a_released_table_keeps(client):  # AC-46
    table = _table(client, G)
    at = f"{URL}/{table['table_id']}/draft"
    texts = _with(G, "a", "b", value_kind="text", unit=None)
    for body in (texts, {**G, "key_name": "Region"}):
        assert _refused(client.put(at, json={"rev": table["rev"], "body": body})) == (422, "The key name and the kind of value are fixed after the first release.")
    assert _refused(client.put(at, json={"rev": table["rev"] - 1, "body": G})) == (409, "Someone else changed this table. Load it again.")


def test_a_discarded_draft(client):  # AC-46b
    fresh = _ok(client.post(URL, json=C), 201)
    gone = client.put(f"{URL}/{fresh['table_id']}/draft", json={"rev": fresh["rev"], "body": None})
    assert (gone.status_code, gone.json(), _ok(client.get(URL))["tables"]) == (200, None, [])
    table = _table(client, G)
    at = f"{URL}/{table['table_id']}"
    saved = _ok(client.put(f"{at}/draft", json={"rev": table["rev"], "body": _with(G, 0.3)}))
    kept = _ok(client.put(f"{at}/draft", json={"rev": saved["rev"], "body": None}))
    assert (kept["draft"], [v["version"] for v in kept["versions"]]) == (None, [1])
    assert _refused(client.post(f"{at}/release", json={"rev": kept["rev"]})) == (409, "There is no draft to release.")


def test_a_viewer_reads_and_does_not_write(client):  # AC-47
    app.dependency_overrides[current_user] = lambda: Principal(user_id="v", name="v", role="viewer")
    assert client.get(URL).status_code == 200
    assert client.post(URL, json=G).status_code == 403


# --- in calculations ---------------------------------------------------------------------------------------------

def test_a_value_is_looked_up(p: Project):  # AC-39, AC-40
    _table(p.client, G)
    got = p.try_(p.calculation("Footprint"), FOOTPRINT)
    alpha = got[p.a]
    assert (alpha["state"], alpha["value"], alpha["unit"]) == ("calculated", pytest.approx(400), "tCO2e")
    assert alpha["tables"] == [{"table": "Grid factors", "version": 1, "key": "Germany", "value": 0.4, "unit": "tCO2e/MWh", "source": SOURCE}]
    assert alpha["worked"] == '1,000 × lookup("Grid factors", "Germany") [0.4] = 400'
    assert [i["name"] for i in alpha["inputs"]] == ["Electricity use", "Country"]
    assert (got[p.g]["state"], got[p.g]["reason"]) == ("missing", "Missing: Grid factors for Peru")


def test_a_single_value_and_a_table_of_texts(p: Project):  # AC-41
    _table(p.client, C)
    got = p.try_(p.calculation("Over limit"), '[Coal share] > lookup("coal limit")')
    assert (got[p.a]["value"], got[p.b]["value"]) == (True, False)
    assert got[p.a]["worked"] == '30 > lookup("Coal limit") [25]: yes'
    _table(p.client, {"name": "Names", "key_name": "Number", "value_kind": "text", "rows": [{"key": "30", "value": "high", "source": "s"}]})
    got = p.try_(p.calculation("Coal level"), 'lookup("Names", [Coal share])')
    assert (got[p.a]["value"], got[p.b]["reason"]) == ("high", "Missing: Names for 3")


def test_a_value_with_a_unit_is_no_key():
    """The field has no unit, so only the value shows that it is no key."""
    size, names = FormulaField("s", "Size", "number"), FormulaTable("t", "Names", "Size", "text", None, 1, {"5000": TableRow("5000", "big", "s")})
    tree = parse_calculation('lookup("Names", [Size])', [size], FormulaField("r", "Result", "text"), tables={"t": names})
    made = [calculate(tree, [size], lambda read, unit=unit: [Fact("big" if read.table else 5000, None if read.table else unit)], 2025, {"t": names})
            for unit in (Unit({"MWh": 1}), Unit({"years": 1}), None)]
    assert [m.refused for m in made] == ["A key is a text or a number without a unit.", None, None]
    assert made[1].value.value == made[2].value.value == "big"


def test_mistakes_in_a_lookup(p: Project):  # AC-42
    _table(p.client, G)
    _table(p.client, C)
    _ok(p.client.post(URL, json={**C, "name": "New list"}), 201)
    calc = p.calculation("Over limit")
    usage = 'Write lookup("Table", key) or lookup("Limit").'
    for formula, message in {
        'lookup("New list") > 1': "There is no released table “New list”.",
        'lookup("Grid factors") > 1': "“Grid factors” needs a key. Write lookup(\"Grid factors\", key).",
        'lookup("Coal limit", "a") > 1': "“Coal limit” is a single value. Write lookup(\"Coal limit\").",
        'lookup("Grid factors", [Electricity use]) > 1': "A key is a text or a number without a unit.",  # 5 GWh is calculated with as 5,000 MWh
        "lookup([Country]) > 1": usage, 'lookup("Grid factors", [Plan approved]) > 1': usage,
    }.items():
        assert p.try_(calc, formula)["error"] == message


def test_a_new_version_replaces_the_results(p: Project):  # AC-43, AC-44, AC-45, AC-48
    table = _table(p.client, G)
    at = p.release("Footprint", FOOTPRINT)
    values = lambda: {c: r["value"] for c, r in p.stored(at).items()}  # noqa: E731
    assert values()[p.a] == pytest.approx(400)
    assert _ok(p.client.get(f"{URL}/{table['table_id']}"))["used_by"] == [f"{get_project(ESG.rsplit('/', 1)[1]).name}: Footprint"]

    table = _release(p.client, table, _with(G, 0.3))
    now = {r["company_id"]: r["values"] for r in _ok(p.client.get(f"{ESG}/results"))["rows"]}
    field = next(iter({f for r in now.values() for f in r if f.endswith("footprint")}))
    assert field not in now[p.a] or now[p.a][field]["value"] is None  # not current any more, before the step ran
    assert now[p.b][field]["value"] == pytest.approx(25)
    p.step()
    alpha = p.stored(at)[p.a]
    assert (alpha["value"], alpha["tables"][0]["version"]) == (pytest.approx(300), 2)
    with transaction() as session:
        old = [r.result["value"] for r in session.scalars(select(CalculationResult).where(CalculationResult.company_id == p.a, CalculationResult.replaced_at.is_not(None)))]
    assert old == [pytest.approx(400)]

    _release(p.client, table, _with(G, 0.3, name="Grid emission factors"))
    shown = _ok(p.client.get(at))
    assert shown["released"]["ways"] == ['[Electricity use] * lookup("Grid emission factors", [Country])']
    assert values()[p.a] == pytest.approx(300)


def test_a_release_queues_the_step(p: Project, monkeypatch):  # AC-43
    table = _table(p.client, G)
    other = _table(p.client, C)
    p.release("Footprint", FOOTPRINT)
    queued = []
    monkeypatch.setattr("arp.domains.argus.calculations.step.queue", lambda project_id, settings: queued.append(project_id))
    _release(p.client, other, _with(C, 30))
    assert queued == []
    _release(p.client, table, _with(G, 0.3))
    assert queued == [ESG.rsplit("/", 1)[1]]


def test_a_key_that_an_earlier_way_lacked(p: Project):
    """Peru is missing in version 1, so the second way is used; the row added in version 2 makes the first one possible."""
    table = _table(p.client, G)
    at = p.release("Footprint", FOOTPRINT, '[Electricity use] * lookup("Grid factors", "France")')
    assert (p.stored(at)[p.g]["value"], p.stored(at)[p.g]["way"]) == (pytest.approx(10), 2)
    _release(p.client, table, {**G, "rows": [*G["rows"], {"key": "Peru", "value": 0.2, "source": SOURCE}]})
    field = {r["company_id"]: list(r["values"].values()) for r in _ok(p.client.get(f"{ESG}/results"))["rows"]}[p.g]
    assert not [v for v in field if v["status"] == "calculated"]  # the old result ended before the step ran
    p.step()
    assert (p.stored(at)[p.g]["value"], p.stored(at)[p.g]["way"]) == (pytest.approx(40), 1)
