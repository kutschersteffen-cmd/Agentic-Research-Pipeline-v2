"""Decoupled runtime hooks between discovery event refresh and the extraction pipeline."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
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


TransitionGradeProvider = Callable[[], dict[str, str]]
PresetProvider = Callable[[], list]

_transition_grade_provider: TransitionGradeProvider | None = None
_preset_provider: PresetProvider | None = None


def register_transition_grade_provider(fn: TransitionGradeProvider) -> None:
    """Register `fn() -> {issuer_id: grade}`: live ratified transition grades for the stewardship worklist."""
    global _transition_grade_provider
    _transition_grade_provider = fn


def get_transition_grade_provider() -> TransitionGradeProvider | None:
    """The registered grade provider, or None before `wire()` (no live grades then)."""
    return _transition_grade_provider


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
