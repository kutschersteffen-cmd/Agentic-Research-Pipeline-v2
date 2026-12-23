"""Themes a project gets from Theme Lab (spec argus-project-screens, decision 24): a sent theme waits until a person takes
it. Taking brings its companies and its schema and replaces every other version of the theme, so at most one is taken."""

from __future__ import annotations

from arp.config import get_settings
from arp.domains.argus.projects import store
from arp.domains.argus.projects.addons import add_addon, remove_addon
from arp.domains.argus.projects.model import Project, ProjectSetup, Source
from arp.domains.argus.projects.schema_copy import copy_schema, project_fields
from arp.domains.argus.projects.sources import THEMES, counts
from arp.domains.argus.projects.store import Conflict, NotFound
from arp.schemas.datapoints import SchemaRef
from arp.storage.taxonomy_store import TaxonomyStore


def taxonomy_of(theme_id: str) -> str:
    return theme_id.rsplit(":", 1)[0]


def same_theme(schema_id: str, other: str) -> bool:
    """Two theme schemas (`sch_<taxonomy>_v<version>`) belong to versions of one theme."""
    return schema_id.rsplit("_v", 1)[0] == other.rsplit("_v", 1)[0]


def schema_of(project: Project, theme: Source) -> str | None:
    """The add-on that holds the theme's schema; None for the main schema."""
    if theme.schema_ref is None:
        return None
    return next((a.addon_id for a in project.addons if a.source_schema_ref.schema_id == theme.schema_ref.schema_id), None)


def _taken(project: Project) -> list[Source]:
    return [s for s in project.setup.sources if s.kind == "theme" and s.id in project.setup.themes_taken]


def companies_to_read(project: Project, addon_id: str | None) -> list[str]:
    """Whom a run over one schema reads: with a theme's schema not the companies only other themes brought, with
    any other schema the whole project."""
    taken = _taken(project)
    addon = project.addon(addon_id) if addon_id else None
    origin = addon.source_schema_ref if addon else project.source_schema_ref
    if origin is None or not any(t.schema_ref and same_theme(t.schema_ref.schema_id, origin.schema_id) for t in taken):
        return project.universe
    mine = {c for t in taken if schema_of(project, t) == addon_id for c in t.company_ids}
    others = {c for t in taken for c in t.company_ids} - mine
    return [c for c in project.universe if c not in others]


def _is_a_theme_schema(ref: SchemaRef | None) -> bool:
    """Whether Theme Lab made the schema: a person may have removed its theme since."""
    if ref is None or "_v" not in ref.schema_id:
        return False
    taxonomy, version = ref.schema_id.removeprefix("sch_").rsplit("_v", 1)
    return version.isdigit() and TaxonomyStore(get_settings().postgres_dsn).get(taxonomy, int(version)) is not None


def schemas_read_by_themselves(project: Project) -> list[str | None]:
    """What the worker's automatic runs read: the schemas of the taken themes, and the main schema. While themes are taken, a
    main schema that Theme Lab made is left out unless its version is one of them."""
    taken, main = _taken(project), project.source_schema_ref
    versions = [t.schema_ref.schema_id for t in taken if main and t.schema_ref and same_theme(t.schema_ref.schema_id, main.schema_id)]
    outdated = main.schema_id not in versions if versions else bool(taken) and project.project_id == THEMES and _is_a_theme_schema(main)
    return [*([] if outdated else [None]), *(a for t in taken if (a := schema_of(project, t)) is not None)]


def _waiting(project_id: str, setup: ProjectSetup, theme_id: str) -> Source:
    theme = next((s for s in setup.sources if s.kind == "theme" and s.id == theme_id), None)
    if theme is None:
        raise NotFound(f"Unknown theme: {theme_id}.")
    if counts(project_id, setup, theme):
        raise Conflict("This theme is taken already.")
    return theme


