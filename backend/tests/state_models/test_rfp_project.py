"""An RFP project's answers (spec fast-rfp-and-reports F1, F2, F3; rfp-live-figures F5): the real auto-fill job (copies by code, the second model's
check of similar answers, drafting) on Postgres, with people editing, approving and leaving answers blank in any order,
also while the second model is checking; and the finding job reading the file in batches that fail, "Read the rest" and
auto-fill again in any order."""

from __future__ import annotations

import asyncio
import contextlib
import re
from datetime import date

from fastapi import HTTPException
from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, precondition, rule, run_state_machine_as_test
from sqlalchemy import select, text

from arp.api.auth import Principal
from arp.api.routers import rfp as router
from arp.config import get_settings
from arp.db import models as m
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.session import require_dsn, transaction
from arp.domains.stewardiq.case_studies.store import NAMESPACE
from arp.job_runtime.job_manager import JobManager
from arp.platform.llm.base import LLMUsage
from arp.rfp import store
from arp.rfp.detect import DetectedQuestions, Known, ReportedQuestion
from arp.rfp.draft import Cited, DraftOut, Entry, FactCheck
from arp.rfp.locations import Layout
from arp.rfp.match import SAME, SIMILAR, Match
from arp.schemas.rfp import RfpAnswerIn, RfpApproveIn, RfpApproveUnchangedIn, RfpCaseStudyIn
from arp.storage.factories import get_run_store

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

# The production files this model checks (from backend/) and the commit they were last read against.
# `python scripts/state_model_mutants.py --stale` names the models whose files changed since SYNC: read the change,
# add a rule for any new transition, then set SYNC to that commit.
COVERS = ("arp/rfp/store.py", "arp/rfp/detect.py", "arp/api/routers/rfp.py")
SYNC = "89d8a956"

ALICE, BOB = Principal(user_id="alice", name="alice", role="analyst"), Principal(user_id="bob", name="bob", role="approver")
SAME_Q, SIM_Q, SIM_ASKED, OPEN_Q = "Do you vote at all meetings?", "Do you publish a stewardship report every year for clients?", \
    "Do you publish a stewardship report every year for all clients?", "Do you sign the PRI?"
ANSWERS = {SAME_Q: "We vote at all meetings.", SIM_Q: "We publish a stewardship report every year."}
FOUND = FactCheck(unanswered=["the part about all clients"])

class StandIn:
    """The model: the check of the similar answer gives `check` ("pass", "find" or "error"), other checks pass; a draft
    is `draft`. `mid` runs at the check of the similar answer."""

    def __init__(self, check: str, draft: str, mid, entry_id: int) -> None:
        self.check, self.draft, self.mid, self.entry_id = check, draft, mid, entry_id

    async def complete_structured(self, *, system, prompt, output_model, **_):
        if output_model is FactCheck:
            first = ANSWERS[SIM_Q] in prompt  # the check of the similar answer; the check of a draft passes
            if first and self.mid is not None:
                self.mid()
            if first and self.check == "error":
                raise RuntimeError("the model is down")
            return (FOUND if first and self.check == "find" else FactCheck()), LLMUsage()
        if self.draft == "none":
            return DraftOut(), LLMUsage()
        return DraftOut(answer="We sign the PRI.", citations=[Cited(entry_id=self.entry_id, quote="vote at all meetings")]), LLMUsage()


# The file the finding job reads: A1..A330 as notes (three batches of 150 lines), the three known questions in A2..A4 with a
# placeholder each in column B, and these the model may report: the last line of the first batch (A147, its placeholder the
# first line of the second), one near the start of a batch (A152), one in the middle (A200), the last line of the second batch
# (A293) and one whose answer place is the one of a question that is there already (A250, "RFP!B2"; the first keeps it).
ASKS = {147: "RFP!B147", 152: "RFP!B152", 200: "RFP!B200", 250: "RFP!B2", 293: "RFP!B293"}


def _file() -> bytes:
    import io

    from openpyxl import Workbook

    ws = Workbook().active
    ws.title = "RFP"
    for r in range(1, 331):
        ws[f"A{r}"] = f"Note {r}"
    ws["A2"], ws["A3"], ws["A4"] = SAME_Q, SIM_ASKED, OPEN_Q
    for r in (2, 3, 4, *ASKS):
        ws[f"B{r}"] = "[Response]"
    for r in ASKS:
        ws[f"A{r}"] = f"Question {r}: how do you handle topic {r}?"
    out = io.BytesIO()
    ws.parent.save(out)
    return out.getvalue()


