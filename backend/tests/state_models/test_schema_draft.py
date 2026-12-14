"""A schema draft's status (spec schema-from-document SD1, SD2): `running` -> `done` or `failed`, `done` -> `saved`.
The real DraftStore runs on Postgres; steps are the ways code moves a draft (finish, fail, save, an API restart) and
a try at any status, which must be refused unless it follows the rules."""

from __future__ import annotations

import contextlib

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule, run_state_machine_as_test

from arp.config import get_settings
from arp.extraction.schema_drafts import INTERRUPTED, DraftStateError, DraftStore, fail_if_running, start_draft
from arp.storage.run_store import RunStore

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

# The production files this model checks (from backend/) and the commit they were last read against.
# `python scripts/state_model_mutants.py --stale` names the models whose files changed since SYNC: read the change,
# add a rule for any new transition, then set SYNC to that commit.
COVERS = ("arp/extraction/schema_drafts.py",)
SYNC = "c1152284b"

STATUSES = ["running", "done", "failed", "saved"]


class DraftMachine(RuleBasedStateMachine):
    def __init__(self, dsn, runs_dir) -> None:
        super().__init__()
        self.settings, self.runs = get_settings(), RunStore(dsn, runs_dir)
        self.store = DraftStore(dsn)
        record = {"name": "n", "schema_id": "sch_n", "kind": "criteria", "focus": None, "author": "a", "framework_id": None, "document": {}}
        self.draft_id = start_draft(self.settings, self.runs, record=record, started_by=("a", "a"))["draft_id"]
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


def test_schema_draft(pg, tmp_path):
    run_state_machine_as_test(lambda: DraftMachine(pg, tmp_path / "runs"), settings=settings.get_profile("state-models"))
