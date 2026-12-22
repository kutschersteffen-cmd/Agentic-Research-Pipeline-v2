"""An RFP project's answers (spec fast-rfp-and-reports F1, F2): the real auto-fill job (copies by code, the second model's
check of similar answers, drafting) on Postgres, with people editing, approving and leaving answers blank in any order,
also while the second model is checking."""

from __future__ import annotations

import asyncio
from datetime import date

from fastapi import HTTPException
from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, rule, run_state_machine_as_test
from sqlalchemy import text

from arp.api.auth import Principal
from arp.api.routers import rfp as router
from arp.db import models as m
from arp.db.session import transaction
from arp.platform.llm.base import LLMUsage
from arp.rfp import store
from arp.rfp.detect import Known
from arp.rfp.draft import Cited, DraftOut, Entry, FactCheck
from arp.rfp.match import SAME, SIMILAR, Match
from arp.schemas.rfp import RfpAnswerIn, RfpApproveIn

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

# The production files this model checks (from backend/) and the commit they were last read against.
# `python scripts/state_model_mutants.py --stale` names the models whose files changed since SYNC: read the change,
# add a rule for any new transition, then set SYNC to that commit.
COVERS = ("arp/rfp/store.py", "arp/api/routers/rfp.py")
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


class RfpProjectMachine(RuleBasedStateMachine):
    def __init__(self) -> None:
        super().__init__()
        with transaction() as s:
            s.execute(text("TRUNCATE rfp_questions, rfp_projects, rfp_library_entries RESTART IDENTITY"))  # a fresh start
            same, sim = (m.RfpLibraryEntry(question=q, answer=a, tags=[], written_by="seed", approved_on=date(2026, 6, 10),
                                           review_by=date(2099, 1, 1), has_figures=False, status="active") for q, a in ANSWERS.items())
            s.add_all([same, sim])
            p = m.RfpProject(investor="X", filename="x.xlsx", content_key="k", run_status="done", created_by="alice")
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
            return [{"id": q.id, "status": q.status, "answer": q.answer, "flags": list(q.flags)}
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


def test_rfp_project(pg):
    run_state_machine_as_test(RfpProjectMachine, settings=settings.get_profile("state-models"))
