"""Argus projects (spec argus-projects PJ1): the real `update_project` on Postgres. Settings, review rules and the schema
change in any order, the same value is saved again, and name, companies, document kinds and setup change in between."""

from __future__ import annotations

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule, run_state_machine_as_test
from sqlalchemy import create_engine, text

from arp.domains.argus.projects import store
from arp.domains.argus.projects.model import ProjectPatch, ProjectSettings, ReviewRules
from arp.schemas.datapoints import SchemaRef

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

# The production files this model checks (from backend/) and the commit they were last read against.
# `python scripts/state_model_mutants.py --stale` names the models whose files changed since SYNC: read the change,
# add a rule for any new transition, then set SYNC to that commit.
COVERS = ("arp/domains/argus/projects/store.py",)
SYNC = "81faef45"

PROJECT = "themes"
SETTINGS = [{}, {"cost_limit_usd": 10}, {"mode": "max"}, {"mode": "max", "cost_limit_usd": 10}]
REVIEWS = [ReviewRules(), ReviewRules(sample_pct=10), ReviewRules(sample_pct=10, always_review_fields=["f1"])]
SCHEMAS = [SchemaRef(schema_id="themes__a", version=1), SchemaRef(schema_id="themes__a", version=2)]


class ProjectMachine(RuleBasedStateMachine):
    def __init__(self, dsn) -> None:
        super().__init__()
        with create_engine(dsn).begin() as conn:  # every sequence starts from the four fresh rows
            conn.execute(text("TRUNCATE projects"))
        self.rev = 1
        self.settings = ProjectSettings().model_dump(mode="json")
        self.review = ReviewRules()
        self.schema: SchemaRef | None = None

    @rule(value=st.sampled_from(SETTINGS))
    def patch_settings(self, value):
        new = ProjectSettings(**value)
        store.update_project(PROJECT, "u", patch=ProjectPatch(settings=new))
        if new.model_dump(mode="json") != self.settings:
            self.rev += 1
            self.settings = new.model_dump(mode="json")

    @rule(review=st.sampled_from(REVIEWS))
    def set_review(self, review):
        store.update_project(PROJECT, "u", review=review)
        if review != self.review:
            self.rev += 1
            self.review = review

    @rule(ref=st.sampled_from(SCHEMAS))
    def set_schema(self, ref):
        store.update_project(PROJECT, "u", schema_ref=ref)
        if ref != self.schema:
            self.rev += 1
            self.schema = ref

    @rule(name=st.sampled_from(["Themes", "Themes team"]), kinds=st.sampled_from([[], ["10-K"], ["10-K", "DEF-14A"]]))
    def patch_other(self, name, kinds):
        store.update_project(PROJECT, "u", patch=ProjectPatch(name=name, document_kinds=kinds))

    @rule(auto=st.booleans(), years=st.sampled_from([1, 2]))
    def change_setup(self, auto, years):
        store.update_project(PROJECT, "u", setup=lambda s: s.model_copy(update={"auto_run": auto, "prior_years": years}))

    @invariant()
    def rules_hold(self):
        project = store.get_project(PROJECT)
        assert project.rev == self.rev, f"PJ1: rev is {project.rev}, one change of settings, schema or review each gives {self.rev}"
        assert project.settings.model_dump(mode="json") == self.settings, "PJ1: the stored settings are not the last ones saved"


def test_argus_projects(pg):
    run_state_machine_as_test(lambda: ProjectMachine(pg), settings=settings.get_profile("state-models"))
