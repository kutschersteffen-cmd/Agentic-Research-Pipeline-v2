"""The Argus bench: measures one settings profile on a cases file (spec `argus-bench`).

Per profile it reports parse seconds per page, gold spans the parse lost, retrieval recall and seconds per field, and,
with labels from reviewed runs, extraction accuracy, auto-accept precision and model cost. The retrieval and precision
code under `arp/golden_set/` is reused, not changed; this module adds the parse timing and ties the numbers to a profile."""

from __future__ import annotations

import asyncio
import functools
import json
import logging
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
from arp.ingestion.local_files import _docling_converter, other_reader, parse_file_with_report, parser_version
from arp.llm.factory import build_llm_client, build_verifier_llm_client
from arp.platform.cost_tracker import estimate_cost_usd
from arp.platform.llm.base import LLMClient
from arp.presets.registry import PRESETS
from arp.retrieval.content_store_factory import content_store_for
from arp.retrieval.embeddings import embed_texts
from arp.schemas.common import SourceDocument
from arp.schemas.datapoints import DataPointSchema, FieldQuality, FieldStatus, RouteKind
from arp.schemas.golden_set import RecordGoldenCase
from arp.storage.document_store import DocumentContentStore
from arp.storage.identifier_map import IdentifierMapStore

logger = logging.getLogger(__name__)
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
    failed_companies: int = 0  # companies whose extraction raised (their labels count as not found)


ROUTE_KEYS = ("text_only", "table_heavy", "scanned", "empty", "docling_pages")


class BenchReport(BaseModel):
    profile: str
    settings: dict
    documents: int
    pages: int
    parse_seconds: float | None
    seconds_per_page: float | None
    routing: dict[str, int] | None = None  # pages per hybrid-parse route, summed over the documents; None without one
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
    The parse cache is forced on (the bench hands its parse to the retrieval step through it) and the model
    cache is only written, never read: a replayed answer costs nothing and takes no time."""
    return step_overrides(profile).apply(MODES[profile.mode].apply(app)).model_copy(update={
        "document_cache_enabled": True, "llm_cache_refresh": True, "llm_verifier_cache_refresh": True})


@dataclass
class _Parsed:
    documents: int
    pages: int
    seconds: float | None  # None when a stored parse was used
    routing: dict[str, int] | None = None


def _parse_documents(
    cases: list[dict], documents_dir: Path, store: DocumentContentStore, reuse: bool, settings: Settings,
) -> _Parsed:
    """Parses (and stores) each case document found on disk once, with the profile's PDF reader; with `reuse`, a
    stored parse is used as it is."""
    own = other_reader(settings)  # None: the app's reader, parsed and versioned exactly as before profile keys
    documents = pages = 0
    seconds: float | None = 0.0
    routing: dict[str, int] | None = None
    for company_id, name in dict.fromkeys((c["company_id"], c["document"]) for c in cases):
        path = documents_dir / company_id / name
        if not path.exists():
            continue
        documents += 1
        key = store.content_key_for_file(path)
        stored = store.lookup(key, parser_version(own)) if reuse else None
        if stored is None:
            _warm_parser()
            started = time.perf_counter()
            text, page_breaks, table_spans, report = parse_file_with_report(path, settings=own)
            elapsed = time.perf_counter() - started
            # The version is read after the parse: when Docling failed during it, the text is pypdf's and is stored (and
            # read back by the retrieval step) under the pypdf version, as the app's local source does.
            stored = store.store(
                key, key_kind="file_bytes", parser_version=parser_version(own), source_suffix=path.suffix.lower(),
                byte_size=path.stat().st_size, text=text, page_breaks=page_breaks, table_spans=table_spans, parse_report=report)
            seconds = None if seconds is None else seconds + elapsed
            if isinstance(parse_routing := (report or {}).get("routing"), dict):
                routing = {k: (routing or {}).get(k, 0) + int(parse_routing.get(k, 0)) for k in ROUTE_KEYS}
        else:
            seconds = None
        pages += max(1, len(stored.page_breaks))
    return _Parsed(documents, pages, seconds, routing)


class _Metered:
    """Wraps a model client and adds up what its calls cost (list prices, as the run manifest does)."""

    def __init__(self, llm: LLMClient, default_model: str) -> None:
        self._llm, self._default_model = llm, default_model
        self.cost_usd = 0.0

    async def complete_structured(self, **kwargs):
        output, usage = await self._llm.complete_structured(**kwargs)
        self.cost_usd += estimate_cost_usd(usage.model or self._default_model, usage)
        return output, usage


@dataclass
class _Extraction:
    """What one labelled company's extraction cost, and its rows (None when the models failed on it)."""

    rows: list | None
    cost_usd: float


