"""Showcase fixes for Argus, PR 2 (spec showcase-argus-fixes): the start page and steps 1 to 3, against the running app."""

import os
import re
from random import choices, randint
from string import ascii_lowercase

import pytest
from playwright.sync_api import expect

from arp.config import Settings
from tests.e2e import PANEL_CLOSED
from tests.pdf_fixtures import FILLER, make_pdf

URL = os.environ.get("ARP_E2E_URL")
API = os.environ.get("ARP_E2E_API_URL", "http://127.0.0.1:8000")  # the stack's API (e2e_stack.sh)
pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(not URL, reason="ARP_E2E_URL not set -- start backend/scripts/e2e_stack.sh"),
]

# Names and ids of this run, so what earlier runs left behind never matches. Letters only: a hex tag such as
# 7b2097 puts a year in a company's name, the upload check then reads that file as "Year 2097" and does not keep it.
TAG = "".join(choices(ascii_lowercase, k=6))


@pytest.fixture
def page():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=Settings().chromium_path)
        page = browser.new_page(viewport={"width": 1280, "height": 800})
        page.add_init_script(PANEL_CLOSED)
        page.set_default_timeout(10_000)
        yield page
        browser.close()


def _ok(r):
    assert r.ok, r.text()
    return r.json()


def _isin() -> str:
    return "XS" + "".join(str(randint(0, 9)) for _ in range(10))  # the shape of an ISIN; check digits are not tested


def _flow(api, csv: str | None = None, **patch) -> str:
    fid = _ok(api.post(API + "/api/argus/flows"))["flow_id"]
    if csv:
        _ok(api.post(f"{API}/api/argus/flows/{fid}/companies/upload",
                     multipart={"file": {"name": "u.csv", "mimeType": "text/csv", "buffer": csv.encode()}}))
    if patch:
        _ok(api.patch(f"{API}/api/argus/flows/{fid}", data=patch))
    return fid


# --- step 1 and the flow shell ---


def test_step_1_rows_can_be_edited_and_removed_until_the_run_starts(page):
    apple, borealis, cedar, isin = f"Apple {TAG}", f"Borealis {TAG}", f"Cedar {TAG}", _isin()
    fid = _flow(page.request, f"name,isin\n{apple},{isin}\n{borealis},\n{cedar},\n")
    page.goto(f"{URL}/#/argus/{fid}/1")
    table = page.get_by_role("table", name="Companies")
    table.get_by_text(cedar).wait_for()
    rows = table.locator("tbody tr")
    listed = page.get_by_role("region", name="In this extraction")  # a company is removed here, in its line beside the count
    assert rows.count() == 3 and listed.get_by_text("3 companies").count() == 1
    for i in range(3):  # AC-56
        assert rows.nth(i).get_by_role("button", name="Edit").count() == 1
    assert listed.get_by_role("button", name=re.compile("^Remove ")).count() == 3
    assert re.search(r"Central ID [0-9a-f]{8}-[0-9a-f]{4}-", rows.nth(0).inner_text())  # AC-60
    assert page.locator(".argus-flow .table-wrap").first.evaluate("el => el.scrollWidth <= el.clientWidth")  # Edit and Remove are in view (the first table; the documents table follows it)

    rows.nth(0).get_by_role("button", name="Edit").click()  # AC-57
    form = page.get_by_role("form", name=f"Edit {apple}")
    values = {k: form.get_by_label(k, exact=True).input_value() for k in ("Name", "Ticker", "ISIN", "LEI", "CIK")}
    assert values == {"Name": apple, "Ticker": "", "ISIN": isin, "LEI": "", "CIK": ""}
    assert form.get_by_role("button", name="Save").count() == 1
    form.get_by_role("button", name="Cancel").click()

    row = rows.filter(has_text=borealis)
    assert "argus-row-await" in row.get_attribute("class")
    row.get_by_role("button", name="Edit").click()  # AC-58
    form = page.get_by_role("form", name=f"Edit {borealis}")
    new_isin = _isin()
    form.get_by_label("ISIN", exact=True).fill(new_isin)
    form.get_by_role("button", name="Save").click()
    row.get_by_text(f"ISIN {new_isin}").wait_for()
    assert "argus-row-await" not in (row.get_attribute("class") or "")

    dialogs = []
    page.on("dialog", lambda d: (dialogs.append(d.message), d.dismiss()))
    listed.get_by_role("button", name=f"Remove {cedar}", exact=True).click()  # AC-149
    expect(rows).to_have_count(2)  # two companies left
    assert dialogs == [] and table.get_by_text(cedar).count() == 0
    # the removal is shown at once; the server follows, and a reload before that asks first (lib/flowRemovals.ts), so wait until it no longer asks
    page.wait_for_function("() => window.dispatchEvent(new Event('beforeunload', { cancelable: true }))")

    def started(route):  # AC-59: the flow as it reads once it has a run
        r = route.fetch()
        route.fulfill(response=r, json={**r.json(), "run_id": "run-x"})

    page.route(f"**/api/argus/flows/{fid}", started)
    page.reload()
    table.get_by_text(apple).wait_for()
    assert table.get_by_role("button", name="Edit").count() == 0 and listed.get_by_role("button", name=re.compile("^Remove ")).count() == 0


