"""`arp golden-set tagged`: what the model reads against the value the filer tagged (AC-1 to AC-9, AC-11b to AC-11e)."""

import json
import re
import shutil
from pathlib import Path
from typing import NamedTuple

import pytest
from typer.testing import CliRunner

from arp.cli import golden_set as cli
from arp.config import Settings, get_settings
from arp.extraction.extractor_agent import ExtractionDraft, PeriodValue
from arp.extraction.verifier_agent import VerifierOutput
from arp.golden_set.tagged import DEFAULT_SCHEMA, _report
from arp.ingestion.xbrl import CompanyFactsSource
from arp.platform.llm.base import LLMUsage
from arp.schemas.common import Citation, DocType
from arp.schemas.datapoints import DataPointSchema
from arp.schemas.golden_set import TaggedField
from tests.pdf_fixtures import FILLER, make_pdf

pytestmark = pytest.mark.usefixtures("pg", "reads_passages")

ESEF_PACKAGE = Path(__file__).parent / "fixtures" / "esef" / "beispiel-2024.zip"
# field name -> (us-gaap tag, tagged value)
TAGGED = {
    "Revenue": ("Revenues", 1000.0),
    "Operating income": ("OperatingIncomeLoss", 200.0),
    "Net income attributable to the parent": ("NetIncomeLoss", 150.0),
    "Cash flow from operating activities": ("NetCashProvidedByUsedInOperatingActivities", 300.0),
    "Capital expenditure": ("PaymentsToAcquirePropertyPlantAndEquipment", 250.0),
    "Total assets": ("Assets", 5000.0),
    "Total equity attributable to the parent": ("StockholdersEquity", 2000.0),
}
AC_1 = {name: value for name, (_, value) in TAGGED.items()} | {"Total assets": 4000.0, "Total equity attributable to the parent": None}


class Read(NamedTuple):
    value: float
    unit: str | None = "USD"
    raw: str | None = None
    period: str = "fiscal 2025"


class Reader:
    """Answers every field with its scripted value (a plain number is in USD; None: not disclosed), whatever the order."""

    def __init__(self, answers: dict, model: str = "gemini-3.8-flash") -> None:
        self.answers, self.model = answers, model
        self.prompts: list[str] = []
        self.fields: list[str] = []

    async def complete_structured(self, *, prompt, output_model, **_):
        self.prompts.append(prompt)
        usage = LLMUsage(input_tokens=1000, output_tokens=100, provider="fake", model=self.model)
        if output_model.__name__ == "VerifierOutput":
            return VerifierOutput(agrees=True, confidence=0.9, notes="ok"), usage
        if "Broken Corp" in prompt:
            raise RuntimeError("the model did not answer")
        name = re.search(r"^Field: (.+)$", prompt, re.M)[1]
        self.fields.append(name)
        answer = self.answers.get(name)
        read = answer if isinstance(answer, Read) else Read(answer)
        if answer is None:
            return ExtractionDraft(values=[], confidence=0.9), usage
        doc_id = re.search(r"doc_id=([^ |\]]+)", prompt)[1]
        quote = Citation(doc_id=doc_id, doc_type=DocType.ANNUAL_REPORT_10K, quote=f"{name} {_line_value(name)}")
        return ExtractionDraft(confidence=0.9, values=[
            PeriodValue(value=read.value, raw_value_text=read.raw or f"{read.value:g}", unit_text=read.unit, period_text=read.period,
                        citations=[quote])]), usage


def _line_value(name: str) -> str:
    return f"{TAGGED[name][1]:.0f}"


class Sec:
    """companyfacts per CIK, without the network."""

    def __init__(self, facts: dict[str, dict]) -> None:
        self.facts = facts

    async def resolve_cik(self, cik, ticker):
        return cik

    async def fact_source(self, cik):
        return CompanyFactsSource(self.facts[cik], cik) if cik in self.facts else None


def _companyfacts(tagged=TAGGED) -> dict:
    def rows(value):
        return {"units": {"USD": [{"start": "2025-01-01", "end": "2025-12-31", "val": value, "fy": 2025, "fp": "FY",
                                   "form": "10-K", "filed": "2026-02-01", "accn": "0001-26-000001"}]}}

    return {"facts": {"us-gaap": {tag: rows(value) for tag, value in tagged.values()}}}