class _Extractor:
    """What `golden-set precision` sets up once: the schema as released and audited, and the sources the extraction reads."""

    def __init__(self, schema: DataPointSchema, documents_dir: Path, settings: Settings) -> None:
        self.settings = settings
        self.schema = schema.model_copy(update={"fields": [f.model_copy(update={"status": FieldStatus.RELEASED}) for f in schema.fields]})
        self.qualities = {(f.field_id, f.version): FieldQuality(field_id=f.field_id, version=f.version, first_audit_passed=True)
                          for f in self.schema.fields}
        self.registry = _registry(documents_dir, settings)
        self.identifier_map = IdentifierMapStore(settings.identifier_map_path, dsn=settings.postgres_dsn)
        self.xbrl_source = None
        if settings.xbrl_facts_enabled:
            from arp.retrieval.registry_factory import _xbrl_source  # the same construction the CLI and API use

            self.xbrl_source = _xbrl_source(settings)

    async def extract(self, label: RecordGoldenCase, documents: list[SourceDocument]) -> _Extraction:
        llm = build_llm_client(self.settings)
        prepared = _Metered(llm, self.settings.llm_model)  # only the pre-steps: `_extract_company` reports its own cost
        try:
            company = await prepare_company(label.company, settings=self.settings, llm=prepared, registry=self.registry,
                                            parent_run=(self.schema.schema_id, "argus-bench"))
            result = await _extract_company(
                company, self.schema, registry=self.registry, llm=llm, verifier_llm=build_verifier_llm_client(self.settings),
                settings=self.settings, documents=documents, identifier_map=self.identifier_map, qualities=self.qualities,
                trial=False, xbrl_source=self.xbrl_source)
        except Exception:  # noqa: BLE001 - a model failure on one company is counted and logged; the other companies still count
            logger.exception("extraction of %s failed", label.company.company_id)
            return _Extraction(None, prepared.cost_usd)
        return _Extraction(result.record.fields, prepared.cost_usd + result.cost_usd)


async def _measure_extraction(
    labels: list[RecordGoldenCase], schema: DataPointSchema, cases: list[dict], documents_dir: Path, settings: Settings,
    store: DocumentContentStore,
) -> BenchExtraction:
    """Whole records for the labelled companies, scored as `golden-set precision` does but on the documents the bench
    parsed (cases keep files directly under `<company_id>/`, which the app's local source does not read)."""
    extractor = _Extractor(schema, documents_dir, settings)
    expected = correct = auto = auto_correct = failed = 0
    cost = 0.0
    started = time.perf_counter()
    for label in labels:
        company_id = label.company.company_id
        names = dict.fromkeys(c["document"] for c in cases if c["company_id"] == company_id)
        parsed = [await asyncio.to_thread(_parse, documents_dir / company_id / n, company_id, store, settings) for n in names]
        documents = [d for d in parsed if d is not None]
        if not documents:  # extracting from nothing would count every not_found label as right
            raise DocumentError(f"No case document of {company_id} is on disk.")
        done = await extractor.extract(label, documents)
        cost += done.cost_usd
        failed += done.rows is None
        for want in label.expected:
            expected += 1
            row = _find_row(want, done.rows) if done.rows is not None else None
            hit = row is not None and _correct(want, row)
            correct += hit
            if row is not None and row.route == RouteKind.AUTO_ACCEPT:
                auto += 1
                auto_correct += hit
    seconds = time.perf_counter() - started
    return BenchExtraction(
        expected=expected, correct=correct, accuracy=correct / expected if expected else None, auto_accepted=auto,
        precision=auto_correct / auto if auto else None, review_rate=(expected - auto) / expected if expected else 0.0,
        seconds_per_field=seconds / expected if expected else None, cost_usd=cost, failed_companies=failed)