def test_an_identity_run_that_ends_updates_step_1_without_a_reload(page):
    fid = _flow(page.request, f"name\nAcme {TAG}\n")
    state = {"status": "running"}

    def flow(route):  # the flow while, and after, its identity run: the server applies the result when the run has ended
        r = route.fetch()
        body = {**r.json(), "identity_run_id": "id-run", "identity": {"run_id": "id-run", "status": state["status"]}}
        if state["status"] == "completed":
            body["rows"] = [{**row, "problem": None} for row in body["rows"]]
        route.fulfill(response=r, json=body)

    page.route(f"**/api/argus/flows/{fid}", flow)
    page.goto(f"{URL}/#/argus/{fid}/1")
    page.get_by_text("Identity run started.").wait_for()
    assert page.locator(".argus-row-await").count() == 1
    state["status"] = "completed"
    page.wait_for_function("() => !document.querySelector('.argus-row-await')", timeout=10_000)  # AC-62
    page.get_by_text("Identities resolved.").wait_for()  # AC-63


@pytest.mark.parametrize("rekeyed", [False, True], ids=["same key", "new key"])
def test_an_open_edit_form_keeps_what_was_typed_when_the_identity_run_ends(page, rekeyed):
    fid = _flow(page.request, f"name\nAcme {TAG}k{rekeyed}\n")
    state = {"status": "running"}

    def flow(route):
        # As the server answers: once the run has ended the row is matched and gets its central id. When the
        # identifiers found belong to a company stored under another key, the row gets that key too.
        r = route.fetch()
        body = {**r.json(), "identity_run_id": "id-run", "identity": {"run_id": "id-run", "status": state["status"]}}
        if state["status"] == "completed":
            key = {"company_id": f"STORED-{TAG}"} if rekeyed else {}
            body["rows"] = [{**row, **key, "problem": None, "central_id": "0c0ffee0-0000-4000-8000-000000000001"} for row in body["rows"]]
            body["companies"] = [{**c, **key} for c in body["companies"]]
        route.fulfill(response=r, json=body)

    page.route(f"**/api/argus/flows/{fid}", flow)
    page.goto(f"{URL}/#/argus/{fid}/1")
    page.get_by_text("Identity run started.").wait_for()
    page.get_by_role("table", name="Companies").get_by_role("button", name=f"Edit Acme {TAG}k{rekeyed}", exact=True).click()  # the Ask ARP card repeats it
    ticker = page.get_by_role("form", name=f"Edit Acme {TAG}k{rekeyed}").get_by_label("Ticker", exact=True)
    ticker.fill("ACM")
    state["status"] = "completed"
    page.get_by_text("Identities resolved.").wait_for()  # the poll that brings the central id has rendered
    assert ticker.input_value() == "ACM"
    assert page.evaluate("document.activeElement.value") == "ACM"  # and the keyboard is still in the field


def test_saved_universes_with_the_same_name_differ_by_their_time(page):
    outs = [{"kind": "universe", "id": f"/u/{i}", "name": "Tech (3 companies)", "version": None, "as_of": f"2026-11-12T1{i}:15:00+00:00",
             "status": "saved", "by": None, "count": 3, "used_by": []} for i in (0, 1)]
    page.route("**/api/outputs?kind=universe", lambda route: route.fulfill(json={"outputs": outs}))
    page.goto(f"{URL}/#/argus/{_flow(page.request)}/1")
    page.locator(".stp-rail").get_by_role("button", name="Portfolio or index", exact=True).click()
    page.get_by_label("Index, portfolio or saved universe").click()
    options = page.get_by_role("group", name="Saved universes").get_by_role("option")
    options.nth(1).wait_for()
    texts = options.all_inner_texts()
    assert len(set(texts)) == 2 and all(re.search(r" \d{2}:\d{2}$", t) for t in texts), texts  # AC-61