DATA = _file()
LAYOUT = Layout(DATA, ".xlsx")
BATCH_FIRSTS = [LAYOUT.items[i][0] for i in range(0, len(LAYOUT.items), 150)]
# which batches fail: none, one, the first and the third (the second is read in between), all
FAILING = [set(), {BATCH_FIRSTS[0]}, {BATCH_FIRSTS[1]}, {BATCH_FIRSTS[0], BATCH_FIRSTS[2]}, set(BATCH_FIRSTS)]


def covered_by(ranges: list[dict]) -> set[str]:
    return {loc for loc, _ in LAYOUT.items for r in ranges if LAYOUT.order[r["first"]] <= LAYOUT.order[loc] <= LAYOUT.order[r["last"]]}


class Finder(StandIn):
    """The finding model: reports the `ASKS` of the lines it is asked to check, and of the context too when `sloppy`; a
    batch whose first line is in `fail` raises."""

    def __init__(self, fail: set[str], sloppy: bool, draft: str, entry_id: int) -> None:
        super().__init__("pass", draft, None, entry_id)
        self.fail, self.sloppy = fail, sloppy
        self.batches: list[list[str]] = []  # the lines to check of every finding call

    async def complete_structured(self, *, system, prompt, output_model, **kw):
        if output_model is not DetectedQuestions:
            return await super().complete_structured(system=system, prompt=prompt, output_model=output_model, **kw)
        block = prompt.split("Lines to check:\n", 1)[1].split("\n\n", 1)[0]
        own = dict(re.match(r"\[([^\]]+)\] (.*)", line).groups() for line in block.splitlines())
        self.batches.append(list(own))
        if next(iter(own)) in self.fail:
            raise RuntimeError("the model is down")
        every = {loc: text for loc, text in LAYOUT.items}
        shown = every if self.sloppy else own
        return DetectedQuestions(questions=[ReportedQuestion(location=f"RFP!A{r}", question=every[f"RFP!A{r}"], answer_location=a)
                                            for r, a in ASKS.items() if f"RFP!A{r}" in shown]), LLMUsage()


