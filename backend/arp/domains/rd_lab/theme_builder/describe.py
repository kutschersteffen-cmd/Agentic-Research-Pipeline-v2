"""Step 1, Theme Graph: start a theme from a description, from another theme's graph, or as a new version."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from arp.db.postgres_models import ThemeGraphEdgeModel, ThemeGraphModel, ThemeGraphNodeModel, ThemeKnowledgeEntryModel
from arp.db.session import transaction
from arp.domains.rd_lab.theme_builder.store import BuilderRecord, BuilderSource, BuilderStore, SignOff
from arp.domains.rd_lab.theme_graph import (
    Conflict,
    GraphExists,
    Invalid,
    copy_rows,
    in_graph,
    init_graph,
    require_writable,
    sync_activities,
)
from arp.domains.rd_lab.theme_graph_review import stamp_review
from arp.schemas.taxonomy import DerivationMethod, Taxonomy, TaxonomyStatus
from arp.schemas.thematic import ActivityDefinition, ThemeDefinition
from arp.storage.taxonomy_store import TaxonomyStore, VersionExists

STATED = "Stated in the description of the theme"


class ThemeActivity(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    belongs: bool = True


class Description(BaseModel):
    """The form of step 1."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=4000)
    sources: list[BuilderSource] = Field(default_factory=list, max_length=20)
    activities: list[ThemeActivity] = Field(min_length=1, max_length=40)
    signal_id: str | None = None


def _theme(body: Description, before: ThemeDefinition | None) -> ThemeDefinition:
    """The theme with the activities that belong to it. An activity keeps its id and its texts while its name stays."""
    if not any(a.belongs for a in body.activities):
        raise Invalid("Add at least one activity that belongs to the theme.")
    known = {a.name.casefold(): a for a in (before.activities if before else [])}
    outside = "; ".join(a.name for a in body.activities if not a.belongs)
    activities = [
        known[a.name.casefold()].model_copy(update={"out_of_scope_description": outside}) if a.name.casefold() in known
        else ActivityDefinition(name=a.name, in_scope_description=a.name, out_of_scope_description=outside, seed_keywords=[a.name])
        for a in body.activities if a.belongs
    ]
    base = before or ThemeDefinition(name=body.name, description=body.description)
    return base.model_copy(update={"name": body.name, "description": body.description, "activities": activities})


def ensure_graph(taxonomy: Taxonomy, user: str) -> None:
    try:
        init_graph(taxonomy, user)
    except GraphExists:
        sync_activities(taxonomy)


def _approve_stated_activities(taxonomy: Taxonomy, user: str) -> None:
    """The user's own description is the source of the activities it names, so they are not proposals to check again."""
    source = {"title": STATED, "url": None, "doc_id": None, "page": None, "quote": taxonomy.theme.description}
    with transaction() as session:
        nodes = list(session.scalars(select(ThemeGraphNodeModel).where(
            in_graph(ThemeGraphNodeModel, taxonomy), ThemeGraphNodeModel.status == "proposed",
            ThemeGraphNodeModel.activity_id.in_([a.activity_id for a in taxonomy.theme.activities]))))
        edges = list(session.scalars(select(ThemeGraphEdgeModel).where(
            in_graph(ThemeGraphEdgeModel, taxonomy), ThemeGraphEdgeModel.status == "proposed",
            ThemeGraphEdgeModel.relation == "INCLUDES_ACTIVITY",
            ThemeGraphEdgeModel.to_node_id.in_([n.node_id for n in nodes]))))
        for row in [*nodes, *edges]:
            row.sources = row.sources or [source]
            stamp_review(row, "approved", user, STATED)


def require_built(record: BuilderRecord) -> None:
    if record.build.state == "running":
        raise Conflict("The graph is being built. Wait until it is done.")


def _keep_form(record: BuilderRecord, body: Description) -> None:
    require_built(record)
    record.sources = body.sources
    record.not_in_theme = [a.name for a in body.activities if not a.belongs]
    record.signal_id = body.signal_id or record.signal_id
    record.sign_off = SignOff()


def create_theme(taxonomies: TaxonomyStore, builder: BuilderStore, body: Description, user: str) -> Taxonomy:
    taxonomy = taxonomies.create(body.name, _theme(body, None), DerivationMethod.MANUAL, "Described in the Theme Builder.")
    builder.change(taxonomy.taxonomy_id, taxonomy.version, lambda r: _keep_form(r, body))
    ensure_graph(taxonomy, user)
    _approve_stated_activities(taxonomy, user)
    return taxonomy


def change_theme(taxonomies: TaxonomyStore, builder: BuilderStore, taxonomy: Taxonomy, body: Description, user: str) -> Taxonomy:
    """Saves the form of a draft; the graph gets a box for a new activity and loses the box of a removed one."""
    require_editable(taxonomy, builder)
    theme = _theme(body, taxonomy.theme)
    builder.change(taxonomy.taxonomy_id, taxonomy.version, lambda r: _keep_form(r, body))
    changed = taxonomies.replace_draft(taxonomy.taxonomy_id, taxonomy.version, body.name, theme)
    ensure_graph(changed, user)
    _approve_stated_activities(changed, user)
    return changed


def require_editable(taxonomy: Taxonomy, builder: BuilderStore) -> BuilderRecord:
    require_writable(taxonomy)
    record = builder.get(taxonomy.taxonomy_id, taxonomy.version)
    if record.sign_off.state == "in_review":
        raise Conflict("This theme waits for approval. Take it back before you change it.")
    require_built(record)
    return record


def extend_theme(taxonomies: TaxonomyStore, builder: BuilderStore, base: Taxonomy, name: str, user: str) -> Taxonomy:
    """A new theme that starts with a copy of `base`'s approved boxes; `base` stays as it is."""
    taxonomy = taxonomies.create(
        name, base.theme.model_copy(update={"theme_id": ThemeDefinition(name=name, description="").theme_id, "name": name}),
        DerivationMethod.MANUAL, f"Started from {base.name} v{base.version}.")
    with transaction() as session:
        if session.get(ThemeGraphModel, (base.taxonomy_id, base.version)) is not None:
            session.add(ThemeGraphModel(taxonomy_id=taxonomy.taxonomy_id, taxonomy_version=1, created_by=user))
            session.flush()
            for model in (ThemeGraphNodeModel, ThemeGraphEdgeModel, ThemeKnowledgeEntryModel):
                copy_rows(session, model, base.taxonomy_id, base.version, taxonomy, approved_only=True)
    ensure_graph(taxonomy, user)
    _carry_form(builder, base, taxonomy)
    return taxonomy


def new_version(taxonomies: TaxonomyStore, builder: BuilderStore, base: Taxonomy, user: str) -> Taxonomy:
    """The next version of an approved theme, as a draft with the same graph."""
    if base.status != TaxonomyStatus.RATIFIED:
        raise Conflict("Only an approved theme gets a new version; change the draft instead.")
    try:
        taxonomy = taxonomies.new_version(base.taxonomy_id, base.theme, None, f"Started from version {base.version}.", after=base.version)
    except VersionExists:
        raise Conflict(f"Version {base.version + 1} has been started already. Work on that one.") from None
    ensure_graph(taxonomy, user)
    _carry_form(builder, base, taxonomy)
    return taxonomy


def _carry_form(builder: BuilderStore, base: Taxonomy, taxonomy: Taxonomy) -> None:
    before = builder.get(base.taxonomy_id, base.version)

    def edit(record: BuilderRecord) -> None:
        record.sources, record.not_in_theme = before.sources, before.not_in_theme

    builder.change(taxonomy.taxonomy_id, taxonomy.version, edit)
