"""Public facade for the Transition Intel bounded context."""

from __future__ import annotations

from arp.domains.transition.analysis import company_detail, lever_audit, plan_analysis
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
from arp.domains.transition.scorecard.definition import ScorecardDefinition
from arp.domains.transition.scorecard.engine import evaluate_scorecard
from arp.domains.transition.scorecards import (
    create_scorecard,
    get_scorecard,
    list_scorecards,
    new_version,
    preview,
    ratify_version,
    update_version,
)
from arp.domains.transition.semantic import RunTransitionSource
from arp.domains.transition.store import WorkbenchError
from arp.transition_barrier import RUN_TYPE as BARRIER_RUN_TYPE
from arp.transition_barrier.dataset import check_rule_book
from arp.transition_barrier.ratings import Ratings, current_cell
from arp.transition_data.benchmarks import check_benchmarks, load_benchmarks, sector_for_isic

DOMAIN_NAME = "transition"

__all__ = [
    "BARRIER_RUN_TYPE",
    "DOMAIN_NAME",
    "CompanyInputs",
    "Ratings",
    "RunTransitionSource",
    "ScorecardDefinition",
    "Theme",
    "TransitionResearchDraft",
    "WorkbenchError",
    "approve_source",
    "barrier_matrix",
    "cell_history",
    "check_benchmarks",
    "check_rule_book",
    "company_detail",
    "create_project",
    "create_scorecard",
    "create_session",
    "latest_session",
    "current_cell",
    "document",
    "draft_for_session",
    "evaluate_scorecard",
    "extract",
    "get_project",
    "get_scorecard",
    "indicators",
    "lever_audit",
    "list_projects",
    "list_scorecards",
    "load_benchmarks",
    "load_draft_golden_cases",
    "new_version",
    "pathways",
    "plan_analysis",
    "preview",
    "propose_cell",
    "propose_criterion",
    "propose_indicator",
    "propose_pathway",
    "ratify_cell",
    "ratify_criterion",
    "ratify_indicator",
    "ratify_pathway",
    "ratify_version",
    "save_inputs",
    "score_draft_golden",
    "search",
    "sector_for_isic",
    "update_version",
    "upload",
]