class RfpProjectMachine(RuleBasedStateMachine):
    def __init__(self) -> None:
        super().__init__()
        with transaction() as s:
            s.execute(text("TRUNCATE rfp_questions, rfp_projects, rfp_library_entries RESTART IDENTITY"))  # a fresh start
            same, sim = (m.RfpLibraryEntry(question=q, answer=a, tags=[], written_by="seed", approved_on=date(2026, 6, 10),
                                           review_by=date(2099, 1, 1), has_figures=False, status="active") for q, a in ANSWERS.items())
            s.add_all([same, sim])
            self.run_id = JobManager(get_run_store()).create_run("rfp", {"finding_done": False, "not_checked": []}, 0).run_id
            p = m.RfpProject(investor="X", filename="x.xlsx", content_key="k", run_status="done", created_by="alice",
                             run_id=self.run_id)
            s.add(p)
            s.flush()
            entry = lambda e: Entry(e.id, e.question, e.answer, e.review_by, e.approved_on)  # noqa: E731
            self.project, self.entry_id, self.sim_entry = p.id, same.id, entry(sim)
            store.add_known(s, p.id, [Known("RFP!A2", "RFP!B2", SAME_Q, Match(SAME, entry(same))),
                                      Known("RFP!A3", "RFP!B3", SIM_ASKED, Match(SIMILAR, entry(sim)))])
            s.add(m.RfpQuestion(project_id=p.id, position=2, location="RFP!A4", answer_location="RFP!B4", question=OPEN_Q,
                                answer="", status="no source", flags=[], sources=[]))
        self.locked: dict[int, tuple[str, str]] = {}  # a question a person decided: its status and answer
        self.ids = [q["id"] for q in self.rows()]

    def rows(self) -> list[dict]:
        with transaction() as s:
            return [{"id": q.id, "status": q.status, "answer": q.answer, "flags": list(q.flags), "location": q.location,
                     "answer_location": q.answer_location}
                    for q in sorted(store.questions_of(s, self.project), key=lambda q: q.id)]

    def person(self, i: int, action) -> None:
        """A person's action on question `i` (modulo the number of questions); refused ones (409, 403) change nothing.
        A decision locks the question."""
        i %= len(self.ids)
        try:
            action(self.ids[i])
        except HTTPException:
            return
        row = next(r for r in self.rows() if r["id"] == self.ids[i])
        if row["status"] in ("edited", "approved", "left blank"):
            self.locked[self.ids[i]] = (row["status"], row["answer"])

    def edit(self, i: int, text: str) -> None:
        self.person(i, lambda qid: router.edit_answer(self.project, qid, RfpAnswerIn(answer=text), user=ALICE))

    def approve(self, i: int) -> None:
        flags = next(r for r in self.rows() if r["id"] == self.ids[i % len(self.ids)])["flags"]
        self.person(i, lambda qid: router.approve(self.project, qid, RfpApproveIn(confirmed_flags=flags), user=BOB))

    def leave_blank(self, i: int) -> None:
        self.person(i, lambda qid: router.leave_blank(self.project, qid))

    @rule(i=st.integers(0, 5), text=st.sampled_from(["Mine.", "Other words."]))
    def person_edits(self, i, text):
        self.edit(i, text)

    @rule(i=st.integers(0, 5), decision=st.sampled_from(["approve", "blank"]))
    def person_decides(self, i, decision):
        before = [r["flags"] for r in self.rows()]
        self.approve(i) if decision == "approve" else self.leave_blank(i)
        assert [r["flags"] for r in self.rows()] == before, "F2: approving or leaving blank changed the flags"

    @rule()
    def another_similar_question(self):
        """The same file is uploaded again: one more answer copied for a similar question."""
        with transaction() as s:
            n = len(self.ids) + 2
            store.add_known(s, self.project, [Known(f"RFP!A{n}", f"RFP!B{n}", SIM_ASKED, Match(SIMILAR, self.sim_entry))])
        self.ids = [r["id"] for r in self.rows()]

    @rule(check=st.sampled_from(["pass", "find", "error"]), draft=st.sampled_from(["none", "some"]),
          mid=st.sampled_from([None, "edit", "blank"]))
    def job_runs(self, check, draft, mid):
        before = self.rows()
        hook = {None: None, "edit": lambda: self.edit(1, "Rewritten."), "blank": lambda: self.leave_blank(1)}[mid]
        llm = StandIn(check, draft, hook, self.entry_id)
        asyncio.run(store.autofill(self.project, llm, llm))
        after = self.rows()
        for row in after:
            if row["id"] in self.locked:
                assert (row["status"], row["answer"]) == self.locked[row["id"]], \
                    f"F1: the job changed the {self.locked[row['id']][0]} answer of question {row['id']}"
        for b, a in zip(before, after, strict=True):
            if "similar question" in b["flags"] and "similar question" not in a["flags"] and b["id"] not in self.locked:
                assert check != "error", "F2: the check failed and the flag `similar question` still went"

    @rule(fail=st.sampled_from(FAILING), rest=st.booleans(), sloppy=st.booleans(), draft=st.sampled_from(["none", "some"]))
    def job_finds(self, fail, rest, sloppy, draft):
        """The finding job: "Auto-fill again" (`rest` False) or "Read the rest" (True), as the route would start it, with
        some of the batches failing. A location is stored as a question once (F3)."""
        notes = store.RunNotes(get_run_store(), self.run_id)
        left = notes.get().get("not_checked", [])
        if (rest and not left) or (not rest and notes.get().get("finding_done") and not left):
            return  # the route starts no finding job then
        before, params = self.rows(), notes.get()
        llm = Finder(fail, sloppy, "some" if rest else draft, self.entry_id)  # a stray draft must show in "Read the rest"
        try:
            asyncio.run(store.detect_and_fill(self.project, DATA, ".xlsx", llm, llm, None, only_new=rest, notes=notes))
        except RuntimeError:
            assert all(b[0] in fail for b in llm.batches), "the finding failed although a batch was read"
            assert (self.rows(), notes.get()) == (before, params), "a run that read nothing changed the project"
            return
        self.ids = [r["id"] for r in self.rows()]
        after = self.rows()
        places = [r["location"] for r in after]
        answers = [r["answer_location"] for r in after]
        assert len(set(places)) == len(places), f"F3: a location was stored as a question twice: {places}"
        assert len(set(answers)) == len(answers), f"F3: an answer place was given to two questions: {answers}"
        read, unread = ({loc for b in llm.batches if b[0] not in fail for loc in b}, {loc for b in llm.batches if b[0] in fail for loc in b})
        covered = covered_by(notes.get()["not_checked"])
        assert not left or {loc for b in llm.batches for loc in b} <= covered_by(left), "F3: lines that were read are sent again"
        assert unread <= covered and not read & covered, "F3: not_checked does not name exactly the lines the model did not read"
        have = {r["location"] for r in before}
        assert {r["location"] for r in after if r["location"] not in have} <= read, "F3: a question came from a line that was not read"
        if rest:
            old = {r["id"]: r for r in before}
            assert all(r == old[r["id"]] for r in after if r["id"] in old), "F3: Read the rest changed a question that was there"
        for row in after:
            if row["id"] in self.locked:
                assert (row["status"], row["answer"]) == self.locked[row["id"]], "F1: the finding job changed a decided answer"


