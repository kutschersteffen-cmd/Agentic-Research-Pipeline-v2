"""Spec sector-schemas, slice 1: a computed row is neither approved nor published while an input's final value differs from
the value it was made from (AC-98); a project copy keeps the origin of a field (AC-27, AC-85)."""

from __future__ import annotations

import pytest

from arp.api.auth import current_user
from arp.api.main import app
from arp.core.computed_inputs import changed_inputs
from arp.job_runtime.review_queue import effective_decisions
from arp.publish.candidates import run_candidates
from arp.schemas.datapoints import DataPointSchema, FieldDataType, FieldDefinition
from arp.schemas.rules import ComputedFrom, ComputedRule
from tests.postgres_helpers import replace_results
from tests.test_review_context import CAROL, DOC, FIELD, KEY, _client, _decide, env  # noqa: F401 - the run and the fixtures

pytestmark = pytest.mark.usefixtures("pg")

COMPUTED_KEY = "ISS1:c1:2024-12-31"
USED = [{"field_id": "f1", "period_end": "2024-12-31", "value": 1234}]


def _computed_row(route="review"):
    return {"field_id": "c1", "field_name": "C", "value": 5, "confidence": 1.0, "grounded": True, "period_end": "2024-12-31",
            "route": route, "route_reasons": [] if route == "auto_accept" else ["input_not_accepted"], "computed_used": USED,
            "citations": FIELD["citations"], "unit": None}


@pytest.fixture
def run(env):  # noqa: F811
    rs, _, _ = env
    rs.append_review_item("ext1", {
        "item_key": COMPUTED_KEY, "issuer_key": "ISS1", "company_id": "C1", "name": "Acme", "field_id": "c1",
        "period_end": "2024-12-31", "field": _computed_row(), "route_reasons": ["input_not_accepted"],
    })
    replace_results(rs, "ext1", [{
        "company_id": "C1", "name": "Acme", "issuer_key": "ISS1", "issuer_scheme": "LEI", "documents": [DOC],
        "fields": [{**FIELD, "route": "auto_accept"}, _computed_row("auto_accept")]}])
    return rs


def _edit_input(rs):
    _decide(rs, CAROL, "correct", value=1100)
    _decide(rs, _second_reviewer(), "correct", step="second", value=1100)


def _second_reviewer():
    from tests.test_review_context import BOB
    return BOB


def _keys(field_id, period_end):
    return f"ISS1:{field_id}:{period_end}"


def test_changed_inputs_sees_an_edit_and_a_reject_but_not_an_approval():
    key = "ISS1:f1:2024-12-31"
    assert changed_inputs(_keys, USED, {key: {"decision": "approve"}}) == []
    assert changed_inputs(_keys, USED, {key: {"decision": "correct", "corrected_value": {"value": 1234.0}}}) == []
    assert changed_inputs(_keys, USED, {key: {"decision": "correct", "corrected_value": {"value": 1100}}}) == ["f1"]
    assert changed_inputs(_keys, USED, {key: {"decision": "reject"}}) == ["f1"]
    assert changed_inputs(_keys, USED, {}) == []


def test_a_changed_unit_or_period_is_a_changed_input():
    key = "ISS1:f1:2024-12-31"
    unit = {key: {"decision": "correct", "corrected_value": {"value": 1234, "unit": "MWh"}}}
    assert changed_inputs(_keys, [{**USED[0], "unit": "GWh"}], unit) == ["f1"]
    assert changed_inputs(_keys, [{**USED[0], "unit": "MWh"}], unit) == []
    period = {key: {"decision": "edit", "edited_value": {"period_end": "2023-12-31"}}}
    assert changed_inputs(_keys, USED, period) == ["f1"]


def test_ac98_approving_a_row_with_a_changed_input_is_refused(run):
    _edit_input(run)
    assert effective_decisions(run, "ext1")[KEY]["decision"] == "correct"
    client = _client(CAROL)
    etag = client.get(f"/api/review/runs/ext1/items/{COMPUTED_KEY}/context").json()["etag"]
    r = client.post(f"/api/review/runs/ext1/items/{COMPUTED_KEY}/decision",
                    json={"decision": "approve", "reason_code": "confirmed", "context_etag": etag})
    assert r.status_code == 409 and r.json()["detail"] == "An input was changed. Run again."
    app.dependency_overrides.pop(current_user, None)


def test_a_row_with_an_unchanged_input_publishes_and_one_with_a_changed_input_does_not(run):
    cands, skips = run_candidates(run, "ext1")
    assert COMPUTED_KEY in {c.item_key for c in cands}
    assert not any(s.reason == "input_changed" for s in skips)
    _edit_input(run)
    cands, skips = run_candidates(run, "ext1")
    assert COMPUTED_KEY not in {c.item_key for c in cands}
    assert any(s.item_key == COMPUTED_KEY and s.reason == "input_changed" for s in skips)  # accepted before the input changed


def test_a_restatement_of_the_computed_row_does_not_publish_it_over_a_changed_input(run):
    from arp.job_runtime.review_queue import append_decision
    from arp.schemas.review import ReviewDecision

    run.append_restatement("ext1", {
        "candidate_id": "rst_c", "item_key": COMPUTED_KEY, "issuer_key": "ISS1", "field_id": "c1", "period_end": "2024-12-31",
        "previous_value": 4, "previous_run_id": "r0", "new_value": 5, "run_id": "ext1", "doc_ids": ["d1"]})
    _edit_input(run)
    for step in ("first", "second"):
        append_decision(run, "ext1", ReviewDecision(
            item_key="rst_c", decision="approve", reason_code="confirmed", reviewer="bob", user_id="u_bob", role="approver",
            snapshot_id="s1", step=step, second_required=step == "first"))
    cands, skips = run_candidates(run, "ext1")
    assert COMPUTED_KEY not in {c.item_key for c in cands}
    assert [s.reason for s in skips if s.item_key == COMPUTED_KEY] == ["input_changed"]


def _schema():
    def f(fid, **kw):
        return FieldDefinition(field_id=fid, name=fid, description="d", data_type=FieldDataType.NUMBER, extraction_instructions="e", **kw)

    rule = ComputedRule(rule_id="R", kind="computed", formula="sum", inputs=["A", "B"])
    return DataPointSchema(name="S", fields=[
        f("A"), f("B"), f("C", computed_from=ComputedFrom(formula="sum", inputs=["A", "B"])), f("T", rules=[rule]),
    ])


def test_ac27_a_copy_renames_the_inputs_and_keeps_the_origin():
    from arp.domains.argus.projects.schema_copy import build_copy

    first = build_copy("esg", "ESG", _schema())
    c = next(x for x in first.fields if x.field_id == "esg__C")
    assert c.computed_from.inputs == ["esg__A", "esg__B"] and c.source_field_id == "C"
    assert next(x for x in first.fields if x.field_id == "esg__T").rules[0].inputs == ["esg__A", "esg__B"]
    again = build_copy("esg", "ESG", first, addon_id="a1")
    assert [x.source_field_id for x in again.fields] == ["A", "B", "C", "T"]  # AC-85: the id of the first schema

