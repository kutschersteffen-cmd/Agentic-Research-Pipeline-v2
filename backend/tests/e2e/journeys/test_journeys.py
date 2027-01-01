"""The eight user journeys of the audit (F4) and controversial activities, on the demo pack, at 1440 and 390 px. No `page.route`: the app answers.

Each journey is one test per width; see harness.py for what is checked after every step, and
.claude/skills/verify/features/README.md for the catalog and how to run them. After every save: reload, then read
the stored state from the API.
"""

import json
import re
import subprocess
import sys
import time
from pathlib import Path

from playwright.sync_api import expect

from arp.config import Settings
from arp.db.json_document_repo import JsonDocumentRepo
from tests.e2e.journeys.harness import HOLDINGS_TOKEN, RUN, api


def _row(loc) -> str:
    return re.sub(r"\s+", " ", loc.inner_text())


def test_argus_results_review(walk):
    """Run results -> value click -> Review queue -> source -> Approve -> reload -> the decision is stored (F4-02, F4-14)."""
    w = walk("argus-results-review")
    page = w.page
    state = {"before": 0, "first_done": 0}

    def first_done() -> int:
        return len([i for i in api("/api/review/items").get("items", []) if i["state"] == "first_done"])

    @w.step("open run results")
    def _():
        w.go(f"#/argus/run/{RUN}")
        return (re.search(r"\d+ of \d+ values \d+%", w.text()) or [""])[0]

    @w.step("click a value cell")
    def _():
        cell = page.locator("main#main table button.run-cell").first  # the results grid (PR #727): the value, named "<company>, <field>"
        label = cell.get_attribute("aria-label")
        cell.click()
        page.wait_for_timeout(2500)
        return f'clicked "{label}"'

    @w.step("open the Review queue", fresh=True)
    def _():
        w.go("#/argus/review")
        w.close_panel()
        state["before"] = int((re.search(r"Needs you (\d+)", w.text()) or [0, 0])[1])
        row = page.locator("main#main table tbody tr.rv-row").nth(2)  # a company heading row stands over its values
        picked = _row(row)[:80]
        row.click()
        page.wait_for_timeout(2000)
        return f"Needs you {state['before']} | picked: {picked}"

    @w.step("open the source passage")
    def _():
        src = page.get_by_role("button", name="Source", exact=True).first
        if src.count():
            src.click()
        page.wait_for_timeout(1500)
        return (re.search(r"p\. \d+ [^.]{0,80}", w.text()) or [""])[0]

    @w.step("approve the item")
    def _():
        state["first_done"] = first_done()
        page.get_by_role("button", name="Approve", exact=True).first.click()
        page.wait_for_timeout(2500)
        return "approved"

    @w.step("reload: the decision is stored")
    def _():
        w.reload(2500)
        now = first_done()
        assert now > state["first_done"], f"decision not stored: items awaiting a second review {state['first_done']} -> {now}"
        after = int((re.search(r"Needs you (\d+)", w.text()) or [0, 0])[1])
        # F4-14: the item now waits for a second reviewer, so it must not count for this one any more
        assert after < state["before"], f'"Needs you" did not drop for the approver: {state["before"]} -> {after}'
        return f"stored ({state['first_done']} -> {now}); Needs you {state['before']} -> {after}"

    w.finish()


def test_glasbox(walk):
    """A fresh deep link to a completed run, in-app from the run page, and the stage counts match the run (F4-03, F4-05)."""
    w = walk("glasbox")
    page = w.page

    @w.step("open Glasbox by deep link (fresh load)")
    def _():
        w.go(f"#/argus/glasbox/{RUN}")
        return "loaded"

    @w.step("open Glasbox in-app from the run page", fresh=True)
    def _():
        w.go(f"#/argus/run/{RUN}")
        if w.phone:  # the Argus pane sits behind the bar's Workspace pane button on a phone
            page.get_by_role("button", name="Workspace pane").first.click()
        # since #748 the Glasbox link lives in the Argus pane; with this run active it opens the run's Glasbox
        row = page.get_by_role("complementary", name="Argus View").get_by_role("link", name="Progress", exact=True)
        assert row.get_attribute("href") == f"#/argus/glasbox/{RUN}"
        row.click()
        page.wait_for_timeout(3000)
        return page.url.split("#")[1]

    @w.step("stage counts match the completed run")
    def _():
        text = w.text()
        run = api(f"/api/runs/{RUN}")
        head = re.search(r"(\d+) companies\s+(\d+) done", text)
        assert head, f"no '<n> companies <n> done' line: {text[:160]}"
        assert run["status"] == "completed"
        assert int(head[2]) == run["completed_count"], f"Glasbox says {head[0]}; the run has {run['completed_count']}/{run['company_count']} done"
        return head[0]

    @w.step("Matrix view and a company row")
    def _():
        page.get_by_role("button", name="Matrix").first.click()
        page.wait_for_timeout(1200)
        page.locator("main#main").get_by_text(re.compile("RWE")).first.click()
        page.wait_for_timeout(1500)
        return w.text("aside.ctx-panel")[:200]

    w.finish()