def test_rfp_project(pg):
    run_state_machine_as_test(RfpProjectMachine, settings=settings.get_profile("state-models"))


def test_a_check_that_fails_leaves_the_flag_and_the_answer(pg):
    """F2: the second model is down while it checks an answer copied for a similar question: the flag `similar question` stays
    and so does the answer. The random model reaches this only on some sequences (F2-3 survived in CI), so it is written out."""
    machine = RfpProjectMachine()
    before = machine.rows()
    flagged = [r for r in before if "similar question" in r["flags"]]
    assert flagged, "the project starts with an answer copied for a similar question"
    llm = StandIn("error", "none", None, machine.entry_id)
    asyncio.run(store.autofill(machine.project, llm, llm))
    after = {r["id"]: r for r in machine.rows()}
    for row in flagged:
        assert "similar question" in after[row["id"]]["flags"], "F2: the check failed and the flag `similar question` still went"
        assert after[row["id"]]["answer"] == row["answer"], "F2: the check failed and the answer changed"


FIG = {"kind": "figure", "figure": "engagements", "year": 2026, "label": "Engagements", "value": "3", "of": None, "as_of": "2026-10-21",
       "simulated": False, "rows": [{"label": "Companies", "value": "2"}]}
FIG_ANSWER = "We held 3 engagements. Figures as of 21 October 2026."
CAROL = Principal(user_id="carol", name="carol", role="approver")


class FigureAnswerMachine(RuleBasedStateMachine):
    """F5: an answer with a figure is edited, approved and reopened by three people in any order; the library never changes."""

    def __init__(self) -> None:
        super().__init__()
        with transaction() as s:
            s.execute(text("TRUNCATE rfp_questions, rfp_projects, rfp_library_entries RESTART IDENTITY"))
            s.add(m.RfpLibraryEntry(question="Do you vote?", answer="We vote.", tags=[], written_by="seed", approved_on=date(2026, 6, 10),
                                    review_by=date(2099, 1, 1), has_figures=False, status="active"))
            p = m.RfpProject(investor="X", filename="x.xlsx", content_key="k", run_status="done", created_by="alice")
            s.add(p)
            s.flush()
            q = m.RfpQuestion(project_id=p.id, position=0, location="RFP!A2", answer_location="RFP!B2", question="How many engagements?",
                              answer=FIG_ANSWER, status="drafted", flags=["check figure"], sources=[FIG])
            s.add(q)
            s.flush()
            self.project, self.qid = p.id, q.id
        self.library = self.entries()

    def entries(self) -> list[tuple]:
        with transaction() as s:
            return [(e.id, e.question, e.answer, e.status, e.approved_on, e.review_by, e.owner, e.source_project_id)
                    for e in s.scalars(select(m.RfpLibraryEntry).order_by(m.RfpLibraryEntry.id))]

    def after(self, action) -> None:
        with contextlib.suppress(HTTPException):  # refused: nothing changed
            action()
        assert self.entries() == self.library, "F5: an answer with a figure changed the library"

    @rule(text=st.sampled_from([FIG_ANSWER, "Our own words."]), who=st.sampled_from([ALICE, BOB, CAROL]))
    def edit_it(self, text, who):
        self.after(lambda: router.edit_answer(self.project, self.qid, RfpAnswerIn(answer=text), user=who))

    @rule(who=st.sampled_from([BOB, CAROL]))
    def approve_it(self, who):
        with transaction() as s:
            flags = list(s.get(m.RfpQuestion, self.qid).flags)
        self.after(lambda: router.approve(self.project, self.qid, RfpApproveIn(confirmed_flags=flags), user=who))

    @rule()
    def reopen_it(self):
        """`Reopen` on the page saves the answer as it is."""
        with transaction() as s:
            answer = s.get(m.RfpQuestion, self.qid).answer
        self.after(lambda: router.edit_answer(self.project, self.qid, RfpAnswerIn(answer=answer), user=ALICE))

    @rule()
    def leave_it_blank(self):
        self.after(lambda: router.leave_blank(self.project, self.qid))


