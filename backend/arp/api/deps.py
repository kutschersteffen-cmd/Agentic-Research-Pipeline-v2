from __future__ import annotations

from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING

from fastapi import Depends, HTTPException, Request
from starlette.datastructures import UploadFile

from arp.agents.calibration_agent import CalibrationAgentScheduler
from arp.agents.taxonomy_researcher import TaxonomyResearcherScheduler
from arp.config import Settings, get_settings
from arp.db.session import require_dsn
from arp.discovery.scheduler import DiscoveryScheduler
from arp.discovery.site_finder import WebSearchClient, build_web_search_client
from arp.emerging_themes.scheduler import EmergingThemesScheduler, LightScanScheduler
from arp.emerging_themes.signal_store import SignalStore
from arp.ingestion.edgar import EdgarDocumentSource
from arp.ingestion.xbrl import XbrlFactSource
from arp.llm.factory import batch_settings, build_llm_client, build_verifier_llm_client
from arp.orchestration.publishing_scheduler import PublishingScheduler
from arp.platform.llm.base import LLMClient
from arp.platform.storage.document_blob_store import blob_store_for
from arp.platform.storage.indexing_config import IndexingConfig
from arp.portfolio.monitoring.scheduler import PortfolioMonitoringScheduler
from arp.publish.facts import PublishStore
from arp.review.analytics import ReviewAnalyticsScheduler
from arp.stewardship.config_store import StreamStore
from arp.storage.identifier_map import IdentifierMapStore
from arp.storage.postgres_engagement_store import PostgresEngagementStore
from arp.storage.topic_store import TopicStateStore

if TYPE_CHECKING:
    from arp.schemas.common import CompanyRef
    from arp.schemas.datapoints import DataPointSchema


def settings_dep() -> Settings:
    return get_settings()


async def read_capped(file: UploadFile, settings: Settings) -> bytes:
    """An upload part's bytes, or 413 once it is over `max_upload_bytes` (reads at most one byte more)."""
    data = await file.read(settings.max_upload_bytes + 1)
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(413, f"File is larger than the {settings.max_upload_bytes // 1_000_000} MB upload limit.")
    return data


def publish_store_dep(settings: Settings = Depends(settings_dep)) -> PublishStore:
    return PublishStore(require_dsn(settings))


def blob_store_dep(settings: Settings = Depends(settings_dep)):
    return blob_store_for(IndexingConfig.from_settings(settings))


from arp.argus.flows import FlowStore  # noqa: E402
from arp.retrieval.registry_factory import (  # noqa: E402, F401
    build_registry,
    get_document_content_store,
    get_registry,
)
from arp.storage.factories import (  # noqa: E402, F401
    get_portfolio_store,
    get_reporting_store,
    get_run_store,
    get_taxonomy_store,
)


def get_flow_store(settings: Settings = Depends(settings_dep)) -> FlowStore:
    return FlowStore(settings.runs_dir / "_flows")


def get_identifier_map(settings: Settings = Depends(settings_dep)) -> IdentifierMapStore:
    return IdentifierMapStore(settings.identifier_map_path, dsn=settings.postgres_dsn)


@lru_cache
def get_edgar_source() -> EdgarDocumentSource:
    """Shared with get_registry()'s EdgarDocumentSource in every respect
    except this one isn't tied to DocumentSourceRegistry -- used directly
    by identity resolution (arp/discovery/identity_pipeline.py) for
    EdgarDocumentSource.search_by_name, not for fetching filings."""
    settings = get_settings()
    return EdgarDocumentSource(
        settings.edgar_user_agent,
        settings.cache_dir,
        content_store=get_document_content_store(),
        submissions_ttl_hours=settings.edgar_submissions_ttl_hours,
        indexing_config=IndexingConfig.from_settings(settings),  # get_xbrl_source freezes tagged values into its blob store
    )


@lru_cache
def get_xbrl_source() -> XbrlFactSource:
    """CapEx/R&D totals resolved directly from SEC's structured XBRL
    companyfacts API, ahead of the LLM extraction pipeline for EDGAR
    filers -- see arp/ingestion/xbrl.py. Composes on the same
    EdgarDocumentSource instance get_edgar_source() already uses for CIK
    resolution, so no separate ticker-map fetch/cache is needed."""
    settings = get_settings()
    return XbrlFactSource(get_edgar_source(), settings.cache_dir, ttl_hours=settings.xbrl_facts_ttl_hours)


@lru_cache
def get_web_search_client() -> WebSearchClient:
    return build_web_search_client(get_settings().discovery_user_agent)


def get_llm_client() -> LLMClient:
    """Not cached: constructing raises a clear error if no API key is
    configured, and we want that error surfaced per-request rather than
    baked into a cached singleton at import time.
    """
    return build_llm_client(get_settings())


def get_verifier_llm_client() -> LLMClient:
    """The Verifier/Kritiker client, deliberately on a different model
    (settings.llm_verifier_model) than get_llm_client()'s extractor model
    -- see arp/llm/factory.py::build_verifier_llm_client."""
    return build_verifier_llm_client(get_settings())


