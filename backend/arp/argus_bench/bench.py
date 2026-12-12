"""The Argus bench: measures one settings profile on a cases file (spec `argus-bench`).

Per profile it reports parse seconds per page, gold spans the parse lost, retrieval recall and seconds per field, and,
with labels from reviewed runs, extraction accuracy, auto-accept precision and model cost. The retrieval and precision
code under `arp/golden_set/` is reused, not changed; this module adds the parse timing and ties the numbers to a profile."""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel

import arp
from arp.argus.profiles import ProfileSettings, run_params, step_overrides
from arp.config import Settings
from arp.extraction.pipeline import _extract_company
from arp.extraction.pre_steps import prepare_company
from arp.extraction.steps import MODES
from arp.golden_set.precision import _correct, _find_row
from arp.golden_set.retrieval import _parse, _registry, ensure_documents, run_cases_retrieval_eval
from arp.ingestion.local_files import parse_file_to_text_with_pages, parser_version
from arp.llm.factory import build_llm_client, build_verifier_llm_client
from arp.platform.cost_tracker import estimate_cost_usd
from arp.platform.llm.base import LLMClient
from arp.presets.registry import PRESETS
from arp.retrieval.content_store_factory import content_store_for
from arp.schemas.datapoints import DataPointSchema, FieldQuality, FieldStatus, RouteKind
from arp.schemas.golden_set import RecordGoldenCase
from arp.storage.document_store import DocumentContentStore
from arp.storage.identifier_map import IdentifierMapStore

DEFAULT_CASES = Path(arp.__file__).resolve().parents[1] / "tests" / "golden" / "retrieval" / "cases.json"


class DocumentError(Exception):
    """A case document could not be downloaded or does not match its recorded hash."""


class BenchExtraction(BaseModel):
    expected: int
    correct: int
    accuracy: float | None
    auto_accepted: int
    precision: float | None
    review_rate: float
    seconds_per_field: float | None
    cost_usd: float


class BenchReport(BaseModel):
    profile: str
    settings: dict
    documents: int
    pages: int
    parse_seconds: float | None
    seconds_per_page: float | None
    gold_spans: int
    lost_spans: int
    k: int
    recall_at_5: float | None
    recall_at_k: float | None
    median_seconds_per_field: float | None
    extraction: BenchExtraction | None


def load_cases(cases_file: Path) -> list[dict]:
    return json.loads(cases_file.read_text())


def schema_ids(cases: list[dict]) -> list[str]:
    return sorted({c["schema_id"] for c in cases})


def settings_of(profile: ProfileSettings, app: Settings) -> Settings:
    """What an Argus run started with this profile uses (`start_extraction`: mode, then the profile's step settings).
    The parse cache is forced on: the bench hands its parse to the retrieval step through it."""
    return step_overrides(profile).apply(MODES[profile.mode].apply(app)).model_copy(update={"document_cache_enabled": True})


@dataclass
class _Parsed:
    documents: int
    pages: int
    seconds: float | None  # None when a stored parse was used


def _parse_documents(cases: list[dict], documents_dir: Path, store: DocumentContentStore, reuse: bool) -> _Parsed:
    """Parses (and stores) each case document found on disk once; with `reuse`, a stored parse is used as it is."""
    version = parser_version()
    documents = pages = 0
    seconds: float | None = 0.0
    for company_id, name in dict.fromkeys((c["company_id"], c["document"]) for c in cases):
        path = documents_dir / company_id / name
        if not path.exists():
            continue
        documents += 1
        key = store.content_key_for_file(path)
        stored = store.lookup(key, version) if reuse else None
        if stored is None:
            started = time.perf_counter()
            text, page_breaks, *rest = parse_file_to_text_with_pages(path)
            elapsed = time.perf_counter() - started
            stored = store.store(
                key, key_kind="file_bytes", parser_version=version, source_suffix=path.suffix.lower(),
                byte_size=path.stat().st_size, text=text, page_breaks=page_breaks,
                table_spans=rest[0] if rest else None, parse_report=rest[1] if len(rest) > 1 else None)
            seconds = None if seconds is None else seconds + elapsed
        else:
            seconds = None
        pages += max(1, len(stored.page_breaks))
    return _Parsed(documents, pages, seconds)


class _Metered:
    """Wraps a model client and adds up what its calls cost (list prices, as the run manifest does)."""

    def __init__(self, llm: LLMClient, default_model: str) -> None:
        self._llm, self._default_model = llm, default_model
        self.cost_usd = 0.0

    async def complete_structured(self, **kwargs):
        output, usage = await self._llm.complete_structured(**kwargs)
        self.cost_usd += estimate_cost_usd(usage.model or self._default_model, usage)
        return output, usage


