"""The loop after two readings of an object type: what is still open is asked again, on its page and of the right reader."""

import re

import pytest

from arp.extraction.object_reading import ObjectDraft
from arp.extraction.read_again import ReadAgain, Reply, Said
from arp.platform.llm.base import LLMUsage
from tests.test_object_types import GROSS, NET, _document, _fact, _gross, _object, _page, _reasons, _run, _schema, _spec
from tests.test_page_layout import _table, report  # noqa: F401 -- the fixture that prints a table into a PDF

pytestmark = pytest.mark.usefixtures("pg", "reads_passages")

SHARED = _spec("fc_avoided_t", unit="t", distinguish={"share": ["financed", "whole_project"]})
AVOIDED = "Avoided emissions of the wind park were 500 t in 2025"
WHY_FINANCED = "Figures are counted in proportion to our part of the financing"
WHY_WHOLE = "Figures are for all of the plant whoever paid for it"
IMPACT = _document([_page("Contents"), _page("Scope 1 emissions", AVOIDED, WHY_FINANCED, WHY_WHOLE)])


class _Readers:
    """Two readers with a first reading each, and `again(reader, question)` -> a Reply or None for every later question."""

    def __init__(self, first, second, again=lambda reader, question: None):
        self.readings, self.again, self.asked = {"ObjectReading": first, "ObjectSecondReading": second}, again, {"ReadAgain": [], "SecondReadAgain": []}

    async def complete_structured(self, *, output_model, prompt, **_):
        name = output_model.__name__
        if not issubclass(output_model, ReadAgain):
            return output_model(objects=self.readings[name]), LLMUsage(model=name)
        questions = re.findall(r"^\d+\. (.*)", prompt.split("\nQuestions:")[1].split("\n\nEvidence:")[0], re.M)
        self.asked[name] += questions
        replies = [r.model_copy(update={"point": i}) for i, q in enumerate(questions, 1) if (r := self.again(name, q))]
        return output_model(replies=replies), LLMUsage(model=name)


def _avoided(share=None, value=500, quote=AVOIDED, page=2):
    return _fact(value, quote, "fc_avoided_t", "t", 2025, page, **({"share": share} if share else {}))


def _wind(*facts) -> ObjectDraft:
    return _object(*facts, name="Wind park")


def _says(answer: str, because: str, **kw) -> Reply:
    return Reply(point=1, stated=True, distinctions=[Said(distinction="share", answer=answer, because=because)], **kw)


async def test_nothing_is_asked_again_when_both_readings_agree():
    llm = _Readers([_wind(_avoided("financed"))], [_wind(_avoided("financed"))])
    (row,) = await _run(llm, _schema(SHARED), IMPACT)
    assert _reasons(row) == [] and llm.asked == {"ReadAgain": [], "SecondReadAgain": []}


async def test_a_value_of_one_reading_is_asked_of_the_other_without_the_value():
    found = _says("financed", WHY_FINANCED, value=500, unit="t", page=2, quote=AVOIDED)
    llm = _Readers([_wind(_avoided("financed"))], [], lambda reader, question: found)
    (row,) = await _run(llm, _schema(SHARED), IMPACT)
    assert llm.asked == {"ReadAgain": [], "SecondReadAgain": ['fc_avoided_t of "Wind park" for 2025: which value does page 2 state?']}
    assert row.value == 500 and _reasons(row) == [] and "Both readings agree." in row.verifier_notes


async def test_a_value_the_other_reader_does_not_find_waits_for_a_person():
    (row,) = await _run(_Readers([_wind(_avoided("financed"))], []), _schema(SHARED), IMPACT)
    assert "unverified_list_item" in _reasons(row)


async def test_an_open_distinction_is_asked_of_the_reader_who_left_it_open():
    llm = _Readers([_wind(_avoided())], [_wind(_avoided("financed"))], lambda reader, question: _says("financed", WHY_FINANCED))
    (row,) = await _run(llm, _schema(SHARED), IMPACT)
    assert llm.asked == {"SecondReadAgain": [], "ReadAgain": [
        'fc_avoided_t of "Wind park" for 2025, the figure 500 t on page 2: share (financed or whole_project)?']}
    assert row.basis.endswith("share=financed") and _reasons(row) == []


