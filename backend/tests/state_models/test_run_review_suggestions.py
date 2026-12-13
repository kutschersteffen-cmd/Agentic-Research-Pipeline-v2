"""The stored run review (spec run-review-agent RS1..RS4): POST a review, the review task finishes, PATCH a suggestion
applied or dismissed, and 15 minutes pass. The real ReviewStore, `review_run` and `check_drafts` run on Postgres; the
facts and the run's context are fixed and the model is the stand-in, which answers with as many documents drafts as the
model chose."""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import UTC, datetime, timedelta

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, precondition, rule, run_state_machine_as_test

from arp.argus.flows import ArgusFlow
from arp.config import Settings
from arp.db.json_document_repo import JsonDocumentRepo
from arp.run_review import agent
from arp.run_review.facts import Fact, FactSet
from arp.run_review.store import NAMESPACE, ReviewStore, SuggestionStateError
from arp.schemas.common import CompanyRef

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

# The production files this model checks (from backend/) and the commit they were last read against.
# `python scripts/state_model_mutants.py --stale` names the models whose files changed since SYNC: read the change,
# add a rule for any new transition, then set SYNC to that commit.
COVERS = ("arp/run_review/store.py", "arp/run_review/agent.py")
SYNC = "4fd5cf3"

COMPANIES = {f"c{n}": CompanyRef(company_id=f"c{n}", name=f"Company {n}") for n in range(1, 9)}
FACTS = FactSet([Fact(id="run:values", text="1 values in 8 companies; 0 not reported, 0 waiting for review")])


class RunReviewMachine(RuleBasedStateMachine):
    def __init__(self, dsn, folder) -> None:
        super().__init__()
        self.run_id = uuid.uuid4().hex
        self.dsn, self.folder = dsn, folder
        self.settings = Settings(postgres_dsn=dsn, standins_dir=folder, anthropic_api_key="")
        self.store = ReviewStore(dsn)
        self.tasks: list[str] = []  # started_at of every review task that was started and has not finished
        self.seen_states: dict[tuple[str | None, str], str] = {}  # (started_at, suggestion id) -> state last seen
        self.stale_read = False  # the last read said "interrupted"

    def raw(self) -> dict | None:
        return JsonDocumentRepo(self.dsn, NAMESPACE).get(self.run_id)

    @rule()
    def post_a_review(self):
        before = self.store.read(self.run_id)
        was_stale = before.error == "The review was interrupted."
        review, started = self.store.start(self.run_id)
        if started:
            self.tasks.append(review.started_at)
        assert not (before.status == "running" and started) or "RS3" in KNOWN_BROKEN, "RS3: a second task was started for a running review"
        assert review.status == "running" and (started or not was_stale) or "RS4" in KNOWN_BROKEN, "RS4: a POST after an interrupted review did not start a new one"

    @precondition(lambda self: self.tasks)
    @rule(drafts=st.integers(0, 8))
    def the_review_task_finishes(self, drafts):
        standin = {"output": {"suggestions": [
            {"kind": "documents", "title": f"d{n}", "why": "w", "evidence": ["run:values" if n % 3 else "nope"], "expected_effect": "e",
             "company_key": f"c{n}"} for n in range(1, drafts + 1)]}}  # every third draft cites a fact that does not exist
        (self.folder / "model").mkdir(exist_ok=True)
        (self.folder / "model" / "RunReviewDrafts.json").write_text(json.dumps(standin))
        asyncio.run(self._run_task())
        self.tasks.pop(0)

    async def _run_task(self):
        import unittest.mock as mock
        flow = ArgusFlow(flow_id="F", created_at="t", updated_at="t", started_by="u", started_by_name="U", source="upload")
        context = agent.Context(self.settings, self.run_id, FACTS, None, COMPANIES, flow, "2026-12-12")
        with mock.patch.object(agent, "build_facts", lambda *a: FACTS), mock.patch.object(agent, "_context", lambda *a: context):
            await agent.review_run(self.settings, None, self.run_id)

    @precondition(lambda self: (self.raw() or {}).get("suggestions"))
    @rule(index=st.integers(0, 4), state=st.sampled_from(["applied", "dismissed"]))
    def patch_a_suggestion(self, index, state):
        suggestions = self.raw()["suggestions"]
        try:
            self.store.set_state(self.run_id, suggestions[index % len(suggestions)]["id"], state, "Ana")
        except SuggestionStateError as error:
            assert error.status == 409

    @rule()
    def fifteen_minutes_pass(self):
        """A running review's start moves 16 minutes back."""
        doc = self.raw()
        if doc and doc["status"] == "running":
            old = doc["started_at"]
            doc["started_at"] = (datetime.fromisoformat(old) - timedelta(minutes=16)).isoformat()
            JsonDocumentRepo(self.dsn, NAMESPACE).put(self.run_id, doc)
            self.tasks = [doc["started_at"] if t == old else t for t in self.tasks]

    @invariant()
    def rs1_a_settled_suggestion_changes_only_with_a_new_review(self):
        doc = self.raw()
        if doc is None:
            return
        for s in doc["suggestions"]:
            key = (doc["started_at"], s["id"])
            before = self.seen_states.get(key)
            assert before in (None, "open", s["state"]) or "RS1" in KNOWN_BROKEN, f"RS1: {s['id']} went from {before} to {s['state']}"
            self.seen_states[key] = s["state"]

    @invariant()
    def rs2_at_most_five_suggestions_numbered_without_gaps(self):
        ids = [s["id"] for s in (self.raw() or {"suggestions": []})["suggestions"]]
        assert ids == [f"s{n}" for n in range(1, len(ids) + 1)] and len(ids) <= 5 or "RS2" in KNOWN_BROKEN, f"RS2: ids {ids}"

    @invariant()
    def rs4_an_old_running_review_reads_failed(self):
        doc = self.raw()
        if doc and doc["status"] == "running" and datetime.now(UTC) - datetime.fromisoformat(doc["started_at"]) > timedelta(minutes=15):
            assert self.store.read(self.run_id).status == "failed" or "RS4" in KNOWN_BROKEN, "RS4: a review running for 15 minutes still reads running"


def test_run_review_suggestions(pg, tmp_path):
    folder = tmp_path / "standins"
    folder.mkdir()
    run_state_machine_as_test(lambda: RunReviewMachine(pg, folder), settings=settings.get_profile("state-models"))