def test_figure_answers_never_change_the_library(pg):
    run_state_machine_as_test(FigureAnswerMachine, settings=settings.get_profile("state-models"))


CASE = {"kind": "case_study", "issue_id": "iss1", "company_id": "alpha", "slot": "named", "content_sha256": "v1", "title": "Alpha Steel AG, Climate",
        "released_at": "2026-10-01", "quote": "Alpha Steel AG set a target."}
CASE_ANSWER = "Alpha Steel AG set a target."


def _release_case(version: str | None) -> None:
    """Releases the named version `version` of case study `iss1` (None: withdraws it)."""
    frozen = None if version is None else {"content": {"header": {"company": "Alpha Steel AG", "theme": "Climate", "period": "2025 to 2026", "status": "Closed"}, "reason": "No target."},
                                           "content_sha256": version,
                                           "record_sha256": "r", "by": "b", "at": "2026-10-01T10:00:00+00:00"}
    JsonDocumentRepo(require_dsn(get_settings()), NAMESPACE).update(
        "iss1", lambda cur: {"version": 1, "texts": {}, "figure": None, "naming": "named", "released": {"named": frozen, "anonymous": None}})


class CaseStudyAnswerMachine(RuleBasedStateMachine):
    """F4 and F5: an answer cites a case study; people release, withdraw, edit, approve and reopen in any order. An approval never
    succeeds while the cited version is gone and the answer is not marked `withdrawn` (F4), and the library never changes (F5)."""

    def __init__(self) -> None:
        super().__init__()
        with transaction() as s:
            s.execute(text("TRUNCATE rfp_questions, rfp_projects, rfp_library_entries RESTART IDENTITY"))
            s.execute(text("DELETE FROM app_documents WHERE namespace = :n"), {"n": NAMESPACE})
            p = m.RfpProject(investor="X", filename="x.xlsx", content_key="k", run_status="done", created_by="alice")
            s.add(p)
            s.flush()
            q = m.RfpQuestion(project_id=p.id, position=0, location="RFP!A2", answer_location="RFP!B2", question="Give a case study.",
                              answer=CASE_ANSWER, status="drafted", flags=["check figure"], sources=[CASE])
            s.add(q)
            s.flush()
            self.project, self.qid = p.id, q.id
            s.execute(text("DELETE FROM stw_engagements WHERE engagement_id = 'iss1'"))
            s.execute(text("INSERT INTO stw_companies (source, company_id, name) VALUES ('test', 'alpha', 'alpha') ON CONFLICT DO NOTHING"))
            s.execute(text("INSERT INTO stw_engagements (source, engagement_id, company_id) VALUES ('test', 'iss1', 'alpha')"))
        _release_case("v1")
        self.released = "v1"  # the version released now
        self.cited = "v1"  # the version the answer cites
        self.library = self.entries()

    def entries(self) -> list[tuple]:
        with transaction() as s:
            return [(e.id, e.question, e.answer, e.status, e.approved_on, e.review_by, e.owner, e.source_project_id)
                    for e in s.scalars(select(m.RfpLibraryEntry).order_by(m.RfpLibraryEntry.id))]

    def row(self) -> m.RfpQuestion:
        with transaction() as s:
            q = s.get(m.RfpQuestion, self.qid)
            s.expunge(q)
            return q

    def after(self, action) -> None:
        with contextlib.suppress(HTTPException):  # refused: nothing changed
            action()
        assert self.entries() == self.library, "F5: an answer with a case study changed the library"

    @rule(version=st.sampled_from(["v1", "v2", None]))
    def release_or_withdraw(self, version):
        before = self.row().status
        _release_case(version)
        self.released = version
        assert self.row().status == before, "F4: a release or withdrawal changed the status of an answer"

    @rule(text=st.sampled_from([CASE_ANSWER, "Our own words."]), who=st.sampled_from([ALICE, BOB, CAROL]))
    def edit_it(self, text, who):
        self.after(lambda: router.edit_answer(self.project, self.qid, RfpAnswerIn(answer=text), user=who))

    def gone(self) -> bool:
        """Known from what the rules did, not from the code under test: the cited version is not released and no edit marked it."""
        return self.released != self.cited and not any(src.get("withdrawn") for src in self.row().sources)

    def refused_when_gone(self, action) -> None:
        """F4: `action` approves; it must not leave an answer approved that was not, while its case study version is gone."""
        before = self.row()
        gone_before = self.gone()
        self.after(action)
        if gone_before and before.status != "approved":
            assert self.row().status != "approved", "F4: approved while the cited case study version was gone and not marked withdrawn"

    @rule(who=st.sampled_from([BOB, CAROL]))
    def approve_it(self, who):
        flags = list(self.row().flags)
        self.refused_when_gone(lambda: router.approve(self.project, self.qid, RfpApproveIn(confirmed_flags=flags), user=who))

    @precondition(lambda self: self.gone())
    @rule(who=st.sampled_from([BOB, CAROL]))
    def approve_it_when_gone(self, who):
        flags = list(self.row().flags)
        self.refused_when_gone(lambda: router.approve(self.project, self.qid, RfpApproveIn(confirmed_flags=flags), user=who))

    @rule(who=st.sampled_from([BOB, CAROL]))
    def withdraw_then_approve(self, who):
        """The case the rules above reach only by chance: the version is withdrawn, then someone approves at once."""
        _release_case(None)
        self.released = None
        flags = list(self.row().flags)
        self.refused_when_gone(lambda: router.approve(self.project, self.qid, RfpApproveIn(confirmed_flags=flags), user=who))

    @rule()
    def approve_all_unchanged(self):
        ids = [self.qid]
        self.refused_when_gone(lambda: router.approve_unchanged(self.project, RfpApproveUnchangedIn(question_ids=ids, confirm_figures=True), user=BOB))

    @rule(stale=st.booleans())
    def insert_it(self, stale):
        """`Insert as draft` of the released version (`stale`: of one that is no longer released); the answer then cites it."""
        row, sha = self.row(), "v-old" if stale else self.released
        if sha is not None:
            body = RfpCaseStudyIn(issue_id="iss1", content_sha256=sha, seen_answer=row.answer)
            self.after(lambda: router.insert_case_study(self.project, self.qid, body, user=ALICE))
            now = self.row()
            if stale:
                assert (now.answer, now.status, now.sources) == (row.answer, row.status, row.sources), "F4: inserted a version that is not the released one"
            elif now.sources != row.sources:
                self.cited = now.sources[0]["content_sha256"]
                assert now.status == "edited" and self.cited == self.released

    @rule()
    def fill_again(self):
        """F1 (`fast-rfp-and-reports`): `Auto-fill again` never changes an answer a person inserted or edited."""
        row = self.row()
        with contextlib.suppress(Exception):  # every draft fails: the run ends `failed`
            asyncio.run(store.autofill(self.project, _Nothing(), _Nothing()))
        now = self.row()
        assert (now.answer, now.status, now.sources) == (row.answer, row.status, row.sources), "F1: auto-fill changed an answer of a person"

    @rule()
    def reopen_it(self):
        """`Reopen` on the page saves the answer as it is."""
        answer = self.row().answer
        self.after(lambda: router.edit_answer(self.project, self.qid, RfpAnswerIn(answer=answer), user=ALICE))

    @rule()
    def leave_it_blank(self):
        self.after(lambda: router.leave_blank(self.project, self.qid))


class _Nothing:
    """A model that drafts nothing that passes and checks nothing."""

    async def complete_structured(self, *, output_model, **_):
        return output_model(), LLMUsage()


def test_case_study_answers_are_never_approved_while_the_version_is_gone(pg):
    run_state_machine_as_test(CaseStudyAnswerMachine, settings=settings.get_profile("state-models"))
