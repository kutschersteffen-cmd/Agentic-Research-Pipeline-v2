"""The eight user journeys of the audit (F4), on the demo pack, at 1440 and 390 px. No `page.route`: the app answers.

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

from arp.config import Settings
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
        state["before"] = int((re.search(r"Needs you · (\d+)", w.text()) or [0, 0])[1])
        row = page.locator("main#main table tbody tr").nth(2)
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
        after = int((re.search(r"Needs you · (\d+)", w.text()) or [0, 0])[1])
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
        head = re.search(r"(\d+) companies · (\d+) done", text)
        assert head, f"no '<n> companies · <n> done' line: {text[:160]}"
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

    @w.step("click a holding row")
    def _():
        # the Holdings table is windowed: its first and last tbody rows are zero-height spacers
        row = page.locator("main#main table tbody tr:not(.pm-spacer)").first
        name = row.inner_text().split("\n")[0]
        row.click()
        page.wait_for_timeout(2000)
        return f'"{name}" -> {page.url.split("#")[1]}'

    w.finish()


def _seed_theme_run(taxonomy_id: str, names: list[str]) -> None:
    """Theme Lab shows only stored runs, and the demo pack has none: store one per theme, as a finished run (no model call)."""
    matches = [{"company_id": f"journey_{taxonomy_id}_{i}", "name": n, "exposure_estimate": "significant", "flagged_for_review": True}
               for i, n in enumerate(names)]
    backend = Path(__file__).resolve().parents[3]
    subprocess.run([sys.executable, "scripts/e2e_theme_lab_seed.py", "--taxonomy-id", taxonomy_id, "--spec", "-"],
                   input=json.dumps(matches), text=True, check=True, cwd=backend)


def test_themelab(walk, tmp_path):
    """Theme switch changes the issuers; upload -> Save -> reload shows it -> Save again keeps it; decision -> reload (F4-06, F4-07)."""
    w = walk("themelab")
    page = w.page
    note = tmp_path / "authority-note.txt"
    note.write_text("Journey test authority note.\n")
    state = {"a": "", "b": "", "pending": 0}

    def issuers() -> str:
        found = re.findall(r"(?:[A-Z][A-Za-z&.]+ ){1,3}(?:AG|SA|ASA|plc|Inc\.?|Corp\.?|SE|NV)\b", w.text())
        return ", ".join(found[:6])

    def stored_sources() -> list[str]:
        return [s.get("title", "") for s in api(f"/api/rd-lab/workspaces/{state['a']}").get("authority_sources", [])]

    def save_draft():  # Save draft is an item of the Save / Publish menu
        page.get_by_role("button", name="Save / Publish").click()
        page.get_by_role("menuitem", name="Save draft").click()

    def open_screen(screen: str):
        """The address names the theme and the screen; on a phone `#/rdLab` alone shows the overview, not the Builder."""
        w.go(f"#/rdLab?theme={state['a']}&screen={screen}")
        page.wait_for_load_state("networkidle")  # the saved workspace arrives after the screen; a click before it is undone

    def open_define():
        open_screen("builder&step=1")

    @w.step("open Theme Lab")
    def _():
        w.go("#/rdLab?screen=builder&step=1")  # Themes & Radar has no theme picker
        select = page.get_by_label("Active theme")
        state["a"] = select.input_value()
        values = select.locator("option").evaluate_all("os => os.map(o => o.value)")
        state["b"] = next(v for v in values if v and v != state["a"])
        _seed_theme_run(state["a"], ["Journey Alpha AG", "Journey Beta SA"])
        _seed_theme_run(state["b"], ["Journey Gamma plc", "Journey Delta ASA"])
        w.reload()
        return f"active {state['a']}, other {state['b']}; {' | '.join(select.locator('option').all_inner_texts())}"

    @w.step("Review & Overrides shows the issuers of theme A's run")  # Builder step 3 lists the saved universe, the same for every theme
    def _():
        open_screen("review")
        return issuers()

    @w.step("switch theme: the issuers follow")
    def _():
        select = page.get_by_label("Active theme")
        before = issuers()
        select.select_option(state["b"])
        page.wait_for_timeout(2500)
        after = issuers()
        assert before != after, f"same issuers for {state['a']} and {state['b']}: {after}"
        return after

    @w.step("upload an authority file on theme A", fresh=True)
    def _():
        open_define()
        page.get_by_label("Upload authority PDF").set_input_files(str(note))
        page.get_by_text("authority-note").first.wait_for()
        return w.text(".tl-pd-toast")

    @w.step("Save Draft stores it")
    def _():
        with page.expect_response(lambda r: "/api/rd-lab/workspaces/" in r.url and r.request.method == "PUT") as put:
            save_draft()
        page.wait_for_timeout(1200)
        assert put.value.status < 300, f"Save Draft answered {put.value.status}"
        assert any("authority-note" in t for t in stored_sources()), f"not stored: {stored_sources()}"
        return w.text(".tl-pd-toast")

    @w.step("reload: the saved upload is shown")
    def _():
        w.reload()
        open_define()
        assert "authority-note" in w.text(), "the uploaded authority source is missing after the reload"
        return "shown"

    @w.step("Save Draft again keeps it")
    def _():
        save_draft()
        page.wait_for_timeout(1500)
        w.reload()
        assert any("authority-note" in t for t in stored_sources()), f"the next Save Draft dropped the upload: {stored_sources()}"
        return "kept"

    @w.step("Review & Overrides: decide a row")
    def _():
        open_screen("review")
        card = (re.search(r"([A-Z][A-Za-z ]+) Pending", w.text()) or ["", ""])[1].strip()
        state["pending"] = int((re.search(r"Review Queue \((\d+) pending\)", w.text()) or [0, 0])[1])
        page.get_by_placeholder(re.compile("Explain approval")).fill("Journey test: approve as cited.")
        page.locator("main#main").get_by_role("button", name="Approve", exact=True).first.click()
        page.wait_for_timeout(1500)
        return f'approved "{card}" | {w.text(".tl-pd-toast")}'

    @w.step("reload: the decision is kept")
    def _():
        w.reload()
        open_screen("review")
        text = w.text()
        queue = re.search(r"Review Queue \((\d+) pending\)", text)
        assert queue and int(queue[1]) < state["pending"], f'the queue is back to "{queue and queue[0]}" (was {state["pending"]} pending) after the reload: the approval was client-only'
        return queue[0] if queue else text[:120]

    w.finish()


def test_design_studio_whatif(walk):
    """Try on a company -> What-If -> the report download has content (F4-08). Custom indicators were removed in H6 (OP-12), so there is no step for them."""
    w = walk("design-studio-whatif")
    page = w.page

    @w.step("open Scoring")
    def _():
        w.go("#/transition/scorecard")
        return w.text()[:80]

    @w.step("try on a company")
    def _():
        page.get_by_role("button", name="Open What-If").click()  # the What-If is a tab of the right pane
        select = page.locator("label", has_text="Try it on a company").locator("select")
        select.wait_for()
        select.select_option(index=1)
        page.wait_for_timeout(2500)
        return (re.search(r"Final [\d.]+[^A-Z]*Grade\S* ?\w?", w.text()) or [w.text()[:100]])[0]

    @w.step("Glass-Box What-If")
    def _():
        page.get_by_role("button", name="Glass-Box What-If").click()
        page.get_by_role("button", name="Run What-If").click()
        page.wait_for_timeout(2500)
        return w.text('[aria-label="Glass-Box What-If Scorecard"]')[80:260]

    @w.step("Export Report (.md) has content")
    def _():
        with page.expect_download() as dl:
            page.get_by_text("Export Report (.md)").click()
        download = dl.value
        assert not download.failure(), f"download failed: {download.failure()}"
        size = Path(download.path()).stat().st_size
        assert size > 200, f"{download.suggested_filename} is {size} bytes"
        return f"{download.suggested_filename} {size} bytes"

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
        page.locator("main#main").get_by_role("button", name="Transition", exact=True).first.click()
        page.wait_for_timeout(1500)
        geometry = page.evaluate(
            """() => { const t = document.querySelector('main table'); if (!t) return null;
            const cell = t.querySelector('tbody tr td:last-child'); return {table: t.scrollWidth, left: Math.round(cell ? cell.getBoundingClientRect().left : 0)} }""")
        assert geometry, "no ledger table"
        assert geometry["left"] <= w.width, f"the Value column starts at x={geometry['left']}, off screen (table {geometry['table']} px)"
        kpi = (re.search(r"REVENUE .{0,60}RATING \w", w.text()) or [""])[0]
        return f"{geometry} {kpi}"

    @w.step("click a value: its source opens")
    def _():
        value = page.locator("main#main table tbody button", has_text=re.compile("EUR|%")).first
        value.scroll_into_view_if_needed()
        label = value.inner_text().strip()
        value.click()
        page.wait_for_timeout(2000)
        return f'"{label}" -> {w.text(".source-panel, aside.ctx-panel")[:160]}'

    w.finish()


def test_ask_turn(walk):
    """Ask ARP from the rail with the router stand-in: question -> answer -> reload -> the chat is listed."""
    w = walk("ask-turn")
    page = w.page
    panel = "aside.ctx-panel, .ask-drawer, [role=dialog]"

    @w.step("open Ask ARP from the rail")
    def _():
        w.go("#/home")
        page.get_by_role("button", name="Ask ARP").first.click()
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
        page.get_by_role("button", name="Ask ARP").first.click()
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
        page.locator('.stp-rail input[type="file"]').set_input_files({"name": "rwe.csv", "mimeType": "text/csv", "buffer": b"name,isin\nRWE AG,DE0007037129\n"})
        table = page.get_by_role("table", name="Companies")
        table.get_by_text("RWE").first.wait_for(timeout=15_000)
        page.wait_for_timeout(2000)
        return _row(table.locator("tbody tr").first)[:160]

    @w.step("upload the annual report and keep it")
    def _():
        page.get_by_role("button", name="Confirm 1 company").click()  # the documents follow once the list is confirmed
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
        row = page.locator("table tbody tr", has_text=state["run"]).first
        assert row.count(), "the run is not listed"
        return _row(row)

    @w.step("Glasbox of the run: 1/1 on every stage", fresh=True)
    def _():
        w.go(f"#/argus/glasbox/{state['run']}")
        stages = re.findall(r"0\d [A-Z][a-z]+ \d+/\d+ done", w.text())
        assert stages and all(re.search(r"(\d+)/\1 done", s) for s in stages), f"stages: {stages}"
        return ", ".join(stages)
