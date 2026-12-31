"""A schema from Theme Lab's values for one activity, and what the drafts ARP writes fill of the template (spec schema-template)."""

import asyncio
from types import SimpleNamespace

import pytest

from arp.extraction.schema_builder import _FieldDraft, _SchemaDraft, draft_schema
from arp.extraction.schema_from_document import ProposedField, WindowFields, draft_fields
from arp.extraction.template_draft import TEMPLATE_PROMPT, TemplateDraft
from arp.research.ready_made import IncompleteStart, activity_schema, offered_groups
from arp.research.taxonomy_schema import ONLY_WITH_GRAPH, generated_field
from arp.schemas.datapoints import FieldDataType
from arp.schemas.thematic import ActivityDefinition

PUMPS = dict(schema_id="sch_pumps", name="Pumps", field_prefix="pumps", activity="Heat pumps", words=["heat pump"])


def test_the_offered_values_are_theme_labs_without_the_ones_that_need_the_graph():
    keys = [v.key for _, _, values in offered_groups() for v in values]
    assert len(offered_groups()) == 4 and "revenue_pct" in keys and not set(keys) & set(ONLY_WITH_GRAPH)


def test_a_schema_has_the_fields_of_theme_lab_in_its_order():
    schema = activity_schema(**PUMPS, keys=["volume", "revenue_pct"])
    assert [(f.field_id, f.name) for f in schema.fields] == [
        ("pumps_revenue_pct", "Heat pumps: revenue share"), ("pumps_volume", "Heat pumps: volume produced or sold")]
    same = generated_field(ActivityDefinition(activity_id="a", name="Heat pumps", in_scope_description="heat pump", out_of_scope_description="", seed_keywords=["heat pump"]), "t", 1, "volume")
    assert schema.fields[1].model_dump(exclude={"field_id"}) == same.model_dump(exclude={"field_id"})


@pytest.mark.parametrize(("change", "says"), [
    ({"activity": " "}, "Name the activity."),
    ({"words": [" "]}, "Give at least one word for the activity."),
    ({"keys": []}, "Choose at least one value."),
    ({"keys": ["revenue_pct", "parts"]}, "Unknown value: parts."),
])
def test_an_incomplete_start_says_what_is_missing(change, says):
    with pytest.raises(IncompleteStart, match=says) as refused:
        activity_schema(**{**PUMPS, "keys": ["volume"], **change})
    assert refused.value.status_code == 422


# --- what ARP drafts ----------------------------------------------------------------------------------------------------------

BASE = dict(description="d", extraction_instructions="i", seed_keywords=["a", "b", "c"])
FILLED = dict(whose="company", value_kind="actual", measured_against="Total capex", min_value=0, max_value=100)


class StandIn:
    """Answers every call with the same draft; no model."""

    def __init__(self, answer):
        self.answer, self.system = answer, ""

    async def complete_structured(self, *, system, prompt, output_model):
        self.system = system
        return self.answer, SimpleNamespace()


def check(fields, system):
    first, second = fields
    assert (first.whose, first.value_kind, first.measured_against, first.check_config.max_value) == ("company", "actual", "Total capex", 100)
    assert (second.whose, second.value_kind, second.measured_against) == (None, None, None)
    assert "Whose value" in system and "Measured against" in system


def test_both_drafts_take_over_what_the_answer_fills_and_leave_the_rest_open():
    llm = StandIn(_SchemaDraft(name="S", description="", fields=[
        _FieldDraft(name="Green capex share", data_type="percentage", **BASE, **FILLED), _FieldDraft(name="Total capex", data_type="currency_amount", **BASE)]))
    check(asyncio.run(draft_schema("green capex", llm))[0].fields, llm.system)

    llm = StandIn(WindowFields(fields=[
        ProposedField(name="Green capex share", data_type="percentage", quote="green capex", **BASE, **FILLED),
        ProposedField(name="Total capex", data_type="currency_amount", quote="total capex", **BASE)]))
    fields, _ = asyncio.run(draft_fields("Report green capex and total capex.", [], "docx", kind="disclosures", focus=None, document_id="d", title="T", llm=llm))
    check(fields, llm.system)


def test_entries_that_do_not_fit_the_field_are_dropped():
    draft = TemplateDraft(whose="company", part="Cement", part_words=["cement"], value_kind="actual", min_value=5, max_value=1, group=" ", does_not_count="x")
    text = draft.entries(FieldDataType.STRING)
    assert text == {"group": None, "whose": "company", "does_not_count": "x"}
    number = draft.entries(FieldDataType.NUMBER)
    assert "part" not in number and number["check_config"].min_value is None
    assert "Limits of the value" in TEMPLATE_PROMPT
