"""An Argus extraction being set up (spec F4-19; AF1..AF5): the real FlowStore on Postgres, two draft flows, steps 1 to 3
(add a company, keep or remove a file, choose the schema), a Start that dispatches or dies, and the ways a draft is deleted.
The F4 audit walked this flow with a reload after every step; the rules say what the store must hold at each of them."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, initialize, invariant, rule, run_state_machine_as_test

from arp.argus.flows import FlowStore, SchemaChoice, safe_key
from arp.core.auth import Principal
from arp.schemas.common import CompanyRef

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

# The production files this model checks (from backend/) and the commit they were last read against.
# `python scripts/state_model_mutants.py --stale` names the models whose files changed since SYNC: read the change,
# add a rule for any new transition, then set SYNC to that commit.
COVERS = ("arp/argus/flows.py",)
SYNC = "6c38c77"

WHO = Principal(user_id="analyst1", name="Analyst One", role="analyst")
NAMES = ["RWE AG", "E.ON SE", "ACME, Inc.", "Acme Inc"]  # the last two slug alike: their keys must stay apart


class FlowMachine(RuleBasedStateMachine):
    def __init__(self, dsn, import_dir) -> None:
        super().__init__()
        self.store = FlowStore(dsn, import_dir)
        self.ids: list[str] = []
        self.shadow: dict[str, dict] = {}  # flow id -> what the steps put in it
        self.deleted: set[str] = set()

    @initialize()
    def two_drafts(self):
        self.new_draft()
        self.new_draft()

    @rule()
    def new_draft(self):
        flow = self.store.create(WHO)
        self.ids.append(flow.flow_id)
        self.shadow[flow.flow_id] = {"companies": [], "decisions": {}, "schema": None, "run_id": None}

    def pick(self, which) -> str:
        """Any draft ever made, deleted ones too: a step on a deleted draft must find nothing (AF5)."""
        return self.ids[which % len(self.ids)]

    def alive(self):
        return [i for i in self.ids if i not in self.deleted]

    def change(self, flow_id, fn):
        """Applies one step to a stored flow; a deleted flow answers None and stays deleted (AF5)."""
        done = self.store.update(flow_id, fn)
        assert (done is None) == (flow_id in self.deleted) or "AF5" in KNOWN_BROKEN, f"AF5: update of {flow_id} answered {done and 'a flow'}"
        return done

    @rule(which=st.integers(0, 1), name=st.sampled_from(NAMES))
    def add_company(self, which, name):
        flow_id = self.pick(which)
        key = safe_key(name)

        def add(flow):
            if all(c.company_id != key for c in flow.companies):
                flow.companies.append(CompanyRef(company_id=key, name=name))
            flow.step = max(flow.step, 1)

        if self.change(flow_id, add) and key not in self.shadow[flow_id]["companies"]:
            self.shadow[flow_id]["companies"].append(key)

    @rule(which=st.integers(0, 1), name=st.sampled_from(NAMES), decision=st.sampled_from(["kept", "removed"]))
    def decide_file(self, which, name, decision):
        flow_id, key = self.pick(which), safe_key(name)

        def decide(flow):
            flow.decisions[key] = decision
            flow.step = max(flow.step, 2)

        if self.change(flow_id, decide):
            self.shadow[flow_id]["decisions"][key] = decision

    @rule(which=st.integers(0, 1), version=st.integers(1, 3))
    def choose_schema(self, which, version):
        flow_id = self.pick(which)

        def choose(flow):
            flow.schema_choice = SchemaChoice(schema_id="sch_transition_capex", version=version)
            flow.step = max(flow.step, 3)

        if self.change(flow_id, choose):
            self.shadow[flow_id]["schema"] = version

    @rule(which=st.integers(0, 1), dispatched=st.booleans())
    def start(self, which, dispatched):
        """Start: the flag goes up; the run is stored and the flag drops (dispatched), or the Start dies and the flag is
        left behind, older than a minute (not starting any more)."""
        flow_id = self.pick(which)

        def begin(flow):
            flow.starting, flow.starting_at = True, datetime.now(UTC).isoformat()

        if not self.change(flow_id, begin):
            return
        if dispatched:
            def finish(flow):
                flow.run_id, flow.starting, flow.step = f"extraction_{flow_id[:6]}", False, max(flow.step, 4)

            self.change(flow_id, finish)
            self.shadow[flow_id]["run_id"] = f"extraction_{flow_id[:6]}"
        else:
            def die(flow):
                flow.starting_at = (datetime.now(UTC) - timedelta(minutes=5)).isoformat()

            self.change(flow_id, die)

    @rule(which=st.integers(0, 1), only_empty=st.booleans())
    def delete(self, which, only_empty):
        flow_id = self.pick(which)
        before = self.store.get(flow_id)
        result = self.store.delete(flow_id, only_empty=only_empty)
        if before is None:
            assert result is None or "AF5" in KNOWN_BROKEN, f"AF5: delete of a missing flow answered {result}"
            return
        if before.run_id:
            assert result is False or "AF2" in KNOWN_BROKEN, f"AF2: a flow with run {before.run_id} was deleted"
        if only_empty and (before.companies or before.step > 1):
            assert result is False or "AF3" in KNOWN_BROKEN, f"AF3: a flow in use (step {before.step}) was deleted as empty"
        if result:
            self.deleted.add(flow_id)

    @invariant()
    def af1_a_reload_shows_every_step(self):
        for flow_id in self.alive():
            flow, shadow = self.store.get(flow_id), self.shadow[flow_id]
            assert flow is not None or "AF1" in KNOWN_BROKEN, f"AF1: flow {flow_id} is gone"
            if flow is None:
                continue
            assert [c.company_id for c in flow.companies] == shadow["companies"] or "AF1" in KNOWN_BROKEN, f"AF1: companies {[c.company_id for c in flow.companies]}, kept {shadow['companies']}"
            assert flow.decisions == shadow["decisions"] or "AF1" in KNOWN_BROKEN, f"AF1: decisions {flow.decisions}, kept {shadow['decisions']}"
            assert (flow.schema_choice.version if flow.schema_choice else None) == shadow["schema"] or "AF1" in KNOWN_BROKEN, "AF1: the schema choice was lost"
            assert flow.run_id == shadow["run_id"] or "AF1" in KNOWN_BROKEN, f"AF1: run {flow.run_id}, kept {shadow['run_id']}"

    @invariant()
    def af4_a_start_that_died_is_not_starting(self):
        from arp.argus.flows import is_starting

        for flow_id in self.alive():
            flow = self.store.get(flow_id)
            if flow and flow.starting and flow.starting_at:
                old = datetime.now(UTC) - datetime.fromisoformat(flow.starting_at) >= timedelta(seconds=60)
                assert not (old and is_starting(flow)) or "AF4" in KNOWN_BROKEN, f"AF4: flow {flow_id} still starting after a minute"

    @invariant()
    def af6_a_deleted_flow_stays_gone(self):
        for flow_id in self.deleted:
            assert self.store.get(flow_id) is None or "AF6" in KNOWN_BROKEN, f"AF6: deleted flow {flow_id} is back"


def test_argus_flow(pg, tmp_path):
    run_state_machine_as_test(lambda: FlowMachine(pg, tmp_path / "flows"), settings=settings.get_profile("state-models"))