def test_portfolios(walk):
    """List -> row click -> portfolio -> holding -> company (F4-04)."""
    w = walk("portfolios", token=HOLDINGS_TOKEN)
    page = w.page

    @w.step("open Portfolios")
    def _():
        w.go("#/portfolios")
        return (re.search(r"\d+ portfolios", w.text()) or [""])[0]

    @w.step("click the first portfolio row")
    def _():
        if w.phone:
            page.get_by_role("complementary", name="Portfolios").get_by_role("link", name="Portfolios", exact=True).click()
            page.wait_for_timeout(1500)
        row = page.locator("main#main table tbody tr").first
        name = row.inner_text().split("\n")[0]
        row.click()
        page.wait_for_timeout(2500)
        return f'"{name}"'

    @w.step("open a portfolio page by its link", fresh=True)
    def _():
        w.go("#/portfolios/portfolio_msci_world")
        return w.text()[:120]

    @w.step("show the top holdings as a table")
    def _():
        widget = page.get_by_role("region", name="Top holdings")
        widget.get_by_role("button", name="Table").click()
        name = widget.locator("tbody tr").first.inner_text().split("\n")[0]
        return f'"{name}"'

    w.finish()


def _seed_theme_run(taxonomy_id: str, names: list[str], tag: int) -> None:
    """Store a finished run of the theme that waits for decisions (no model call); the demo pack's own runs are decided by no journey."""
    matches = [{"company_id": f"journey_{taxonomy_id}_{tag}_{i}", "name": n, "exposure_estimate": "significant", "flagged_for_review": True}
               for i, n in enumerate(names)]
    backend = Path(__file__).resolve().parents[3]
    subprocess.run([sys.executable, "scripts/e2e_theme_lab_seed.py", "--taxonomy-id", taxonomy_id, "--spec", "-"],
                   input=json.dumps(matches), text=True, check=True, cwd=backend)


def test_themelab(walk, tmp_path):
    """Another theme shows its own companies; a decision survives a reload; a new theme goes from the form with an uploaded source to the approval (F4-06, F4-07)."""
    w = walk("themelab")
    page = w.page
    note = tmp_path / "authority-note.txt"
    note.write_text("Journey test authority note.\n")
    state: dict = {}

    run_table = page.get_by_role("table", name="Result by company")  # the companies of earlier runs are in another table

    def companies() -> list[str]:
        run_table.wait_for()
        return sorted(run_table.locator("tbody tr td:first-child").all_inner_texts())

    def draft() -> dict:
        return api(f"/api/theme-builder/themes/{state['draft']}")

    @w.step("open the Overview")
    def _():
        approved = [t for t in api("/api/theme-builder/themes") if t["status"] == "approved"]
        state["a"], state["b"] = [f"{t['taxonomy_id']}/{t['version']}" for t in approved[:2]]
        _seed_theme_run(approved[0]["taxonomy_id"], ["Journey Alpha AG", "Journey Beta SA"], w.width)
        _seed_theme_run(approved[1]["taxonomy_id"], ["Journey Gamma plc", "Journey Delta ASA"], w.width)
        w.go("#/rdLab")
        if w.phone:  # the phone starts on the list of screens
            page.get_by_role("link", name="Overview", exact=True).click()
        page.get_by_role("table", name="Your themes").get_by_role("link", name=approved[0]["name"]).first.wait_for()
        return w.text()[:120]

    @w.step("the tab Run lists the run of theme A, and of theme B its own")
    def _():
        w.go(f"#/rdLab/search/{state['a']}/run")
        assert companies() == ["Journey Alpha AG", "Journey Beta SA"]
        w.go(f"#/rdLab/search/{state['b']}/run")
        run_table.get_by_text("Journey Gamma plc").wait_for()
        assert companies() == ["Journey Delta ASA", "Journey Gamma plc"]

    @w.step("decide a company; the decision is there after a reload")
    def _():
        run_table.get_by_role("button", name="Decide Journey Gamma plc").click()
        page.get_by_role("button", name="It belongs").click()
        run_table.get_by_role("button", name="Undo the decision on Journey Gamma plc").wait_for()
        w.reload()
        run_table.get_by_role("button", name="Undo the decision on Journey Gamma plc").wait_for()
        rows = api(f"/api/theme-builder/themes/{state['b']}/run")["rows"]
        assert {r["name"]: r["status"] for r in rows} == {"Journey Gamma plc": "belongs", "Journey Delta ASA": "unclear"}, rows

    @w.step("describe a new theme with an uploaded source and build its graph", fresh=True)
    def _():
        w.go("#/rdLab/machine/new")
        page.get_by_label("Name", exact=True).fill(f"Journey theme {w.width}")
        page.get_by_label("What is this theme about?").fill("Companies that make machines which split water.")
        page.get_by_role("button", name="Upload PDF").click()
        page.locator(".tb-drop input").set_input_files(str(note))
        page.get_by_role("button", name="Add source").click()
        page.get_by_label("Activity", exact=True).fill("Makes electrolysers")
        page.get_by_role("button", name="Add activity").click()
        page.get_by_role("button", name="Build the graph").click()
        page.get_by_role("button", name="Submit theme").wait_for(timeout=40_000)
        state["draft"] = page.url.split("/machine/")[1]
        assert [s["title"].startswith("authority-note") for s in draft()["sources"]] == [True], draft()["sources"]
        return f"{draft()['boxes']} boxes"

    @w.step("check every box, then submit the theme")
    def _():
        for _ in range(draft()["boxes_open"]):
            open_before = draft()["boxes_open"]
            page.locator(".tg-card[data-proposed]").first.click()
            page.get_by_role("button", name="Approve", exact=True).click()
            page.get_by_text(re.compile(rf"^{open_before - 1} of ")).or_(page.get_by_text("Every box is checked.")).first.wait_for()
        page.get_by_role("button", name="Submit theme").click()
        page.get_by_text("Waiting for approval.").wait_for()
        assert page.get_by_role("button", name="Approve theme").count() == 0, "the submitter could approve their own theme"
        w.reload()
        assert draft()["status"] == "in_review"

    w.finish()