@lru_cache
def get_scheduler() -> DiscoveryScheduler:
    return DiscoveryScheduler(get_settings(), get_run_store())


@lru_cache
def get_topic_store() -> TopicStateStore:
    settings = get_settings()
    return TopicStateStore(settings.emerging_themes_state_dir / "topics", dsn=settings.postgres_dsn)


@lru_cache
def _signal_store_for(dsn: str) -> SignalStore:
    return SignalStore(dsn)


def get_signal_store() -> SignalStore:
    return _signal_store_for(require_dsn(get_settings()))


get_signal_store.cache_clear = _signal_store_for.cache_clear  # type: ignore[attr-defined]


@lru_cache
def _emerging_themes_scheduler_for(state_dir: Path, dsn: str | None, batch_enabled: bool) -> EmergingThemesScheduler:
    settings = batch_settings(
        get_settings().model_copy(update={"emerging_themes_state_dir": state_dir}),
        batch_enabled,
    )
    # The factory builds a fresh client per run: a batching client must never be shared across runs.
    return EmergingThemesScheduler(
        settings,
        get_run_store(),
        get_topic_store(),
        llm_factory=lambda: build_llm_client(settings),
        signal_store=_signal_store_for(dsn) if dsn else None,
    )


def get_emerging_themes_scheduler() -> EmergingThemesScheduler:
    settings = get_settings()
    return _emerging_themes_scheduler_for(
        settings.emerging_themes_state_dir,
        settings.postgres_dsn,
        "emerging_themes" in settings.batch_scheduled_run_types,
    )


get_emerging_themes_scheduler.cache_clear = _emerging_themes_scheduler_for.cache_clear  # type: ignore[attr-defined]


@lru_cache
def _light_scan_scheduler_for(state_dir: Path, enabled: bool, dsn: str) -> LightScanScheduler:
    settings = get_settings().model_copy(
        update={"emerging_themes_state_dir": state_dir, "emerging_themes_light_scan_enabled": enabled}
    )
    return LightScanScheduler(settings, _signal_store_for(dsn))


def get_light_scan_scheduler() -> LightScanScheduler:
    settings = get_settings()
    return _light_scan_scheduler_for(
        settings.emerging_themes_state_dir,
        settings.emerging_themes_light_scan_enabled,
        require_dsn(settings),
    )


get_light_scan_scheduler.cache_clear = _light_scan_scheduler_for.cache_clear  # type: ignore[attr-defined]


@lru_cache
def get_taxonomy_researcher_scheduler() -> TaxonomyResearcherScheduler:
    return TaxonomyResearcherScheduler(
        get_settings(), get_run_store(), get_taxonomy_store(), get_llm_client, get_web_search_client()
    )


@lru_cache
def get_calibration_scheduler() -> CalibrationAgentScheduler:
    return CalibrationAgentScheduler(get_settings(), get_run_store(), get_registry())


@lru_cache
def get_portfolio_monitoring_scheduler() -> PortfolioMonitoringScheduler:
    return PortfolioMonitoringScheduler(get_settings(), get_portfolio_store())


@lru_cache
def get_publishing_scheduler() -> PublishingScheduler:
    return PublishingScheduler(get_settings(), get_portfolio_store(), get_run_store())


@lru_cache
def get_review_analytics_scheduler() -> ReviewAnalyticsScheduler:
    return ReviewAnalyticsScheduler(get_settings(), get_run_store())


@lru_cache
def get_engagement_store() -> PostgresEngagementStore:
    return PostgresEngagementStore(require_dsn(get_settings()))


@lru_cache
def get_stream_store() -> StreamStore:
    return StreamStore(get_settings().stewardship_streams_dir)


def resolve(request: Request, dep: Callable):
    """`dep()`, honouring the app's dependency overrides: for a store an endpoint needs only after the request is
    validated, so a missing database answers after a 403 or 422."""
    return request.app.dependency_overrides.get(dep, dep)()


def get_extraction_starter(request: Request) -> Callable[[DataPointSchema, list[CompanyRef], Settings], str]:
    """Creates and schedules a (non-trial) extraction run the way `POST /api/extraction/runs` does; returns its run_id.
    Raises when the run cannot be created."""

    def start(schema: DataPointSchema, companies: list[CompanyRef], settings: Settings) -> str:
        from arp.api.run_scheduling import schedule_llm_run
        from arp.extraction.pipeline import create_extraction_run, execute_extraction_run

        run_store = resolve(request, get_run_store)
        registry, xbrl_source = resolve(request, get_registry), resolve(request, get_xbrl_source)

        async def run(run_id: str, llm: LLMClient, verifier_llm: LLMClient) -> None:
            await execute_extraction_run(run_id, schema, companies, llm=llm, verifier_llm=verifier_llm, registry=registry,
                                         settings=settings, run_store=run_store, xbrl_source=xbrl_source)

        return schedule_llm_run(create_fn=lambda: create_extraction_run(schema, companies, settings, run_store), run=run,
                                settings=settings, run_store=run_store)

    return start
