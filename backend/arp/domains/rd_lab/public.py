"""Public facade for the R&D Lab bounded context."""

from __future__ import annotations

from arp.domains.rd_lab.bom import import_boms, list_boms, parse_file, review_line, show_bom
from arp.domains.rd_lab.bom_models import Bom, BomLine
from arp.domains.rd_lab.company_risks import public as company_risks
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
    GovernanceError,
    RedactedExportResult,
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
from arp.domains.rd_lab.theme_builder.values import RUN_TYPE as VALUES_RUN_TYPE
from arp.domains.rd_lab.theme_builder.values import execute_values_run
from arp.domains.rd_lab.theme_builder.values import read_after_theme_run as read_values_after_theme_run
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
    NodeIn,
    QueryThemeGraphResponse,
    ReviewIn,
    Status,
    TraceResponse,
)
from arp.domains.rd_lab.theme_graph_review import add_entry, open_proposal_count, review_item
from arp.domains.rd_lab.theme_graph_schema import graph_words
from arp.domains.rd_lab.theme_graph_trace import Direction, trace_graph
from arp.domains.rd_lab.theme_graph_turtle import export_turtle
from arp.domains.rd_lab.theme_tracking import (
    TrackingError,
    driver_trends,
    ledger_themes,
    load_documents,
    query_plan,
    run_line,
    theme_trends,
    track_after_scan,
    track_week,
    tracking_lines,
)
from arp.domains.rd_lab.theme_tracking import (
    query_groups as tracked_query_groups,
)
from arp.domains.rd_lab.universe_companies import UnknownUniverseSource, universe_source_companies
from arp.domains.rd_lab.universe_sources import (
    CascadeCompany,
    UniverseSourcesResponse,
    collect_universe_sources,
)
from arp.domains.rd_lab.workspace_store import (
    ThemeWorkspaceStore,
    WorkspaceConflictError,
)
from arp.emerging_themes.pipeline import run_emerging_themes
from arp.research.pipeline import create_theme_run, execute_theme_run
from arp.research.theme_exposures import (
    NotSynced,
    sync_after_finish,
    sync_run_exposures,
    theme_run_ids,
)
from arp.storage.taxonomy_store import TaxonomyStore
from arp.storage.topic_store import TopicStateStore

DOMAIN_NAME = "rd_lab"

__all__ = [
    "VALUES_RUN_TYPE",
    "execute_values_run",
    "read_values_after_theme_run",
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
    "UnknownUniverseSource",
    "universe_source_companies",
    "DOMAIN_NAME",
    "CatalogError",
    "CatalogRow",
    "CodeIn",
    "CodeReviewIn",
    "Direction",
    "NotSynced",
    "EdgeIn",
    "EntryIn",
    "GovernanceError",
    "Graph",
    "GraphEdge",
    "GraphEntry",
    "GraphNode",
    "NodeCode",
    "NodeIn",
    "QueryThemeGraphResponse",
    "RdLabRelationSource",
    "RdLabThemeSource",
    "RedactedExportResult",
    "ReviewIn",
    "SeedResult",
    "Status",
    "TaxonomyStore",
    "ThemeGraphError",
    "ThemeWorkspaceStore",
    "TopicStateStore",
    "TraceResponse",
    "TrackingError",
    "UniverseSourcesResponse",
    "WorkspaceConflictError",
    "add_edge",
    "add_entry",
    "add_node",
    "box_counts",
    "check_graph",
    "collect_universe_sources",
    "create_theme_run",
    "execute_theme_run",
    "export_json",
    "export_turtle",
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
    "propose_code",
    "radar_rows",
    "read_graph",
    "read_graph_or_empty",
    "review_code",
    "review_item",
    "review_line",
    "open_proposal_count",
    "run_line",
    "run_draft",
    "run_emerging_themes",
    "sector_gaps",
    "seed_codes",
    "seed_rows",
    "show_bom",
    "suggest_merges",
    "sync_after_finish",
    "sync_run_exposures",
    "taxonomy_rows",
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
