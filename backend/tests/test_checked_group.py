"""`evidence_reading` "checked" with many fields in one call: which fields share it, what the prompt says, and what is asked again."""

import json
import re

import pytest
from pydantic import ValidationError

from arp.config import Settings
from arp.extraction.checked_group import bundles
from arp.extraction.extractor_agent import FieldDraft, GroupDraft, extract_questions
from arp.extraction.pipeline import _extract_company, input_settings
from arp.extraction.steps import StepSettings
from arp.ingestion.registry import DocumentSourceRegistry
from arp.platform.llm.base import LLMUsage
from arp.schemas.datapoints import DataPointSchema, FieldDefinition
from tests.test_extraction_grouping import _COMPANY, _DOC, _FINES, _SPILLS, _WATER, _draft, _field
from tests.test_extraction_pipeline import _FixedDocSource, _settings
from tests.test_gemini_and_modes import _response, _Scripted

NAMES = ("spills", "fines", "water")
DOUBT = "does not contain the number"  # code's own doubt; the entity check of this short document marks every row
GOOD = dict(zip(NAMES, (_SPILLS, _FINES, _WATER), strict=True))


def answers(**drafts) -> GroupDraft:
    return GroupDraft(fields=[FieldDraft(field_id=k, draft=d) for k, d in drafts.items()])


def asked(prompt: str) -> list[str]:
    return re.findall(r"### field_id: (\w+)", prompt)


async def run(llm, tmp_path, *, fields=None, traces=None, **settings):
    schema = DataPointSchema(name="S", fields=fields or [_field(n) for n in NAMES])
    result = await _extract_company(
        _COMPANY, schema, registry=DocumentSourceRegistry([_FixedDocSource([_DOC])]), llm=llm, traces=traces,
        settings=_settings(tmp_path).model_copy(update={"evidence_reading": "checked", "max_concurrent_llm_calls": 1, **settings}))
    return {f.field_id: f for f in result.record.fields}, result


@pytest.mark.usefixtures("pg")
async def test_one_call_reads_all_fields_and_each_names_its_own_evidence(fake_llm, tmp_path):
    llm = fake_llm({"GroupDraft": [answers(**GOOD)]})
    traces: dict = {}
    # a high-risk field shares the call as well: code confirms its answer, no second model does
    rows, result = await run(llm, tmp_path, fields=[_field("spills", high_risk=True), _field("fines"), _field("water")], traces=traces)
    assert llm.calls == ["GroupDraft"]
    assert {k: (r.value, r.grounded) for k, r in rows.items()} == {"spills": (7, True), "fines": (3, True), "water": (42, True)}
    assert not any(DOUBT in (r.verifier_notes or "") for r in rows.values())
    assert result.usage.input_tokens == 10  # the shared call counts once
    prompt = llm.prompts[0]
    named = re.findall(r"Evidence blocks for this field: (.+)", prompt)
    assert len(named) == 3
    shown = re.findall(r"(?m)^B(\d+) \[", prompt)
    assert {n for line in named for n in re.findall(r"B(\d+)", line)} == set(shown)
    assert all(e["grouped"] for e in traces["fields"].values())


@pytest.mark.usefixtures("pg")
async def test_only_the_open_fields_are_asked_again_together_with_the_reason(fake_llm, tmp_path):
    wrong = answers(spills=_draft(9, "Spills: 7 incidents"), fines=_draft(8, "Fines: 3 penalties"), water=_WATER)
    llm = fake_llm({"GroupDraft": [wrong, answers(spills=_SPILLS, fines=_FINES)]})
    rows, _ = await run(llm, tmp_path)
    assert [asked(p) for p in llm.prompts] == [["spills", "fines", "water"], ["spills", "fines"]]
    assert "does not contain the number 9" in llm.prompts[1]
    assert [rows[n].value for n in NAMES] == [7, 3, 42]


