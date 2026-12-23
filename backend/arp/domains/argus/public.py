"""Public facade for the Argus bounded context."""

from __future__ import annotations

from arp.argus.flows import FlowStore
from arp.checks.modality import classify_modality
from arp.config import get_settings
from arp.db.fields import SchemaRegistry
from arp.domains.argus.projects.addons import add_addon, remove_addon
from arp.domains.argus.projects.model import Source as ProjectSource
from arp.domains.argus.projects.model import ThemeRating
from arp.domains.argus.projects.results import ProjectResults
from arp.domains.argus.projects.results import results as _project_results
from arp.domains.argus.projects.runs import refresh_or_run
from arp.domains.argus.projects.schema_copy import copy_schema
from arp.domains.argus.projects.setup import add_theme
from arp.domains.argus.projects.store import ProjectError as ProjectError
from arp.domains.argus.projects.store import get_project as _get_project
from arp.domains.argus.projects.store import list_projects
from arp.extraction import pipeline as _extraction_pipeline
from arp.extraction.extractor_agent import format_evidence
from arp.extraction.field_graph import document_evidence, field_evidence, merge_evidence
from arp.extraction.field_requests import request_fields
from arp.ingestion.xbrl import XbrlFactSource
from arp.job_runtime.review_queue import queue_for_review
from arp.presets.registry import PRESETS
from arp.review.decide import bulk_accept, decide
from arp.schemas.datapoints import SchemaRef
from arp.walkthrough.view import build_walkthrough

DOMAIN_NAME = "argus"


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


def add_to_project(project_id: str, theme: ProjectSource, schema_ref: SchemaRef, by: str, replaces: list[str]) -> None:
    """Hands a theme with its companies and ratings to a project and gives it a copy of `schema_ref`: as its schema when it
    has none, else as an add-on named like the theme. A schema the project copied before is not copied again. Add-ons copied
    from a schema in `replaces` (earlier versions of it) leave the project first, so versions don't use up its add-ons."""
    project = _get_project(project_id)
    copied = {ref.schema_id for ref in (project.source_schema_ref, *(a.source_schema_ref for a in project.addons)) if ref}
    if project.schema_ref is None:
        copy_schema(project, schema_ref, by)
    elif schema_ref.schema_id not in copied:
        for addon in project.addons:
            if addon.source_schema_ref.schema_id in replaces:
                remove_addon(project_id, addon.addon_id, by)
        add_addon(project_id, theme.label[:60], schema_ref, by)
    add_theme(project_id, theme, by)


__all__ = [
    "DOMAIN_NAME",
    "FlowStore",
    "PRESETS",
    "ProjectError",
    "ProjectSource",
    "ThemeRating",
    "XbrlFactSource",
    "add_to_project",
    "build_walkthrough",
    "bulk_accept",
    "classify_modality",
    "create_extraction_run",
    "decide",
    "execute_extraction_run",
    "document_evidence",
    "field_evidence",
    "merge_evidence",
    "request_fields",
    "format_evidence",
    "list_projects",
    "project_results",
    "queue_for_review",
    "refresh_or_run",
    "release_schema",
    "save_schema",
]
