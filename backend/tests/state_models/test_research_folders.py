"""A research folder (spec research-folder RF1..RF4, thesis-watch RF5): people and the agent save, approve, correct and watch in any order.
The real store runs on Postgres with the contents of tests/test_research_folder.py; the language model and the SEC are left out."""

from __future__ import annotations

from datetime import UTC, datetime

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, precondition, rule, run_state_machine_as_test

from arp.domains.rd_lab.research_folder import folder as order
from arp.domains.rd_lab.research_folder.contents import GivenFigures
from arp.domains.rd_lab.research_folder.folder import APPROVED_BY_A_PERSON, STEPS, NotNow, ResearchFolder, state_of, watch_phase
from arp.domains.rd_lab.research_folder.store import ResearchFolderStore
from arp.domains.rd_lab.research_folder.watch import ReadReport, WatchReport
from tests.test_research_folder import FIGURES, contents

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

# The production files this model checks (from backend/) and the commit they were last read against.
# `python scripts/state_model_mutants.py --stale` names the models whose files changed since SYNC: read the change,
# add a rule for any new transition, then set SYNC to that commit.
COVERS = ("arp/domains/rd_lab/research_folder/folder.py", "arp/domains/rd_lab/research_folder/store.py")
SYNC = "9e88b4112"

ANY_STEP = st.sampled_from(STEPS)
GIVEN = GivenFigures(company="Cable Co", figures=FIGURES, source="Annual report, page 3")


