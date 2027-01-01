"""`evidence_reading` "checked": what the model reads first, when it is asked again, and that no second model runs."""

import numpy as np
import pytest

from arp.config import Settings
from arp.extraction import checked_evidence as ce
from arp.extraction import confirmed_reading
from arp.extraction.confirmed_reading import _unfounded_no, read_until_confirmed
from arp.extraction.extractor_agent import ExtractionDraft, PeriodValue
from arp.extraction.field_graph import extract_one_field
from arp.extraction.number_checks import Checked
from arp.extraction.pipeline import input_settings
from arp.extraction.printed_numbers import PrintedNumber
from arp.extraction.surroundings import UNNAMED
from arp.platform.llm.base import LLMUsage
from arp.schemas.common import Citation, DocType, DocumentChunk, SourceDocument
from arp.schemas.datapoints import CheckConfig, FieldDataType, FieldDefinition

WANTED = "The board of directors oversees the climate strategy of the company twice in every year."
FILLER = "Our colleagues in many countries enjoyed a cheerful summer party with music and with cake. "
TEXT = FILLER * 300 + WANTED + " " + FILLER * 300 + "Scope 1 emissions were 1,200 tCO2e in 2025, and 1,350 tCO2e in 2024."
DOC = SourceDocument(company_id="c", doc_type=DocType.SUSTAINABILITY_REPORT, title="ESG", full_text=TEXT)
SCOPE1 = FieldDefinition(field_id="scope1", name="Scope 1 emissions", description="Gross.", data_type=FieldDataType.NUMBER,
                         unit="tCO2e", extraction_instructions="Group total.", seed_keywords=["Scope 1"])
BOARD = FieldDefinition(field_id="board", name="Climate oversight", description="Who oversees climate.", data_type=FieldDataType.STRING,
                        extraction_instructions="Quote it.", seed_keywords=["board", "climate strategy"])


def passage(start: int, end: int, name: str = "p") -> DocumentChunk:
    return DocumentChunk(chunk_id=name, doc_id=DOC.doc_id, company_id="c", doc_type=DOC.doc_type, text=TEXT[start:end], char_start=start, char_end=end)


END = passage(len(TEXT) - 80, len(TEXT), "end")


def answer(value: float | None, quote: str = "") -> ExtractionDraft:
    if value is None:
        return ExtractionDraft(confidence=0.9)
    return ExtractionDraft(confidence=0.9, values=[PeriodValue(value=value, raw_value_text=str(value), citations=[
        Citation(doc_id=DOC.doc_id, doc_type=DOC.doc_type, quote=quote)])])


GOOD = answer(1200, "Scope 1 emissions were 1,200 tCO2e in 2025")


async def read(answers: list[ExtractionDraft], rest=(), field=SCOPE1):
    asked = []

    async def model(question, evidence):
        asked.append((question.extraction_instructions, [c.chunk_id for c in evidence]))
        return answers[len(asked) - 1], LLMUsage()

    return await read_until_confirmed(field, [END], list(rest), {DOC.doc_id: DOC}, 0.92, model), asked


async def test_a_confirmed_answer_ends_the_reading():
    done, asked = await read([GOOD], rest=[passage(0, 500)])
    assert (len(asked), done.doubts) == (1, [])


async def test_a_quote_without_the_number_goes_back_with_the_reason_and_the_rest():
    done, asked = await read([answer(999, "Scope 1 emissions were 1,200 tCO2e"), GOOD], rest=[passage(0, 500)])
    assert "does not contain the number 999" in asked[1][0]
    assert asked[1][1] == ["end", "p"]
    assert (done.draft, done.doubts, len(done.usages)) == (GOOD, [], 2)


async def test_an_answer_code_cannot_confirm_is_asked_for_three_times_and_keeps_its_doubt():
    done, asked = await read([answer(1200, "a quote the report does not hold")] * 3)
    assert len(asked) == 3
    assert "word for word" in done.doubts[0]


async def test_a_doubted_value_the_model_withdraws_is_kept_for_a_person():
    doubted = answer(999, "Scope 1 emissions were 1,200 tCO2e")
    done, asked = await read([doubted, answer(None)], rest=[passage(0, 500)])
    assert (len(asked), done.draft, len(done.usages)) == (2, doubted, 2)
    assert "does not contain the number 999" in done.doubts[0] and "gave no value when it was asked again" in done.doubts[1]


@pytest.fixture
def around(monkeypatch):
    """What the page says against a value, by value."""
    against: dict[float, list[str]] = {}
    monkeypatch.setattr(confirmed_reading, "surrounding_doubts", lambda _field, value, *_, **__: list(against.get(value, [])))
    return against


