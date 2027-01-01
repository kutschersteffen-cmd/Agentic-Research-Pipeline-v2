"""`evidence_reading` "checked" with many fields in one call: which fields share it, what the prompt says, and what is asked again."""

import json
import re

import pytest
from pydantic import ValidationError

from arp.config import Settings
from arp.extraction.checked_group import bundles
from arp.extraction.extractor_agent import ExtractionDraft, FieldDraft, GroupDraft
from arp.extraction.pipeline import _extract_company, input_settings
from arp.extraction.shared_reading import answer_model, extract_questions
from arp.extraction.steps import StepSettings
from arp.ingestion.registry import DocumentSourceRegistry
from arp.schemas.common import DocumentChunk
from arp.schemas.datapoints import DataPointSchema, FieldDataType, FieldDefinition
from tests.test_extraction_grouping import _COMPANY, _DOC, _FINES, _SPILLS, _WATER, _draft, _field
from tests.test_extraction_pipeline import _FixedDocSource, _settings
from tests.test_gemini_and_modes import _response, _Scripted

pytestmark = pytest.mark.usefixtures("reads_passages")

NAMES = ("spills", "fines", "water")
DOUBT = "does not contain the number"  # code's own doubt; the entity check of this short document marks every row
GOOD = dict(zip(NAMES, (_SPILLS, _FINES, _WATER), strict=True))


def answers(**drafts) -> GroupDraft:
    return GroupDraft(fields=[FieldDraft(field_id=k, draft=d) for k, d in drafts.items()])


def asked(prompt: str) -> list[str]:
    return re.findall(r"### field_id: (\w+)", prompt)