async def _measure_extraction(
    labels: list[RecordGoldenCase], schema: DataPointSchema, cases: list[dict], documents_dir: Path, settings: Settings,
    store: DocumentContentStore,
) -> BenchExtraction:
    """Whole records for the labelled companies, scored as `golden-set precision` does but on the documents the bench
    parsed (cases keep files directly under `<company_id>/`, which the app's local source does not read)."""
    released = schema.model_copy(update={"fields": [f.model_copy(update={"status": FieldStatus.RELEASED}) for f in schema.fields]})
    qualities = {(f.field_id, f.version): FieldQuality(field_id=f.field_id, version=f.version, first_audit_passed=True) for f in released.fields}
    llm = _Metered(build_llm_client(settings), settings.llm_model)
    verifier = _Metered(build_verifier_llm_client(settings), settings.llm_verifier_model)
    registry = _registry(documents_dir, settings)
    identifier_map = IdentifierMapStore(settings.identifier_map_path, dsn=settings.postgres_dsn)
    expected = correct = auto = auto_correct = 0
    started = time.perf_counter()
    for label in labels:
        names = dict.fromkeys(c["document"] for c in cases if c["company_id"] == label.company.company_id)
        parsed = [await asyncio.to_thread(_parse, documents_dir / label.company.company_id / n, label.company.company_id, store)
                  for n in names]
        company = await prepare_company(label.company, settings=settings, llm=llm, registry=registry, parent_run=(schema.schema_id, "argus-bench"))
        result = await _extract_company(
            company, released, registry=registry, llm=llm, verifier_llm=verifier, settings=settings,
            documents=[d for d in parsed if d is not None], identifier_map=identifier_map, qualities=qualities, trial=False)
        for want in label.expected:
            expected += 1
            row = _find_row(want, result.record.fields)
            hit = row is not None and _correct(want, row)
            correct += hit
            if row is not None and row.route == RouteKind.AUTO_ACCEPT:
                auto += 1
                auto_correct += hit
    seconds = time.perf_counter() - started
    return BenchExtraction(
        expected=expected, correct=correct, accuracy=correct / expected if expected else None, auto_accepted=auto,
        precision=auto_correct / auto if auto else None, review_rate=(expected - auto) / expected if expected else 0.0,
        seconds_per_field=seconds / expected if expected else None, cost_usd=llm.cost_usd + verifier.cost_usd)


async def bench_profile(
    name: str, profile: ProfileSettings, *, cases_file: Path, documents_dir: Path, app_settings: Settings, reuse_parse: bool,
    labels: list[RecordGoldenCase] | None = None,
) -> BenchReport:
    """One profile's report. The documents must already be on disk and hash-checked (`ensure_documents`)."""
    settings = settings_of(profile, app_settings)
    cases = load_cases(cases_file)
    store = content_store_for(settings)
    parsed = await asyncio.to_thread(_parse_documents, cases, documents_dir, store, reuse_parse)
    retrieval = await run_cases_retrieval_eval(cases_file, documents_dir=documents_dir, settings=settings)
    k = settings.evidence_max_chunks
    extraction = None
    if labels is not None:
        extraction = await _measure_extraction(labels, PRESETS[schema_ids(cases)[0]](), cases, documents_dir, settings, store)
    return BenchReport(
        profile=name, settings=run_params(profile, name)["settings"], documents=parsed.documents, pages=parsed.pages,
        parse_seconds=parsed.seconds,
        seconds_per_page=round(parsed.seconds / parsed.pages, 3) if parsed.seconds is not None and parsed.pages else None,
        gold_spans=retrieval["gold_spans"], lost_spans=retrieval["stale_spans"], k=k, recall_at_5=retrieval["recall_at_5"],
        recall_at_k=retrieval[f"recall_at_{k}"], median_seconds_per_field=retrieval["median_seconds_per_field"],
        extraction=extraction)


async def run_bench(
    profiles: list[tuple[str, ProfileSettings]], *, cases_file: Path, documents_dir: Path, app_settings: Settings,
    reuse_parse: bool, labels: list[RecordGoldenCase] | None = None,
    on_report: Callable[[BenchReport], None] | None = None,
) -> list[BenchReport]:
    """Downloads and hash-checks the case documents once (a DocumentError says which one failed), then benches each profile in order."""
    try:
        await asyncio.to_thread(ensure_documents, load_cases(cases_file), cases_file.parent / "documents.json", documents_dir)
    except ValueError as exc:
        raise DocumentError(str(exc)) from exc
    reports = []
    for name, profile in profiles:
        report = await bench_profile(name, profile, cases_file=cases_file, documents_dir=documents_dir, app_settings=app_settings,
                                     reuse_parse=reuse_parse, labels=labels)
        reports.append(report)
        if on_report is not None:
            on_report(report)
    return reports


def _percent(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.1%}"


def _per_page(report: BenchReport) -> str:
    if report.seconds_per_page is not None:
        return f"{report.seconds_per_page:.2f}"
    return "n/a" if report.pages == 0 else "cached"  # no pages: nothing to divide by; else a stored parse was used


def summary_line(report: BenchReport) -> str:
    e = report.extraction
    extraction = "n/a" if e is None else (
        f"{e.correct}/{e.expected} correct ({_percent(e.accuracy)}), precision {_percent(e.precision)}, ${e.cost_usd:.2f}")
    return (f"{report.profile}: {report.documents} documents, {report.pages} pages, {_per_page(report)} s/page; "
            f"{report.gold_spans} gold spans, {report.lost_spans} lost; recall@5 {_percent(report.recall_at_5)}, "
            f"recall@{report.k} {_percent(report.recall_at_k)}; extraction {extraction}")


def _plain(value: float | None) -> str:
    return "n/a" if value is None else f"{value:g}"


def threshold_misses(
    report: BenchReport, *, min_recall: float | None, max_lost_spans: int | None, min_accuracy: float | None,
) -> list[str]:
    """One line per threshold the report misses; a null value (nothing measured) counts as a miss."""
    misses = []
    if min_recall is not None and (report.recall_at_k is None or report.recall_at_k < min_recall):
        misses.append(f"{report.profile}: recall_at_k {_plain(report.recall_at_k)} is below the minimum {min_recall:g}.")
    if max_lost_spans is not None and report.lost_spans > max_lost_spans:
        misses.append(f"{report.profile}: lost_spans {report.lost_spans} is above the maximum {max_lost_spans}.")
    accuracy = report.extraction.accuracy if report.extraction else None
    if min_accuracy is not None and (accuracy is None or accuracy < min_accuracy):
        misses.append(f"{report.profile}: accuracy {_plain(accuracy)} is below the minimum {min_accuracy:g}.")
    return misses