@pytest.fixture
def tagged(tmp_path, monkeypatch):
    """Runs the command over companies given as {company_id: cik or None}; each has an annual report unless `folders` differs."""
    monkeypatch.setenv("ARP_PDF_PARSER", "text")  # no layout model
    get_settings.cache_clear()
    settings = Settings(anthropic_api_key="unused", runs_dir=tmp_path / "runs", cache_dir=tmp_path / "cache", documents_dir=tmp_path / "docs")
    monkeypatch.setattr(cli, "get_settings", lambda: settings)
    monkeypatch.setattr("arp.retrieval.registry_factory._xbrl_source", lambda settings: Sec({"1": _companyfacts()}))

    def run(answers, *args, companies=None, prepare=None, name="Acme Corp"):
        companies = companies or {"acme": "1"}
        for company_id in companies:
            folder = tmp_path / "docs" / company_id / DocType.ANNUAL_REPORT_10K.value
            if not folder.exists():
                folder.mkdir(parents=True)
                (prepare or _report_pdf)(folder)
        (tmp_path / "companies.json").write_text(json.dumps(
            [{"company_id": c, "name": "Broken Corp" if c == "broken" else name, "cik": cik, "fiscal_year_end": "12-31"} for c, cik in companies.items()]))
        reader = Reader(answers)
        monkeypatch.setattr(cli, "build_llm_client", lambda settings: reader)
        monkeypatch.setattr(cli, "build_verifier_llm_client", lambda settings: Reader(answers, "gemini-helium"))
        result = CliRunner().invoke(cli.golden_set_app, [
            "tagged", "--companies", str(tmp_path / "companies.json"), "--documents-dir", str(tmp_path / "docs"), *args])
        assert result.exception is None or isinstance(result.exception, SystemExit), result.exception
        return result, reader

    return run


def _report_pdf(folder: Path) -> None:
    lines = [f"{name} {_line_value(name)}" for name in TAGGED]
    make_pdf(folder / "report.pdf", ["Acme Corp Annual Report 2025", "\n".join(["Fiscal 2025, in USD", *lines])], n_pages=2)


def _fields(path: Path) -> dict:
    schema = DataPointSchema.model_validate_json(DEFAULT_SCHEMA.read_text())
    names = {f.field_id: f.name for f in schema.fields}
    return {names[f["field_id"]]: f for f in json.loads(path.read_text())["fields"]}


def test_the_bundled_schema_has_seven_currency_fields_without_a_target_unit():
    schema = DataPointSchema.model_validate_json(DEFAULT_SCHEMA.read_text())
    assert (schema.schema_id, [f.name for f in schema.fields]) == ("sch_key_financials", list(TAGGED))
    for f in schema.fields:
        assert f.data_type == "currency_amount" and f.unit is None
        assert {t.split(":")[0] for t in f.xbrl_tags} == {"us-gaap", "ifrs-full"}


def test_five_right_one_wrong_one_missed(tagged, tmp_path):  # AC-1, AC-7, AC-11e
    out = tmp_path / "report.json"
    result, reader = tagged(AC_1, "--out", str(out))
    assert result.exit_code == 0, result.output
    assert "right 5, wrong 1, missed 1" in result.output
    assert "precision 83.3 %, coverage 85.7 %" in result.output
    assert set(reader.fields) == set(TAGGED)  # the tagged value never stands in for a model call
    fields = _fields(out)
    assert len(fields) == 7
    wrong, missed = fields["Total assets"], fields["Total equity attributable to the parent"]
    assert {k: wrong[k] for k in ("company_id", "outcome", "expected", "actual", "page")} == {
        "company_id": "acme", "outcome": "wrong", "expected": 5000.0, "actual": 4000.0, "page": 2}
    assert {k: missed[k] for k in ("company_id", "outcome", "expected", "actual", "page")} == {
        "company_id": "acme", "outcome": "missed", "expected": 2000.0, "actual": None, "page": None}
    report = json.loads(out.read_text())
    assert report["companies"][0]["cost_usd"] > 0
    assert (report["extractor_model"], report["verifier_model"], report["reading"]) == ("gemini-3.8-flash", "gemini-helium", "passages")


def test_the_upper_bound_with_54_right_and_none_wrong_is_6_6_percent():  # AC-2
    schema = DataPointSchema.model_validate_json(DEFAULT_SCHEMA.read_text())
    right = TaggedField(company_id="c", field_id="f", period_end="2025-12-31", outcome="right", expected=1, expected_unit="USD")
    assert cli._percent(_report(schema, "m1", "m2", [], [right] * 54).error_upper_bound) == "6.6 %"


@pytest.mark.parametrize("name,answer,outcome", [
    ("Revenue", 1004.0, "right"),  # AC-3
    ("Revenue", 1006.0, "wrong"),
    ("Capital expenditure", -250.0, "right"),  # AC-4
    ("Operating income", -200.0, "wrong"),  # only capital expenditure ignores the sign
    ("Revenue", Read(1.0, "$ thousand"), "right"),  # AC-11b: the scale word is applied, a bare "$" is the tagged currency
    ("Revenue", Read(1.0, "in thousands", "$ 1"), "right"),  # the unit text is a table header, the "$" stands in the cell
    ("Revenue", Read(1.0, "thousands", "$1"), "right"),
    ("Revenue", Read(1.0, "US$ thousand"), "right"),
    ("Revenue", Read(1.0, "U.S. dollars in thousands"), "right"),
    ("Revenue", Read(1.0, "thousands of dollars"), "right"),
    ("Revenue", Read(1000.0, "HK$"), "wrong"),
    ("Revenue", Read(1000.0, "C$"), "wrong"),
    ("Revenue", Read(1000.0, "euros"), "wrong"),
    ("Revenue", Read(1000.0, None), "wrong"),  # no currency was read
])
def test_one_value_is_scored(tagged, tmp_path, name, answer, outcome):
    out = tmp_path / "report.json"
    tagged(AC_1 | {name: answer}, "--out", str(out))
    assert _fields(out)[name]["outcome"] == outcome


