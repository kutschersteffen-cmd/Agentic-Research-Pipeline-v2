"""A report of the desk (spec `engagement-desk` R1..R3, `uk-stewardship-report` R1, R4..R9): edits, rhythms, drafts by ARP,
stops, notes, checks, reading, approval, signature and new versions in any order, by two approvers and an analyst, with old versions
and with the second reader switched on and off. The job of a draft is played step by step; the model is not part of it."""

from __future__ import annotations

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule, run_state_machine_as_test

from arp.domains.stewardiq.desk import report_document as document
from arp.domains.stewardiq.desk import reports as reports_module
from arp.domains.stewardiq.desk.desk_settings import change_settings, desk_settings
from arp.domains.stewardiq.desk.lists import DeskError
from arp.domains.stewardiq.desk.report_charts import ReportPicture
from arp.domains.stewardiq.desk.report_sections import SECTIONS
from arp.domains.stewardiq.desk.reports import ChangedReport, DecidedNotes, DraftStopped, NewReport, Reports, ReportSignatureIn
from arp.domains.stewardiq.desk.uk_code import LastText, TextSource
from arp.domains.stewardiq.desk.uk_code_notes import Finding
from tests.test_stewardiq_war_room import db, needs_pg  # noqa: F401

KNOWN_BROKEN: dict[str, str] = {}
COVERS = ("arp/domains/stewardiq/desk/report_document.py", "arp/domains/stewardiq/desk/reports.py", "arp/domains/stewardiq/desk/uk_code.py")
SYNC = "50f550efcb4a6e6168aa45afa38896513cd0827d"

ROLES = {"A": "approver", "B": "approver", "C": "analyst"}
PEOPLE = st.sampled_from(sorted(ROLES))
STALE = st.sampled_from([0, 0, 0, 1])  # how many versions the caller is behind
OPEN = [p.key for p in SECTIONS["uk_code"] if p.key not in ("glance", "ai_use", "principle_3", "principle_4")]
DRAFTED = [p.key for p in SECTIONS["uk_code"] if not p.follows_record and not p.by_person]
SOURCE = TextSource(kind="document", title="Notes", quote="A quote.")
SIGNATURE = {"body": "The board", "approved_on": "2026-12-01", "name": "Kim Lee", "role": "Chair"}


