"""Public facade for the R&D Lab bounded context."""

from __future__ import annotations

from arp.domains.rd_lab.bom import import_boms, list_boms, parse_file, review_line, show_bom
from arp.domains.rd_lab.bom_models import Bom, BomLine
from arp.domains.rd_lab.company_risks import public as company_risks
from arp.domains.rd_lab.downstream import (
    CohortRow,
    DownstreamHandoffLinks,
    OverlappingIssuer,
    PortfolioConcentrationRequest,
    PortfolioConcentrationResult,
    PortfolioHolding,
    StewardshipCohortMember,
    StewardshipCohortRequest,
    StewardshipCohortResult,
    ThemeCompanyExposure,
    ThemeConcentrationBreakdown,
    build_stewardship_cohort,
    compute_portfolio_concentration,
)
from arp.domains.rd_lab.drivers import (
    Driver,
    DriverDetail,
    DriverImportResult,
    DriverIn,
    DriverLink,
    DriverLinkIn,
    DriverLinkReviewIn,
    DriverPatch,
    create_driver,
    get_driver,
    import_drivers,
    list_drivers,
    propose_driver_link,
    review_driver_link,
    update_driver,
)
from arp.domains.rd_lab.drivers_impact import company_drivers, driver_impact
from arp.domains.rd_lab.governance import (
    ExportRow,
    ForkDraftRequest,
    GovernanceError,
    OverrideEntry,
    OverrideRequest,
    RatifyWorkspaceRequest,
    RedactedExportRequest,
    RedactedExportResult,
    SubmitReviewRequest,
    back_to_draft,
    build_redacted_export,
    fork_draft,
    ratify_workspace,
    record_override,
    snapshot_repo_for,
    submit_for_review,
)
from arp.domains.rd_lab.prefilter_cascade import (
    CascadeCompany,
    CascadeStep,
    DataRule,
    PreFilterCascadeRequest,
    PreFilterCascadeResult,
    UniverseSourceEntry,
    UniverseSourcesResponse,
    collect_universe_sources,
    evaluate_prefilter_cascade,
)
from arp.domains.rd_lab.preflight import (
    PreFlightCompany,
    PreFlightCompanyImpact,
    PreFlightRequest,
    PreFlightSummary,
    evaluate_preflight,
)
from arp.domains.rd_lab.research_folder.contents import GivenFigures
from arp.domains.rd_lab.research_folder.export import as_zip as research_folder_zip
from arp.domains.rd_lab.research_folder.folder import APPROVED_BY_A_PERSON as APPROVED_RESEARCH_STEPS
from arp.domains.rd_lab.research_folder.folder import STEPS as RESEARCH_STEPS
from arp.domains.rd_lab.research_folder.folder import ResearchFolder
from arp.domains.rd_lab.research_folder.folder import Run as ResearchRun
from arp.domains.rd_lab.research_folder.folder import Step as ResearchStep
from arp.domains.rd_lab.research_folder.folder import StepRecord as ResearchStepRecord
from arp.domains.rd_lab.research_folder.folder import StepState as ResearchStepState
from arp.domains.rd_lab.research_folder.folder import WatchPhase as ResearchWatchPhase
from arp.domains.rd_lab.research_folder.folder import next_step as next_research_step
from arp.domains.rd_lab.research_folder.folder import state_of as research_step_state
from arp.domains.rd_lab.research_folder.folder import watch_phase as research_watch_phase
from arp.domains.rd_lab.research_folder.run import start as start_research_run
from arp.domains.rd_lab.research_folder.store import ResearchFolderStore
from arp.domains.rd_lab.research_folder.watch import Choice as WatchChoice
from arp.domains.rd_lab.research_folder.watch import Decision as WatchDecision
from arp.domains.rd_lab.research_folder.watch import Limits as WatchLimits
from arp.domains.rd_lab.research_folder.watch import Reading as WatchReading
from arp.domains.rd_lab.research_folder.watch import Watch as ResearchWatch
from arp.domains.rd_lab.research_folder.watch import WatchItem, WatchReport, WatchRun, WatchState
from arp.domains.rd_lab.research_folder.watch import state_of_reading as watch_state
from arp.domains.rd_lab.research_folder.watch_run import look_for_reports as look_for_research_reports
from arp.domains.rd_lab.research_folder.watch_run import start as start_research_watch
from arp.domains.rd_lab.semantic import RdLabRelationSource, RdLabThemeSource
from arp.domains.rd_lab.theme_catalog import (
    STATUSES as CATALOG_STATUSES,
)
from arp.domains.rd_lab.theme_catalog import (
    CatalogError,
    import_rows,
    list_lines,
    listed,
    load_records,
    merge_candidates,
    parse_csv,
    radar_rows,
    sector_gaps,
    seed_rows,
    suggest_merges,
    taxonomy_rows,
    track_candidate,
    untrack_candidate,
)
from arp.domains.rd_lab.theme_catalog import (
    Row as CatalogRow,
)
from arp.domains.rd_lab.theme_catalog_adopt import adopt_folder
from arp.domains.rd_lab.theme_catalog_draft import (
    DRAFT_METHODS as CATALOG_DRAFT_METHODS,
)
from arp.domains.rd_lab.theme_catalog_draft import (
    make_drafter,
    run_draft,
)
from arp.domains.rd_lab.theme_graph import (
    ThemeGraphError,
    add_edge,
    add_node,
    box_counts,
    init_graph,
    load_taxonomy,
    read_graph,
    read_graph_or_empty,
)
from arp.domains.rd_lab.theme_graph_check import check_graph
from arp.domains.rd_lab.theme_graph_codes import (
    CodeIn,
    CodeReviewIn,
    NodeCode,
    SeedResult,
    list_codes,
    propose_code,
    review_code,
    seed_codes,
)
from arp.domains.rd_lab.theme_graph_io import export_json, import_json
from arp.domains.rd_lab.theme_graph_models import (
    EdgeIn,
    EntryIn,
    Graph,
    GraphEdge,
    GraphEntry,
    GraphNode,
    InitResult,
    NodeIn,
    QueryThemeGraphResponse,
    QueueItem,
    ReviewIn,
    SchemaPreview,
    Status,
    TraceResponse,
)
from arp.domains.rd_lab.theme_graph_review import add_entry, open_proposal_count, review_item, review_queue
from arp.domains.rd_lab.theme_graph_schema import graph_words, preview_schema
from arp.domains.rd_lab.theme_graph_synthesize import SynthesizeRequest, SynthesizeResult, synthesize_graph
from arp.domains.rd_lab.theme_graph_trace import Direction, trace_graph
from arp.domains.rd_lab.theme_graph_turtle import export_turtle
from arp.domains.rd_lab.theme_tracking import (
    TrackingError,
    driver_trends,
    ledger_themes,
    load_documents,
    query_plan,
    run_line,
    theme_detail,
    theme_trends,
    track_after_scan,
    track_week,
    tracking_lines,
)
from arp.domains.rd_lab.theme_tracking import (
    query_groups as tracked_query_groups,
)
from arp.domains.rd_lab.universe_companies import UnknownUniverseSource, universe_source_companies
from arp.domains.rd_lab.workspace_store import (
    ThemeWorkspace,
    ThemeWorkspaceStore,
    ThemeWorkspaceUpdate,
    WorkspaceConflictError,
)
from arp.emerging_themes.pipeline import run_emerging_themes
from arp.research.pipeline import create_theme_run, execute_theme_run
from arp.research.theme_exposures import (
    NotSynced,
    sync_after_finish,
    sync_after_graph_init,
    sync_run_exposures,
    theme_run_ids,
)
from arp.storage.taxonomy_store import TaxonomyStore
from arp.storage.topic_store import TopicStateStore