NOW, BEFORE = answer(1200, "Scope 1 emissions were 1,200 tCO2e"), answer(1350, "1,350 tCO2e in 2024")


async def test_another_number_replaces_the_first_only_when_it_is_better_founded(around):  # AC-65
    around |= {1200: ["may be a part"], 1350: ["may be a target"]}
    done, asked = await read([NOW, BEFORE])
    assert (len(asked), done.draft) == (2, NOW)
    assert done.doubts == ["may be a part", "Asked again, the model answered 1350.0, which is no better founded."]
    around[1350] = [f"{UNNAMED} 1,350 name what is asked for."]
    done, _ = await read([NOW, BEFORE])
    assert (done.draft, done.doubts) == (BEFORE, around[1350])


async def test_a_number_that_stands_in_its_quote_is_better_founded_than_one_that_does_not(around):  # AC-65
    around[1200] = ["may be a part", "may be a target"]
    done, _ = await read([answer(999, "Scope 1 emissions were 1,200 tCO2e"), NOW, NOW])
    assert done.draft == NOW


async def test_a_row_in_other_words_alone_is_not_asked_again(around):  # AC-64
    around[1200] = [f"{UNNAMED} 1,200 name what is asked for."]
    done, asked = await read([NOW], rest=[passage(0, 500)])
    assert (len(asked), done.doubts) == (1, around[1200])


@pytest.mark.parametrize(("schema", "covers", "doubted"), [
    ({}, "part", True), ({}, "company", False), ({}, "not stated", False), ({"whose": "company"}, "part", True), ({"whose": "either"}, "part", False),
    ({"description": "Of one segment."}, "part", False), ({"object_type": "plant"}, "part", False),
    ({"object_type": "plant", "whose": "company"}, "part", True)])
def test_an_answer_for_a_part_of_the_company_is_doubted(around, schema, covers, doubted):  # AC-66
    draft = NOW.model_copy(update={"values": [NOW.values[0].model_copy(update={"covers": covers})]})
    found = list(confirmed_reading.doubts_about(SCOPE1.model_copy(update=schema), draft, [END], {DOC.doc_id: DOC}, 0.92))
    assert any("covers a part of the company" in d for d in found) is doubted


async def test_a_limit_of_the_field_is_no_reason_here():  # the rules of the schema are checked once, by `second_reading.py`
    share = SCOPE1.model_copy(update={"data_type": FieldDataType.PERCENTAGE, "unit": "%", "check_config": CheckConfig(max_value=100)})
    done, asked = await read([GOOD], field=share)
    assert (len(asked), [d for d in done.doubts if "outside" in d]) == (1, [])


async def test_not_disclosed_stands_after_the_second_package():
    _, asked = await read([answer(None), answer(None)], rest=[passage(0, 500)])
    assert len(asked) == 2
    _, asked = await read([answer(None)])
    assert len(asked) == 1


async def test_an_excluded_word_in_the_quote_is_a_doubt():
    done, _ = await read([GOOD] * 3, field=SCOPE1.model_copy(update={"exclusion_keywords": ["emissions were"]}))
    assert "rules out" in done.doubts[0]


YES_NO = BOARD.model_copy(update={"data_type": FieldDataType.BOOLEAN, "name": "Scope 1 emissions fell"})
FELL = "Scope 1 emissions were 1,200 tCO2e in 2025, and 1,350 tCO2e in 2024"


async def test_a_no_whose_quote_denies_nothing_is_read_once_more():  # AC-60
    done, asked = await read([answer(False, FELL), answer(True, FELL)], field=YES_NO)
    assert "no quote for it denies anything" in asked[1][0]
    assert (len(asked), done.draft.values[0].value, done.doubts) == (2, True, [])


async def test_a_no_the_model_repeats_stands():  # AC-60: two figures can say no without the word
    done, asked = await read([answer(False, FELL)] * 2, field=YES_NO)
    assert (len(asked), done.draft.values[0].value, done.doubts) == (2, False, [])


@pytest.mark.parametrize(("said", "quote", "doubts"), [
    (False, "The company does not report its Scope 1 emissions", 0), (False, "Not only Scope 1 emissions fell", 1), (True, FELL, 0)])
def test_a_no_with_a_denial_and_a_yes_are_not_doubted_for_it(said, quote, doubts):  # AC-61
    assert len(list(_unfounded_no(YES_NO, answer(said, quote)))) == doubts


