"""The Schema Workbench against the running app: fields, rules and the release of a schema (spec schema-workbench-a), and
what a run then reads (schema-rules AC-56, AC-57, AC-71). Suggest-rules is stubbed with Playwright routing."""

import os
from uuid import uuid4

import pytest

from arp.config import Settings
from tests.rules_fixtures import R1, R2, schema_f
from tests.schema_filled import filled

F = filled(schema_f())  # only a filled schema can be released
URL = os.environ.get("ARP_E2E_URL")
API = os.environ.get("ARP_E2E_API_URL", "http://127.0.0.1:8000")  # the stack's API (e2e_stack.sh)
pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(not URL, reason="ARP_E2E_URL not set -- start backend/scripts/e2e_stack.sh"),
]


@pytest.fixture
def page():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=Settings().chromium_path)
        page = browser.new_page(viewport={"width": 1280, "height": 800})
        page.set_default_timeout(10_000)
        yield page
        browser.close()


def _ok(r):
    assert r.ok, r.text()
    return r.json()


def _open(page, *drop, address="transition/workbench/{}"):
    """Stores schema F without the fields `drop` as a draft of its own and opens it; returns its id."""
    tag = uuid4().hex[:8]
    schema = F.model_dump(mode="json")
    fields = [f for f in schema["fields"] if f["field_id"] not in drop]
    sid = f"sch_wb_{tag}"
    _ok(page.request.post(f"{API}/api/extraction/schemas", data={"schema_id": sid, "name": f"Targets {tag}", "fields": fields}))
    page.goto(f"{URL}/#/{address.format(sid)}")
    page.get_by_role("heading", name=f"Targets {tag}").wait_for()
    return sid


def _stored(page, sid):
    return _ok(page.request.get(f"{API}/api/extraction/schemas/{sid}"))


def _press(page, name):
    page.get_by_role("button", name=name, exact=True).click()


def _field(schema, fid):
    return next(f for f in schema["fields"] if f["field_id"] == fid)


def test_a_suggested_rule_and_its_helper_field_reach_the_run(page):  # AC-71, and AC-46: a dropped one adds nothing
    sid = _open(page, "pct", "nz")
    helpers = [f for f in F.model_dump(mode="json")["fields"] if f["field_id"] in ("pct", "nz")]
    rules = [{"field_id": fid, "rule": r.model_dump(mode="json")} for fid, r in (("ambition", R1()), ("nz2050", R2()))]
    page.route("**/api/extraction/schemas/suggest-rules", lambda route: route.fulfill(json={"rules": rules, "helper_fields": helpers}))
    _press(page, "Rules")
    _press(page, "Suggest rules")
    waiting = page.get_by_role("table", name="Suggested rules").get_by_role("row")
    waiting.filter(has_text="Net-zero target").get_by_role("button", name="Drop").click()
    waiting.filter(has_text="Target reduction").get_by_role("button", name="Add").click()
    page.get_by_role("table", name="Rules", exact=True).get_by_text("needs Target reduction >= 50").wait_for()
    stored = _stored(page, sid)
    assert _field(stored, "ambition")["rules"] == [R1().model_dump(mode="json")]
    ids = [f["field_id"] for f in stored["fields"]]
    assert ids.count("pct") == 1 and "nz" not in ids


def test_more_settings_are_stored_and_the_others_stay(page):  # schema-workbench-more-settings AC-3, AC-10
    sid = _open(page)
    before = _field(_stored(page, sid), "green")
    page.get_by_role("cell", name="Green capex", exact=True).click()
    _press(page, "Edit field")
    page.get_by_role("button", name="More settings").click()
    page.get_by_label("Add a country").fill("Germany")
    page.get_by_label("Add a country").press("Enter")
    other_source = page.get_by_label("Flag it when it differs by more than")
    other_source.fill("150")
    _press(page, "Save")
    page.get_by_text("Enter a number from 0 to 100.").wait_for()
    other_source.fill("5")
    _press(page, "Save")
    page.get_by_role("dialog").wait_for(state="hidden")
    after = _field(_stored(page, sid), "green")
    assert after["applicability_rules"]["countries"] == ["DE"] and after["check_config"] == {**before["check_config"], "cross_source_tolerance": 0.05}
    # A field's version counts over all schemas that hold it, so what other tests stored decides whether it moves.
    assert {k for k in before if before[k] != after[k]} - {"version"} == {"applicability_rules", "check_config"}


def test_a_rule_typed_in_is_stored_and_a_deleted_one_is_not(page):  # AC-56
    sid = _open(page)
    _press(page, "Rules")
    _press(page, "New rule")
    page.get_by_label("Field", exact=True).select_option("green")
    page.get_by_label("Other field").select_option("total")
    _press(page, "Add rule")
    page.get_by_role("table", name="Rules", exact=True).get_by_text("Green capex is not larger than Total capex").wait_for()
    green = _field(_stored(page, sid), "green")
    assert green["check_config"]["le_of"] == ["total"] and green["during_extraction"] == ["le_of:total"]  # schema-template AC-18
    _press(page, "Edit rule")
    _press(page, "Delete rule")
    _press(page, "Delete rule")
    page.get_by_role("table", name="Rules", exact=True).get_by_text("Green capex is not larger than Total capex").wait_for(state="detached")
    stored = _stored(page, sid)
    assert not _field(stored, "green")["check_config"]["le_of"]
    assert [f["field_id"] for f in stored["fields"]] == [f.field_id for f in F.fields]