def test_ledger_rwe(walk):
    """Company ledger of RWE: the four page tabs, the Value column is on screen, a value opens its source (F4-11)."""
    w = walk("ledger-rwe")
    page = w.page
    slugs = {"Overview": "overview", "Transition": "transition", "Stewardship": "stewardship", "Ledger": "ledger"}

    @w.step("open #/argus/ledger/RWE")
    def _():
        w.go("#/argus/ledger/RWE")
        return page.url.split("#")[1]

    for tab, slug in slugs.items():

        @w.step(f"page tab {tab}")
        def _(tab=tab, slug=slug):
            page.locator(f'a[href="#/companies/RWE/{slug}"]').first.click()
            page.wait_for_timeout(2000)
            return f"{page.url.split('#')[1]}{' [No data yet]' if 'No data yet' in w.text() else ''}"

    @w.step("ledger: the Value column is on screen and the KPI strip is filled")
    def _():
        page.locator("main#main").get_by_role("button", name="Open all").click()
        page.wait_for_timeout(500)
        geometry = page.evaluate(
            """() => { const t = document.querySelector('main #ledger-transition table'); if (!t) return null;
            const cell = t.querySelector('tbody tr td:last-child'); return {table: t.scrollWidth, left: Math.round(cell ? cell.getBoundingClientRect().left : 0)} }""")
        assert geometry, "no ledger table"
        assert geometry["left"] <= w.width, f"the Value column starts at x={geometry['left']}, off screen (table {geometry['table']} px)"
        kpi = (re.search(r"REVENUE .{0,60}RATING \w", w.text()) or [""])[0]
        return f"{geometry} {kpi}"

    @w.step("click a value: its source opens")
    def _():
        value = page.locator("main#main #ledger-transition tbody button", has_text=re.compile("EUR|%")).first
        value.scroll_into_view_if_needed()
        label = value.inner_text().strip()
        value.click()
        page.wait_for_timeout(2000)
        return f'"{label}" -> {w.text(".source-panel, aside.ctx-panel")[:160]}'

    w.finish()