def test_a_step_that_does_not_exist_goes_to_the_furthest_step(page):
    fid = _flow(page.request, f"name\nAcme {TAG}\n", step=2, companies_confirmed=True)
    for bad in ("7", "2.5", "-1"):  # AC-104
        page.goto(f"{URL}/#/argus/{fid}/{bad}")
        page.wait_for_function(f"() => location.hash === '#/argus/{fid}/1'")  # the documents are part of step 1 now (spec research-workbench, slice 5)
        page.get_by_role("table", name="Files").wait_for()
        assert page.get_by_role("group", name="Extraction").locator("li a").nth(1).get_attribute("aria-current") == "page"
    new = _flow(page.request)  # AC-105: a real step the flow has not reached still opens
    page.goto(f"{URL}/#/argus/{new}/3")
    page.get_by_role("region", name="What to extract").wait_for()
    assert page.evaluate("location.hash") == f"#/argus/{new}/3"


def test_an_error_banner_has_no_status_number(page):
    page.goto(f"{URL}/#/argus/{_flow(page.request)}/1")
    page.locator(".stp-rail").get_by_role("button", name="Upload", exact=True).click()
    page.locator('.stp-rail input[type="file"]').set_input_files({"name": "u.json", "mimeType": "application/json", "buffer": b"{not json"})
    alert = page.locator("#main").get_by_role("alert")
    alert.wait_for()
    assert alert.inner_text().strip() and not re.match(r"\d{3}\b", alert.inner_text())  # AC-106


FOCUSED = "(x) => (document.activeElement.getAttribute('aria-label') || document.activeElement.getAttribute('href') || document.activeElement.tagName) === x"


def test_row_actions_name_their_row_and_keep_keyboard_focus(page):
    api = page.request
    a, b, c = (f"{n} {TAG}f" for n in ("Ash", "Birch", "Cedar"))
    fid = _flow(api, f"name\n{a}\n{b}\n{c}\n")
    page.goto(f"{URL}/#/argus/{fid}/1")
    table = page.get_by_role("table", name="Companies")
    listed = page.get_by_role("region", name="In this extraction")  # Remove stands here, beside the count
    table.get_by_text(c).wait_for()
    for name in (a, b, c):  # a screen reader's button list tells the rows apart
        assert table.get_by_role("button", name=f"Edit {name}", exact=True).count() == 1
        assert listed.get_by_role("button", name=f"Remove {name}", exact=True).count() == 1
    assert table.get_by_role("columnheader", name="Actions").count() == 1

    # a Save or a Remove that fails leaves the keyboard on its button, not on the page
    failing = {"on": True}
    page.route(f"**/api/argus/flows/{fid}/companies/*", lambda route: route.fulfill(status=500, json={"detail": "store down"})
               if failing["on"] and route.request.method in ("PUT", "DELETE") else route.continue_())
    table.get_by_role("button", name=f"Edit {b}", exact=True).press("Enter")
    page.get_by_role("form", name=f"Edit {b}").get_by_role("button", name="Save").press("Enter")
    page.locator("#main").get_by_role("alert").filter(has_text="store down").wait_for()
    assert page.evaluate("document.activeElement.textContent") == "Save"
    page.get_by_role("form", name=f"Edit {b}").get_by_role("button", name="Cancel").press("Enter")
    listed.get_by_role("button", name=f"Remove {b}", exact=True).press("Enter")
    page.locator("#main").get_by_role("alert").filter(has_text="store down").wait_for()
    page.wait_for_function(FOCUSED, arg=f"Remove {b}")  # the company is back in the list, and the keyboard on its button
    failing["on"] = False

    table.get_by_role("button", name=f"Edit {a}", exact=True).press("Enter")
    page.get_by_role("form", name=f"Edit {a}").get_by_role("button", name="Cancel").press("Enter")
    page.wait_for_function(FOCUSED, arg=f"Edit {a}")  # Cancel: back on the row's Edit
    table.get_by_role("button", name=f"Edit {a}", exact=True).press("Enter")
    form = page.get_by_role("form", name=f"Edit {a}")
    form.get_by_label("Name", exact=True).fill(f"{a} Corp")
    form.get_by_role("button", name="Save").press("Enter")
    page.wait_for_function(FOCUSED, arg=f"Edit {a} Corp")  # Save: the same row's Edit
    listed.get_by_role("button", name=f"Remove {b}", exact=True).press("Enter")
    page.wait_for_function(FOCUSED, arg=f"Remove {c}")  # Remove: the next row's button
    listed.get_by_role("button", name=f"Remove {c}", exact=True).press("Enter")
    page.wait_for_function(FOCUSED, arg=f"Remove {a} Corp")  # no next row: the one before
    listed.get_by_role("button", name=f"Remove {a} Corp", exact=True).press("Enter")
    page.wait_for_function(FOCUSED, arg="In this extraction")  # no row left: the list itself


