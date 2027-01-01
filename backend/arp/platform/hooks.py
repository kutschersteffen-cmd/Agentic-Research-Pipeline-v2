"""Decoupled runtime hooks between discovery event refresh and the extraction pipeline."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Iterable
from datetime import date
from typing import Any, NamedTuple

CreateExtractionFn = Callable[..., str]
ExecuteExtractionFn = Callable[..., Awaitable[str]]

_extraction_runner: tuple[CreateExtractionFn, ExecuteExtractionFn] | None = None


def register_extraction_runner(create_fn: CreateExtractionFn, execute_fn: ExecuteExtractionFn) -> None:
    """Register the extraction run creator and executor for event-driven refresh."""
    global _extraction_runner
    _extraction_runner = (create_fn, execute_fn)


def get_extraction_runner() -> tuple[CreateExtractionFn, ExecuteExtractionFn]:
    """Return the registered `(create_extraction_run, execute_extraction_run)` pair."""
    if _extraction_runner is None:
        raise RuntimeError("Extraction runner not registered; call arp.runtime.container.wire() at startup.")
    return _extraction_runner


SchemaProvider = Callable[[str], Any]

_schema_provider: SchemaProvider | None = None


def register_schema_provider(fn: SchemaProvider) -> None:
    """Register `fn(kind) -> DataPointSchema`: the schema a kind of extraction reads (spec schema-per-extraction)."""
    global _schema_provider
    _schema_provider = fn


def get_schema(kind: str) -> Any:
    """The schema of an extraction kind: the latest released version, else the one its module builds."""
    if _schema_provider is None:
        raise RuntimeError("Schema provider not registered; call arp.runtime.container.wire() at startup.")
    return _schema_provider(kind)


PresetProvider = Callable[[], list]

_preset_provider: PresetProvider | None = None


def register_preset_provider(fn: PresetProvider) -> None:
    """Register `fn() -> list[DataPointSchema]`: published presets listed after the bundled ones."""
    global _preset_provider
    _preset_provider = fn


def get_preset_provider() -> PresetProvider | None:
    """The registered preset provider, or None before `wire()` (bundled presets only then)."""
    return _preset_provider


ThemeTracker = Callable[..., Awaitable[None]]

_theme_tracker: ThemeTracker | None = None


def register_theme_tracker(fn: ThemeTracker) -> None:
    """Register `async fn(settings, signal_store, period, companies, llm)`: tracks the catalog's tracked themes after a full radar run."""
    global _theme_tracker
    _theme_tracker = fn


def get_theme_tracker() -> ThemeTracker | None:
    """The registered tracker, or None before `wire()` (no tracking then)."""
    return _theme_tracker


QueryTermsProvider = Callable[..., list[list[str]]]

_query_terms_provider: QueryTermsProvider | None = None


def register_query_terms_provider(fn: QueryTermsProvider) -> None:
    """Register `fn(settings) -> list[list[str]]`: extra queries (a group of terms each) the radar's EDGAR and GDELT sources add to their defaults."""
    global _query_terms_provider
    _query_terms_provider = fn


def get_query_terms_provider() -> QueryTermsProvider | None:
    """The registered provider, or None before `wire()` (default terms only then)."""
    return _query_terms_provider


ExposureSync = Callable[[Any, str], None]

_exposure_sync: ExposureSync | None = None


def register_exposure_sync(fn: ExposureSync) -> None:
    """Register `fn(run_store, run_id)`: stores a finished theme run's company exposures per theme graph node."""
    global _exposure_sync
    _exposure_sync = fn


def get_exposure_sync() -> ExposureSync | None:
    """The registered sync, or None before `wire()` (no exposures are stored then)."""
    return _exposure_sync


class PortfolioEmissions(NamedTuple):
    """The financed emissions (Scope 1 + 2) of one portfolio at one snapshot, and what they were computed from."""

    as_of: str
    tco2e: float
    per_eur_m: dict[str, float]  # position -> tCO2e per EUR m held
    simulated: bool


PortfolioEmissionsProvider = Callable[[str, "str | None"], dict[str, PortfolioEmissions]]

_portfolio_emissions_provider: PortfolioEmissionsProvider | None = None


def register_portfolio_emissions_provider(fn: PortfolioEmissionsProvider) -> None:
    """Register `fn(dsn, as_of) -> {portfolio_id: PortfolioEmissions}`: the Portfolios figure, for the alert rules."""
    global _portfolio_emissions_provider
    _portfolio_emissions_provider = fn