@pytest.mark.usefixtures("pg")
async def test_an_answer_never_confirmed_is_asked_for_three_times_and_goes_to_a_person(fake_llm, tmp_path):
    bad = _draft(9, "Spills: 7 incidents")
    llm = fake_llm({"GroupDraft": [answers(**{**GOOD, "spills": bad}), answers(spills=bad), answers(spills=bad)]})
    rows, _ = await run(llm, tmp_path)
    assert [asked(p) for p in llm.prompts[1:]] == [["spills"], ["spills"]]
    assert DOUBT in rows["spills"].verifier_notes and rows["spills"].review_reasons
    assert DOUBT not in (rows["water"].verifier_notes or "")


@pytest.mark.usefixtures("pg")
async def test_a_field_left_out_or_of_the_wrong_type_gets_its_own_call(fake_llm, tmp_path):
    text = _draft("many", "Fines: 3 penalties")
    llm = fake_llm({"GroupDraft": [answers(spills=_SPILLS, fines=text)], "ExtractionDraft": [_FINES, _WATER]})
    rows, _ = await run(llm, tmp_path)
    assert llm.calls == ["GroupDraft", "ExtractionDraft", "ExtractionDraft"]
    assert [rows[n].value for n in NAMES] == [7, 3, 42]


@pytest.mark.usefixtures("pg")
async def test_a_failed_first_call_reads_one_by_one_and_a_failed_later_one_keeps_the_answers(fake_llm, tmp_path):
    llm = fake_llm({"ExtractionDraft": [_SPILLS, _FINES, _WATER]})  # nothing scripted for the shared call: it raises
    rows, _ = await run(llm, tmp_path)
    assert [rows[n].value for n in NAMES] == [7, 3, 42]
    llm = fake_llm({"GroupDraft": [answers(**{**GOOD, "spills": _draft(9, "Spills: 7 incidents")})]})
    rows, _ = await run(llm, tmp_path)
    assert [rows[n].value for n in NAMES] == [9, 3, 42]
    assert DOUBT in rows["spills"].verifier_notes and rows["spills"].review_reasons


@pytest.mark.usefixtures("pg")
async def test_open_fields_with_much_evidence_are_asked_again_in_several_calls(fake_llm, tmp_path, monkeypatch):
    monkeypatch.setattr("arp.extraction.confirmed_reading.AGAIN_CHARS", 10)
    wrong = answers(spills=_draft(9, "Spills: 7 incidents"), fines=_draft(8, "Fines: 3 penalties"), water=_WATER)
    llm = fake_llm({"GroupDraft": [wrong, answers(spills=_SPILLS), answers(fines=_FINES)]})
    rows, _ = await run(llm, tmp_path)
    assert [asked(p) for p in llm.prompts[1:]] == [["spills"], ["fines"]]
    assert [rows[n].value for n in NAMES] == [7, 3, 42]


@pytest.mark.usefixtures("pg")
async def test_the_groups_of_the_schema_decide_which_fields_share_a_call(fake_llm, tmp_path):
    fields = [_field(n).model_copy(update={"group": g}) for n, g in zip(NAMES, ("Safety", "Safety", None), strict=True)]
    llm = fake_llm({"GroupDraft": [answers(**GOOD)], "ExtractionDraft": [_WATER]})
    rows, _ = await run(llm, tmp_path, fields=fields)
    assert asked(next(p for p, c in zip(llm.prompts, llm.calls, strict=True) if c == "GroupDraft")) == ["spills", "fines"]
    assert [rows[n].value for n in NAMES] == [7, 3, 42]


def test_bundles_follow_the_groups_fill_up_or_stay_single():
    items = [(FieldDefinition(**{**_field(f"f{i}").model_dump(), "group": g}), None, []) for i, g in enumerate("ABABA")]

    def ids(**settings):
        return [[f.field_id for f, _, _ in b] for b in bundles(items, Settings(**settings))]

    assert ids() == [["f0", "f2", "f4"], ["f1", "f3"]]
    assert ids(checked_fields_per_call=2) == [["f0", "f2"], ["f4"], ["f1", "f3"]]
    assert ids(checked_read_together="all", checked_fields_per_call=4) == [["f0", "f1", "f2", "f3"], ["f4"]]
    assert ids(checked_read_together="single") == [["f0"], ["f1"], ["f2"], ["f3"], ["f4"]]