def test_a_text_field_reads_its_best_sentence_first_and_whole_passages_later(monkeypatch):
    monkeypatch.setattr(ce, "embed_texts", lambda texts: np.ones((len(texts), 4), dtype=np.float32))
    ce._VECTORS.clear()
    at = TEXT.index(WANTED)
    passages = [passage(0, 3500, "a"), passage(at - 1500, at + 2000, "b"), *(passage(i * 3500, (i + 1) * 3500, f"c{i}") for i in range(1, 7))]
    found = ce.checked_evidence(BOARD, passages, [DOC], 2025)
    ce._VECTORS.clear()
    assert any(WANTED in c.text for c in found.first)
    assert ce.SENTENCE_CHARS <= sum(len(c.text) for c in found.first) < ce.SENTENCE_CHARS + 1200
    assert all(c.text == TEXT[c.char_start:c.char_end] for c in found.first)
    assert found.rest == passages


def test_a_report_without_pages_shows_the_rows_of_its_tables_and_its_best_sentences(monkeypatch):  # AC-72
    monkeypatch.setattr(ce, "embed_texts", lambda texts: np.ones((len(texts), 4), dtype=np.float32))
    ce._VECTORS.clear()
    table = "Emissions | 2025 |  | 2024 | \nScope 1 (tCO2e) | 1,200 |  | 1,350 | \nScope 2 (tCO2e) | 900 |  | 950 | \n"
    doc = DOC.model_copy(update={"full_text": FILLER * 60 + "\n" + table + FILLER * 60})
    words = DocumentChunk(chunk_id="p", doc_id=doc.doc_id, company_id="c", doc_type=doc.doc_type, text=doc.full_text[:2000], char_start=0, char_end=2000)
    found = ce.checked_evidence(SCOPE1, [words], [doc], 2025)
    ce._VECTORS.clear()
    best = found.first[0]
    assert "number 1,200 | row Scope 1 (tCO2e) | column 2025 | year 2025" in best.unit_note
    assert "Scope 1 (tCO2e) | 1,200" in best.text and best.text == doc.full_text[best.char_start:best.char_end]
    assert best.page is None
    assert any(c.chunk_id.startswith("text:") for c in found.first)
    assert found.rest[-1] == words


def test_the_second_model_is_off_only_where_code_confirms():
    assert Settings(evidence_reading="passages").has_second_model
    assert not Settings(evidence_reading="checked").has_second_model
    assert Settings(evidence_reading="checked", second_model=True).has_second_model
    assert not Settings(second_model=False).has_second_model
    assert not {"second_model", "evidence_reading"} & input_settings(Settings(evidence_reading="passages")).keys()  # existing hashes stay


@pytest.mark.usefixtures("pg")
@pytest.mark.parametrize(("second", "calls"), [(None, ["ExtractionDraft"]), (True, ["ExtractionDraft", "VerifierOutput"])])
async def test_a_run_asks_the_second_model_only_when_it_is_switched_on(fake_llm, second, calls):
    from arp.extraction.verifier_agent import VerifierOutput

    llm = fake_llm({"ExtractionDraft": [GOOD], "VerifierOutput": [VerifierOutput(agrees=True, confidence=0.8, notes="ok")]})
    rows, _, _ = await extract_one_field(
        "Acme", SCOPE1, documents=[DOC], documents_by_id={DOC.doc_id: DOC}, llm=llm, verifier_llm=llm,
        settings=Settings(evidence_reading="checked", second_model=second, hybrid_retrieval_enabled=False),
        fuzzy_threshold=0.9, confidence_review_threshold=0.6, planned_periods=["2025-12-31"])
    assert llm.calls == calls
    assert (rows[0].value, rows[0].grounded, rows[0].verifier_confidence) == (1200, True, 0.8 if second else None)


@pytest.mark.parametrize("space", [" ", "\u00a0", "\u202f"])
def test_a_number_with_a_space_between_thousands_is_found_in_the_text(space):
    text = f"Scope 1 (tCO2e) 2024 11{space}345 2025 71{space}234 Total"
    doc = SourceDocument(company_id="c", doc_type=DocType.SUSTAINABILITY_REPORT, title="DEU", full_text=text, page_breaks=[0])
    number = PrintedNumber(value=71234, text="71 234", page=1, near="Scope 1", left="Scope 1", above="", below="", right="", column="", headings=(),
                           year=2025, place=1)
    row = ce._row(Checked(number, 1.0), doc)
    assert row is not None and row.chunk_id.endswith(f":{text.index('71')}")
