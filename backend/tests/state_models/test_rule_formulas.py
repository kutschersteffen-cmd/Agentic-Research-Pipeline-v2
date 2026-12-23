"""A formula rule and its examples (spec rule-formulas F1): saved, edited, copied into a project and released, in any order.
The real SchemaRegistry runs on Postgres."""

from __future__ import annotations

import contextlib
import uuid

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule, run_state_machine_as_test

from arp.core.rule_formula import example_facts, run_rule
from arp.db.fields import FieldVersionError, ReleaseRefused, SchemaRegistry
from arp.domains.argus.projects.schema_copy import build_copy, register_copy
from arp.domains.argus.projects.store import Invalid
from arp.schemas.datapoints import DataPointSchema, FieldDefinition, SchemaRef

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

# The production files this model checks (from backend/) and the commit they were last read against.
# `python scripts/state_model_mutants.py --stale` names the models whose files changed since SYNC: read the change,
# add a rule for any new transition, then set SYNC to that commit.
COVERS = ("arp/db/fields.py", "arp/schemas/rules.py", "arp/domains/argus/projects/schema_copy.py")
SYNC = "1f89d56f"

LIMITS = st.sampled_from([5, 20])
# The two examples of a rule "at most 10", and the ways they can be missing or wrong.
EXAMPLES = st.lists(st.tuples(st.sampled_from([1, 10, 30]), st.sampled_from(["kept", "broken"])), max_size=3)


class FormulaMachine(RuleBasedStateMachine):
    def __init__(self, dsn) -> None:
        super().__init__()
        self.registry = SchemaRegistry(dsn)
        self.schema_id = f"sch_{uuid.uuid4().hex}"
        self.ids = [self.schema_id]
        self.registry.save(self.content(5, []))

    def content(self, limit, examples) -> DataPointSchema:
        fid = f"{self.schema_id}_f"
        formula = {
            "rule_id": "r1", "kind": "formula", "test": {"left": {"field": fid}, "op": "<=", "right": {"value": limit}},
            "examples": [{"values": {fid: value}, "expect": expect} for value, expect in examples]}
        field = FieldDefinition(
            field_id=fid, name="F", description="d", data_type="number", unit="t", extraction_instructions="i", rules=[formula])
        return DataPointSchema(schema_id=self.schema_id, name="S", fields=[field])

    @rule(limit=LIMITS, examples=EXAMPLES)
    def save(self, limit, examples):
        with contextlib.suppress(FieldVersionError):
            self.registry.save(self.content(limit, examples))

    @rule(limit=LIMITS, examples=EXAMPLES)
    def edit(self, limit, examples):
        self.registry.save_draft(self.registry.get(self.schema_id), self.content(limit, examples))

    @rule()
    def edit_to_fitting_examples(self):
        self.edit(5, [(1, "kept"), (10, "broken")])

    @rule()
    def release(self):
        with contextlib.suppress(ReleaseRefused):
            self.registry.release(self.schema_id, self.registry.get(self.schema_id).version, released_by="a")

    @rule()
    def copy_into_a_project(self):
        project_id = f"p{uuid.uuid4().hex[:8]}"
        latest = self.registry.get(self.schema_id)
        with contextlib.suppress(Invalid, ReleaseRefused):
            copy = register_copy(
                SchemaRef(schema_id=self.schema_id, version=latest.version), lambda source: build_copy(project_id, "P", source), "a")
            self.ids.append(copy.schema_id)

    @invariant()
    def released_rules_have_fitting_examples(self):
        for schema_id in self.ids:
            for version in range(1, self.registry.get(schema_id).version + 1):
                schema = self.registry.get(schema_id, version)
                if schema.release_flag:
                    self.fits(schema)

    def fits(self, schema: DataPointSchema) -> None:
        (formula,), fields = schema.fields[0].rules, schema.formula_fields()
        shown = [run_rule(formula.test, None, [], fields, example_facts(e.values, fields), []).outcome for e in formula.examples]
        ok = shown == [e.expect for e in formula.examples] and {"kept", "broken"} <= set(shown)
        assert ok or "F1" in KNOWN_BROKEN, "F1: a released version holds a formula rule without a fitting kept and a fitting broken example"


def test_rule_formulas(pg):
    run_state_machine_as_test(lambda: FormulaMachine(pg), settings=settings.get_profile("state-models"))