def test_phone_labels_stay_on_one_line(page):
    fid = _flow(page.request, f"name,isin\nApple {TAG}p,{_isin()}\n")
    page.set_viewport_size({"width": 390, "height": 844})
    # the label is as wide as its text needs, so no word of it is broken
    one_line = """td => {
        const s = getComputedStyle(td, '::before'), c = document.createElement('canvas').getContext('2d');
        c.font = `${s.fontSize} ${s.fontFamily}`;
        return parseFloat(s.width) >= c.measureText(td.dataset.label).width - 1;
    }"""
    page.goto(f"{URL}/#/argus/{fid}/1")  # a phone: the panel stays closed
    cell = page.get_by_role("table", name="Companies").locator('td[data-label="Company"]').first
    cell.wait_for()
    assert cell.evaluate(one_line)  # not "Compa / ny"


# --- step 2 ---


def test_step_2_keeps_a_passing_upload_and_labels_type_and_state(page, tmp_path):
    a, b = f"Applewood {TAG}", f"Birchwood {TAG}"
    fid = _flow(page.request, f"name\n{a}\n{b}\n", step=2, reporting_year=2025, companies_confirmed=True)
    page.goto(f"{URL}/#/argus/{fid}/1")
    page.get_by_label(a, exact=True).wait_for(state="attached")
    assert page.get_by_role("button", name=f"Add a document for {a}").count() == 1  # one company at a time, or many files at once
    assert page.get_by_label("Documents for many companies").count() == 1

    files = page.get_by_role("table", name="Files")
    for name, stem in ((a, "a"), (b, "b")):
        pdf = make_pdf(tmp_path / f"{stem}-2025.pdf", [f"{name} Annual Report 2025", FILLER], n_pages=2)
        page.get_by_label(name, exact=True).set_input_files(str(pdf))
        files.get_by_text(pdf.name).wait_for()
    page.get_by_text("Continue with 2 files for 2 companies").wait_for()  # AC-81: nothing else was clicked
    go = page.get_by_role("button", name="Continue to extraction profile")
    go.wait_for()
    assert go.is_enabled()
    assert files.locator("tr", has_text="a-2025.pdf").locator('td[data-label="Type"]').inner_text() == "Annual report (SEC 10-K)"  # AC-83 (label of 10-K changed by spec argus-annual-report)

    page.locator("#argus-upload-type").select_option(label="Sustainability report")
    other = make_pdf(tmp_path / "other.pdf", [f"Someone Else {TAG} Report 2025", FILLER], n_pages=2)
    page.get_by_label(a, exact=True).set_input_files(str(other))
    row = files.locator("tr", has_text="other.pdf")
    row.wait_for()
    assert row.locator('td[data-label="Type"]').inner_text() == "Sustainability report"  # AC-84
    keep = row.locator('td[data-label="In this extraction"]')  # AC-82: its check failed
    assert "Not decided" in keep.inner_text()
    assert keep.get_by_role("button", name="Keep").count() == 1 and keep.get_by_role("button", name="Remove").count() == 1


# --- step 3 ---


def _fields(prefix, n, look_in="Annual report"):
    return [{"field_id": f"{prefix}{i}_{TAG}", "name": f"{prefix} field {i}", "description": f"Meaning {i}", "data_type": "number",
             "extraction_instructions": look_in} for i in range(n)]


def _schema(api, key, name, fields):
    return _ok(api.post(API + "/api/extraction/schemas", data={"schema_id": f"sch_{key}_{TAG}", "name": name, "fields": fields}))


def _choose(page, name):
    saved = page.locator("#argus-saved-schema")
    saved.select_option(label=saved.locator("option").filter(has_text=name).first.inner_text())
    table = page.get_by_role("table", name="Fields to extract")
    table.wait_for()
    return table