class ReportMachine(RuleBasedStateMachine):
    def __init__(self, dsn: str, alive: set[str]) -> None:
        super().__init__()
        self.alive = alive  # the runs whose job still goes
        alive.clear()
        self.jobs: dict[str, str] = {}  # run -> report, also of those that were stopped
        self.stopped: set[str] = set()
        self.dsn, self.reports = dsn, Reports(dsn, sees_holdings=True)
        self.id = self.reports.create(NewReport(kind="uk_code", year=2026), "A").id
        self.wrote = {self.id: {"A"}}  # who wrote each report, kept apart from the stored authors
        self.approved: dict[str, tuple[dict, list]] = {}  # the report and its pictures
        self.settled: dict[str, dict[str, str]] = {self.id: {}}  # what a person wrote or checked
        self.second_reader(True)

    def attempt(self, act) -> bool:
        try:
            act()
        except DeskError:
            return False
        return True

    def version(self, stale: int) -> int:
        return self.reports._stored(self.id).version - stale

    @rule(on=st.booleans())
    def second_reader(self, on):
        from arp.db.session import transaction

        with transaction(self.dsn) as session:
            stored = desk_settings(session)
        change_settings(self.dsn, stored.model_copy(update={"second_reader_reports": on}), may_approve=True)
        self.needs_second = on

    @rule(by=PEOPLE, keys=st.just(OPEN) | st.lists(st.sampled_from(OPEN), max_size=5, unique=True), text=st.sampled_from(["Text", "Text", "Text", ""]), stale=STALE)
    def write(self, by, keys, text, stale):
        self.write_as(by, keys, text, stale)

    def write_as(self, by, keys, text, stale):
        body = ChangedReport(version=self.version(stale), sections=[{"key": k, "text": text} for k in keys])
        if self.attempt(lambda: self.reports.change(self.id, body, by)):
            self.wrote[self.id].add(by)
            self.settled[self.id] = {k: t for k, t in {**self.settled[self.id], **dict.fromkeys(keys, text)}.items() if t}

    @rule(by=PEOPLE, keys=st.lists(st.sampled_from(DRAFTED), min_size=1, max_size=4, unique=True), stale=STALE)
    def check(self, by, keys, stale):
        body = ChangedReport(version=self.version(stale), checked=keys)
        if self.attempt(lambda: self.reports.change(self.id, body, by)):
            self.wrote[self.id].add(by)
            stored = self.reports._stored(self.id).texts
            self.settled[self.id].update({k: stored[k] for k in keys if k in stored})

    @rule(by=PEOPLE, stale=STALE)
    def draft(self, by, stale):
        run, busy = f"run-{len(self.jobs)}", self.busy()
        if self.attempt(lambda: self.reports.draft(self.id, self.version(stale), by, lambda: run)):
            assert not busy or "R8" in KNOWN_BROKEN, "R8: two jobs at one report"
            self.jobs[run] = self.id
            self.alive.add(run)
            self.wrote[self.id].add(by)

    def busy(self) -> bool:
        return any(self.jobs[run] == self.id for run in self.alive - self.stopped)

    @rule(key=st.sampled_from(DRAFTED), text=st.sampled_from(["By ARP", "Also by ARP"]), latest=st.sampled_from([True, True, True, False]), found=st.booleans())
    def arp_writes(self, key, text, latest, found):
        """A job brings a result, now and then one that was stopped or replaced meanwhile."""
        if not self.jobs:
            return
        run = [*self.jobs][-1 if latest else 0]
        report_id, before = self.jobs[run], self.reports._stored(self.jobs[run])
        step = (lambda r: document.with_last_text(r, key, LastText(text=text, source="Old.pdf"), "old")) if found else (lambda r: document.with_draft(r, key, text, [SOURCE]))
        try:
            self.reports.write(report_id, run, step)
        except DraftStopped:
            assert self.reports._stored(report_id) == before
            return
        assert run not in self.stopped or "R7" in KNOWN_BROKEN, "R7: a stopped draft wrote"
        after = self.reports._stored(report_id).texts
        assert all(after.get(k) == t for k, t in self.settled[report_id].items()) or "R5" in KNOWN_BROKEN, "R5: ARP changed a person's text"

    @rule(by=PEOPLE, key=st.sampled_from(DRAFTED), settled=st.sampled_from(["", "written", "checked"]))
    def draft_twice(self, by, key, settled):
        """Everything else is written, ARP drafts one part, a person settles it or not, ARP drafts again and someone sends it."""
        self.new_version(by)  # an approved report is not drafted, and one that is read goes back first
        self.send_back()
        self.write_as(by, [k for k in OPEN if k != key], "Text", 0)
        self.write_as(by, [key], "", 0)
        for text in ("By ARP", "Also by ARP"):
            self.draft(by, 0)
            self.arp_writes(key, text, latest=True, found=False)
            self.stop()
            if settled == "written":
                self.write_as(by, [key], "Mine", 0)
            elif settled == "checked":
                self.check(by, [key], 0)
        self.send_as_it_is(0)

    @rule(by=PEOPLE, key=st.sampled_from(DRAFTED), found=st.booleans(), use=st.booleans(), stale=STALE)
    def decide(self, by, key, found, use, stale):
        """ARP writes or finds a text and doubts a word of it; a person takes the suggestion or keeps the word."""
        self.new_version(by)
        self.send_back()
        self.draft(by, 0)
        self.arp_writes(key, "By ARP", latest=True, found=found)
        if self.busy():
            doubt = Finding(kind="conflict", hit="ARP", why="It was us.", fix="us")
            self.reports.write(self.id, [*self.jobs][-1], lambda r: document.with_conflicts(r, key, [doubt]))
        self.stop()
        unchecked = document.unchecked_parts(self.reports._stored(self.id))
        notes = [n.id for n in self.reports.get(self.id).code.notes if n.part == key]
        body = DecidedNotes(version=self.version(stale), use=notes if use else [], keep=[] if use else notes)
        if notes and self.attempt(lambda: self.reports.decide(self.id, body, by)):
            self.wrote[self.id].add(by)
            after = self.reports._stored(self.id)
            assert document.unchecked_parts(after) == unchecked or "R9" in KNOWN_BROKEN, "R9: a decision on a note checked the text"
            if key in self.settled[self.id]:
                self.settled[self.id][key] = after.texts[key]
        self.send_as_it_is(0)

    @rule()
    def stop(self):
        running = [run for run, report_id in self.jobs.items() if report_id == self.id]
        if self.attempt(lambda: self.reports.stop(self.id, lambda run: None)):
            self.stopped.update(running)

    @rule()
    def the_worker_dies(self):
        self.alive.clear()

    @rule(by=PEOPLE, key=st.sampled_from(OPEN), rhythm=st.sampled_from(["yearly", "on_change"]), stale=STALE)
    def choose_rhythm(self, by, key, rhythm, stale):
        body = ChangedReport(version=self.version(stale), rhythms=[{"key": key, "rhythm": rhythm}])
        if self.attempt(lambda: self.reports.change(self.id, body, by)):
            self.wrote[self.id].add(by)

    @rule(by=PEOPLE, stale=STALE)
    def sign(self, by, stale):
        """A signature is the one change an approved report takes, and it takes it once."""
        self.sign_as(by, stale)

    def sign_as(self, by, stale):
        before, pictures = self.approved.get(self.id, (None, []))
        if not self.attempt(lambda: self.reports.sign(self.id, ReportSignatureIn(version=self.version(stale), **SIGNATURE), ROLES[by])):
            return
        assert (before and before["code"]["signature"] is None) or "R4" in KNOWN_BROKEN, "R4: signed twice or before it was approved"
        after = self.reports.get(self.id).model_dump()
        signed = {**before, "version": before["version"] + 1, "code": {**before["code"], "signature": after["code"]["signature"]}}
        assert after == signed or "R1" in KNOWN_BROKEN, "R1: the signature changed the report"
        self.approved[self.id] = after, pictures

    @rule(stale=STALE)
    def send(self, stale):
        self.send_as_it_is(stale)

    def send_as_it_is(self, stale):
        unchecked = document.unchecked_parts(self.reports._stored(self.id))
        drawn = [ReportPicture(chart_id=c.id, title=c.widget.title, columns=["A"], rows=[[f"sent {self.version(0)}"]]) for c in self.reports._stored(self.id).code.charts]
        if self.attempt(lambda: self.reports.send_for_reading(self.id, self.version(stale), drawn)):
            assert not unchecked or "R6" in KNOWN_BROKEN, "R6: sent with a text nobody checked"
            self.stopped.update(run for run, report_id in self.jobs.items() if report_id == self.id)

    @rule(by=PEOPLE, signs=st.booleans(), gap=st.sampled_from([None, None, *OPEN[:2]]))
    def finish(self, by, signs, gap):
        """One person writes every section, or all but one, and sends it, everyone tries to approve it, at last without a second
        reader, and it is signed twice: random edits rarely get this far."""
        self.write_as(by, OPEN, "Text", 0)
        if gap:
            self.write_as(by, [gap], "", 0)
        self.send_as_it_is(0)
        for reader in ROLES:
            self.approve_as(reader, 0)
        self.second_reader(False)
        self.approve_as("A", 0)
        for _ in range(2 * signs):
            self.sign_as("A", 0)

    @rule(by=PEOPLE, stale=STALE)
    def approve(self, by, stale):
        self.approve_as(by, stale)

    def approve_as(self, by, stale):
        if not self.attempt(lambda: self.reports.approve(self.id, self.version(stale), by, ROLES[by], approves_own=False)):
            return
        report = self.reports.get(self.id)
        assert all(s.text for s in report.sections) or "R2" in KNOWN_BROKEN, "R2: approved with open points"
        assert not (self.needs_second and by in self.wrote[self.id]) or "R3" in KNOWN_BROKEN, "R3: an author approved"
        self.approved[self.id] = self.whole(self.id)

    def whole(self, report_id):
        return self.reports.get(report_id).model_dump(), self.reports.pictures(report_id)

    @rule()
    def return_it(self):
        self.send_back()

    def send_back(self):
        self.attempt(lambda: self.reports.send_back(self.id, "Because"))

    @rule(by=PEOPLE)
    def copy(self, by):
        self.new_version(by)

    def new_version(self, by):
        old = self.id
        if self.id in self.approved:
            self.id = self.reports.new_version(old, by).id
            self.wrote[self.id] = {*self.wrote[old], by}
            self.settled[self.id] = dict(self.settled[old])

    @invariant()
    def approved_reports_stay(self):
        for key, before in self.approved.items():
            assert self.whole(key) == before or "R1" in KNOWN_BROKEN, "R1: an approved report changed"


@needs_pg
def test_engagement_reports(db, monkeypatch):  # noqa: F811
    alive: set[str] = set()
    monkeypatch.setattr(reports_module, "job_alive", lambda _dsn, run: run in alive)
    run_state_machine_as_test(lambda: ReportMachine(db, alive), settings=settings.get_profile("state-models"))
