"""Theme framework versions (spec design-studio-redesign AC-47, FW1..FW8): the real FrameworkStore on Postgres, one
framework per run, created, edited, submitted, returned, ratified, versioned and deleted by four people. Edits include
the multi-architecture scoring scale, the indicator list and the ESMA disclosures (design-studio PR 2); FW6 is the
design-studio-one-engine rule that nothing the engine does not score is submitted or live."""

from __future__ import annotations

import itertools
import tempfile
from contextlib import suppress
from pathlib import Path

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, initialize, invariant, precondition, rule, run_state_machine_as_test

from arp.core.auth import Principal
from arp.domains.transition.framework_store import FrameworkStore
from arp.domains.transition.frameworks import EDITABLE, default_scoring, unscored_settings
from arp.domains.transition.store import WorkbenchError
from arp.domains.transition.verdict_migrate import run

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

# The production files this model checks (from backend/) and the commit they were last read against.
# `python scripts/state_model_mutants.py --stale` names the models whose files changed since SYNC: read the change,
# add a rule for any new transition, then set SYNC to that commit.
COVERS = ("arp/domains/transition/frameworks.py", "arp/domains/transition/framework_store.py", "arp/domains/transition/verdict_migrate.py")
SYNC = "12e53e7"

PEOPLE = {name: Principal(user_id=name, name=name, role=role) for name, role in
          (("analyst1", "analyst"), ("analyst2", "analyst"), ("approver1", "approver"), ("approver2", "approver"))}
SCHEMAS = {"transition_plan_indicators"}
_names = itertools.count()


def _anyone_known(_taxonomy_id, _version) -> bool:
    return True