def test_ask_turn(walk):
    """The chat beside a page with the router stand-in: question -> answer -> reload -> the chat is listed."""
    w = walk("ask-turn")
    page = w.page
    panel = "aside.ctx-panel, .ask-drawer, [role=dialog]"

    def ask():
        if w.phone:  # no keyboard: the Panel switch of the menu, then the chat's tab
            page.get_by_role("button", name="Menu").click()
            page.get_by_role("button", name="Panel", exact=True).click()
            page.get_by_role("tab", name="Ask").click()
        else:
            page.keyboard.press("/")

    @w.step("open the chat beside the page")
    def _():
        w.go("#/home")
        ask()
        page.wait_for_timeout(1200)
        return w.text(panel)[:80]

    @w.step('ask "Which Data Hub issues are open?"')
    def _():
        box = page.locator(panel).locator("textarea").first
        box.wait_for(timeout=10_000)
        box.fill("Which Data Hub issues are open?")
        box.press("Enter")
        page.wait_for_timeout(8000)
        text = w.text(panel)
        assert not re.search(r"is not set|failed|Field required|not allowed", text[-900:]), text[-300:]
        return ", ".join(re.findall(r"\+\d+ more|Export CSV|Copy brief", text)) or text[-200:]

    @w.step("reload: the chat is listed")
    def _():
        w.reload(0)
        ask()
        page.wait_for_timeout(1200)
        chats = re.search(r"Chats ?(\d+)", w.text(panel))
        assert chats and int(chats[1]) >= 1, f"no chat listed after the reload: {w.text(panel)[:120]}"
        return chats[0]

    w.finish()


def test_argus_new_run(walk):
    """New extraction with the model stand-ins: add by ISIN -> upload + keep -> reload -> profile -> check -> Start -> completed
    -> Review -> Results -> Inspector by button -> Run history -> Glasbox 1/1. Guards the main extraction path."""
    w = walk("argus-new-run")
    _prepare_extraction(w)
    _start_and_finish_run(w)
    w.finish()


def _prepare_extraction(w):
    page = w.page
    pdf = Settings().documents_dir / "RWE" / "10-K" / "RWE_annual_report_2025.pdf"

    @w.step("open New extraction")
    def _():
        w.go("#/argus/new")
        w.close_panel()
        return page.url.split("#")[1]

    @w.step("add one company with its ISIN from a file")
    def _():
        page.locator(".stp-rail").get_by_role("button", name="Upload", exact=True).click()
        page.locator('.stp-rail input[type="file"]').set_input_files({"name": "rwe.csv", "mimeType": "text/csv", "buffer": b"name,isin\nRWE AG,DE0007037129\n"})
        table = page.get_by_role("table", name="Companies")
        table.get_by_text("RWE").first.wait_for(timeout=15_000)
        page.wait_for_timeout(2000)
        return _row(table.locator("tbody tr").first)[:160]

    @w.step("upload the annual report and keep it")
    def _():
        page.get_by_role("button", name="Confirm 1 company").click()  # the documents follow once the list is confirmed
        year = page.get_by_label("Reporting year")  # the report is for 2025; the default moves on every 1 January
        if year.input_value() != "2025":
            year.fill("2025")
            with page.expect_response(lambda r: r.request.method == "PATCH" and "/api/argus/flows/" in r.url):
                year.press("Tab")
            page.wait_for_function("document.querySelector('#argus-reporting-year')?.disabled === false")
        page.get_by_label("RWE AG", exact=True).set_input_files(str(pdf), timeout=30_000)
        files = page.get_by_role("table", name="Files")
        files.get_by_text(pdf.name).first.wait_for(timeout=120_000)
        page.wait_for_timeout(3000)
        keep = page.get_by_role("button", name="Keep all that pass")
        if keep.is_enabled():
            keep.click()
        page.wait_for_timeout(2000)
        return _row(files.locator("tbody tr").first)

    @w.step("reload: the company and the kept file are still there")
    def _():
        w.reload()
        w.close_panel()
        assert page.get_by_role("button", name="Continue to extraction profile").is_enabled(), "Continue to extraction profile is disabled after the reload"
        return "Continue to extraction profile is enabled"

    @w.step("profile: pick the saved schema")
    def _():
        page.get_by_role("button", name="Continue to extraction profile").click()
        page.wait_for_url(re.compile(r"/3$"))
        page.wait_for_timeout(1200)
        select = page.locator("#argus-saved-schema")
        pick = next(o for o in select.locator("option").all_inner_texts() if "Transition CapEx (EUR)" in o)
        select.select_option(label=pick)
        page.get_by_role("table", name="Fields to extract").wait_for(timeout=20_000)
        page.wait_for_timeout(1500)
        again = page.get_by_role("button", name="Run again")
        for i in range(again.count()):  # a field extracted before: run it again
            again.nth(i).click()
            page.wait_for_timeout(800)
        return pick

    @w.step("check screen")
    def _():
        page.get_by_role("button", name="Continue to check").click()
        page.wait_for_url(re.compile(r"/check$"))
        page.wait_for_timeout(2500)
        text = w.text()
        return text[text.rfind("Ready to start"):][:220]


