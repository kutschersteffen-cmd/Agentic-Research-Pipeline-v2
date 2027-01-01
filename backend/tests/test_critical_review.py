"""The critical review (spec critical-review): one look across all values of a company, after the code checks and before the release."""

from __future__ import annotations

import pytest

from arp.argus.profiles import ProfileSettings, app_settings, run_params
from arp.config import Settings
from arp.extraction import critical_review
from arp.extraction.critical_review import CriticalReview, ReviewFinding
from arp.extraction.pipeline import _extract_company
from arp.ingestion.registry import DocumentSourceRegistry
from arp.review.context import _doubt_evidence
from arp.schemas.common import Citation, CompanyRef, DocType, SourceDocument
from arp.schemas.datapoints import CheckOutcome, CheckResult, ExtractedField, Severity
from tests.postgres_helpers import pg_dsn  # noqa: F401  (the pg fixture)
from tests.test_computed_fields import _field, _schema, _settings
from tests.test_doc_routing import _doc, _run_docs, _script
from tests.test_extraction_pipeline import _FixedDocSource

TEXT = "Report of the year.\nEligible portfolio 7,000 million, of which allocated 900 million.\n"
QUOTE = "Eligible portfolio 7,000 million, of which allocated 900 million."
DETAIL = f'Critical review: The eligible amount, not the allocated one. Report 2024, page 2: "{QUOTE}" Proposed: 900.'

pytestmark = pytest.mark.usefixtures("pg")


def _wrong(ids=("v0",), quote=QUOTE, kind="value_wrong", what="The eligible amount, not the allocated one.") -> ReviewFinding:
    return ReviewFinding(ids=list(ids), what_is_wrong=what, quote=quote, should_be="900", definition_words="allocated", kind=kind)


def _row(fid: str, value: float | None = 7000.0) -> ExtractedField:
    quote = [Citation(doc_id="d1", doc_type=DocType.ANNUAL_REPORT, quote="Eligible portfolio 7,000 million", grounded=True, page=2)] if value is not None else []
    return ExtractedField(field_id=fid, field_name=fid, value=value, confidence=0.97, grounded=value is not None, citations=quote, unit="million", period_end="2024-12-31")


async def _run(tmp_path, monkeypatch, llm, *, on=True, text=TEXT, rows=None, company="c1", **settings):
    """The rows of a run of the fields A and B on one report, and the run's token count."""
    schema, quality = _schema(_field("A"), _field("B"))
    monkeypatch.setattr("arp.extraction.pipeline.extract_one_field", _reads(rows or {"A": _row("A"), "B": _row("B")}))
    monkeypatch.setattr("arp.checks.runner.LAYERS", {n: [] for n in range(1, 6)})
    report = SourceDocument(doc_id="d1", company_id=company, doc_type=DocType.ANNUAL_REPORT, title="Report 2024", full_text=text, page_breaks=[0, 20], sha256="s1")
    result = await _extract_company(
        CompanyRef(company_id=company, name="Acme"), schema, registry=DocumentSourceRegistry([_FixedDocSource([report])]), llm=None, verifier_llm=llm,
        settings=_settings(tmp_path).model_copy(update={"critical_review": on, **settings}), qualities=quality, run_id="r1")
    return {f.field_id: f for f in result.record.fields}, result


def _reads(rows):
    async def read(company_name, field, **_):
        return [rows[field.field_id]], False, []

    return read


def _mine(row) -> dict[str, CheckResult]:
    return {c.check_id: c for c in row.checks if c.check_id.startswith("critical_review")}


async def test_off_by_default_no_call_and_no_check(tmp_path, monkeypatch, fake_llm):  # AC-1
    assert Settings().critical_review is False
    llm = fake_llm({})
    rows, _ = await _run(tmp_path, monkeypatch, llm, on=False)
    assert llm.calls == [] and not _mine(rows["A"])
    assert (rows["A"].route, rows["A"].route_reasons) == ("auto_accept", [])


async def test_a_wrong_value_waits_for_a_person_unchanged(tmp_path, monkeypatch, fake_llm):  # AC-2, AC-6
    rows, result = await _run(tmp_path, monkeypatch, fake_llm({"CriticalReview": [CriticalReview(findings=[_wrong()])]}))
    held, other = rows["A"], rows["B"]
    assert (held.route, held.route_reasons) == ("review", ["check_failed", "check:critical_review"])
    check = _mine(held)["critical_review"]
    assert (check.outcome, check.severity, check.detail) == (CheckOutcome.FAIL, Severity.WARN, DETAIL)
    assert [(c.doc_id, c.page, c.quote) for c in check.citations] == [("d1", 2, QUOTE)]
    (shown,) = _doubt_evidence(held.model_dump(mode="json"), [], None)  # the Review page opens the report there
    assert (shown["doubt"], shown["page"], shown["quote"], shown["company_id"]) == (True, 2, QUOTE, "c1")
    assert (held.value, held.unit, held.period_end, held.review_reasons, held.verifier_notes) == (7000.0, "million", "2024-12-31", ["check_failed"], None)
    assert (other.route, _mine(other)["critical_review"].outcome) == ("auto_accept", CheckOutcome.PASS)
    assert result.usage.input_tokens == 10


