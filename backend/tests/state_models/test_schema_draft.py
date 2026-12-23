"""A schema draft's status (spec schema-from-document SD1, SD2; spec schema-workbench-a SD3): `running` -> `done` or `failed`, `done` -> `saved`.
The real DraftStore runs on Postgres; steps are the ways code moves a draft (finish, fail, stop, save, an API restart, a model call that ends) and
a try at any status, which must be refused unless it follows the rules."""

from __future__ import annotations

import asyncio
import contextlib
from unittest import mock

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule, run_state_machine_as_test

from arp.config import get_settings
from arp.db.runs import RunStore
from arp.extraction import schema_drafts
from arp.extraction.schema_drafts import (
    INTERRUPTED,
    STOPPED,
    DraftStateError,
    DraftStore,
    fail_if_running,
    run_draft,
    start_draft,
    stop,
)
from arp.schemas.datapoints import DataPointSchema, FieldDefinition

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

# The production files this model checks (from backend/) and the commit they were last read against.
# `python scripts/state_model_mutants.py --stale` names the models whose files changed since SYNC: read the change,
# add a rule for any new transition, then set SYNC to that commit.
COVERS = ("arp/extraction/schema_drafts.py",)
SYNC = "25598eb7"

STATUSES = ["running", "done", "failed", "saved"]


class DraftMachine(RuleBasedStateMachine):
    def __init__(self, dsn, runs_dir) -> None:
        super().__init__()
        self.settings, self.runs = get_settings(), RunStore(dsn, runs_dir)
        self.store = DraftStore(dsn)
        record = {"name": "n", "schema_id": "sch_n", "kind": "description", "focus": None, "author": "a", "document": None, "text": "t"}
        started = start_draft(self.settings, self.runs, record=record, started_by=("a", "a"))
        self.draft_id, self.run_id = started["draft_id"], started["run_id"]
        self.stopped = False
        self.history = ["running"]

    def status(self) -> str:
        return self.store.repo.get(self.draft_id)["status"]

    def after_step(self) -> None:
        self.history.append(self.status())

    def attempt(self, to: str, **changes) -> None:
        with contextlib.suppress(DraftStateError):
            self.store.move(self.draft_id, to, **changes)
        self.after_step()

    @rule()
    def finish(self):
        self.attempt("done", report={}, schema={})

    @rule()
    def fail(self):
        self.attempt("failed", message="boom")

    @rule()
    def stop(self):
        with contextlib.suppress(DraftStateError):
            stop(self.settings, self.runs, self.draft_id)
            self.stopped = True
        self.after_step()

    @rule(meanwhile=st.sampled_from(["nothing", "stop"]), answers=st.booleans())
    def model_call_ends(self, meanwhile, answers):
        """The background part of the draft from its start to the model's answer or error, with a stop in between or not."""

        async def answer(text, llm):
            if meanwhile == "stop":
                stop(self.settings, self.runs, self.draft_id)
                self.stopped = True
                self.after_step()
            if not answers:
                raise RuntimeError("boom")
            return DataPointSchema(name="n", fields=[FieldDefinition(name="f")]), None

        with mock.patch.object(schema_drafts, "draft_schema", answer), mock.patch.object(schema_drafts, "build_llm_client", lambda settings: None):
            asyncio.run(run_draft(self.settings, self.runs, self.draft_id))
        self.after_step()

    @rule()
    def save(self):
        self.attempt("saved", saved_schema_id="sch_n")

    @rule()
    def restart(self):
        fail_if_running(self.settings, self.runs, self.draft_id)
        self.after_step()
        if self.history[-1] == "failed" and self.history[-2] == "running":
            assert self.store.repo.get(self.draft_id)["message"] == INTERRUPTED

    @rule(to=st.sampled_from(STATUSES))
    def try_any(self, to):
        self.attempt(to)

    @invariant()
    def rules_hold(self):
        before, after = self.history[-2:] if len(self.history) > 1 else ("running", "running")
        assert before == "running" or after != "running" or "SD1" in KNOWN_BROKEN, f"SD1: a {before} draft went back to running"
        assert after != "saved" or before in ("done", "saved") or "SD2" in KNOWN_BROKEN, f"SD2: a {before} draft was saved"
        if self.stopped and "SD3" not in KNOWN_BROKEN:
            record = self.store.repo.get(self.draft_id)
            assert (record["status"], record["message"]) == ("failed", STOPPED), f"SD3: a stopped draft is {record['status']}"
            assert self.runs.load_manifest(self.run_id).status == "cancelled", "SD3: the run of a stopped draft is not cancelled"


def test_schema_draft(pg, tmp_path):
    run_state_machine_as_test(lambda: DraftMachine(pg, tmp_path / "runs"), settings=settings.get_profile("state-models"))


PATH_TO = {"running": (), "done": ("done",), "failed": ("failed",), "saved": ("done", "saved")}
ALLOWED = {("running", "done"), ("running", "failed"), ("done", "saved")}


def test_every_move_between_two_statuses_follows_the_table(pg, tmp_path):
    """The model above searches at random and can miss a single wrong entry of the table (SD1-1 survived 60 sequences);
    this tries all 16 moves from each status, so a draft that may go where it may not, or may not go where it may, fails."""
    settings_, runs, store = get_settings(), RunStore(pg, tmp_path / "runs"), DraftStore(pg)
    record = {"name": "n", "schema_id": "sch_n", "kind": "description", "focus": None, "author": "a", "document": None, "text": "t"}
    for source, path in PATH_TO.items():
        for target in STATUSES:
            started = start_draft(settings_, runs, record=record, started_by=("a", "a"))
            draft_id = started["draft_id"]
            for step in path:
                store.move(draft_id, step, report={}, schema={}, saved_schema_id="sch_n")
            if (source, target) in ALLOWED:
                assert store.move(draft_id, target, report={}, schema={}, saved_schema_id="sch_n")["status"] == target
            else:
                with contextlib.suppress(DraftStateError):
                    store.move(draft_id, target)
                    rule_id = {"running": "SD1", "saved": "SD2"}.get(target, "SD3")  # the rule the move breaks
                    raise AssertionError(f"{rule_id}: a {source} draft moved to {target}")
                assert store.repo.get(draft_id)["status"] == source