def test_a_saved_schema_with_long_texts_keeps_its_layout(page):
    page.set_viewport_size({"width": 1440, "height": 800})  # the 300 px list pane takes room from 1280, which this table's two 240 px columns no longer fit
    look_in = ("Annual report, sustainability report and the notes on capital expenditure. " * 8)[:600].strip()
    name = f"Wraps{TAG}".ljust(60, "x")
    # names and a unit as a real schema has them: they must still leave the table inside its box
    fields = [{**f, "name": n, "unit": "USD millions"} for f, n in zip(_fields("w", 4, look_in), ("Revenue", "Capex", "Scope 1", "Green capex share"), strict=True)]
    _schema(page.request, "wide", name, fields)
    page.goto(f"{URL}/#/argus/{_flow(page.request)}/3")
    table = _choose(page, name)
    table.get_by_text("Meaning 3").wait_for()
    # no word of a field name or an ordinary unit is broken across lines ("USD / milli / ons")
    broken = table.locator('td[data-label="Field"] .xbrl-name').evaluate_all("""tds => tds.flatMap(td => {
        const node = td.firstChild, out = [];
        for (const m of (node && node.nodeType === 3 ? node.data : '').matchAll(/\\S+/g)) {
            const r = document.createRange();
            r.setStart(node, m.index);
            r.setEnd(node, m.index + m[0].length);
            if (r.getClientRects().length > 1) out.push(m[0]);
        }
        return out;
    })""")
    assert broken == [], broken
    # CI's fonts are wider than a laptop's: the layout must hold with them too, so widen the line with type and unit
    page.add_style_tag(content=".argus-schema-fields .xbrl-sub { letter-spacing: 0.1em; }")
    widths = table.locator("thead th").evaluate_all("ths => ths.map(th => th.getBoundingClientRect().width)")
    assert widths[1] >= 200, widths  # AC-87
    assert page.locator(".argus-schema-fields .table-wrap").evaluate("el => el.scrollWidth <= el.clientWidth")  # and nothing is cut off
    cells = table.locator('td[data-label="Definition and instructions"]')
    for i in range(4):  # AC-88
        assert cells.nth(i).get_by_role("button", name="Show more").count() == 1
        lines = cells.nth(i).locator(".argus-clamp").evaluate("el => el.getBoundingClientRect().height / parseFloat(getComputedStyle(el).fontSize)")
        assert lines <= 3 * 1.8, lines
    cells.nth(0).get_by_role("button", name="Show more").click()  # AC-89
    assert look_in in cells.nth(0).inner_text() and cells.nth(0).get_by_role("button", name="Show less").count() == 1
    assert cells.nth(0).locator(".argus-clamp").count() == 0

    pick = page.get_by_role("region", name="What to extract")  # AC-90: the saved schemas are a dropdown now
    option = page.locator("#argus-saved-schema option").filter(has_text=name).first.inner_text()
    assert name in option and "4 fields" in option  # the whole name and its field count
    card, box = pick.bounding_box(), page.locator("#argus-saved-schema").bounding_box()
    assert box["x"] + box["width"] <= card["x"] + card["width"] + 1
    page.set_viewport_size({"width": 390, "height": 800})  # the long name does not widen a phone's page either
    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")


def test_added_fields_get_ids_no_other_schema_or_field_has(page):
    api = page.request
    keys = {"a": f"Alpha {TAG}", "g": f"Gamma {TAG}"}
    for key, name in keys.items():
        _schema(api, key, name, _fields(key, 2))

    def add(name, version):
        page.get_by_role("button", name="Add field").click()
        page.get_by_label("Field name").fill(name)
        page.get_by_role("combobox", name="Type", exact=True).select_option(label="Number")
        page.get_by_label("What it asks").fill("Meaning")
        page.get_by_label("What counts").fill("Annual report")
        page.get_by_role("region", name="Field").get_by_role("button", name="Add field").click()
        page.get_by_label("Field name").wait_for(state="detached")
        assert page.locator("#main").get_by_role("alert").count() == 0
        page.get_by_text(f"v{version} · draft").first.wait_for()

    page.goto(f"{URL}/#/transition/workbench/sch_a_{TAG}")  # AC-91, AC-92
    add("Revenue", 1)
    page.goto(f"{URL}/#/transition/workbench/sch_g_{TAG}")  # AC-94: one field is typed at a time
    add("Second", 1)
    add("X", 1)
    stored = {key: _ok(api.get(f"{API}/api/extraction/schemas/sch_{key}_{TAG}"))["fields"] for key in keys}
    assert [f["name"] for f in stored["a"]] == ["a field 0", "a field 1", "Revenue"]
    assert [f["name"] for f in stored["g"]] == ["g field 0", "g field 1", "Second", "X"]
    ids = [f["field_id"] for fields in stored.values() for f in fields]
    assert len(set(ids)) == len(ids) == 7, ids


