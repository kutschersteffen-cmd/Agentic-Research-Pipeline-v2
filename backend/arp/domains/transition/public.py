"""Public facade for the Transition Intel bounded context."""

from __future__ import annotations

import arp.domains.transition.ratings as ratings
from arp.domains.transition.analysis import company_detail, plan_analysis
from arp.domains.transition.audit import evidence_audit
from arp.domains.transition.audit import lever_rows as lever_audit
from arp.domains.transition.barrier.dataset import check_rule_book
from arp.domains.transition.barrier.dataset import filter_scores as barrier_scores
from arp.domains.transition.barrier.dataset import sectors as barrier_sectors
from arp.domains.transition.barrier.ratings import Ratings, current_cell
from arp.domains.transition.barrier.register_mirror import RULEBOOK_SCHEMA_ID, build_rulebook_schema, mirror_from_data_dir
from arp.domains.transition.handoffs import (
    compose_schema,
    publish_preset,
    published_presets,
)
from arp.domains.transition.inputs import CompanyInputs, save_inputs
from arp.domains.transition.overlays import (
    barrier_matrix,
    cell_history,
    indicators,
    pathways,
    propose_cell,
    propose_criterion,
    propose_indicator,
    propose_pathway,
    ratify_cell,
    ratify_criterion,
    ratify_indicator,
    ratify_pathway,
)
from arp.domains.transition.projects import Theme, create_project, get_project, list_projects
from arp.domains.transition.reference_tables import (
    ReleaseTable,
    SaveTable,
    TableBody,
    TableList,
    TableView,
    create_table,
    get_table,
    list_tables,
    released_tables,
)
from arp.domains.transition.reference_tables import release as release_table
from arp.domains.transition.reference_tables import save_draft as save_table_draft
from arp.domains.transition.research import (
    TransitionResearchDraft,
    approve_source,
    create_session,
    document,
    draft_for_session,
    extract,
    latest_session,
    search,
    upload,
)
from arp.domains.transition.research_golden import load_cases as load_draft_golden_cases
from arp.domains.transition.research_golden import score as score_draft_golden
from arp.domains.transition.semantic import RunTransitionSource
from arp.domains.transition.store import WorkbenchError
from arp.schemas.transition_barrier import BARRIER_RUN_TYPE
from arp.transition_data.benchmarks import check_benchmarks, load_benchmarks, sector_for_isic

DOMAIN_NAME = "transition"

__all__ = [
    "ReleaseTable",
    "SaveTable",
    "TableBody",
    "TableList",
    "TableView",
    "create_table",
    "get_table",
    "list_tables",
    "release_table",
    "released_tables",
    "save_table_draft",
    "BARRIER_RUN_TYPE",
    "CompanyInputs",
    "DOMAIN_NAME",
    "RULEBOOK_SCHEMA_ID",
    "Ratings",
    "RunTransitionSource",
    "Theme",
    "TransitionResearchDraft",
    "WorkbenchError",
    "approve_source",
    "barrier_matrix",
    "barrier_scores",
    "barrier_sectors",
    "build_rulebook_schema",
    "cell_history",
    "check_benchmarks",
    "check_rule_book",
    "compose_schema",
    "company_detail",
    "create_project",
    "create_session",
    "latest_session",
    "current_cell",
    "document",
    "draft_for_session",
    "evidence_audit",
    "extract",
    "get_project",
    "indicators",
    "lever_audit",
    "list_projects",
    "load_benchmarks",
    "load_draft_golden_cases",
    "mirror_from_data_dir",
    "pathways",
    "plan_analysis",
    "propose_cell",
    "propose_criterion",
    "propose_indicator",
    "propose_pathway",
    "publish_preset",
    "published_presets",
    "ratings",
    "ratify_cell",
    "ratify_criterion",
    "ratify_indicator",
    "ratify_pathway",
    "save_inputs",
    "score_draft_golden",
    "search",
    "sector_for_isic",
    "upload",
]