async def run(llm, tmp_path, *, fields=None, traces=None, verifier_llm=None, **settings):
    schema = DataPointSchema(name="S", fields=fields or [_field(n) for n in NAMES])
    result = await _extract_company(
        _COMPANY, schema, registry=DocumentSourceRegistry([_FixedDocSource([_DOC])]), llm=llm, verifier_llm=verifier_llm, traces=traces,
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
async def test_a_withdrawn_value_leaves_the_loop_and_is_kept_while_the_others_are_asked_again(fake_llm, tmp_path):
    first = answers(spills=_draft(9, "Spills: 7 incidents"), fines=_draft(8, "Fines: 3 penalties"), water=_WATER)
    second = answers(spills=ExtractionDraft(value=None, confidence=0.9), fines=_draft(8, "Fines: 3 penalties"))
    llm = fake_llm({"GroupDraft": [first, second, answers(fines=_FINES)]})
    rows, _ = await run(llm, tmp_path)
    assert [asked(p) for p in llm.prompts[1:]] == [["spills", "fines"], ["fines"]]
    assert [rows[n].value for n in NAMES] == [9, 3, 42]
    assert "gave no value when it was asked again" in rows["spills"].verifier_notes and rows["spills"].review_reasons


@pytest.mark.usefixtures("pg")
async def test_without_asking_again_the_first_answers_stand_with_their_doubts(fake_llm, tmp_path):  # AC-69
    first = answers(spills=_draft(9, "Spills: 7 incidents"), fines=ExtractionDraft(value=None, confidence=0.9), water=_WATER)
    llm = fake_llm({"GroupDraft": [first]})
    rows, _ = await run(llm, tmp_path, checked_ask_again=False)
    assert llm.calls == ["GroupDraft"]
    assert [rows[n].value for n in NAMES] == [9, None, 42]
    assert "does not contain the number 9" in rows["spills"].verifier_notes and rows["spills"].review_reasons


@pytest.mark.usefixtures("pg")
async def test_without_asking_again_a_call_that_found_nothing_is_repeated(fake_llm, tmp_path):  # AC-70
    nothing = answers(**dict.fromkeys(NAMES, ExtractionDraft(value=None, confidence=0.9)))
    llm = fake_llm({"GroupDraft": [nothing, answers(spills=_draft(9, "Spills: 7 incidents"))]})
    rows, _ = await run(llm, tmp_path, checked_ask_again=False)
    assert [asked(p) for p in llm.prompts] == [list(NAMES), list(NAMES)]
    assert [rows[n].value for n in NAMES] == [9, None, None]


@pytest.mark.usefixtures("pg")
async def test_without_asking_again_a_field_read_on_its_own_is_read_once(fake_llm, tmp_path):  # AC-71
    llm = fake_llm({"ExtractionDraft": [_draft(9, "Spills: 7 incidents")]})
    rows, _ = await run(llm, tmp_path, fields=[_field("spills")], checked_ask_again=False)
    assert llm.calls == ["ExtractionDraft"]
    assert rows["spills"].value == 9 and "does not contain the number 9" in rows["spills"].verifier_notes


def test_not_asking_again_makes_another_input_hash_only_when_it_is_set():
    assert "checked_ask_again" not in input_settings(Settings(evidence_reading="checked"))
    assert input_settings(Settings(evidence_reading="checked", checked_ask_again=False))["checked_ask_again"] is False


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

    same = {**standard_settings().model_dump(), "model": "gemini-helium", "reading": "passages"}
    with pytest.raises(ValidationError, match="must differ"):
        ProfileSettings(**same)
    ProfileSettings(**{**same, "second_model": False})
    ProfileSettings(**{**same, "reading": "checked"})


def small(value, quote, block=1, **more) -> dict:
    return {"values": [{"citations": [{"block": block, "quote": quote}], "raw_value_text": str(value), "value": value, **more}], "confidence": 0.9}


SMALL = {"spills": small(7, "Spills: 7 incidents", unit="incidents"), "fines": small(3, "Fines: 3 penalties"), "water": small(42, "Water: 42 ML", 2)}
BLOCKS = [DocumentChunk(chunk_id=f"c{n}", doc_id=f"d{n}", company_id="acme", doc_type="sustainability_report", text=text, char_start=0, char_end=len(text))
          for n, text in enumerate(("Spills: 7 incidents. Fines: 3 penalties.", "Water: 42 ML."), 1)]


def ask(client, fields=None):
    return extract_questions("Acme", [(f, BLOCKS) for f in fields or [_field(n) for n in NAMES]], client)


def test_the_schema_has_a_required_key_per_field_and_only_what_the_model_knows():  # given a list, Gemini stopped after one field
    choice = _field("status").model_copy(update={"data_type": FieldDataType.ENUM, "allowed_values": ["open", "closed"]})
    schema = answer_model([_field("spills"), choice]).model_json_schema()
    assert schema["$defs"]["Fields"]["required"] == ["spills", "status"]
    for part in schema["$defs"].values():
        assert part["required"] == list(part["properties"])
    text = json.dumps(schema)
    assert '"enum": ["open", "closed"]' in text
    assert not any(word in text for word in ("doc_id", "passage_id", "char_start", "minimum", "maximum", "default"))


async def test_the_block_number_names_document_and_passage(tmp_path):
    drafts, usage = await ask(_Scripted(tmp_path, [_response(json.dumps({"fields": SMALL}))]))
    assert {k: d.values[0].value for k, d in drafts.items()} == {"spills": 7, "fines": 3, "water": 42}
    assert [(c.doc_id, c.passage_id) for d in drafts.values() for c in d.values[0].citations] == [("d1", "c1"), ("d1", "c1"), ("d2", "c2")]
    assert (drafts["spills"].values[0].unit_text, drafts["spills"].values[0].raw_value_text) == ("incidents", "7")
    again, usage = await ask(_Scripted(tmp_path, []))  # from the disk cache
    assert usage.cached and again == drafts


async def test_an_answer_in_the_full_format_is_read_as_well(tmp_path):  # stand-in files are written in it
    drafts, _ = await ask(_Scripted(tmp_path, [_response(answers(**GOOD).model_dump_json())]))
    assert {k: (d.values[0].value, d.values[0].raw_value_text, d.confidence) for k, d in drafts.items()} == {
        k: (d.values[0].value, d.values[0].raw_value_text, d.confidence) for k, d in GOOD.items()}
    assert [d.values[0].citations[0].passage_id for d in drafts.values()] == ["c1", "c1", "c2"]  # found by the quote


async def test_a_text_and_a_choice_are_written_out_once(tmp_path):
    fields = [_field("policy").model_copy(update={"data_type": FieldDataType.STRING}), _field("reported").model_copy(update={"data_type": FieldDataType.BOOLEAN})]
    schema = answer_model(fields).model_json_schema()["$defs"]
    assert not {"raw_value_text", "unit"} & {*schema["TextValue"]["properties"], *schema["YesNoValue"]["properties"]}
    answer = {n: {"values": [{"citations": [{"block": 1, "quote": "Spills: 7 incidents"}], "value": v}], "confidence": 1}
              for n, v in (("policy", "7 incidents"), ("reported", True))}
    drafts, _ = await ask(_Scripted(tmp_path, [_response(json.dumps({"fields": answer}))]), fields)
    assert [d.values[0].raw_value_text for d in drafts.values()] == ["7 incidents", "Spills: 7 incidents"]


async def test_a_wrong_block_number_is_looked_up_by_the_quote(tmp_path):
    drafts, _ = await ask(_Scripted(tmp_path, [_response(json.dumps({"fields": {**SMALL, "water": small(42, "Water: 42 ML", 99)}}))]))
    assert drafts["water"].values[0].citations[0].passage_id == "c2"


async def test_one_bad_part_does_not_cost_the_shared_answer(tmp_path):
    fields = {"spills": small("seven", "Spills: 7 incidents"), "fines": small(3, "Fines: 3 penalties"), "water": {**SMALL["water"], "confidence": 7}}
    fields["fines"]["values"][0]["citations"].append({"quote": 5})
    drafts, usage = await ask(_Scripted(tmp_path, [_response(json.dumps({"fields": fields}))]))
    assert list(drafts) == ["fines", "water"]  # spills is no number: it is read on its own
    assert len(drafts["fines"].values[0].citations) == 1 and drafts["water"].confidence == 1
    assert (usage.attempts, usage.dropped_items) == (1, 1)


@pytest.mark.parametrize("raw, text, value", [
    ("94%", "Aligned 94%", 94), ("17,628", "Revenue 17,628, of it 29.5%", 17628), ("17.628", "Umsatz 17.628, davon 29,5 %", 17628),
    ("17,628", "Revenue 17,628", None), ("\u2014", "Aligned \u2014", None),
    ("3\u20135 %", "Share 3\u20135 %", None), ("2.5 in 2025", "Share 2.5 in 2025", None), ("42 2025", "Water 42 2025", None), ("12 345", "Revenue 12 345", 12345)])
async def test_a_number_given_only_as_printed_is_read_by_code(tmp_path, raw, text, value):  # Gemini left `value` out of whole answers
    answer = {"spills": {"values": [{"citations": [{"block": 1, "quote": text}], "raw_value_text": raw}], "confidence": 0.9}}
    drafts, _ = await extract_questions("Acme", [(_field("spills"), [BLOCKS[0].model_copy(update={"text": text})])],
                                        _Scripted(tmp_path, [_response(json.dumps({"fields": answer}))]))
    assert drafts["spills"].values[0].value == value


def test_a_reading_says_whose_answer_it_shows():
    from arp.extraction.confirmed_reading import Confirmed
    from arp.extraction.second_opinion import _settled
    from arp.platform.llm.base import LLMUsage

    first, second = LLMUsage(model="first"), LLMUsage(model="second")
    kept = _settled(Confirmed(_draft(9, "Spills: 7 incidents"), [], [first], [DOUBT]), _SPILLS, [], [], second)
    assert (kept.from_second, kept.second, kept.usages) == (False, second, [first, second])
    taken = _settled(Confirmed(_draft(7, "no such sentence"), [], [first], ["No quote"]), _SPILLS, [], [], second)
    assert taken.from_second and taken.doubts == []


async def run_with_second(fake_llm, tmp_path, second_answer, *, first=None, **settings):
    """The first model leaves `spills` with a number its quote does not hold, three times; the other two are right."""
    first = first or _draft(9, "Spills: 7 incidents")
    llm = fake_llm({"GroupDraft": [answers(**{**GOOD, "spills": first}), answers(spills=first), answers(spills=first)]})
    second = fake_llm({"GroupDraft": [second_answer] if second_answer else []})
    traces: dict = {}
    rows, result = await run(llm, tmp_path, verifier_llm=second, traces=traces, second_model="open", **settings)
    return rows, result, second, traces


@pytest.mark.usefixtures("pg")
async def test_the_second_model_reads_only_the_open_fields_and_never_the_first_answer(fake_llm, tmp_path):
    seven = _draft(7, "Spills: 7 incidents")
    rows, result, second, traces = await run_with_second(fake_llm, tmp_path, answers(spills=seven), first=ExtractionDraft(value=None, confidence=0.9))
    assert [asked(p) for p in second.prompts] == [["spills"]]
    assert "This is another reading" not in second.prompts[0]
    assert (rows["spills"].value, rows["spills"].grounded) == (7, True) and "Only the second model found this value." in rows["spills"].verifier_notes
    assert "check_failed" in rows["spills"].review_reasons
    assert [rows[n].value for n in NAMES] == [7, 3, 42]
    assert result.usage.input_tokens == 30  # two calls of the first model, one of the second
    assert traces["fields"]["spills"]["verifier"] is None  # its answer is the row's own, there is no verdict on another one


@pytest.mark.usefixtures("pg")
async def test_two_models_that_differ_leave_the_value_to_a_person_who_sees_both(fake_llm, tmp_path):
    rows, _, _, _ = await run_with_second(fake_llm, tmp_path, answers(spills=_draft(7, "Spills: 7 incidents")))
    assert rows["spills"].value == 9 and "check_failed" in rows["spills"].review_reasons
    assert DOUBT in rows["spills"].verifier_notes and "The second model read 7." in rows["spills"].verifier_notes


@pytest.mark.usefixtures("pg")
@pytest.mark.parametrize("second_answer", [None, answers()])
async def test_a_second_model_that_fails_or_leaves_the_field_out_changes_nothing(fake_llm, tmp_path, second_answer):
    rows, _, second, _ = await run_with_second(fake_llm, tmp_path, second_answer)
    assert len(second.calls) == 1
    assert rows["spills"].value == 9 and DOUBT in rows["spills"].verifier_notes and "second model" not in rows["spills"].verifier_notes


@pytest.mark.usefixtures("pg")
@pytest.mark.parametrize("settings", [{"llm_verifier_model": "same", "llm_model": "same"}, {"second_model": False}])
async def test_no_second_model_when_it_is_off_or_the_first_one_itself(fake_llm, tmp_path, settings):
    llm = fake_llm({"GroupDraft": [answers(**{**GOOD, "spills": _draft(9, "Spills: 7 incidents")})] * 3})
    second = fake_llm({})
    await run(llm, tmp_path, verifier_llm=second, **{"second_model": "open", **settings})
    assert second.calls == []


@pytest.mark.usefixtures("pg")
async def test_a_field_read_on_its_own_goes_to_the_second_model_on_its_own(fake_llm, tmp_path):
    bad = _draft(9, "Spills: 7 incidents")
    llm, second = fake_llm({"ExtractionDraft": [bad, bad, bad]}), fake_llm({"ExtractionDraft": [_draft(9, "Spills: 7 incidents")]})
    rows, _ = await run(llm, tmp_path, fields=[_field("spills")], verifier_llm=second, second_model="open", checked_read_together="single")
    assert second.calls == ["ExtractionDraft"]
    assert "The second model read 9." in rows["spills"].verifier_notes  # it agrees, but code cannot confirm it either


@pytest.mark.usefixtures("pg")
async def test_the_agreeing_second_answer_that_code_confirms_stands(fake_llm, tmp_path):
    rows, _, _, _ = await run_with_second(fake_llm, tmp_path, answers(spills=_SPILLS), first=_draft(7, "no such sentence"))
    assert (rows["spills"].value, rows["spills"].grounded) == (7, True) and "word for word" not in (rows["spills"].verifier_notes or "")


def test_open_is_a_choice_of_the_profile_and_checks_every_answer_with_another_reading():
    from arp.argus.profiles import ProfileSettings, step_overrides

    same = {"mode": "normal", "passages_per_field": 12, "batch_size": 0, "send_below_score": 0.6, "model": "gemini-helium", "ocr": "auto",
            "cost_limit_usd": 5, "reading": "checked", "second_model": "open"}
    with pytest.raises(ValidationError, match="must differ"):
        ProfileSettings(**same)
    settings = step_overrides(ProfileSettings(**{**same, "model": None})).apply(Settings())
    assert settings.second_model == "open" and not settings.has_second_model
    assert settings.model_copy(update={"evidence_reading": "passages"}).has_second_model
    assert input_settings(settings)["second_model"] == "open"


def test_large_numbers_that_differ_only_at_the_end_are_two_values():
    from arp.extraction.second_opinion import _values

    assert _values(_draft(44_017_123.0, "q")) != _values(_draft(44_017_124.0, "q"))
    assert _values(_draft(7, "q")) == _values(_draft(7.0, "q"))


async def test_a_number_says_its_row_and_whom_it_covers(fake_llm):  # AC-67
    said = {"citations": [{"block": 1, "quote": "Spills: 7 incidents"}], "value": 7, "period": None, "planned_period_end": None, "basis": None,
            "state": "found", "raw_value_text": "7", "unit": None, "row": "Spills", "covers": "part"}
    asked_for = answer_model([_field("spills")])
    llm = fake_llm({"GroupDraft": [asked_for.model_validate({"fields": {"spills": {"values": [said], "conflicting_sources": False, "confidence": 1}}})]})
    block = DocumentChunk(chunk_id="p", doc_id=_DOC.doc_id, company_id="c", doc_type=_DOC.doc_type, text="Spills: 7 incidents", char_start=0, char_end=19)
    drafts, _ = await extract_questions("C", [(_field("spills"), [block])], llm)
    value = drafts["spills"].values[0]
    assert (value.row_text, value.covers) == ("Spills", "part")
    assert not {"row_text", "covers"} & value.model_dump().keys()  # stored answers stay as they are
    schema = json.dumps(asked_for.model_json_schema())
    assert '"not stated"' in schema and "row_text" not in json.dumps(ExtractionDraft.model_json_schema())