def test_unset_settings_and_groups_change_nothing_stored():
    assert "group" not in _field("spills").model_dump()
    assert not {"checked_read_together", "checked_fields_per_call"} & input_settings(Settings()).keys()
    assert input_settings(Settings(evidence_reading="checked"))["checked_fields_per_call"] == 30
    with pytest.raises(ValidationError):
        StepSettings(checked_fields_per_call=41)


def test_an_extraction_profile_sets_both():
    from arp.argus.profiles import standard_settings, step_overrides

    unset = step_overrides(standard_settings())
    assert (unset.checked_read_together, unset.checked_fields_per_call) == (None, None)
    chosen = step_overrides(standard_settings().model_copy(update={"reading": "checked", "read_together": "all", "fields_per_call": 10}))
    assert (chosen.evidence_reading, chosen.checked_read_together, chosen.checked_fields_per_call) == ("checked", "all", 10)


def test_a_profile_holds_every_extraction_setting_that_is_not_in_the_schema():
    from arp.argus.profiles import standard_settings, step_overrides
    from arp.run_review.facts import recorded_settings

    chosen = {"second_model": False, "quote_match": 0.8, "tagged_first": False, "vision_model": "gemini-4-neon"}
    profile = standard_settings().model_copy(update=chosen)
    steps = step_overrides(profile)
    assert (steps.second_model, steps.grounding_fuzzy_threshold, steps.xbrl_facts_enabled, steps.vision_model) == (False, 0.8, False, "gemini-4-neon")
    read_back = recorded_settings({"settings": steps.model_dump(exclude_none=True)}, standard_settings())
    assert {k: getattr(read_back, k) for k in chosen} == chosen


def test_without_a_second_model_the_extractor_may_be_the_verifier_model():
    from arp.argus.profiles import ProfileSettings, standard_settings

    same = {**standard_settings().model_dump(), "model": "gemini-helium"}
    with pytest.raises(ValidationError, match="must differ"):
        ProfileSettings(**same)
    ProfileSettings(**{**same, "second_model": False})
    ProfileSettings(**{**same, "reading": "checked"})


async def test_the_answer_has_a_required_key_per_field(fake_llm):  # given a list, Gemini answered the first field and stopped
    class Client(fake_llm):
        async def complete_structured(self, *, output_model, **kw):
            fields = output_model.model_json_schema()["properties"]["fields"]
            assert fields["required"] == list(fields["properties"]) == list(NAMES)
            by_key = output_model.model_validate({"fields": {k: d.model_dump() for k, d in GOOD.items()}})
            assert by_key == output_model.model_validate(answers(**GOOD).model_dump())  # the list is read as well
            assert output_model.model_validate(by_key.model_dump(mode="json")) == by_key  # as the disk cache does
            return by_key, LLMUsage()

    drafts, _ = await extract_questions("Acme", [(_field(n), []) for n in NAMES], Client({}))
    assert {k: d.values[0].value for k, d in drafts.items()} == {"spills": 7, "fines": 3, "water": 42}


async def test_one_broken_citation_does_not_cost_the_shared_answer(tmp_path):
    good = {k: d.model_dump(mode="json") for k, d in GOOD.items()}
    good["fines"]["values"][0]["citations"].append({"quote": 5})
    client = _Scripted(tmp_path, [_response(json.dumps({"fields": good}))])
    drafts, usage = await extract_questions("Acme", [(_field(n), []) for n in NAMES], client)
    assert list(drafts) == list(NAMES) and len(drafts["fines"].values[0].citations) == 1
    assert (usage.attempts, usage.dropped_items) == (1, 1)