def get_portfolio_emissions_provider() -> PortfolioEmissionsProvider:
    """The registered provider. Raises before `wire()`: an alert rule must not pass over a limit in silence."""
    if _portfolio_emissions_provider is None:
        raise RuntimeError("Portfolio emissions provider not registered; call arp.runtime.container.wire() at startup.")
    return _portfolio_emissions_provider


RfpFigures = Callable[[date, bool], Callable[[str, Iterable], list]]

_rfp_figures: RfpFigures | None = None


def register_rfp_figures(fn: RfpFigures) -> None:
    """Register `fn(today, holdings) -> offer(question, used) -> [Figure]`: the StewardIQ figures an RFP answer may use
    (`holdings`: the person who asks may see holdings)."""
    global _rfp_figures
    _rfp_figures = fn


def get_rfp_figures() -> RfpFigures | None:
    """The registered provider, or None before `wire()` (no figures are offered then)."""
    return _rfp_figures


class RfpCaseStudies(NamedTuple):
    offer: Callable[[str], list]  # question -> the released case studies it may use
    current: Callable[[list[str]], dict]  # issue ids -> the version of each that is released now


_rfp_case_studies: RfpCaseStudies | None = None


def register_rfp_case_studies(access: RfpCaseStudies) -> None:
    """Register the released case studies an RFP answer may use and the lookup of what is released now."""
    global _rfp_case_studies
    _rfp_case_studies = access


def get_rfp_case_studies() -> RfpCaseStudies | None:
    """The registered access, or None before `wire()` (no case studies are offered then)."""
    return _rfp_case_studies


CalculationTrigger = Callable[[Any, str, Any], None]

_calculation_trigger: CalculationTrigger | None = None


def register_calculation_trigger(fn: CalculationTrigger) -> None:
    """Register `fn(run_store, run_id, settings)`: starts the calculation step of the project a run belongs to."""
    global _calculation_trigger
    _calculation_trigger = fn


def request_calculations(run_store: Any, run_id: str, settings: Any = None) -> None:
    """Asks for the calculation step after a run ended or a value of it was decided. Never raises: the run and the decision stand
    whatever the step does."""
    if _calculation_trigger is None:
        return
    try:
        _calculation_trigger(run_store, run_id, settings)
    except Exception:  # noqa: BLE001 - see the docstring
        logging.getLogger(__name__).warning("Calculations of run %s were not started", run_id, exc_info=True)


BarrierRating = Callable[[str, str, Any], str]

_barrier_rating: BarrierRating | None = None


def register_barrier_rating(fn: BarrierRating) -> None:
    """Register `fn(code, region, run_store) -> str`: the rating a transition barrier cell has now."""
    global _barrier_rating
    _barrier_rating = fn


def barrier_rating(code: str, region: str, run_store: Any) -> str:
    if _barrier_rating is None:
        raise RuntimeError("Barrier rating not registered; call arp.runtime.container.wire() at startup.")
    return _barrier_rating(code, region, run_store)


ReadContext = Callable[[str, dict[str, Any], dict[str, Any]], "dict[str, Any] | str | None"]

_read_context: ReadContext | None = None


def register_read_context(fn: ReadContext) -> None:
    """Register `fn(capability, args, context) -> args | text | None`: the arguments of a read as the page of the question gives them. A text
    says why the read cannot run; None: the read is not of this domain."""
    global _read_context
    _read_context = fn


def read_context(capability: str, args: dict[str, Any], context: dict[str, Any]) -> dict[str, Any] | str | None:
    return None if _read_context is None else _read_context(capability, args, context)


_reference_tables: Callable[[], list[Any]] | None = None


def register_reference_tables(fn: Callable[[], list[Any]]) -> None:
    """Register `fn() -> list[FormulaTable]`: the newest released version of every reference table."""
    global _reference_tables
    _reference_tables = fn


def reference_tables() -> list[Any]:
    return _reference_tables() if _reference_tables else []


_table_readers: dict[str, tuple[Callable[[str], list[str]], Callable[[str], None]]] = {}


def register_table_reader(domain: str, used_by: Callable[[str], list[str]], released: Callable[[str], None]) -> None:
    """Register what of a domain reads reference tables: `used_by(table_id)` names its formulas, `released(table_id)` calculates them again."""
    _table_readers[domain] = (used_by, released)


def table_used_by(table_id: str) -> list[str]:
    return [name for used_by, _ in _table_readers.values() for name in used_by(table_id)]


def table_released(table_id: str) -> None:
    """A table has a new version. Never raises: the release stands, and a result of the old version no longer counts as current."""
    for domain, (_, released) in _table_readers.items():
        try:
            released(table_id)
        except Exception:  # noqa: BLE001 - see the docstring
            logging.getLogger(__name__).warning("%s did not follow the release of table %s", domain, table_id, exc_info=True)