def test_release_asks_first(page, tmp_path):
    api = page.request
    names = [f"{n} {TAG}" for n in ("Ash", "Beech", "Cherry")]
    fid = _flow(api, "name\n" + "\n".join(names) + "\n", reporting_year=2025, step=3, companies_confirmed=True)
    for i, c in enumerate(_ok(api.get(f"{API}/api/argus/flows/{fid}"))["companies"]):
        pdf = make_pdf(tmp_path / f"r{i}.pdf", [f"{c['name']} Annual Report 2025", FILLER], n_pages=2).read_bytes()
        files = _ok(api.post(f"{API}/api/argus/flows/{fid}/documents/upload", multipart={
            "company_id": c["company_id"], "doc_type": "10-K", "file": {"name": f"r{i}.pdf", "mimeType": "application/pdf", "buffer": pdf}}))["files"]
    assert [(f["check"], f["state"]) for f in files] == [(f"✓ {n}, 2025", "kept") for n in names]  # the dialog counts companies with a kept file
    s = f"Release {TAG}"
    entries = {"unit": "t", "whose": "company", "value_kind": "actual", "does_not_count": "Estimates", "seed_keywords": ["one", "two", "three"], "check_config": {"non_negative": True}}
    _schema(api, "rel", s, [{**f, **entries} for f in _fields("r", 2)])  # only a filled schema can be released
    page.goto(f"{URL}/#/argus/{fid}/3")
    _choose(page, s)
    page.get_by_role("button", name="Continue to check").click()  # the Check step names what the Start will do
    trial = page.get_by_role("group", name="Start the run").get_by_text("A draft runs on one company only")
    trial.wait_for()
    page.goto(f"{URL}/#/transition/workbench/sch_rel_{TAG}")  # a schema is released in the Schema Workbench
    release = page.get_by_role("button", name="Release", exact=True)
    release.click()
    page.get_by_role("heading", name=f"Release {s}").wait_for()  # AC-95: a page of its own says what is released first
    assert "never changes" in page.locator("#main").inner_text()
    page.get_by_role("button", name="Back to the draft").click()
    page.get_by_text("v1 · draft").first.wait_for()  # AC-96
    release.click()
    page.get_by_role("heading", name=f"Release {s}").wait_for()
    page.get_by_role("button", name="Hold to release", exact=True).click(delay=1100)  # it is held, so that nobody releases by accident
    page.get_by_text("Released. You can now choose it in Argus View.").wait_for()
    page.goto(f"{URL}/#/argus/{fid}/check")
    page.get_by_role("region", name="Check").get_by_text(f"{s} v1", exact=True).wait_for()  # AC-97: the released version runs on all 3 companies, so the one-company note is gone
    expect(trial).to_have_count(0)


def test_settings_are_disabled_while_a_save_is_in_flight(page):
    fid = _flow(page.request)
    page.goto(f"{URL}/#/argus/{fid}/3")
    held = []  # the save stays in flight until continued
    page.route(f"**/api/argus/flows/{fid}", lambda route: held.append(route) if route.request.method == "PATCH" else route.continue_())
    page.locator('details[aria-label="Settings"] > summary').click()
    speed = page.locator("#fs-batch")
    speed.select_option("batch")
    page.wait_for_function("() => document.querySelector('#fs-mode').disabled")  # AC-101
    assert speed.is_disabled()
    held[0].continue_()
    page.wait_for_function("() => !document.querySelector('#fs-mode').disabled")
    assert not speed.is_disabled()


def test_a_chosen_schema_that_no_longer_exists_is_cleared_with_a_message(page):
    api = page.request
    fid = _flow(api, schema_choice={"kind": "schema", "schema_id": f"sch_gone_{TAG}", "version": 1, "profile": None})
    page.goto(f"{URL}/#/argus/{fid}/3")
    page.get_by_text("The schema chosen earlier no longer exists. Choose another.").wait_for()  # AC-102
    expect(page.get_by_role("button", name="Continue to check")).to_be_disabled()  # nothing is chosen, so the step cannot move on
    page.wait_for_function("async (u) => (await (await fetch(u)).json()).schema_choice === null", arg=f"{API}/api/argus/flows/{fid}")  # AC-103
