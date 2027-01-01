"""Questions of a formula rule to the report (spec rule-formulas, slice 3): when the model is asked, and what counts as an answer."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from pydantic import ValidationError
from typer.testing import CliRunner

from arp.checks.runner import CheckContext, check_record
from arp.cli.golden_set import golden_set_app
from arp.config import Settings
from arp.extraction import rule_questions
from arp.extraction.pipeline import _extract_company
from arp.extraction.rule_questions import RuleAnswer, answer_questions
from arp.golden_set.rule_questions import QuestionCase
from arp.ingestion.registry import DocumentSourceRegistry
from arp.platform.llm.base import LLMUsage
from arp.schemas.common import CompanyRef, DocType, DocumentChunk, PeriodPlan, SourceDocument
from tests.postgres_helpers import pg_dsn  # noqa: F401  (the pg fixture of the pipeline tests)
from tests.test_computed_fields import _settings
from tests.test_extraction_pipeline import _FixedDocSource
from tests.test_rule_formulas import _row, _schema, _tree

CASES = Path(__file__).parent / "golden" / "rule_questions" / "cases.jsonl"
FIRM = "Is it firm?"
QUOTE = "The coal exit is a firm commitment of the board."
B = _row("b", 5)


def _report(doc_id="d1", text=f"Page one.\n{QUOTE}\n", current="2024-12-31", **kw) -> SourceDocument:
    return SourceDocument(doc_id=doc_id, company_id="c1", doc_type=DocType.ANNUAL_REPORT, title=f"Report {doc_id}", full_text=text, page_breaks=[0, 10],
                          period_plan=PeriodPlan(current=current), **kw)


@pytest.fixture
def read(monkeypatch) -> list[list[str]]:
    """Every report is one passage; holds the documents each question was searched in."""
    searched: list[list[str]] = []

    def passages(documents, question, keywords, settings):
        searched.append([d.doc_id for d in documents])
        return [DocumentChunk(chunk_id=f"p-{d.doc_id}", doc_id=d.doc_id, company_id="c1", doc_type=d.doc_type, text=d.full_text, char_start=0, char_end=len(d.full_text))
                for d in documents]

    monkeypatch.setattr(rule_questions, "document_evidence", passages)
    return searched


async def _checked(schema, rows, llm, documents):
    ctx = CheckContext(company=CompanyRef(company_id="c1", name="A"), issuer_key="k", schema=schema, documents_by_id={}, record_fields=rows)
    usages = await answer_questions(ctx, documents, llm, Settings(), asyncio.Semaphore(4))
    assert len(usages) <= len(llm.calls)
    return [c for row in await check_record(schema, rows, ctx) for c in row.checks if c.check_id.startswith("rule.")]


async def _one(fake_llm, formula: str, *said, rows=(B,), documents=None, only_if=None):
    """The stored check of a rule with `formula` on `b`, and how often the model was asked."""
    schema = _schema(test=_tree(formula), only_if=only_if and _tree(only_if))
    llm = fake_llm({"RuleAnswer": list(said)})
    return (await _checked(schema, list(rows), llm, [_report()] if documents is None else documents))[0], len(llm.calls)


YES, NO = RuleAnswer(answer="yes", quote=QUOTE), RuleAnswer(answer="no", quote=QUOTE)


async def test_a_yes_keeps_the_rule_and_is_stored_with_its_place(fake_llm, read):  # AC-61
    web = "https://example.org/report.pdf"
    check, _ = await _one(fake_llm, f'answer("{FIRM}")', YES, documents=[_report(source_url=web)])
    assert (check.outcome, check.detail) == ("pass", "")
    assert check.model_dump()["answers"] == [{"question": FIRM, "answer": "yes", "quote": QUOTE, "page": 2, "document": "Report d1", "src": web}]


async def test_a_no_breaks_it(fake_llm, read):  # AC-62
    check, _ = await _one(fake_llm, f'answer("{FIRM}")', NO)
    assert (check.outcome, check.severity) == ("fail", "warn")
    assert check.detail == f"The report says yes to “{FIRM}”. Failed. Found “{FIRM}” = no (p. 2)."


@pytest.mark.parametrize("said, documents", [
    (RuleAnswer(answer="yes", quote="The coal exit is certain."), None),  # AC-63
    (RuleAnswer(answer="yes", quote=" "), None),
    (RuleAnswer(answer="unclear", quote=QUOTE), None),
    (YES, []),
])
async def test_without_a_quote_from_a_passage_there_is_no_answer(fake_llm, read, said, documents):
    check, _ = await _one(fake_llm, f'answer("{FIRM}")', said, documents=documents)
    assert (check.outcome, check.reason) == ("not_applicable", "missing")
    assert check.detail == f"Not checked. Not found: an answer to “{FIRM}”."
    assert "answers" not in check.model_dump()


@pytest.mark.parametrize("quote, counts", [
    ("We have not committed to phase out coal-fired power generation in all our markets by the end of 2030 under current policies.", True),
    ("we have not committed to phase out  coal\u2010fired power generation", True),  # spaces, line breaks, dashes and case may differ
    ("We have committed to phase out coal-fired power generation in all our markets by the end of 2030 under current policies.", False),
    ("policies", False),
    ("able to say more", False),  # the report says "unable"
])
async def test_a_quote_counts_only_word_for_word(fake_llm, read, quote, counts):  # AC-63b
    text = ("Page one.\nWe have not committed to phase out\ncoal-fired power generation in all our markets by the end of 2030 under current policies. "
            "We are unable to say more.")
    check, _ = await _one(fake_llm, f'answer("{FIRM}")', RuleAnswer(answer="yes", quote=quote), documents=[_report(text=text)])
    assert check.outcome == ("pass" if counts else "not_applicable")
    assert check.detail == ("" if counts else f"Not checked. Not found: an answer to “{FIRM}”.")


async def test_a_failed_call_leaves_the_rule_unchecked(fake_llm, read):
    check, asked = await _one(fake_llm, f'answer("{FIRM}")')  # the stand-in raises: it has no answer
    assert (check.outcome, check.reason, asked) == ("not_applicable", "missing", 1)


@pytest.mark.parametrize("formula, only_if, said, outcome, asked", [
    ('[Green capex] > 1 or answer("Is it firm?")', None, [], "pass", 0),  # AC-64
    ('[Green capex] > 9 and answer("Is it firm?")', None, [], "fail", 0),
    ('[Green capex] > 9 or answer("Is it firm?")', None, [YES], "pass", 1),
    ('answer("Is it firm?") and [Taxonomy-aligned capex] > 1', None, [NO], "fail", 1),  # a no settles it, although T is missing
    ('answer("Is it firm?") = [Claims progress]', None, [], "not_applicable", 0),  # no answer could settle it
    ('answer("Is it firm?")', "[Claims progress]", [], "not_applicable", 0),
    ('answer("Is it firm?") or answer("Is it funded?")', None, [YES], "pass", 1),
    ('answer("Is it firm?") or answer("Is it funded?")', None, [NO, YES], "pass", 2),
    ('answer("Is it firm?")', 'answer("Is it promised?")', [NO], "not_applicable", 1),
    ('([Green capex] > 9 and answer("Is it firm?")) or answer("Is it funded?")', None, [YES], "pass", 1),  # only the second one counts
])
async def test_the_report_is_asked_only_when_the_result_depends_on_it(fake_llm, read, formula, only_if, said, outcome, asked):
    check, calls = await _one(fake_llm, formula, *said, only_if=only_if)
    assert (check.outcome, calls) == (outcome, asked)


async def test_the_question_is_about_the_period_of_the_row(fake_llm, read):
    schema, llm = _schema(test=_tree(f'answer("{FIRM}")')), fake_llm({"RuleAnswer": [YES, NO]})
    checks = await _checked(schema, [B, _row("b", 4, period_end="2023-12-31")], llm, [_report()])
    assert sorted(c.outcome for c in checks) == ["fail", "pass"]
    assert sorted(line for p in llm.prompts for line in p.splitlines() if line.startswith("Period")) == [
        "Period: the one that ends on 2023-12-31", "Period: the one that ends on 2024-12-31"]


async def test_one_question_for_every_rule_of_a_period(fake_llm, read):  # AC-65
    schema = _schema(test=_tree(f'answer("{FIRM}")'))
    second = {"rule_id": "r2", "kind": "formula", "test": _tree(f'[Scope 1] > 1 and answer("{FIRM}")')}
    schema = schema.model_validate({**schema.model_dump(), "fields": [{**f.model_dump(), "rules": [second]} if f.field_id == "s1" else f.model_dump() for f in schema.fields]})
    rows = [B, _row("s1", 5, unit="tCO2e"), _row("b", 4, period="2023-12-31")]
    llm = fake_llm({"RuleAnswer": [YES, YES]})
    checks = await _checked(schema, rows, llm, [_report()])
    assert [c.outcome for c in checks] == ["pass"] * 3 and len(llm.calls) == 2  # once for 2024, once for 2023


@pytest.mark.parametrize("period, searched", [("2024-12-31", ["d1", "d3"]), ("2020-12-31", ["d1", "d2", "d3"]), (None, ["d1", "d2", "d3"])])
async def test_the_documents_that_report_the_period_are_searched(fake_llm, read, period, searched):
    later = _report("d3", current="2025-12-31")
    later.period_plan.comparatives = ["2024-12-31"]
    await _one(fake_llm, f'answer("{FIRM}")', YES, rows=[_row("b", 5, period=period)], documents=[_report("d1"), _report("d2", current="2023-12-31"), later])
    assert read == [searched]


@pytest.mark.parametrize("test, message", [
    (" and ".join(f'answer("q{n}")' for n in range(4)), "A rule can ask at most 3 questions."),
    (f'answer("{"q" * 301}")', "A question has at most 300 characters."),
])
def test_a_rule_asks_little(test, message):
    with pytest.raises(ValueError, match=message):
        _tree(test)


def test_the_questions_of_the_condition_count_too():
    two = lambda a, b: _tree(f'answer("{a}") and answer("{b}")')  # noqa: E731
    _schema(test=two("a", "b"), only_if=two("b", "c"))
    with pytest.raises(ValidationError, match="A rule can ask at most 3 questions."):
        _schema(test=two("a", "b"), only_if=two("c", "d"))


def test_a_question_waits_until_after_extraction():  # AC-67
    schema = _schema(test=_tree(f'answer("{FIRM}")')).model_dump()
    schema["fields"][0]["during_extraction"] = ["rule:r1"]
    with pytest.raises(ValidationError, match="A rule with a question to the report applies after extraction."):
        type(_schema()).model_validate(schema)


@pytest.mark.usefixtures("pg")
async def test_a_run_finds_the_passage_and_pays_for_the_answer(tmp_path, monkeypatch, fake_llm):
    schema = _schema(test=_tree('answer("Is the coal exit a firm commitment?")'))
    schema = schema.model_copy(update={"fields": schema.fields[:1]})

    async def reads(company_name, field, **_):
        return [B], False, []

    monkeypatch.setattr("arp.extraction.pipeline.extract_one_field", reads)
    llm = fake_llm({"RuleAnswer": [YES]})
    result = await _extract_company(
        CompanyRef(company_id="c1", name="Acme"), schema, registry=DocumentSourceRegistry([_FixedDocSource([_report(sha256="s1")])]), llm=llm,
        settings=_settings(tmp_path), qualities={}, run_id="r1")
    (check,) = [c for c in result.record.fields[0].checks if c.check_id == "rule.r1"]
    assert (check.outcome, check.answers[0].page, result.usage.input_tokens) == ("pass", 2, 10)
    assert QUOTE in llm.prompts[0]


@pytest.mark.usefixtures("pg")
@pytest.mark.parametrize("mistake, code", [(None, 0), (("unclear", "yes"), 0), (("no", "yes"), 1), (("yes", "unclear"), 1)])
def test_the_golden_cases_are_counted(monkeypatch, mistake, code):  # AC-68, with a stand-in for the model
    cases = [QuestionCase.model_validate_json(line) for line in CASES.read_text().splitlines()]
    assert len(cases) >= 20 and {c.answer for c in cases} == {"yes", "no", "unclear"}
    label = {c.question: c.answer for c in cases}
    once = [mistake] * (1 if mistake and mistake[1] == "yes" else 9)

    class Model:
        async def complete_structured(self, *, system, prompt, output_model):
            answer = label[prompt.split("Question: ")[1].split("\n")[0]]
            if once and once[0] and answer == once[0][0]:
                answer = once.pop()[1]
            passage = prompt.split("Passages:\n")[1].split("]\n", 1)[1]
            return output_model(answer=answer, quote=next(line for line in passage.splitlines()[1:] if len(line.split()) > 2)), LLMUsage()

    monkeypatch.setattr("arp.cli.golden_set.build_llm_client", lambda settings: Model())
    result = CliRunner().invoke(golden_set_app, ["rule-questions", "--cases", str(CASES), "--min-correct", "0.9"])
    assert result.exit_code == code, result.output
    assert result.output.count("[FAIL]") == (0 if mistake is None else 1 if mistake[1] == "yes" else 9)
