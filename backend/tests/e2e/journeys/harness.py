"""The journey harness: one browser context per (journey, width), every step checked the same way.

A journey is a list of steps a user would take. After each step the harness looks for what a user would call broken:
the "This screen stopped working" screen, a page error, an API answer >= 500, a React loop in the console, and
`[object Object]` / `NaN` / a traceback in the text. A failed step does not stop the journey: the next step still runs,
unless the screen crashed, in which case steps are skipped until one marked `fresh=True` loads the page again.
The journey fails at the end with one line per failed step. No `page.route`: the network is the real app's.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path

import httpx

URL = os.environ.get("ARP_JOURNEY_URL") or os.environ.get("ARP_E2E_URL")
API = os.environ.get("ARP_E2E_API_URL", "http://127.0.0.1:8000")  # the stack's API (e2e_stack.sh)
OUT = Path(os.environ.get("ARP_JOURNEY_OUT") or Path(tempfile.gettempdir()) / "arp-journeys")
TOKEN = "t_approver1"  # config/users.e2e.json
HOLDINGS_TOKEN = "t_monitor1"  # config/users.e2e.json: the user with the holdings_reader grant (H9: holdings answer 403 without it)
RUN = "extraction_ab475b6f3b99"  # a completed showcase run of the demo pack: 9 companies, 648 values, review items
CRASH = re.compile(r"(This screen|The app) stopped working")  # the page boundary, and the root one of PR #717
BAD_TEXT = re.compile(r"\[object Object\]|Traceback \(most recent|Internal Server Error|\bNaN\b")
# the last one is the panel-selection guard of PR #717: a page that publishes its panel on every render (a render loop that no longer crashes)
REACT_LOOP = re.compile(r"Minified React error|Maximum update depth|The above error occurred|Context panel: .* is published on every render")


def api(path: str, token: str = TOKEN):
    """The stored state, read straight from the API (not through the page)."""
    r = httpx.get(f"{API}{path}", headers={"Authorization": f"Bearer {token}"}, timeout=30)
    r.raise_for_status()
    return r.json()


class Walker:
    def __init__(self, page, name: str, width: int):
        self.page, self.name, self.width = page, name, width
        self.phone = width < 700
        self.events: list[str] = []  # page errors, React errors and API >= 500, in order
        self.api_4xx: list[str] = []  # not failures by themselves (a 404 can be the answer), kept in the report
        self.steps: list[dict] = []
        self.crashed = False
        self.shoot_all = True  # a long sweep keeps only the screenshots of failed steps
        OUT.mkdir(parents=True, exist_ok=True)
        page.on("pageerror", lambda e: self.events.append(f"pageerror: {str(e).splitlines()[0][:160]}"))
        page.on("console", self._console)
        page.on("response", self._response)

    def _console(self, msg):
        if msg.type == "error" and REACT_LOOP.search(msg.text):
            self.events.append(f"console: {msg.text.splitlines()[0][:160]}")

    def _response(self, r):
        if "/api/" not in r.url:
            return
        line = f"{r.status} {r.request.method} {r.url.split('/api/', 1)[1][:140]}"
        if r.status >= 500:
            self.events.append(f"api {line}")
        elif r.status >= 400:
            self.api_4xx.append(line)

    def step(self, label: str, *, fresh: bool = False):
        """Decorator that runs the step at once: `@w.step("open the run")` above `def _(): ...`. The function may
        return a note; it is kept in the report."""

        def run(fn):
            n = len(self.steps) + 1
            if fresh:
                self.crashed = False
            if self.crashed:
                self.steps.append({"n": n, "label": label, "res": "skipped", "note": "the screen crashed earlier"})
                return fn
            before, res, note = len(self.events), "ok", ""
            try:
                note = str(fn() or "")
            except Exception as e:  # a step that cannot be done is a finding, not the end of the journey
                res, note = "FAIL", str(e).split("\n")[0][:300]
            self.page.wait_for_timeout(600)
            problems = self.events[before:]
            if self.page.get_by_text(CRASH).count():
                self.crashed, res = True, "FAIL"
                problems = ["crash screen: the screen stopped working", *problems]
            text = self.page.evaluate("document.body.innerText")
            if bad := BAD_TEXT.search(text):
                problems = [f"text on screen: {bad.group(0)}", *problems]
            if problems and res == "ok":
                res = "FAIL"
            shot = f"{self.name}-{n:02d}-{re.sub(r'[^a-z0-9]+', '_', label.lower())[:40]}-{self.width}.png"
            if self.shoot_all or res == "FAIL":
                self.page.screenshot(path=str(OUT / shot))
            self.steps.append({"n": n, "label": label, "res": res, "note": note, "problems": sorted(set(problems)), "shot": shot,
                               "hash": self.page.evaluate("location.hash")})
            return fn

        return run

    # --- small helpers the journeys share

    def go(self, hash_path: str, settle: int = 1200):
        self.page.goto(f"{URL}/{hash_path}", wait_until="networkidle")
        self.page.wait_for_timeout(settle)

    def reload(self, wait: int = 1500):
        self.page.reload(wait_until="networkidle")
        self.page.wait_for_timeout(wait)

    def close_panel(self):
        close = self.page.get_by_role("button", name="Close panel")
        if close.count():
            close.first.click()

    def text(self, selector: str = "main#main") -> str:
        loc = self.page.locator(selector).first
        return re.sub(r"\s+", " ", loc.inner_text() if loc.count() else "")

    # --- the result

    def report(self) -> str:
        lines = [f"{self.name} @{self.width}"]
        for s in self.steps:
            extra = f" | {' ; '.join(s['problems'])}" if s.get("problems") else ""
            lines.append(f"  {s['n']}. {s['res']} {s['label']}{' - ' + s['note'] if s['note'] else ''}{extra}")
        return "\n".join(lines)

    def finish(self):
        with (OUT / "journeys.jsonl").open("a") as fh:
            fh.write(json.dumps({"journey": self.name, "width": self.width, "steps": self.steps, "api_4xx": self.api_4xx}) + "\n")
        print(self.report())
        failed = [s for s in self.steps if s["res"] == "FAIL"]
        assert not failed, "\n".join(
            [f"{self.name} @{self.width}: {len(failed)} of {len(self.steps)} steps failed"]
            + [f"  step {s['n']} {s['label']}: {s['note']} {' ; '.join(s.get('problems', []))}".rstrip() for s in failed])
