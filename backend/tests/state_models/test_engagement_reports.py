"""A report of the desk (spec `engagement-desk` R1..R3, `uk-stewardship-report` R1, R4): edits, rhythms, reading, approval,
signature and new versions in any order, by two approvers and an analyst, with old versions and with the second reader
switched on and off."""

from __future__ import annotations

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule, run_state_machine_as_test

from arp.domains.stewardiq.desk.desk_settings import change_settings, desk_settings
from arp.domains.stewardiq.desk.lists import DeskError
from arp.domains.stewardiq.desk.report_sections import SECTIONS
from arp.domains.stewardiq.desk.reports import ChangedReport, NewReport, Reports, ReportSignatureIn
from tests.test_stewardiq_war_room import db, needs_pg  # noqa: F401

KNOWN_BROKEN: dict[str, str] = {}
COVERS = ("arp/domains/stewardiq/desk/report_document.py", "arp/domains/stewardiq/desk/reports.py", "arp/domains/stewardiq/desk/uk_code.py")
SYNC = "2306c170"

ROLES = {"A": "approver", "B": "approver", "C": "analyst"}
PEOPLE = st.sampled_from(sorted(ROLES))
STALE = st.sampled_from([0, 0, 0, 1])  # how many versions the caller is behind
OPEN = [p.key for p in SECTIONS["uk_code"] if p.key not in ("glance", "ai_use", "principle_3", "principle_4")]
SIGNATURE = {"body": "The board", "approved_on": "2026-12-01", "name": "Kim Lee", "role": "Chair"}


class ReportMachine(RuleBasedStateMachine):
    def __init__(self, dsn: str) -> None:
        super().__init__()
        self.dsn, self.reports = dsn, Reports(dsn, sees_holdings=True)
        self.id = self.reports.create(NewReport(kind="uk_code", year=2026), "A").id
        self.wrote = {self.id: {"A"}}  # who wrote each report, kept apart from the stored authors
        self.approved: dict[str, dict] = {}
        self.second_reader(True)

    def attempt(self, act) -> bool:
        try:
            act()
        except DeskError:
            return False
        return True

    def version(self, stale: int) -> int:
        return self.reports.get(self.id).version - stale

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

    @rule(by=PEOPLE, key=st.sampled_from(OPEN), rhythm=st.sampled_from(["yearly", "on_change"]), stale=STALE)
    def choose_rhythm(self, by, key, rhythm, stale):
        body = ChangedReport(version=self.version(stale), rhythms=[{"key": key, "rhythm": rhythm}])
        if self.attempt(lambda: self.reports.change(self.id, body, by)):
            self.wrote[self.id].add(by)

    @rule(by=PEOPLE, stale=STALE)
    def sign(self, by, stale):
        """A signature is the one change an approved report takes, and it takes it once."""
        before = self.approved.get(self.id)
        if not self.attempt(lambda: self.reports.sign(self.id, ReportSignatureIn(version=self.version(stale), **SIGNATURE), ROLES[by])):
            return
        assert (before and before["code"]["signature"] is None) or "R4" in KNOWN_BROKEN, "R4: signed twice or before it was approved"
        after = self.reports.get(self.id).model_dump()
        signed = {**before, "version": before["version"] + 1, "code": {**before["code"], "signature": after["code"]["signature"]}}
        assert after == signed or "R1" in KNOWN_BROKEN, "R1: the signature changed the report"
        self.approved[self.id] = after

    @rule(stale=STALE)
    def send(self, stale):
        self.attempt(lambda: self.reports.send_for_reading(self.id, self.version(stale)))

    @rule(by=PEOPLE, reader=PEOPLE)
    def finish(self, by, reader):
        """One person writes every section and sends it, and someone tries to approve it: random edits rarely get this far."""
        self.write_as(by, OPEN, "Text", 0)
        self.attempt(lambda: self.reports.send_for_reading(self.id, self.version(0)))
        self.approve_as(reader, 0)

    @rule(by=PEOPLE, stale=STALE)
    def approve(self, by, stale):
        self.approve_as(by, stale)

    def approve_as(self, by, stale):
        if not self.attempt(lambda: self.reports.approve(self.id, self.version(stale), by, ROLES[by], approves_own=False)):
            return
        report = self.reports.get(self.id)
        assert all(s.text for s in report.sections) or "R2" in KNOWN_BROKEN, "R2: approved with open points"
        assert not (self.needs_second and by in self.wrote[self.id]) or "R3" in KNOWN_BROKEN, "R3: an author approved"
        self.approved[self.id] = report.model_dump()

    @rule()
    def send_back(self):
        self.attempt(lambda: self.reports.send_back(self.id, "Because"))

    @rule(by=PEOPLE)
    def new_version(self, by):
        old = self.id
        if self.id in self.approved:
            self.id = self.reports.new_version(old, by).id
            self.wrote[self.id] = {*self.wrote[old], by}

    @invariant()
    def approved_reports_stay(self):
        for key, before in self.approved.items():
            assert self.reports.get(key).model_dump() == before or "R1" in KNOWN_BROKEN, "R1: an approved report changed"


@needs_pg
def test_engagement_reports(db):  # noqa: F811
    run_state_machine_as_test(lambda: ReportMachine(db), settings=settings.get_profile("state-models"))