def receive_theme(project_id: str, theme: Source, by: str) -> None:
    """Stores a theme Theme Lab sent. It waits, in place of another version that waits; a version sent again replaces itself
    and stays taken when it was."""
    def change(stored: ProjectSetup) -> ProjectSetup:
        replaced = {theme.id}
        if theme.id not in stored.themes_taken:
            replaced |= {s.id for s in stored.sources if s.kind == "theme" and s.id not in stored.themes_taken and taxonomy_of(s.id) == taxonomy_of(theme.id)}
        return stored.model_copy(update={"sources": [*(s for s in stored.sources if s.kind != "theme" or s.id not in replaced), theme]})

    store.update_project(project_id, by, setup=change)


def _copy_theme_schema(project: Project, theme: Source, by: str) -> Project:
    """The project with a copy of the theme's schema: its main schema when it has none, else an add-on in place of the one of
    another version. A schema the project copied before is not copied again."""
    ref = theme.schema_ref
    if ref is None:  # sent before themes brought their schema along
        return project
    if project.schema_ref is None:
        return copy_schema(project, ref, by)
    outdated = [a.addon_id for a in project.addons
                if a.source_schema_ref.schema_id != ref.schema_id and same_theme(a.source_schema_ref.schema_id, ref.schema_id)]
    copied = {r.schema_id for r in (project.source_schema_ref, *(a.source_schema_ref for a in project.addons)) if r}
    if ref.schema_id not in copied:
        return add_addon(project.project_id, theme.label[:60], ref, by, replaces=outdated)
    for addon_id in outdated:
        project = remove_addon(project.project_id, addon_id, by)
    return project


def _moved_field(field_id: str | None, theme: Source, before: Project, after: Project) -> str | None:
    """The chosen field; one of another version of the theme becomes the same field of the new version, which new runs read."""
    chosen = next(((a, f) for a, f in project_fields(before) if f.field_id == field_id), None)
    if chosen is None or theme.schema_ref is None:
        return field_id
    addon = before.addon(chosen[0]) if chosen[0] else None
    origin = addon.source_schema_ref if addon else before.source_schema_ref
    if origin is None or not same_theme(origin.schema_id, theme.schema_ref.schema_id):
        return field_id
    fields, new = project_fields(after), schema_of(after, theme)
    moved = next((f.field_id for a, f in fields if a == new and f.source_field_id == chosen[1].source_field_id), None)
    return moved or (field_id if any(f.field_id == field_id for _, f in fields) else None)


def take_theme(project_id: str, theme_id: str, by: str) -> Project:
    """The schema first: when the write of the setup fails, taking the theme again finds the copy and finishes."""
    before = store.get_project(project_id)
    theme = _waiting(project_id, before.setup, theme_id)
    after = _copy_theme_schema(before, theme, by)
    taxonomy = taxonomy_of(theme_id)
    chosen = before.setup.revenue_share_fields.get(taxonomy)
    moved = _moved_field(chosen, theme, before, after)

    def change(stored: ProjectSetup) -> ProjectSetup:
        _waiting(project_id, stored, theme_id)
        others = {s.id for s in stored.sources if s.kind == "theme" and s.id != theme_id and taxonomy_of(s.id) == taxonomy}
        fields = dict(stored.revenue_share_fields)
        if moved != chosen and fields.get(taxonomy) == chosen:  # else someone chose another one meanwhile
            fields.pop(taxonomy)
            fields |= {taxonomy: moved} if moved else {}
        return stored.model_copy(update={
            "sources": [s for s in stored.sources if s.kind != "theme" or s.id not in others],
            "themes_taken": [*(t for t in stored.themes_taken if t not in others), theme_id],
            "revenue_share_fields": fields})

    return store.update_project(project_id, by, setup=change)


def drop_theme(project_id: str, theme_id: str, by: str) -> Project:
    def change(stored: ProjectSetup) -> ProjectSetup:
        waiting = _waiting(project_id, stored, theme_id)
        return stored.model_copy(update={"sources": [s for s in stored.sources if s != waiting]})

    return store.update_project(project_id, by, setup=change)