@pytest.mark.parametrize("reply", [_says("financed", ""), _says("not said", ""), _says("half", WHY_FINANCED), None])
async def test_an_answer_without_its_words_or_outside_the_allowed_ones_counts_for_nothing(reply):
    llm = _Readers([_wind(_avoided())], [_wind(_avoided())], lambda reader, question: reply)
    (row,) = await _run(llm, _schema(SHARED), IMPACT)
    assert "check_failed" in _reasons(row) and "The report does not say: share." in row.verifier_notes


async def test_two_meanings_of_one_figure_are_one_question_with_both_reasons():
    def again(reader, question):
        return _says("financed", WHY_FINANCED) if reader == "ReadAgain" else _says("whole_project", WHY_WHOLE)

    llm = _Readers([_wind(_avoided("financed"))], [_wind(_avoided("whole_project"))], again)
    (row,) = await _run(llm, _schema(SHARED), IMPACT)
    assert [len(q) for q in llm.asked.values()] == [1, 1]
    assert row.basis == "object:emissions:wind-park" and "unverified_list_item" in _reasons(row)
    assert f'share is financed ("{WHY_FINANCED}") or whole_project ("{WHY_WHOLE}")' in row.verifier_notes
    assert "does not say" not in row.verifier_notes


async def test_a_reader_who_corrects_the_meaning_settles_the_question():
    llm = _Readers([_wind(_avoided("financed"))], [_wind(_avoided("whole_project"))], lambda reader, question: _says("financed", WHY_FINANCED))
    (row,) = await _run(llm, _schema(SHARED), IMPACT)
    assert row.basis.endswith("share=financed") and _reasons(row) == []


async def test_two_different_values_are_asked_of_both_readers():
    right = Reply(point=1, stated=True, value=61.3, unit="Mt CO2e", page=2, quote=GROSS)
    emissions = _spec("fc_scope1_t", unit="tCO2e")
    llm = _Readers([_object(_gross())], [_object(_gross(55.0, NET))], lambda reader, question: right)
    (row,) = await _run(llm, _schema(emissions))
    assert [len(q) for q in llm.asked.values()] == [1, 1]
    assert (row.value, _reasons(row), row.alternatives) == (61.3, [], [])


async def test_the_same_number_again_keeps_the_fact_that_was_read_with_its_table():
    again = Reply(point=1, stated=True, value="500", page=2, quote="500")  # no unit this time
    llm = _Readers([_wind(_avoided("financed"), _avoided("financed", 600))], [_wind(_avoided("financed"))], lambda reader, question: again)
    (row, *_) = await _run(llm, _schema(SHARED), IMPACT)
    assert (row.value, row.canonical_unit) == (500, "t")


async def test_a_failing_question_leaves_the_value_open():
    def again(reader, question):
        raise RuntimeError("provider error")

    (row,) = await _run(_Readers([_wind(_avoided("financed"))], [], again), _schema(SHARED), IMPACT)
    assert row.value == 500 and "unverified_list_item" in _reasons(row)


async def test_what_one_reader_answers_counts_when_the_page_says_the_same():
    page = _document([_page("Contents"), _page("Scope 1 emissions", AVOIDED, "All figures are attributed to the green bonds")])
    llm = _Readers([_wind(_avoided())], [_wind(_avoided("financed"))])
    (row,) = await _run(llm, _schema(SHARED), page.model_copy(update={"local_path": None}))
    assert "unverified_list_item" in _reasons(row)  # no layout, no words of the page to compare with


async def test_equal_row_names_in_two_tables_are_two_facts():
    group, daughter = "Green buildings of the parent 700 t", "Green buildings of the subsidiary 90 t"
    pages = _document([_page("Contents"), _page("Scope 1 emissions", group), _page("Scope 1 emissions", daughter)])
    facts = _object(_avoided("financed", 700, group), _avoided("financed", 90, daughter, page=3), name="Green buildings")
    rows = await _run(_Readers([facts], [facts]), _schema(SHARED), pages)
    assert [(r.object_name, r.value, _reasons(r)) for r in rows] == [("Green buildings", 700, []), ("Green buildings (page 3)", 90, [])]
