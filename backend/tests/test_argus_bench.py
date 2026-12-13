"""`arp argus bench` (spec argus-bench, slice 1): the small set is two cases for one company, gold text on page 1 and 3."""

from __future__ import annotations

import asyncio
import json

import pytest
from typer.testing import CliRunner

from arp.argus.profiles import ProfileStore, standard_settings
from arp.argus_bench import bench
from arp.cli import app
from arp.config import get_settings
from arp.extraction.steps import MODES
from arp.ingestion import local_files
from arp.platform.cost_tracker import estimate_cost_usd
from arp.platform.llm.base import LLMUsage
from arp.schemas.common import CompanyRef
from arp.schemas.datapoints import ExtractedField, ExtractionRecord, RouteKind, ValueState
from arp.schemas.golden_set import ExpectedValue, RecordGoldenCase

SPAN_1 = "Acme commits to reducing absolute greenhouse gas emissions by 40% by 2033."
SPAN_2 = "Acme commits to reaching net zero greenhouse gas emissions by 2045."
PAGES = [0, 90, 180]
runner = CliRunner()


def _case(case_id, field_id, span, document="report.txt", schema_id="transition_plan_indicators"):
    return {"case_id": case_id, "schema_id": schema_id, "field_id": field_id, "company_id": "acme", "document": document,
            "gold": [{"span_text": span}]}


@pytest.fixture
def small_set(pg, tmp_path, monkeypatch):
    """The cases file and a text 'report' that the stand-in parser reports as 3 pages."""
    monkeypatch.setenv("ARP_HYBRID_RETRIEVAL_ENABLED", "false")
    monkeypatch.setenv("ARP_RERANK_ENABLED", "false")
    get_settings.cache_clear()
    docs = tmp_path / "set" / "documents" / "acme"
    docs.mkdir(parents=True)
    (docs / "report.txt").write_text(f"{SPAN_1}\n\n{'filler ' * 20}\n\n{SPAN_2}\n")
    cases = tmp_path / "set" / "cases.json"
    cases.write_text(json.dumps([_case("c1", "tp_a_headline_1", SPAN_1), _case("c2", "tp_a_ambition_3", SPAN_2)]))
    calls = []

    def parse(path):
        calls.append(path)
        return path.read_text(), PAGES, []

    monkeypatch.setattr(local_files, "parse_file_to_text_with_pages", parse)  # what `parse_file_with_report` calls
    monkeypatch.setattr(bench, "_warm_parser", lambda: None)
    monkeypatch.setattr(bench, "_warm_embedder", lambda: None)
    return cases, calls


def _bench(cases, *args, out=None):
    argv = ["argus", "bench", "--cases", str(cases), *args] + (["--out", str(out)] if out else [])
    return runner.invoke(app, argv)


def test_bench_one_line_per_profile_in_order_with_the_profiles_own_settings(small_set, tmp_path):
    cases, _ = small_set
    store = ProfileStore(get_settings().postgres_dsn)
    store.create("Few", standard_settings().model_copy(update={"passages_per_field": 1}))
    out = tmp_path / "r.json"
    result = _bench(cases, "--profile", "Few", "--profile", "Standard", out=out)
    assert result.exit_code == 0, result.output
    lines = result.stdout.strip().splitlines()
    assert [ln.split(":")[0] for ln in lines] == ["Few", "Standard"]
    assert lines[1].startswith("Standard: 1 documents, 3 pages,") and lines[1].endswith("extraction n/a")
    few, standard = json.loads(out.read_text())
    assert (few["k"], few["settings"]["evidence_max_chunks"]) == (1, 1)
    assert standard["k"] == MODES["normal"].evidence_max_chunks
    assert (standard["documents"], standard["pages"], standard["gold_spans"], standard["lost_spans"]) == (1, 3, 2, 0)
    assert standard["extraction"] is None and standard["parse_seconds"] >= 0
    assert abs(standard["seconds_per_page"] - standard["parse_seconds"] / 3) <= 0.0005


def test_bench_without_profile_uses_the_default_profile(small_set, tmp_path):
    cases, _ = small_set
    store = ProfileStore(get_settings().postgres_dsn)
    store.create("Few", standard_settings().model_copy(update={"passages_per_field": 1}))
    store.make_default("Few")
    out = tmp_path / "r.json"
    result = _bench(cases, out=out)
    assert result.stdout.startswith("Few:") and len(result.stdout.strip().splitlines()) == 1
    assert json.loads(out.read_text())[0]["profile"] == "Few"


def test_unknown_profile_exits_2_before_any_work(small_set):
    cases, calls = small_set
    result = _bench(cases, "--profile", "Nope")
    assert result.exit_code == 2 and "Unknown profile: Nope" in result.stderr and result.stdout == "" and calls == []