def _start_and_finish_run(w):
    page = w.page
    state = {"run": ""}

    @w.step("start the run from the Check page")
    def _():
        start = page.get_by_role("button", name="Start", exact=True)
        start.wait_for()
        start.click()
        page.wait_for_url(re.compile(r"argus/glasbox/"), timeout=30_000)  # Progress follows the start
        state["run"] = (re.search(r"argus/glasbox/([a-z_0-9]+)", page.url) or [None, ""])[1]
        assert state["run"], "no Progress page after Start: " + " / ".join(page.locator("[role=alert]").all_inner_texts())
        return state["run"]

    @w.step("the run completes")
    def _():
        run = {}
        for _i in range(180):  # up to 15 minutes: the first run of a fresh pack reads and indexes the report
            run = api(f"/api/runs/{state['run']}")
            if run["status"] not in ("running", "queued"):
                break
            time.sleep(5)
        w.reload()
        assert run["status"] == "completed", f"run {run['status']}: {run.get('error', '')}"
        return f"{run['status']}, {run['completed_count']} done"

    @w.step("one button leads to each next page: Review, Results, Inspector")
    def _():
        for button, path in (("Continue to review", "review"), ("Continue to results", "run"), ("Continue to inspector", "inspector")):
            page.get_by_role("link", name=button).click()
            page.wait_for_url(re.compile(rf"argus/{path}/{state['run']}"))
            page.wait_for_timeout(1500)
        w.go(f"#/argus/run/{state['run']}")
        values = re.search(r"\d+ of \d+ values \d+%", w.text())
        assert values, "the Results page counts no values"
        return values[0]

    @w.step("the run is in Run history", fresh=True)
    def _():
        w.go("#/argus/runs")
        row = page.locator(f'table tbody tr[data-run="{state["run"]}"]')
        assert row.count(), "the run is not listed"
        return _row(row)

    @w.step("Glasbox of the run: every step done for every company", fresh=True)
    def _():
        w.go(f"#/argus/glasbox/{state['run']}")
        steps = page.get_by_role("list", name="Steps").get_by_role("listitem")
        steps.first.wait_for()
        stages = [" ".join(s.split()) for s in steps.all_inner_texts()]  # "Load 1 of 1 company"
        assert stages and all(re.search(r"(\d+) of \1 compan", s) for s in stages), f"steps: {stages}"
        return ", ".join(stages)


def test_controversial_activities(walk):
    """Collect the evidence, 22 activities before and after a reload; reject the open item, confirm, and the verdict stays (AC-63)."""
    w = walk("controversial-activities")
    page = w.page
    backend = Path(__file__).resolve().parents[3]
    table = page.get_by_role("table", name="Controversial activities")
    state: dict = {}

    def seed():
        done = subprocess.run([sys.executable, "-m", "arp", "involvement", "seed-demo"], text=True, check=True, cwd=backend, capture_output=True)
        state["ref"] = done.stdout.split()[-1]

    def stored() -> dict:
        return api(f"/api/companies/{state['ref']}/involvement")

    def rows() -> int:
        return table.locator("tbody tr").count()

    @w.step("open the ledger of a company without evidence")
    def _():
        seed()
        JsonDocumentRepo(Settings().postgres_dsn, "involvement_evidence").delete(f"{state['ref']}:{stored()['year']}")
        w.go(f"#/companies/{state['ref']}/ledger?open=involvement")
        expect(page.get_by_text("No evidence collected yet.")).to_be_visible()

    @w.step("collect the evidence")
    def _():
        page.get_by_role("button", name="Collect evidence").click()
        expect(table).to_be_visible(timeout=120_000)
        assert rows() == 22, f"{rows()} activities"

    @w.step("reload: the evidence is stored")
    def _():
        w.reload()
        assert rows() == 22 and stored()["collection"] == "done", f"{rows()} activities, {stored()['collection']}"

    @w.step("reject the open item about tobacco")
    def _():
        seed()
        w.reload()
        page.get_by_role("button", name="Tobacco production").click()
        page.get_by_role("button", name="Reject", exact=True).first.click()
        expect(page.get_by_role("button", name="Take back")).to_be_visible()

    @w.step("confirm the verdict")
    def _():
        page.get_by_role("button", name="Confirm", exact=True).click()
        expect(page.get_by_role("button", name="Confirmed")).to_be_visible()

    @w.step("reload: the confirmation is stored")
    def _():
        w.reload()
        row = _row(table.locator("tbody tr", has_text="Tobacco production"))
        confirmed = next(a for a in stored()["activities"] if a["activity"] == "tobacco")["confirmed"]
        assert "Not involved, derived" in row and confirmed["confirmed_by"] in row, row
        return row

    w.finish()