def test_ready_made_values_become_a_schema_and_a_gap_is_filled(page):  # schema-template
    page.goto(f"{URL}/#/transition/workbench/new")
    page.get_by_role("radio", name="Ready-made values").check()
    tag = uuid4().hex[:8]
    page.get_by_label("Schema name").fill(f"Pumps {tag}")
    page.get_by_label("Activity", exact=True).fill("Heat pumps")
    page.get_by_label("Words for the activity").fill("heat pump, geothermal pump")
    _press(page, "None")
    page.get_by_role("checkbox", name="Revenue share", exact=True).check()
    _press(page, "Create draft")
    page.get_by_role("cell", name="Heat pumps: revenue share", exact=True).click()
    _press(page, "Edit field")
    page.get_by_label("Highest value").fill("90")  # the ready-made share already has 100: a changed limit is what marks the range
    page.get_by_label("Group (optional)").fill("Revenue")
    _press(page, "Save")
    page.get_by_role("dialog").wait_for(state="hidden")
    [field] = _stored(page, page.url.rsplit("/", 1)[1])["fields"]
    assert (field["group"], field["check_config"]["max_value"]) == ("Revenue", 90) and "range" in field["during_extraction"]


def test_release_from_an_old_address_and_a_change_makes_the_next_version(page):  # AC-57, schema-workbench-a AC-81
    sid = _open(page, address="definitions/extraction/{}")
    assert page.url.endswith(f"#/transition/workbench/{sid}")
    _press(page, "Release")
    page.get_by_role("table", name="Before the release").get_by_text("No test yet").wait_for()
    page.get_by_role("button", name="Hold to release", exact=True).click(delay=1100)
    page.get_by_text("Released. You can now choose it in Argus View.").wait_for()
    assert _stored(page, sid)["release_flag"] is True
    page.get_by_role("cell", name="Halving target", exact=True).click()
    _press(page, "Edit field")
    page.get_by_label("Field name").fill("Halving target (edited)")
    _press(page, "Save")
    _press(page, "Save draft")
    page.get_by_text("v2 · draft").first.wait_for()
    stored = _stored(page, sid)
    assert (stored["version"], stored["release_flag"], stored["fields"][0]["name"]) == (2, False, "Halving target (edited)")


def test_a_press_beside_a_window_keeps_the_focus_in_reach(page):  # shadcn-look AC-20, AC-21: jsdom moves no focus on a press
    def beside():
        page.mouse.click(5, 5)

    _open(page)
    page.get_by_role("cell", name="Green capex", exact=True).click()
    _press(page, "Edit field")
    unit = page.get_by_label("Unit", exact=True)
    unit.fill("EUR m")
    beside()
    question = page.get_by_role("alertdialog")
    question.wait_for()
    beside()  # leaves the question open, and the keyboard in it
    page.wait_for_function("() => document.activeElement.closest('[role=alertdialog]')")
    _press(page, "Keep editing")
    page.wait_for_function("() => document.activeElement.value === 'EUR m'")
    beside()
    _press(page, "Discard")
    page.get_by_role("dialog").wait_for(state="hidden")


def test_a_table_of_a_fixed_size_shows_its_rows_in_full(page):  # schema-workbench-a AC-1: five of them under the head
    _open(page)
    window = page.get_by_role("region", name="Schemas")
    window.get_by_role("row").nth(1).wait_for()
    assert window.evaluate("el => el.clientHeight - el.querySelector('thead').offsetHeight") == 5 * 37


def test_filling_a_gap_or_adding_examples_leads_back_to_the_release_without_a_question(page):  # schema-template AC-20
    sid = f"sch_wb_{uuid4().hex[:8]}"
    green, total = f"{sid}_green", f"{sid}_total"
    kept, broken = ({"values": {green: value, total: 10}, "expect": expect} for value, expect in ((5, "kept"), (50, "broken")))
    rule = {"rule_id": "r1", "kind": "formula", "test": {"left": {"field": green}, "op": "<=", "right": {"field": total}}, "examples": [kept]}
    common = {"description": "d", "data_type": "currency_amount", "extraction_instructions": "i"}
    fields = [{**common, "field_id": green, "name": "Green capex", "rules": [rule]}, {**common, "field_id": total, "name": "Total capex"}]
    _ok(page.request.post(f"{API}/api/extraction/schemas", data={"schema_id": sid, "name": sid, "fields": fields}))
    page.goto(f"{URL}/#/transition/workbench/{sid}/release")
    page.get_by_role("button", name="Fill in Green capex").click()
    page.get_by_label("What does not count").fill("Leases")
    _press(page, "Save")
    page.get_by_role("table", name="Before the release").wait_for()
    assert page.get_by_role("alertdialog").count() == 0
    assert _field(_stored(page, sid), green)["does_not_count"] == "Leases"
    _press(page, "Add examples")
    _press(page, "Add example")
    page.get_by_label("Green capex, example 2").fill("50")
    page.get_by_label("Total capex, example 2").fill("10")
    _press(page, "Save")
    page.get_by_role("table", name="Before the release").wait_for()
    assert page.get_by_role("alertdialog").count() == 0
    assert _field(_stored(page, sid), green)["rules"][0]["examples"] == [kept, broken]
