"""Public facade for the Argus bounded context."""

from __future__ import annotations

from arp.argus.flows import FlowStore
from arp.argus.profiles import (
    AppSettings,
    ProfileMissing,
    ProfileOverrides,
    ProfileSettings,
    ProfileStore,
    app_settings,
    changed,
    check_extractor,
    check_models,
    check_search,
    effective,
    run_params,
    step_overrides,
    value_calls,
)
from arp.checks.modality import classify_modality
from arp.checks.numeric import candidates as number_candidates
from arp.checks.numeric import parse_number
from arp.checks.plausibility import (
    check_less_or_equal,
    check_part_of_whole,
    check_percentage,
    check_range,
    check_ratio,
    check_sign,
    check_sum_identity,
    check_sum_to_target,
)
from arp.checks.rules import evaluate_rules, rule_sentence
from arp.checks.runner import check_format
from arp.checks.schema_answers import Checked, Finding, Row, check_answers, question_lines, read_checked
from arp.checks.types import CheckContext
from arp.config import get_settings
from arp.db.fields import SchemaRegistry
from arp.domains.argus.calculations import chat as _calculation_chat
from arp.domains.argus.calculations.agent import CALCULATION_CAPABILITIES
from arp.domains.argus.calculations.step import after_run_or_decision as queue_calculations
from arp.domains.argus.calculations.step import calculations_with_table, recalculate_table
from arp.domains.argus.projects.datasets import all_datasets
from arp.domains.argus.projects.gaps import list_gaps
from arp.domains.argus.projects.model import Source as ProjectSource
from arp.domains.argus.projects.model import ThemeRating
from arp.domains.argus.projects.results import ProjectResults
from arp.domains.argus.projects.results import results as _project_results
from arp.domains.argus.projects.runs import NothingToRun as NothingToRun
from arp.domains.argus.projects.runs import RunStart, refresh_or_run, start_run
from arp.domains.argus.projects.store import ProjectError as ProjectError
from arp.domains.argus.projects.store import get_project as _get_project
from arp.domains.argus.projects.store import list_projects
from arp.domains.argus.projects.themes import receive_theme as add_to_project
from arp.domains.argus.values_read import read_values
from arp.extraction import pipeline as _extraction_pipeline
from arp.extraction.extractor_agent import format_evidence
from arp.extraction.field_graph import (
    closest_evidence,
    document_evidence,
    extract_one_field,
    field_evidence,
    merge_evidence,
    whole_report_evidence,
)
from arp.extraction.field_requests import request_fields
from arp.extraction.steps import MODES, StepSettings
from arp.ingestion.xbrl import XbrlFactSource
from arp.job_runtime.review_queue import queue_for_review
from arp.presets.registry import PRESETS
from arp.review.decide import bulk_accept, decide
from arp.walkthrough.view import build_walkthrough

DOMAIN_NAME = "argus"

# Ask ARP prepares changes of calculations and takes the arguments of their reads from the page (spec calculation-workbench, "In the chat")
is_calculation_change = _calculation_chat.is_change
prepare_calculation_change = _calculation_chat.prepare
apply_calculation_change = _calculation_chat.apply
calculation_read_args = _calculation_chat.read_args
calculation_names_line = _calculation_chat.names_line


def create_extraction_run(*args, **kwargs):
    """Create a new extraction run via Argus's extraction pipeline."""
    return _extraction_pipeline.create_extraction_run(*args, **kwargs)


async def execute_extraction_run(*args, **kwargs):
    """Execute an extraction run via Argus's extraction pipeline."""
    return await _extraction_pipeline.execute_extraction_run(*args, **kwargs)


def save_schema(schema):
    """Save `schema` as a new registry version (the registry behind `/api/extraction/schemas`)."""
    return SchemaRegistry(get_settings().postgres_dsn).save(schema)


def release_schema(schema_id: str, version: int, released_by: str | None = None):
    """Release one registry version of a schema."""
    return SchemaRegistry(get_settings().postgres_dsn).release(schema_id, version, released_by=released_by)


def project_results(project_id: str, run_store, flows, addon_id: str | None = None, sector: str | None = None) -> tuple[str, ProjectResults]:
    """The project's name and the results table it shows (the main schema, or the add-on's). `ProjectError` (404) for an
    unknown project or add-on."""
    project = _get_project(project_id)
    return project.name, _project_results(project, run_store, flows, addon_id, sector)


__all__ = [
    "MODES",
    "AppSettings",
    "ProfileMissing",
    "ProfileOverrides",
    "ProfileSettings",
    "ProfileStore",
    "StepSettings",
    "app_settings",
    "changed",
    "check_extractor",
    "check_models",
    "check_search",
    "effective",
    "run_params",
    "step_overrides",
    "value_calls",
    "DOMAIN_NAME",
    "FlowStore",
    "PRESETS",
    "ProjectError",
    "ProjectSource",
    "ThemeRating",
    "XbrlFactSource",
    "add_to_project",
    "CALCULATION_CAPABILITIES",
    "all_datasets",
    "build_walkthrough",
    "bulk_accept",
    "classify_modality",
    "create_extraction_run",
    "decide",
    "execute_extraction_run",
    "extract_one_field",
    "closest_evidence",
    "document_evidence",
    "field_evidence",
    "merge_evidence",
    "whole_report_evidence",
    "request_fields",
    "check_format",
    "check_less_or_equal",
    "check_part_of_whole",
    "check_percentage",
    "check_range",
    "check_ratio",
    "check_sign",
    "check_sum_identity",
    "check_sum_to_target",
    "evaluate_rules",
    "rule_sentence",
    "CheckContext",
    "format_evidence",
    "RunStart",
    "list_gaps",
    "list_projects",
    "project_results",
    "calculations_with_table",
    "queue_calculations",
    "recalculate_table",
    "queue_for_review",
    "read_values",
    "refresh_or_run",
    "start_run",
    "release_schema",
    "save_schema",
    "number_candidates",
    "parse_number",
    "Checked",
    "Finding",
    "Row",
    "check_answers",
    "question_lines",
    "read_checked",
]
