"""The calibration agent's check of a project's schema before reading: over HTTP, with a stand-in for the model."""

from __future__ import annotations

import pytest

from arp.db.fields import SchemaRegistry
from arp.domains.argus.projects import store
from arp.domains.argus.projects.schema_check import FIELDS_PER_CALL, CheckAnswer, FieldAnswer, UnclearField, check_schema
from arp.platform.llm.base import LLMUsage
from arp.runtime import job_handlers
from arp.schemas.datapoints import DataPointSchema, DerivedRule, FieldDataType, ObjectType
from arp.schemas.rules import ComputedFrom
from tests import test_argus_calibration as runs
from tests.test_argus_workbench import _field

env, _project_errors = runs.env, runs._project_errors
URL, PROJECT = runs.URL, runs.PROJECT


class Checker:
    """Answers with `answer`; fields it does not name are printed, those in `skip` are left out."""

    def __init__(self, *fields: FieldAnswer, unclear=(), skip=()):
        self.fields, self.unclear, self.skip, self.prompts, self.systems = {f.field_id: f for f in fields}, list(unclear), set(skip), [], []

    async def complete_structured(self, *, system, prompt, **_):
        self.prompts.append(prompt)
        self.systems.append(system)
        asked = [line[2:].split(":")[0] for line in prompt.splitlines() if line.startswith("- ")]
        rows = [self.fields.get(i) or FieldAnswer(field_id=i, answer="printed") for i in asked if i not in self.skip]
        return CheckAnswer(fields=rows, unclear=self.unclear), LLMUsage(model="gemini-helium", input_tokens=1000, output_tokens=100)


@pytest.fixture
def ask(env, monkeypatch):
    def check(llm: Checker) -> dict:
        monkeypatch.setattr(job_handlers, "build_verifier_llm_client", lambda settings: llm)
        return runs._analyse(env, schema_check=True)

    return check


def test_a_project_without_a_run_gets_its_findings_and_stays_as_it_is(env, ask):
    env.project("c1", "c2", "c3")
    before = store.get_project(PROJECT)
    schema = SchemaRegistry(env.dsn).get(runs.SCHEMA)
    body = ask(Checker(
        FieldAnswer(field_id="f1", answer="calculates", words="add up", suggestion="Ask for the printed total."),
        unclear=[UnclearField(field_id="f2", problem="Two totals are common.", words="total", extraction_instructions="The group total.")]))
    check = body["schema_check"]
    assert (body["status"], body["runs_read"], check["unchecked"]) == ("done", 0, [])
    assert check["checked"] >= 2 and body["cost_usd"] > 0
    assert [(f["kind"], f["field_id"], f["words"]) for f in check["findings"]] == [("calculates", "f1", "add up"), ("unclear", "f2", "total")]
    [p] = body["proposals"]
    assert p["change"] == {"rules": {"fields": {"f2": {"extraction_instructions": "The group total."}}}}
    assert [f["proposal_id"] for f in check["findings"]] == [None, p["proposal_id"]]
    assert store.get_project(PROJECT) == before
    assert SchemaRegistry(env.dsn).get(runs.SCHEMA) == schema


def test_the_check_and_the_analysis_do_not_replace_each_other_and_both_feed_the_workbench(env, ask):
    companies = env.project("c1", "c2", "c3")
    runs._store_run(env, runs._widen_values())
    assert env.client.get(f"{URL}/schema-check").status_code == 404
    analysis = runs._analyse(env)
    check = ask(Checker(unclear=[UnclearField(field_id="f2", problem="Unclear.", extraction_instructions="The group total.")]))
    assert env.client.get(f"{URL}/latest").json()["calibration_id"] == analysis["calibration_id"]
    assert env.client.get(f"{URL}/schema-check").json()["calibration_id"] == check["calibration_id"]
    for body in (analysis, check):
        r = env.client.post(f"/api/argus/projects/{PROJECT}/workbench", json={
            "companies": companies, "from_proposal": body["proposals"][0]["proposal_id"]})
        assert r.status_code == 202, r.text


def test_a_viewer_reads_the_check_and_cannot_start_it(env, ask):
    env.project("c1", "c2", "c3")
    ask(Checker())
    runs.ROLE["role"] = "viewer"
    assert env.client.post(URL, json={"schema_check": True}).status_code == 403
    assert env.client.get(f"{URL}/schema-check").status_code == 200


async def test_computed_fields_are_not_asked_and_a_left_out_field_is_named():
    total = _field("sum").model_copy(update={"computed_from": ComputedFrom(formula="sum", inputs=["f1", "f2"])})
    yes = _field("yes").model_copy(update={"data_type": FieldDataType.BOOLEAN})
    both = _field("both").model_copy(update={"data_type": FieldDataType.BOOLEAN, "derived_rule": DerivedRule(all_of=["yes"])})
    llm = Checker(skip={"f2"})
    check, ideas, _ = await check_schema(DataPointSchema(schema_id="s", name="s", fields=[_field("f1"), _field("f2"), yes, total, both]), llm)
    assert "- sum:" not in llm.prompts[0] and "- both:" not in llm.prompts[0]
    assert (check.checked, check.unchecked, check.findings, ideas) == (2, [_field("f2").name], [], [])


async def test_a_long_schema_takes_several_calls_that_share_the_unclear_fields():
    fields = [_field(f"f{n}") for n in range(FIELDS_PER_CALL + 1)]
    llm = Checker(unclear=[UnclearField(field_id=f.field_id, problem="Unclear.") for f in fields])
    check, _, _ = await check_schema(DataPointSchema(schema_id="s", name="s", fields=fields), llm)
    assert len(llm.prompts) == 2 and check.checked == FIELDS_PER_CALL + 1
    assert "at most 6 printed fields" in llm.systems[0]
    assert [f.field_id for f in check.findings] == ["f0", "f1", "f2", "f3", "f4", "f5", f"f{FIELDS_PER_CALL}"]  # what each call names of the other's part takes no room


async def test_the_model_sees_what_the_schema_already_settles_for_an_object():
    bond = ObjectType(type_id="bond", name="Bond", description="One green bond of the issuer.", search_queries=["green bond"])
    field = _field("f1").model_copy(update={"object_type": "bond", "distinguish": {"s2": ["location", "market"]}})
    llm = Checker()
    await check_schema(DataPointSchema(schema_id="s", name="s", object_types=[bond], fields=[field, _field("f2")]), llm)
    assert "Object type: Bond. One green bond of the issuer.\n- f1:" in llm.prompts[0]
    assert "asked beside every value: s2: location, market" in llm.prompts[0]
    assert "Single values of the company.\n- f2:" in llm.prompts[0]


async def test_an_unknown_field_is_dropped_and_a_breach_is_not_listed_as_unclear_too():
    enum = _field("f1").model_copy(update={"data_type": FieldDataType.ENUM, "allowed_values": ["sale", "closure"]})
    llm = Checker(FieldAnswer(field_id="f1", answer="assesses"), unclear=[
        UnclearField(field_id="f1", problem="Unclear."), UnclearField(field_id="nope", problem="Unclear.")])
    check, _, _ = await check_schema(DataPointSchema(schema_id="s", name="s", fields=[enum]), llm)
    assert "answers ['sale', 'closure']" in llm.prompts[0]
    assert [(f.kind, f.field_id) for f in check.findings] == [("assesses", "f1")]