async def test_an_open_schema_is_a_note_and_holds_nothing_back(tmp_path, monkeypatch, fake_llm):  # AC-3
    rows, _ = await _run(tmp_path, monkeypatch, fake_llm({"CriticalReview": [CriticalReview(findings=[_wrong(kind="schema_open")])]}))
    mine = _mine(rows["A"])
    assert rows["A"].route == "auto_accept" and mine["critical_review"].outcome == CheckOutcome.PASS
    assert (mine["critical_review.schema"].severity, mine["critical_review.schema"].detail) == (Severity.INFO, DETAIL)


@pytest.mark.parametrize("finding, held", [
    (_wrong(quote="Nothing in the report says this at all."), False),  # AC-4
    (_wrong(quote=""), False),
    (_wrong(ids=("v9", "v0")), True),  # AC-5
])
async def test_only_a_quote_of_the_report_and_a_known_value_count(tmp_path, monkeypatch, fake_llm, finding, held):
    rows, _ = await _run(tmp_path, monkeypatch, fake_llm({"CriticalReview": [CriticalReview(findings=[finding])]}))
    assert (rows["A"].route == "review", rows["B"].route) == (held, "auto_accept")


async def test_two_findings_on_a_value_are_one_check(tmp_path, monkeypatch, fake_llm):  # AC-11
    both = CriticalReview(findings=[_wrong(ids=("v0", "v0")), _wrong(what="And the wrong year.")])
    rows, _ = await _run(tmp_path, monkeypatch, fake_llm({"CriticalReview": [both]}))
    check, = [c for c in rows["A"].checks if c.check_id == "critical_review"]
    assert check.detail == f'{DETAIL} Critical review: And the wrong year. {DETAIL.split(". ", 1)[1]}'


@pytest.mark.parametrize("script, length, calls", [
    ({}, len(TEXT), 1),  # AC-7: the stand-in raises
    ({"CriticalReview": [CriticalReview(findings=[_wrong()])]}, critical_review.MAX_CHARS + 1, 0),  # AC-8
])
async def test_without_an_answer_the_values_say_so_and_the_run_goes_on(tmp_path, monkeypatch, fake_llm, script, length, calls):
    llm = fake_llm(script)
    rows, result = await _run(tmp_path, monkeypatch, llm, text=TEXT.ljust(length), rows={"A": _row("A"), "B": _row("B", None)})
    note = _mine(rows["A"])["critical_review.not_run"]
    assert (len(llm.calls), rows["A"].route, result.usage.input_tokens) == (calls, "auto_accept", 0)
    assert (note.severity, note.detail, _mine(rows["B"])) == (Severity.INFO, "The critical review did not run.", {})


async def test_one_call_per_company_with_a_value(tmp_path, monkeypatch, fake_llm):  # AC-9
    llm = fake_llm({"CriticalReview": [CriticalReview(findings=[])] * 2})
    await _run(tmp_path, monkeypatch, llm, company="c1")
    await _run(tmp_path, monkeypatch, llm, company="c2")
    await _run(tmp_path, monkeypatch, llm, company="c3", rows={"A": _row("A", None), "B": _row("B", None)})
    assert llm.calls == ["CriticalReview"] * 2


async def test_the_reviewer_sees_definitions_pages_and_values_but_not_who_read_them(tmp_path, monkeypatch, fake_llm):  # AC-10
    llm = fake_llm({"CriticalReview": [CriticalReview(findings=[])]})
    await _run(tmp_path, monkeypatch, llm)
    prompt, = llm.prompts
    assert "- A: A (number). d e" in prompt and "===== page 2 =====\nEligible portfolio" in prompt
    assert '"id": "v0"' in prompt and '"value": 7000.0' in prompt and '"quote": "Eligible portfolio 7,000 million"' in prompt
    assert "0.97" not in prompt and "confidence" not in prompt and "gemini" not in prompt


async def test_a_run_that_turns_it_on_reads_no_value_again(tmp_path, fake_llm):  # AC-12
    kw = {"audit": True, "evidence_reading": "passages"}
    await _run_docs(tmp_path, [_doc()], fake_llm, _script(), **kw)
    _, row, llm = await _run_docs(tmp_path, [_doc()], fake_llm, {"CriticalReview": [CriticalReview(findings=[])]}, critical_review=True, **kw)
    assert llm.calls == ["CriticalReview"] and row["reused_from_run"]


def test_a_profile_carries_it_into_the_run():  # AC-14
    before = {"mode": "normal", "passages_per_field": 12, "batch_size": 0, "send_below_score": 0.6, "model": None, "ocr": "auto", "cost_limit_usd": 25}
    assert "critical_review" not in run_params(ProfileSettings(**before), "x")["settings"]
    assert run_params(ProfileSettings(**before, critical_review=True), "x")["settings"]["critical_review"] is True
    assert app_settings(Settings(), "normal").critical_review is False
