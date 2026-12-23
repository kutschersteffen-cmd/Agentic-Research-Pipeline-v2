"""What the pages of the project Themes show per theme (spec argus-project-screens, decision 24): the list as Theme Lab sent
it, whether the companies have a report, their open values and the last run. Only reads."""

from __future__ import annotations

import uuid
from collections import Counter

from pydantic import BaseModel, Field
from sqlalchemy import select

from arp.argus.flows import safe_key
from arp.config import get_settings
from arp.core.auth import Principal
from arp.db.companies import universe_keys
from arp.db.fields import SchemaRegistry
from arp.db.models import Company, RunCompany
from arp.db.runs import RunStore
from arp.db.session import transaction
from arp.domains.argus.projects.documents import companies_with_document
from arp.domains.argus.projects.model import Project, Source, ThemeRating
from arp.domains.argus.projects.schema_copy import project_fields
from arp.domains.argus.projects.sources import counts
from arp.domains.argus.projects.themes import same_theme
from arp.review.items import list_open_items
from arp.schemas.common import JobStatus, RunManifest
from arp.schemas.datapoints import FieldDefinition

_ENDED = (JobStatus.COMPLETED, JobStatus.PARTIALLY_COMPLETED)


class ThemeCompany(ThemeRating):
    name: str
    has_report: bool
    open: int = Field(description="Values of the theme's schema that wait for a person.")


class ShareField(BaseModel):
    field_id: str
    name: str
    unit: str | None
    addon_id: str | None = Field(description="The add-on whose schema has the field; null for the main schema.")


class ThemeView(BaseModel):
    id: str
    name: str
    version: int
    taken: bool
    sent_at: str | None
    addon_id: str | None = Field(description="The add-on that holds the theme's schema; null for the main schema.")
    schema_fields: list[str] = Field(description="The field names of the theme's schema.")
    revenue_share: ShareField | None = Field(description="Null without a chosen field, and when the field belongs to another theme's schema.")
    last_run_at: str | None
    companies: list[ThemeCompany]


class ProjectThemes(BaseModel):
    themes: list[ThemeView]


class _Work:
    """What the views of all themes share, read once."""

    def __init__(self, project: Project, run_store: RunStore, principal: Principal) -> None:
        self.project = project
        self.themes = [s for s in project.setup.sources if s.kind == "theme"]
        ids = list({i for s in self.themes for i in s.company_ids})
        keys = [uuid.UUID(i) for i in ids]
        runs = [m for m in run_store.extraction_runs() if m.params.get("project_id") == project.project_id and not m.params.get("workbench_id")]
        with transaction() as session:
            self.names = {str(i): name for i, name in session.execute(select(Company.id, Company.name).where(Company.id.in_(keys)))}
            filed = universe_keys(session, [uuid.UUID(i) for i in self.names])
            self.asked: dict[str, set[str]] = {}
            for run_id, company in session.execute(select(RunCompany.run_id, RunCompany.company_id).where(
                    RunCompany.run_id.in_([m.run_id for m in runs]), RunCompany.company_id.in_(keys))):
                self.asked.setdefault(run_id, set()).add(str(company))
        self.ended = [m for m in runs if m.status in _ENDED]
        self.with_report = companies_with_document(ids, project.document_kinds)
        self.open = self._open_values(run_store, principal, runs, {safe_key(key).lower(): str(i) for i, key in filed.items()})
        chosen = project.setup.revenue_share_field
        self.share = next(((a, f) for a, f in project_fields(project) if f.field_id == chosen), None) if chosen else None

    def _open_values(self, run_store: RunStore, principal: Principal, runs: list[RunManifest], registry_id: dict[str, str]) -> Counter:
        """(add-on, registry company id) -> its open values."""
        addon = {m.run_id: m.params.get("project_addon") or None for m in runs}
        items = list_open_items(run_store, principal, project=self.project.project_id)
        return Counter((addon.get(i.run_id), registry_id.get(safe_key(str(i.payload.get("company_id"))).lower())) for i in items)


def _addon_of(project: Project, theme: Source) -> str | None:
    if theme.schema_ref is None:
        return None
    return next((a.addon_id for a in project.addons if a.source_schema_ref.schema_id == theme.schema_ref.schema_id), None)


def _share_field(work: _Work, theme: Source) -> ShareField | None:
    """The chosen field, unless it was made for another theme: its share of revenue would be wrong here."""
    if work.share is None:
        return None
    addon_id, field = work.share
    addon = work.project.addon(addon_id) if addon_id else None
    origin = addon.source_schema_ref if addon else work.project.source_schema_ref
    made_for = [t.id for t in work.themes if origin and t.schema_ref and same_theme(t.schema_ref.schema_id, origin.schema_id)]
    if made_for and theme.id not in made_for:
        return None
    return ShareField(field_id=field.field_id, name=field.name, unit=field.unit, addon_id=addon_id)


def _schema_fields(theme: Source) -> list[FieldDefinition]:
    ref = theme.schema_ref
    return SchemaRegistry(get_settings().postgres_dsn).get(ref.schema_id, ref.version).fields if ref else []


def _view(theme: Source, work: _Work) -> ThemeView:
    addon_id, taken = _addon_of(work.project, theme), counts(work.project.project_id, work.project.setup, theme)
    ids = set(theme.company_ids)
    label, version = theme.label, (theme.id or "").rsplit(":", 1)[-1]
    last = max((m.created_at for m in work.ended
                if taken and (m.params.get("project_addon") or None) == addon_id and ids & work.asked.get(m.run_id, set())), default=None)
    return ThemeView(
        id=theme.id, name=label.removesuffix(f" v{version}"), version=int(version), taken=taken,
        sent_at=theme.sent_at, addon_id=addon_id, schema_fields=[f.name for f in _schema_fields(theme)], revenue_share=_share_field(work, theme),
        last_run_at=last,
        companies=[ThemeCompany(**r.model_dump(), name=work.names[r.company_id], has_report=r.company_id in work.with_report,
                                open=work.open[addon_id, r.company_id] if taken else 0) for r in theme.ratings if r.company_id in work.names])


def project_themes(project: Project, run_store: RunStore, principal: Principal) -> ProjectThemes:
    work = _Work(project, run_store, principal)
    return ProjectThemes(themes=[_view(t, work) for t in work.themes])