def test_a_billion_of_dollars_is_the_tagged_billion(tagged, tmp_path, monkeypatch):  # AC-11b
    facts = _companyfacts({"Revenue": ("Revenues", 1_000_000_000.0)})
    monkeypatch.setattr("arp.retrieval.registry_factory._xbrl_source", lambda settings: Sec({"1": facts}))
    result, _ = tagged({"Revenue": Read(1.0, "$ billion")})
    assert "right 1, wrong 0, missed 0" in result.output


@pytest.mark.parametrize("reading,pages", [("pages", True), ("passages", False)])
def test_the_command_chooses_what_the_model_reads(tagged, reading, pages):  # slice 2
    result, reader = tagged(AC_1, "--reading", reading)
    assert f"reading {reading}" in result.output
    assert all(("passage_id=page:" in p) == pages for p in reader.prompts) and reader.prompts


def test_a_company_without_tagged_facts_is_skipped_and_not_counted(tagged):  # AC-5
    result, _ = tagged(AC_1, companies={"acme": "1", "private": None})
    assert "private: skipped, no tagged facts" in result.output
    assert "right 5, wrong 1, missed 1" in result.output


def test_nothing_scored_exits_1(tagged):  # AC-11d
    result, reader = tagged({}, companies={"private": None})
    assert result.exit_code == 1 and "nothing was scored" in result.output
    assert reader.prompts == []


def test_a_folder_with_only_an_esef_package_has_no_documents(tagged):  # AC-11d
    result, _ = tagged({}, companies={"beispiel": None}, prepare=lambda folder: shutil.copy(ESEF_PACKAGE, folder))
    assert result.exit_code == 1 and "beispiel: skipped, no documents" in result.output


def test_an_esef_package_gives_the_expected_value_and_is_not_read(tagged, tmp_path):  # AC-6
    def prepare(folder: Path) -> None:
        shutil.copy(ESEF_PACKAGE, folder)
        make_pdf(folder / "report.pdf", ["Beispiel AG Annual Report 2024", FILLER], n_pages=2)

    out = tmp_path / "report.json"
    _, reader = tagged({}, "--out", str(out), companies={"beispiel": None}, prepare=prepare, name="Beispiel AG")
    assert (_fields(out)["Revenue"]["expected"], _fields(out)["Revenue"]["expected_unit"]) == (1234500000.0, "EUR")
    assert reader.prompts and not any("proposes a dividend" in p or "1,234.5" in p for p in reader.prompts)


def test_fewer_right_than_the_baseline_exits_1_and_names_the_field(tagged, tmp_path):  # AC-8, AC-9
    out = tmp_path / "before.json"
    six_right = AC_1 | {"Total assets": 5000.0}
    tagged(six_right, "--out", str(out))
    worse, _ = tagged(AC_1, "--baseline", str(out))
    assert worse.exit_code == 1 and "worse than the baseline: acme kf_total_assets" in worse.output
    same, _ = tagged(six_right | {"Revenue": 1.0, "Total equity attributable to the parent": 2000.0}, "--baseline", str(out))
    assert same.exit_code == 0, same.output  # another field is wrong now, but as many are right


@pytest.mark.parametrize("args,exit_code", [(("--min-precision", "0.9"), 1), (("--min-coverage", "0.9"), 1), ((), 0)])
def test_the_limits(tagged, args, exit_code):  # AC-11c
    result, _ = tagged(AC_1, *args)
    assert result.exit_code == exit_code, result.output


def test_a_company_that_fails_does_not_lose_the_others(tagged, tmp_path, monkeypatch):
    monkeypatch.setattr("arp.retrieval.registry_factory._xbrl_source", lambda settings: Sec({"1": _companyfacts(), "2": _companyfacts()}))
    out = tmp_path / "report.json"
    result, _ = tagged(AC_1, "--out", str(out), companies={"broken": "2", "acme": "1"})
    assert result.exit_code == 1 and "FAIL: broken could not be read" in result.output
    assert "right 5, wrong 1, missed 1" in result.output
    assert "the model did not answer" in json.loads(out.read_text())["companies"][0]["error"]


def test_a_value_read_for_an_unclear_period_is_missed_and_named(tagged):
    result, _ = tagged(AC_1 | {"Revenue": Read(1000.0, period="the period under review")})
    assert "right 4, wrong 1, missed 2" in result.output
    assert "read nothing for this period (but 1000.0 for the period under review)" in result.output