class FrameworkMachine(RuleBasedStateMachine):
    def __init__(self, dsn) -> None:
        super().__init__()
        self.store = FrameworkStore(dsn)
        self.framework_id = ""

    def step(self, action) -> None:
        before = {v["version"]: v for v in self.store.versions(self.framework_id)}
        with suppress(WorkbenchError):  # a refusal is a legal answer; the rules below check it changed nothing it must not
            action()
        after = {v["version"]: v for v in self.store.versions(self.framework_id)}
        for number, old in before.items():
            if old["status"] != "draft":
                assert number in after or "FW3" in KNOWN_BROKEN, f"FW3: version {number} ({old['status']}) was deleted"
                same = number not in after or all(old[k] == after[number][k] for k in EDITABLE)
                assert same or "FW3" in KNOWN_BROKEN, f"FW3: version {number} ({old['status']}) changed its fields"

    @initialize(person=st.sampled_from(sorted(PEOPLE)))
    def create(self, person):
        sent = {"name": f"fw model {next(_names)}", "sectors": ["Power"], "schema_id": "transition_plan_indicators"}
        self.framework_id = self.store.create(sent, PEOPLE[person], _anyone_known)["framework_id"]

    @rule(person=st.sampled_from(sorted(PEOPLE)), version=st.integers(1, 3), unit=st.sampled_from(["t", "kg"]))
    def edit(self, person, version, unit):
        self.step(lambda: self.store.edit(self.framework_id, version, {"unit": unit}, PEOPLE[person], _anyone_known))

    @rule(person=st.sampled_from(sorted(PEOPLE)), version=st.integers(1, 3))
    def submit(self, person, version):
        self.step(lambda: self.store.submit(self.framework_id, version, PEOPLE[person], SCHEMAS))

    @rule(person=st.sampled_from(sorted(PEOPLE)), version=st.integers(1, 3))
    def send_back(self, person, version):
        self.step(lambda: self.store.send_back(self.framework_id, version, PEOPLE[person]))

    @rule(person=st.sampled_from(sorted(PEOPLE)), version=st.integers(1, 3))
    def ratify(self, person, version):
        self.step(lambda: self.store.ratify(self.framework_id, version, PEOPLE[person]))

    @rule(person=st.sampled_from(sorted(PEOPLE)))
    def new_version(self, person):
        newest = (self.versions() or [None])[-1]
        self.step(lambda: self.store.new_version(self.framework_id, PEOPLE[person]))
        created = (self.versions() or [None])[-1]
        if newest is not None and created is not None and created["version"] == newest["version"] + 1:
            for key in ("indicators", "esma_disclosures", "scoring"):
                assert created[key] == newest[key] or "FW7" in KNOWN_BROKEN, f"FW7: version {created['version']} did not carry {key} over"

    # Deleting the only version ends the run (nothing left to check), so a delete needs a second version.
    @rule(person=st.sampled_from(sorted(PEOPLE)), version=st.integers(1, 3), low=st.sampled_from([0, 10]), high=st.sampled_from([5, 10, 100]),
          floor=st.sampled_from([0, 10]))
    def edit_scale(self, person, version, low, high, floor):
        """A rating scale and grades that may or may not fit it: the store must refuse the ones that do not (FW8)."""
        scoring = {**default_scoring(), "scale_config": {"min": low, "max": high, "unit": "%"},
                   "grades": [{"grade": "A", "min": 75}, {"grade": "B", "min": 55}, {"grade": "C", "min": floor}]}
        self.step(lambda: self.store.edit(self.framework_id, version, {"scoring": scoring}, PEOPLE[person], _anyone_known))

    @rule(high=st.sampled_from([5, 10]))
    def author_saves_reversed_scale_on_newest(self, high):
        """A scale whose max is not above its min, with grades that fit the min: only the scale check can refuse it."""
        scoring = {**default_scoring(), "scale_config": {"min": 10, "max": high, "unit": "%"},
                   "grades": [{"grade": "A", "min": 75}, {"grade": "B", "min": 55}, {"grade": "C", "min": 10}]}
        self.on_newest(None, lambda fid, version, who: self.store.edit(fid, version, {"scoring": scoring}, who, _anyone_known))

    @rule(person=st.sampled_from(sorted(PEOPLE)), version=st.integers(1, 3), name=st.sampled_from(["Capex share", "Scope 1"]))
    def edit_indicators(self, person, version, name):
        indicator = {"key": name.lower().replace(" ", "_"), "name": name, "type": "percentage", "unit": "%", "pass_op": ">=", "pass_value": 30}
        self.step(lambda: self.store.edit(self.framework_id, version, {"indicators": [indicator]}, PEOPLE[person], _anyone_known))

    @rule(person=st.sampled_from(sorted(PEOPLE)), version=st.integers(1, 3), objective=st.sampled_from(["", "Rate transition credibility"]))
    def edit_esma(self, person, version, objective):
        self.step(lambda: self.store.edit(self.framework_id, version, {"esma_disclosures": {"objective": objective}}, PEOPLE[person], _anyone_known))

    @precondition(lambda self: len(self.versions()) > 1)
    @rule(person=st.sampled_from(sorted(PEOPLE)), version=st.integers(1, 3))
    def delete(self, person, version):
        self.step(lambda: self.store.delete(self.framework_id, version, PEOPLE[person]))

    # Directed steps: the author acts on, and an approver ratifies, the newest version, so the long paths (two
    # versions, a second ratification) are reached inside twenty steps.
    def on_newest(self, person, act) -> None:
        newest = (self.versions() or [None])[-1]
        if newest is not None:
            self.step(lambda: act(self.framework_id, newest["version"], PEOPLE[person or newest["author"]]))

    @rule(unit=st.sampled_from(["t", "kg"]))
    def author_edits_newest(self, unit):
        self.on_newest(None, lambda fid, version, who: self.store.edit(fid, version, {"unit": unit}, who, _anyone_known))

    @rule(scoring=st.sampled_from([default_scoring(), {**default_scoring(), "architecture": "flat"}]))
    def author_saves_scoring_on_newest(self, scoring):
        self.on_newest(None, lambda fid, version, who: self.store.edit(fid, version, {"scoring": scoring}, who, _anyone_known))

    @rule(scoring=st.sampled_from([{**default_scoring(), "architecture": "flat"}, {**default_scoring(), "scale_config": {"min": 0, "max": 10, "unit": "%"}}]))
    def author_saves_unscored_and_submits(self, scoring):
        """The path FW6 guards, in one step (the edit rules above make a random walk reach it less often)."""
        self.on_newest(None, lambda fid, version, who: self.store.edit(fid, version, {"scoring": scoring}, who, _anyone_known))
        self.on_newest(None, lambda fid, version, who: self.store.submit(fid, version, who, SCHEMAS))

    @rule(person=st.sampled_from(sorted(PEOPLE)))
    def verdict_migrate_apply(self, person):
        """FW9: `verdict-migrate --apply` may add a draft, but never changes, ratifies or deletes a version that exists."""
        before = {v["version"]: v for v in self.store.versions(self.framework_id)}
        with tempfile.TemporaryDirectory() as out:
            run(Path(out), apply=True, author=person)
        after = {v["version"]: v for v in self.store.versions(self.framework_id)}
        assert all(after.get(number) == old for number, old in before.items()), "FW9: verdict-migrate changed a version"

    @rule()
    def author_submits_newest(self):
        self.on_newest(None, lambda fid, version, who: self.store.submit(fid, version, who, SCHEMAS))

    @rule(person=st.sampled_from(["approver1", "approver2"]))
    def approver_ratifies_newest(self, person):
        self.on_newest(person, self.store.ratify)

    @rule(person=st.sampled_from(["approver1", "approver2"]))
    def publish_newest(self, person):
        """The usual path in one step: the author submits, an approver ratifies."""
        self.on_newest(None, lambda fid, version, who: self.store.submit(fid, version, who, SCHEMAS))
        self.on_newest(person, self.store.ratify)

    @precondition(lambda self: len(self.versions()) > 1)
    @rule()
    def author_deletes_newest(self):
        self.on_newest(None, self.store.delete)

    def versions(self) -> list[dict]:
        return self.store.versions(self.framework_id) if self.framework_id else []

    @invariant()
    def fw1_one_live_version(self):
        live = [v["version"] for v in self.versions() if v["status"] == "live"]
        assert len(live) <= 1 or "FW1" in KNOWN_BROKEN, f"FW1: versions {live} are live"

    @invariant()
    def fw2_one_open_version(self):
        open_ = [v["version"] for v in self.versions() if v["status"] in ("draft", "to_ratify")]
        assert len(open_) <= 1 or "FW2" in KNOWN_BROKEN, f"FW2: versions {open_} are open"

    @invariant()
    def fw4_nobody_ratifies_their_own(self):
        for v in self.versions():
            assert v["ratified_by"] != v["author"] or "FW4" in KNOWN_BROKEN, f"FW4: {v['author']} ratified version {v['version']}"

    @invariant()
    def fw6_nothing_unscored_is_submitted_or_live(self):
        for v in self.versions():
            assert v["status"] in ("draft", "retired") or not unscored_settings(v["scoring"]) or "FW6" in KNOWN_BROKEN, \
                f"FW6: version {v['version']} ({v['status']}) has settings the engine does not score"

    @invariant()
    def fw8_stored_scoring_fits_its_scale(self):
        """Written out here, not by the production check, so a bug in that check cannot hide itself."""
        for v in self.versions():
            scale = v["scoring"].get("scale_config") or {"min": 0, "max": 100}
            floor = v["scoring"]["grades"][-1]["min"]
            ok = scale["max"] > scale["min"] and floor == scale["min"]
            assert ok or "FW8" in KNOWN_BROKEN, f"FW8: version {v['version']} stores scale {scale} with the lowest grade at {floor}"

    @invariant()
    def fw5_one_project_for_all_versions(self):
        projects = {v["project_id"] for v in self.versions()}
        assert len(projects) <= 1 or "FW5" in KNOWN_BROKEN, f"FW5: the versions name {len(projects)} projects"


def test_frameworks(pg):
    run_state_machine_as_test(lambda: FrameworkMachine(pg), settings=settings.get_profile("state-models"))