class ResearchFolderMachine(RuleBasedStateMachine):
    def __init__(self, dsn) -> None:
        super().__init__()
        self.store = ResearchFolderStore(dsn)
        self.id = self.store.create("Copper", "ana").folder_id
        self.decisions = 0
        self.filings = 0

    def folder(self) -> ResearchFolder:
        return self.store.get(self.id)

    def version(self, step) -> int:
        record = self.folder().steps.get(step)
        return record.version if record else 0

    def write(self, step, version) -> None:
        if step == "calculation":
            self.store.calculate(self.id, version, "agent")
        else:
            self.store.save(self.id, step, contents()[step], version, "ana")

    @rule(times=st.integers(1, 10))
    def go_on(self, times):
        """The next thing the folder waits for, so that twenty steps also reach the report."""
        for _ in range(times):
            step = order.next_step(self.folder())
            if step is None:
                return
            if state_of(self.folder(), step) == "to_approve":
                self.store.approve(self.id, step, self.version(step), "pia")
            else:
                self.write(step, self.version(step))

    @rule(step=ANY_STEP)
    def save_any_step(self, step):
        before = self.folder()
        open_now = all(state_of(before, s) == "done" for s in order.steps_before(step))
        try:
            self.write(step, self.version(step))
        except NotNow:
            assert not open_now, f"RF1: {step} was refused although every step before it is done"
            return
        assert open_now, f"RF1: {step} was saved on a step that is not done"
        record = self.folder().steps[step]
        assert record.approval is None, f"RF1: the new version of {step} is approved already"

    @precondition(lambda self: self.folder().steps)
    @rule(data=st.data())
    def act_on_an_old_version(self, data):
        step = data.draw(st.sampled_from(sorted(self.folder().steps)))
        before = self.folder()
        for act in (self.write, lambda step, version: self.store.approve(self.id, step, version, "pia")):
            try:
                act(step, self.version(step) - 1)
            except NotNow:
                continue
            raise AssertionError(f"RF2: an old version of {step} was saved over or approved")
        assert self.folder() == before, f"RF2: an old version of {step} changed the folder"

    @rule()
    def start_the_agent(self):
        before = self.folder()
        can = "question" in before.steps and order.step_to_run(before) is not None and not (before.run and before.run.state == "running")
        try:
            self.store.begin_run(self.id, "ana")
        except NotNow:
            assert not can, "RF3: the start was refused although the agent has something to do"
            assert self.folder() == before, "RF3: a refused start changed the folder"
            return
        assert can, "RF3: the agent was started twice, or with nothing to do"

    @rule(state=st.sampled_from(["stopped", "failed"]))
    def the_run_ends(self, state):
        before = self.folder().run
        self.store.end_run(self.id, state, "why")
        after = self.folder().run
        if before is None or before.state != "running":
            assert after == before, "RF3: a run that has ended changed"
        else:
            assert (after.state, after.message) == (state, "why"), "RF3: the run did not end"

    @rule()
    def a_late_worker_ends_the_run_again(self):
        self.the_run_ends("stopped")
        self.the_run_ends("failed")

    @precondition(lambda self: "question" in self.folder().steps)
    @rule()
    def a_person_gives_figures(self):
        before = self.folder()
        try:
            self.store.give_figures(self.id, GIVEN, "ana")
        except NotNow:
            assert before.run.state == "running", "RF4: figures were refused although nobody works on the folder"
            return
        assert not (before.run and before.run.state == "running"), "RF4: figures were changed while the agent works"
        after = self.folder()
        for step in ("sources", "findings"):
            assert state_of(after, step) == state_of(before, step), f"RF4: new figures changed the state of {step}"
        for step in STEPS[STEPS.index("assumptions"):]:
            assert state_of(after, step) in ("empty", "outdated"), f"RF4: {step} does not rest on the new figures"

    @rule()
    def figures_after_a_new_question(self):
        """RF4, aimed: what the new question made outdated stays outdated."""
        self.write("question", self.version("question"))
        self.a_person_gives_figures()

    @rule()
    def start_the_watch(self):
        before = self.folder()
        busy = before.watch and before.watch.run and before.watch.run.state == "running"
        try:
            self.store.start_watch(self.id, "ana")
        except NotNow:
            assert busy or order.next_step(before), "RF5: the watch was refused on a complete folder"
            return
        assert not busy and order.next_step(before) is None, "RF5: the watch started on a folder that is not complete"

    @precondition(lambda self: watch_phase(self.folder()) == "running")
    @rule()
    def the_watch_reads_a_report(self):
        self.filings += 1
        found = WatchReport(accession=f"a-{self.filings:03}", company="Cable Co", form="10-Q", filed_at=f"2026-01-01T00:{self.filings:02}",
                            period_end="2025-12-31", url="https://example.org/q")  # fmt: skip
        self.store.edit_watch(self.id, lambda watch: order.add_reading(watch, ReadReport(**found.model_dump(), read_at=datetime.now(UTC), read_by="ana", readings={})))
        self.store.end_watch_run(self.id, "stopped", "")

    @precondition(lambda self: self.folder().watch and self.folder().watch.reports)
    @rule(choice=st.sampled_from(["keep", "change", "end"]))
    def an_approver_decides(self, choice):
        before = self.folder()
        phase, newest = watch_phase(before), [r.accession for r in order.newest_reports(before.watch)]
        try:
            self.store.decide(self.id, choice, "because", newest, "pia")
        except NotNow:
            assert phase in ("running", "outdated", "ended"), f"RF5: a decision was refused while the watch is {phase}"
            return
        assert phase not in ("running", "outdated", "ended"), f"RF5: a decision was taken while the watch is {phase}"
        self.decisions += 1
        if choice == "change":
            assert state_of(self.folder(), "assumptions") == "to_approve", "RF5: changed assumptions do not wait for an approval"
            assert watch_phase(self.folder()) == "outdated", "RF5: the watch goes on with assumptions that are being changed"

    @rule(choice=st.sampled_from(["keep", "change", "end"]))
    def a_whole_watch(self, choice):
        """RF5, aimed: from any state to a decision, and on to the next watch."""
        for _ in range(2):
            self.go_on(len(STEPS) + len(APPROVED_BY_A_PERSON))
            self.start_the_watch()
            self.the_watch_reads_a_report()
            self.an_approver_decides(choice)

    @invariant()
    def done_rests_on_done(self):
        folder = self.folder()
        states = [state_of(folder, s) for s in STEPS]
        first_open = next((i for i, state in enumerate(states) if state != "done"), len(STEPS))
        assert "done" not in states[first_open:], f"RF1: a step is done after one that is not: {states}"
        for step, state in zip(STEPS, states, strict=True):
            if state == "done":
                assert (folder.steps[step].approval is not None) == (step in APPROVED_BY_A_PERSON), f"RF1: {step} is done without its approval"

    @invariant()
    def decisions_stay(self):
        watch = self.folder().watch
        assert len(watch.decisions if watch else []) == self.decisions, "RF5: a decision was lost"


def test_research_folders(pg):
    run_state_machine_as_test(lambda: ResearchFolderMachine(pg), settings=settings.get_profile("state-models"))