async def bench_profile(
    name: str, profile: ProfileSettings, *, cases_file: Path, documents_dir: Path, app_settings: Settings, reuse_parse: bool,
    labels: list[RecordGoldenCase] | None = None,
) -> BenchReport:
    """One profile's report. The documents must already be on disk and hash-checked (`ensure_documents`)."""
    settings = settings_of(profile, app_settings)
    cases = load_cases(cases_file)
    store = content_store_for(settings)
    parsed = await asyncio.to_thread(_parse_documents, cases, documents_dir, store, reuse_parse, settings)
    if settings.hybrid_retrieval_enabled:
        await asyncio.to_thread(_warm_embedder)
    retrieval = await run_cases_retrieval_eval(cases_file, documents_dir=documents_dir, settings=settings)
    k = settings.evidence_max_chunks
    extraction = None
    if labels is not None:
        extraction = await _measure_extraction(labels, PRESETS[schema_ids(cases)[0]](), cases, documents_dir, settings, store)
    return BenchReport(
        profile=name, settings=run_params(profile, name)["settings"], documents=parsed.documents, pages=parsed.pages,
        parse_seconds=parsed.seconds,
        seconds_per_page=round(parsed.seconds / parsed.pages, 3) if parsed.seconds is not None and parsed.pages else None,
        routing=parsed.routing,
        gold_spans=retrieval["gold_spans"], lost_spans=retrieval["stale_spans"], k=k, recall_at_5=retrieval["recall_at_5"],
        recall_at_k=retrieval[f"recall_at_{k}"], median_seconds_per_field=retrieval["median_seconds_per_field"],
        extraction=extraction)


def unknown_label_companies(cases: list[dict], labels: list[RecordGoldenCase]) -> str | None:
    """A label for a company the cases do not list would be extracted on no document and score every not_found label right."""
    known = {c["company_id"] for c in cases}
    unknown = sorted({label.company.company_id for label in labels} - known)
    return f"The labels name companies the cases file does not: {', '.join(unknown)}" if unknown else None


@functools.cache
def _warm_parser() -> None:
    """Loads Docling's layout model before the first timed parse (once per process; it loads lazily otherwise)."""
    try:
        from docling.datamodel.base_models import InputFormat

        _docling_converter(False).initialize_pipeline(InputFormat.PDF)
    except Exception:  # noqa: BLE001 - a model that cannot load shows up in the parse that needs it
        logger.warning("could not warm up the parser", exc_info=True)


@functools.cache
def _warm_embedder() -> None:
    """Loads the embedder before the first timed retrieval (once per process)."""
    try:
        embed_texts(["warm up"])
    except Exception:  # noqa: BLE001 - a model that cannot load shows up in the retrieval that needs it
        logger.warning("could not warm up the embedder", exc_info=True)


async def run_bench(
    profiles: list[tuple[str, ProfileSettings]], *, cases_file: Path, documents_dir: Path, app_settings: Settings,
    reuse_parse: bool, labels: list[RecordGoldenCase] | None = None,
    on_report: Callable[[BenchReport], None] | None = None,
) -> list[BenchReport]:
    """Downloads and hash-checks the case documents once (a DocumentError says which one failed), then benches each profile in order."""
    cases = load_cases(cases_file)
    if labels and (message := unknown_label_companies(cases, labels)):
        raise ValueError(message)
    try:
        await asyncio.to_thread(ensure_documents, cases, cases_file.parent / "documents.json", documents_dir)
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
        f"{e.correct}/{e.expected} correct ({_percent(e.accuracy)}), precision {_percent(e.precision)}, ${e.cost_usd:.2f}"
        + (f", {e.failed_companies} companies failed" if e.failed_companies else ""))
    docling = f", {report.routing['docling_pages']}/{report.pages} pages to Docling" if report.routing else ""
    return (f"{report.profile}: {report.documents} documents, {report.pages} pages, {_per_page(report)} s/page{docling}; "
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
