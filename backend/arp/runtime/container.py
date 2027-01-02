"""Explicit composition root wiring the 5 bounded contexts and runtime hooks at process startup."""

from __future__ import annotations

from types import ModuleType

from arp import standins
from arp.agent.skills import load_skills, set_skills
from arp.db.fields import SchemaRegistry
from arp.db.trace_store import PostgresTraceRecorder
from arp.domains import DOMAINS
from arp.orchestration.resume import register_run_type
from arp.platform import sec_client
from arp.platform.agent.catalog import register as register_capabilities
from arp.platform.hooks import (
    register_barrier_rating,
    register_calculation_trigger,
    register_exposure_sync,
    register_extraction_runner,
    register_portfolio_emissions_provider,
    register_preset_provider,
    register_query_terms_provider,
    register_read_context,
    register_rfp_case_studies,
    register_rfp_figures,
    register_schema_provider,
    register_theme_tracker,
)
from arp.platform.semantic.actions import ActionKind, register_action_executor
from arp.platform.semantic.registry import register_semantic_adapters
from arp.platform.trace import register_trace_recorder
from arp.runtime.extraction_kinds import schema_for
from arp.runtime.job_kinds import register_job_kinds
from arp.runtime.platform_capabilities import PLATFORM_CAPABILITIES

_capabilities_registered = False


def domain_facades() -> dict[str, ModuleType]:
    """Return the 5 vertical-slice bounded-context public facades keyed by domain name."""
    from arp.domains.argus import public as argus
    from arp.domains.data_hub import public as data_hub
    from arp.domains.rd_lab import public as rd_lab
    from arp.domains.stewardiq import public as stewardiq
    from arp.domains.transition import public as transition

    facades: dict[str, ModuleType] = {
        "stewardiq": stewardiq,
        "argus": argus,
        "transition": transition,
        "rd_lab": rd_lab,
        "data_hub": data_hub,
    }
    if tuple(facades.keys()) != DOMAINS:
        raise RuntimeError(f"domain_facades keys {tuple(facades.keys())} do not match DOMAINS {DOMAINS}")
    return facades


def wire() -> None:
    """Register cross-domain runtime hooks via domain public facades (idempotent)."""
    global _capabilities_registered
    from arp.domains.argus import public as argus
    from arp.domains.data_hub import public as data_hub
    from arp.domains.rd_lab import public as rd_lab
    from arp.domains.stewardiq import public as stewardiq
    from arp.domains.transition import public as transition

    register_extraction_runner(argus.create_extraction_run, argus.execute_extraction_run)
    register_schema_provider(lambda kind: schema_for(kind, SchemaRegistry()))
    register_job_kinds()
    register_run_type(rd_lab.VALUES_RUN_TYPE, rd_lab.execute_values_run)
    if (folder := standins.active_dir()) is not None:
        sec_client.use_stand_in(standins.StandInSec(folder))
    register_rfp_figures(stewardiq.rfp_figures)
    register_rfp_case_studies(stewardiq.rfp_case_studies)
    register_trace_recorder(PostgresTraceRecorder())
    register_preset_provider(transition.published_presets)
    register_barrier_rating(lambda code, region, run_store: transition.current_cell(code, region, run_store).rating.value)
    register_theme_tracker(rd_lab.track_after_scan)
    register_exposure_sync(rd_lab.sync_after_finish)
    register_calculation_trigger(argus.queue_calculations)
    register_read_context(argus.calculation_read_args)
    register_query_terms_provider(rd_lab.tracked_query_groups)
    register_portfolio_emissions_provider(data_hub.portfolio_summary.portfolio_emissions)
    register_semantic_adapters(
        MetricSource=data_hub.PostgresMetricSource(), EntityResolver=data_hub.PostgresEntityResolver(),
        FactSource=data_hub.PostgresFactSource(), HoldingsSource=data_hub.PortfolioHoldingsSource(),
        OperationsSource=data_hub.DataHubOperationsSource(), TransitionSource=transition.RunTransitionSource(),
        StewardshipSource=stewardiq.PostgresStewardshipSource(),
        ThemeSource=rd_lab.RdLabThemeSource(), RelationSource=rd_lab.RdLabRelationSource(),
        ActionStore=data_hub.PostgresActionStore(), CompanyGraphSource=data_hub.PostgresCompanyGraphSource(),
    )
    data_hub.register_default_action_executors()
    register_action_executor(ActionKind.PROPOSE_ENGAGEMENT_CHANGE, stewardiq.record_engagement_change)
    if not _capabilities_registered:
        register_capabilities(*PLATFORM_CAPABILITIES, *argus.CALCULATION_CAPABILITIES)
        set_skills(load_skills())
        _capabilities_registered = True
    from arp.agent.router import register_extra_read
    from arp.config import get_settings
    from arp.platform import telemetry
    from arp.runtime.wave1_capabilities import (
        DiscoverRequest,
        WorkspaceReadRequest,
        discover_capabilities,
        query_workspace,
        register_wave1_actions,
    )

    telemetry.configure_otlp(get_settings().otlp_endpoint)
    register_wave1_actions()
    register_extra_read(
        "query_workspace",
        "Read real Wave-1 workspaces (theme_lab, argus, rfp, reports)",
        WorkspaceReadRequest,
        query_workspace,
    )
    register_extra_read(
        "discover_capabilities",
        "Discover ARP capabilities, Wave-1 workspaces, and Kinetic Actions",
        DiscoverRequest,
        lambda req, _who: discover_capabilities(req),
    )