def test_a_lost_span_is_counted_and_a_threshold_miss_exits_1(small_set, tmp_path):
    cases, _ = small_set
    rows = json.loads(cases.read_text()) + [_case("c3", "tp_a_ambition_4", "Text that is not in the report.")]
    cases.write_text(json.dumps(rows))
    result = _bench(cases, "--max-lost-spans", "0", "--min-recall", "1.01")
    assert "2 gold spans, 1 lost" in result.stdout
    assert result.exit_code == 1
    assert "Standard: lost_spans 1 is above the maximum 0." in result.stderr
    assert "Standard: recall_at_k " in result.stderr and "is below the minimum 1.01." in result.stderr


def test_nothing_found_gives_null_recall_that_counts_as_a_miss(small_set, tmp_path):
    cases, _ = small_set
    cases.write_text(json.dumps([_case("c1", "tp_a_headline_1", "Not there."), _case("c2", "tp_a_ambition_3", "Nor this.")]))
    out = tmp_path / "r.json"
    result = _bench(cases, "--min-recall", "0.5", out=out)
    assert result.exit_code == 1 and json.loads(out.read_text())[0]["recall_at_k"] is None
    assert "recall@5 n/a" in result.stdout
    assert "Standard: recall_at_k n/a is below the minimum 0.5." in result.stderr


def test_min_accuracy_needs_labels_and_labels_need_one_schema(small_set, tmp_path):
    cases, _ = small_set
    result = _bench(cases, "--min-accuracy", "0.5")
    assert result.exit_code == 2 and "--min-accuracy needs --labels." in result.stderr and result.stdout == ""
    labels = tmp_path / "labels.json"
    labels.write_text("[]")
    cases.write_text(json.dumps([_case("c1", "tp_a_headline_1", SPAN_1), _case("c2", "x", SPAN_2, schema_id="tnfd_core")]))
    result = _bench(cases, "--labels", str(labels))
    assert result.exit_code == 2 and "The cases file mixes schemas: tnfd_core, transition_plan_indicators" in result.stderr


def test_a_document_with_the_wrong_hash_exits_1(small_set):
    cases, calls = small_set
    (cases.parent / "documents.json").write_text(json.dumps([{"company_id": "acme", "document": "report.txt", "url": "http://x/", "sha256": "0" * 64}]))
    result = _bench(cases)
    assert result.exit_code == 1 and "does not match its recorded hash." in result.stderr and calls == []


def test_a_missing_document_adds_no_pages_and_loses_its_spans(small_set, tmp_path):
    cases, _ = small_set
    cases.write_text(json.dumps([_case("c1", "tp_a_headline_1", SPAN_1, document="gone.txt")]))
    out = tmp_path / "r.json"
    result = _bench(cases, out=out)
    report = json.loads(out.read_text())[0]
    assert result.exit_code == 0
    assert (report["documents"], report["pages"], report["seconds_per_page"], report["lost_spans"]) == (0, 0, None, 1)
    assert "n/a s/page" in result.stdout


def _run(cases, tmp_path, **kwargs):
    profile = standard_settings()
    return asyncio.run(bench.run_bench(
        [("Standard", profile)], cases_file=cases, documents_dir=cases.parent / "documents", app_settings=get_settings(),
        reuse_parse=kwargs.pop("reuse_parse", False), **kwargs))[0]


def test_parse_runs_once_per_run_and_the_retrieval_step_reads_it_back(small_set, tmp_path, monkeypatch):
    cases, calls = small_set
    import time

    def slow_parse(path):
        calls.append(path)
        time.sleep(0.2)
        return path.read_text(), PAGES, []

    monkeypatch.setattr(local_files, "parse_file_to_text_with_pages", slow_parse)
    for run in (1, 2):
        report = _run(cases, tmp_path)
        assert report.parse_seconds >= 0.2 and len(calls) == run


def test_reuse_parse_uses_the_stored_parse_and_reports_no_parse_time(small_set, tmp_path):
    cases, calls = small_set
    _run(cases, tmp_path)
    report = _run(cases, tmp_path, reuse_parse=True)
    assert len(calls) == 1 and (report.parse_seconds, report.seconds_per_page) == (None, None)
    assert "cached s/page" in bench.summary_line(report)