DOMAIN_NAME = "rd_lab"

__all__ = [
    "Driver",
    "DriverDetail",
    "DriverImportResult",
    "DriverIn",
    "DriverLink",
    "DriverLinkIn",
    "DriverLinkReviewIn",
    "DriverPatch",
    "company_drivers",
    "company_risks",
    "driver_trends",
    "create_driver",
    "driver_impact",
    "get_driver",
    "graph_words",
    "import_drivers",
    "list_drivers",
    "propose_driver_link",
    "review_driver_link",
    "update_driver",
    "adopt_folder",
    "Bom",
    "BomLine",
    "CATALOG_DRAFT_METHODS",
    "CATALOG_STATUSES",
    "CascadeCompany",
    "CascadeStep",
    "UnknownUniverseSource",
    "universe_source_companies",
    "DOMAIN_NAME",
    "DataRule",
    "CatalogError",
    "CatalogRow",
    "CodeIn",
    "CodeReviewIn",
    "Direction",
    "NotSynced",
    "EdgeIn",
    "EntryIn",
    "ExportRow",
    "ForkDraftRequest",
    "GovernanceError",
    "Graph",
    "GraphEdge",
    "GraphEntry",
    "GraphNode",
    "InitResult",
    "NodeCode",
    "NodeIn",
    "OverrideEntry",
    "OverrideRequest",
    "PreFilterCascadeRequest",
    "PreFilterCascadeResult",
    "PreFlightCompany",
    "PreFlightCompanyImpact",
    "PreFlightRequest",
    "PreFlightSummary",
    "QueryThemeGraphResponse",
    "QueueItem",
    "RatifyWorkspaceRequest",
    "RdLabRelationSource",
    "RdLabThemeSource",
    "RedactedExportRequest",
    "RedactedExportResult",
    "ReviewIn",
    "SchemaPreview",
    "SeedResult",
    "Status",
    "SubmitReviewRequest",
    "SynthesizeRequest",
    "SynthesizeResult",
    "TaxonomyStore",
    "ThemeGraphError",
    "ThemeWorkspace",
    "ThemeWorkspaceStore",
    "ThemeWorkspaceUpdate",
    "TopicStateStore",
    "TraceResponse",
    "TrackingError",
    "UniverseSourceEntry",
    "UniverseSourcesResponse",
    "WorkspaceConflictError",
    "add_edge",
    "add_entry",
    "CohortRow",
    "DownstreamHandoffLinks",
    "OverlappingIssuer",
    "PortfolioConcentrationRequest",
    "PortfolioConcentrationResult",
    "PortfolioHolding",
    "StewardshipCohortMember",
    "StewardshipCohortRequest",
    "StewardshipCohortResult",
    "ThemeCompanyExposure",
    "ThemeConcentrationBreakdown",
    "add_node",
    "back_to_draft",
    "box_counts",
    "build_redacted_export",
    "build_stewardship_cohort",
    "check_graph",
    "collect_universe_sources",
    "compute_portfolio_concentration",
    "create_theme_run",
    "evaluate_prefilter_cascade",
    "evaluate_preflight",
    "execute_theme_run",
    "export_json",
    "export_turtle",
    "fork_draft",
    "import_boms",
    "import_json",
    "import_rows",
    "init_graph",
    "ledger_themes",
    "list_boms",
    "list_codes",
    "list_lines",
    "listed",
    "load_documents",
    "load_records",
    "make_drafter",
    "load_taxonomy",
    "merge_candidates",
    "parse_csv",
    "parse_file",
    "preview_schema",
    "propose_code",
    "radar_rows",
    "ratify_workspace",
    "read_graph",
    "read_graph_or_empty",
    "record_override",
    "review_code",
    "review_item",
    "review_line",
    "open_proposal_count",
    "review_queue",
    "run_line",
    "run_draft",
    "run_emerging_themes",
    "sector_gaps",
    "seed_codes",
    "seed_rows",
    "show_bom",
    "snapshot_repo_for",
    "submit_for_review",
    "suggest_merges",
    "sync_after_finish",
    "sync_after_graph_init",
    "sync_run_exposures",
    "synthesize_graph",
    "taxonomy_rows",
    "theme_detail",
    "theme_run_ids",
    "theme_trends",
    "trace_graph",
    "track_after_scan",
    "track_candidate",
    "track_week",
    "query_plan",
    "tracked_query_groups",
    "tracking_lines",
    "untrack_candidate",
    "APPROVED_RESEARCH_STEPS",
    "GivenFigures",
    "RESEARCH_STEPS",
    "ResearchFolder",
    "ResearchFolderStore",
    "ResearchRun",
    "ResearchStep",
    "ResearchStepRecord",
    "ResearchStepState",
    "ResearchWatch",
    "ResearchWatchPhase",
    "WatchChoice",
    "WatchDecision",
    "WatchItem",
    "WatchLimits",
    "WatchReading",
    "WatchReport",
    "WatchRun",
    "WatchState",
    "look_for_research_reports",
    "research_watch_phase",
    "start_research_watch",
    "watch_state",
    "next_research_step",
    "research_folder_zip",
    "research_step_state",
    "start_research_run",
]