def test_extraction_accuracy_precision_and_cost_come_from_the_models_calls(small_set, tmp_path, monkeypatch):
    cases, _ = small_set
    usage = LLMUsage(input_tokens=1000, output_tokens=100, model="claude-sonnet-5-5")
    seen = []

    class Model:
        async def complete_structured(self, **kwargs):
            seen.append(usage)
            return object(), usage

    def row(field_id, value):
        return ExtractedField(field_id=field_id, field_name=field_id, value=value, confidence=0.9, value_state=ValueState.FOUND,
                              route=RouteKind.AUTO_ACCEPT if field_id == "tp_a_headline_1" else RouteKind.REVIEW)

    async def prepare(company, *, llm, **kwargs):
        await llm.complete_structured()  # a pre-step's call: counted by the bench, not by `_extract_company`
        return company

    async def extract(company, schema, *, llm, documents, **kwargs):
        assert [d.title for d in documents] == ["report.txt"] and all(f.status.value == "released" for f in schema.fields)
        before = len(seen)
        for _ in range(2):  # one call per field
            await llm.complete_structured()
        record = ExtractionRecord(company_id="acme", name="Acme", schema_id=schema.schema_id, run_id="r",
                                  fields=[row("tp_a_headline_1", "yes"), row("tp_a_ambition_3", "wrong")])
        return type("Result", (), {"record": record, "cost_usd": sum(estimate_cost_usd(u.model, u) for u in seen[before:])})()

    monkeypatch.setattr(bench, "build_llm_client", lambda settings: Model())
    monkeypatch.setattr(bench, "build_verifier_llm_client", lambda settings: Model())
    monkeypatch.setattr(bench, "prepare_company", prepare)
    monkeypatch.setattr(bench, "_extract_company", extract)
    labels = [RecordGoldenCase(case_id="acme", company=CompanyRef(company_id="acme", name="Acme"), expected=[
        ExpectedValue(field_id="tp_a_headline_1", value="yes", value_state=ValueState.FOUND),
        ExpectedValue(field_id="tp_a_ambition_3", value="right", value_state=ValueState.FOUND)])]
    report = _run(cases, tmp_path, labels=labels)
    e = report.extraction
    assert (e.expected, e.correct, e.accuracy, e.auto_accepted, e.precision, e.review_rate) == (2, 1, 0.5, 1, 1.0, 0.5)
    assert e.cost_usd == pytest.approx(sum(estimate_cost_usd(u.model, u) for u in seen), abs=1e-6) and len(seen) == 3  # the pre-step's call and the two of the extraction
    assert "extraction 1/2 correct (50.0%), precision 100.0%, $" in bench.summary_line(report)
    assert bench.threshold_misses(report, min_recall=None, max_lost_spans=None, min_accuracy=0.6) == [
        "Standard: accuracy 0.5 is below the minimum 0.6."]


def test_a_parse_that_fell_back_to_pypdf_is_stored_and_read_under_the_pypdf_version(small_set, tmp_path, monkeypatch):
    cases, calls = small_set

    def failing_docling(path):
        calls.append(path)
        monkeypatch.setattr(local_files, "_plain_pdf", True)  # docling failed to load during this parse
        return path.read_text(), PAGES, []

    monkeypatch.setattr(local_files, "parse_file_to_text_with_pages", failing_docling)
    _run(cases, tmp_path)
    assert len(calls) == 1  # the retrieval step found the parse under the version it looks for now
    store = bench.content_store_for(get_settings())
    path = cases.parent / "documents" / "acme" / "report.txt"
    assert store.lookup(store.content_key_for_file(path), local_files.parser_version()) is not None


def test_settings_of_never_reads_the_model_cache():
    s = bench.settings_of(standard_settings(), get_settings())
    assert (s.llm_cache_refresh, s.llm_verifier_cache_refresh) == (True, True)


def test_labels_for_a_company_the_cases_do_not_list_exit_2(small_set, tmp_path):
    cases, calls = small_set
    labels = tmp_path / "labels.json"
    labels.write_text(json.dumps([{"case_id": "x", "company": {"company_id": "other", "name": "Other"}, "expected": []}]))
    result = _bench(cases, "--labels", str(labels))
    assert result.exit_code == 2 and "The labels name companies the cases file does not: other" in result.stderr and calls == []


def test_a_company_whose_extraction_raises_counts_its_labels_as_wrong_and_is_reported(small_set, tmp_path, monkeypatch):
    cases, _ = small_set

    class Model:
        async def complete_structured(self, **kwargs):
            raise TimeoutError("model timeout")

    monkeypatch.setattr(bench, "build_llm_client", lambda settings: Model())
    monkeypatch.setattr(bench, "build_verifier_llm_client", lambda settings: Model())
    monkeypatch.setattr(bench, "prepare_company", lambda company, *, llm, **kw: llm.complete_structured())
    labels = [RecordGoldenCase(case_id="acme", company=CompanyRef(company_id="acme", name="Acme"), expected=[
        ExpectedValue(field_id="tp_a_headline_1", value="yes", value_state=ValueState.FOUND)])]
    e = _run(cases, tmp_path, labels=labels).extraction
    assert (e.expected, e.correct, e.failed_companies) == (1, 0, 1)
    assert "1 companies failed" in bench.summary_line(_run(cases, tmp_path, labels=labels))
