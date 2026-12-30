"""Step 2, Activities: check the boxes of the graph, submit the theme, and let a second person approve it."""

from __future__ import annotations

from typing import Literal
from uuid import uuid4

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from arp.core.auth import needs_second_person
from arp.db.fields import SchemaRegistry
from arp.db.postgres_models import ThemeGraphEdgeModel, ThemeGraphNodeModel, ThemeKnowledgeEntryModel
from arp.db.session import transaction
from arp.domains.rd_lab.governance import GovernanceError
from arp.domains.rd_lab.theme_builder import schema_draft
from arp.domains.rd_lab.theme_builder.describe import require_editable
from arp.domains.rd_lab.theme_builder.store import BuilderRecord, BuilderStore, SignOff
from arp.domains.rd_lab.theme_graph import Conflict, Invalid, NotFound, in_graph, read_graph_or_empty, require_writable
from arp.domains.rd_lab.theme_graph_models import GraphNode
from arp.domains.rd_lab.theme_graph_review import stamp_review
from arp.domains.rd_lab.theme_graph_schema import graph_words
from arp.research.taxonomy_schema import build_taxonomy_schema, schema_id_for
from arp.schemas.datapoints import DataPointSchema
from arp.schemas.taxonomy import Taxonomy, TaxonomyStatus
from arp.schemas.thematic import ActivityDefinition
from arp.storage.taxonomy_store import TaxonomyStore

BoxDecision = Literal["approve", "reject", "reopen"]
_STATUS = {"approve": "approved", "reject": "rejected", "reopen": "proposed"}


def _give_source(node: ThemeGraphNodeModel, taxonomy: Taxonomy) -> None:
    """An approved box needs a quote. A box that came from the theme's own activities rests on the activity's text."""
    if any(s["quote"].strip() for s in node.sources):
        return
    if node.activity_id is None:
        raise Invalid("This box has no source, so it cannot be approved.")
    node.sources = [{"title": f"Taxonomy {taxonomy.taxonomy_id} v{taxonomy.version}", "url": None, "doc_id": None, "page": None,
                     "quote": node.definition.strip() or node.name}]


def _settle_links(session: Session, taxonomy: Taxonomy, node: ThemeGraphNodeModel, user: str) -> None:
    """A link follows its two boxes: approved when both are, rejected when one is, else open."""
    edge = ThemeGraphEdgeModel
    edges = list(session.scalars(select(edge).where(
        in_graph(edge, taxonomy), or_(edge.from_node_id == node.node_id, edge.to_node_id == node.node_id))))
    status = dict(session.execute(select(ThemeGraphNodeModel.node_id, ThemeGraphNodeModel.status).where(in_graph(ThemeGraphNodeModel, taxonomy))).all())
    for row in edges:
        ends = {status[row.from_node_id], status[row.to_node_id]}
        status_now = next((s for s in ("rejected", "proposed") if s in ends), "approved")
        if row.status != status_now:
            row.sources = row.sources or node.sources
            stamp_review(row, status_now, user, "Follows its two boxes")


def decide_box(taxonomy: Taxonomy, builder: BuilderStore, node_id: str, decision: BoxDecision, reason: str, user: str) -> None:
    require_editable(taxonomy, builder)
    if decision == "reject" and not reason.strip():
        raise Invalid("Say in one sentence why the box does not fit.")
    with transaction() as session:
        node = session.get(ThemeGraphNodeModel, (taxonomy.taxonomy_id, taxonomy.version, node_id), with_for_update=True)
        if node is None:
            raise NotFound("Unknown box.")
        if node.kind == "Theme":
            raise Invalid("The theme itself is not a box to check.")
        if decision == "approve":
            _give_source(node, taxonomy)
        stamp_review(node, _STATUS[decision], user, reason.strip())
        session.flush()
        _settle_links(session, taxonomy, node, user)


MAX_WORDS, MAX_WORD_LENGTH = 60, 100


def _clean_words(words: list[str]) -> list[str]:
    """The search words without spaces at the ends, empty ones and repeats (case does not tell two words apart)."""
    seen: dict[str, str] = {}
    for word in (w.strip() for w in words):
        if word:
            seen.setdefault(word.casefold(), word)
    cleaned = list(seen.values())
    if len(cleaned) > MAX_WORDS:
        raise Invalid(f"At most {MAX_WORDS} search words for one activity.")
    if too_long := next((w for w in cleaned if len(w) > MAX_WORD_LENGTH), None):
        raise Invalid(f"A search word has at most {MAX_WORD_LENGTH} characters: {too_long[:30]}…")
    return cleaned


def set_words(taxonomies: TaxonomyStore, builder: BuilderStore, taxonomy: Taxonomy, node_id: str, words: list[str]) -> GraphNode:
    """A person replaces the search words of an activity box. The draft's activity gets the same words, so a word taken out does not come back
    when the theme is approved; the box keeps its status."""
    require_editable(taxonomy, builder)
    cleaned = _clean_words(words)
    with transaction() as session:
        node = session.get(ThemeGraphNodeModel, (taxonomy.taxonomy_id, taxonomy.version, node_id), with_for_update=True)
        if node is None:
            raise NotFound("Unknown box.")
        if node.kind != "BusinessActivity":
            raise Invalid("Only an activity has search words.")
        node.synonyms = cleaned
        session.flush()
        activity_id, shown = node.activity_id, GraphNode.model_validate(node)
    if activity_id:
        keywords = list(dict.fromkeys([shown.name, *cleaned]))

        def edit(draft: Taxonomy) -> Taxonomy:
            activities = [a.model_copy(update={"seed_keywords": keywords}) if a.activity_id == activity_id else a for a in draft.theme.activities]
            return draft.model_copy(update={"theme": draft.theme.model_copy(update={"activities": activities})})

        taxonomies.change_draft(taxonomy.taxonomy_id, taxonomy.version, edit)
    return shown


def submit_theme(taxonomy: Taxonomy, builder: BuilderStore, user: str) -> None:
    require_editable(taxonomy, builder)
    boxes = [n for n in read_graph_or_empty(taxonomy).nodes if n.kind != "Theme"]
    still_open = sum(n.status == "proposed" for n in boxes)
    if still_open:
        raise Conflict(f"{still_open} boxes are still to check.")
    if not any(n.kind == "BusinessActivity" and n.status == "approved" for n in boxes):
        raise Conflict("Approve at least one activity first: a run looks for activities in the filings.")

    def edit(record: BuilderRecord) -> None:
        record.sign_off = SignOff(state="in_review", submitted_by=user, submission=uuid4().hex)

    builder.change(taxonomy.taxonomy_id, taxonomy.version, edit)


CHANGED = "It was changed and submitted again since you opened it. Check what is new, then decide."


def require_not_in_review(builder: BuilderStore, taxonomy: Taxonomy) -> None:
    """The graph of a theme that waits for approval stays as it was submitted, whichever route changes it."""
    if builder.get(taxonomy.taxonomy_id, taxonomy.version).sign_off.state == "in_review":
        raise Conflict("This theme waits for approval. Take it back before you change it.")


def _in_review(record: BuilderRecord) -> None:
    if record.sign_off.state != "in_review":
        raise Conflict("This theme does not wait for approval.")


def take_back(taxonomy: Taxonomy, builder: BuilderStore, user: str) -> None:
    def edit(record: BuilderRecord) -> None:
        _in_review(record)
        if record.sign_off.submitted_by != user:
            raise GovernanceError("Only the person who submitted the theme can take it back.", 403)
        record.sign_off = SignOff()

    builder.change(taxonomy.taxonomy_id, taxonomy.version, edit)


def _second_person(record: BuilderRecord, user: str, submission: str, approves_own: bool = False) -> None:
    _in_review(record)
    if needs_second_person(user, [record.sign_off.submitted_by], approves_own):
        raise GovernanceError("You submitted this theme. Another person has to approve it.", 403)
    if record.sign_off.submission != submission:
        raise Conflict(CHANGED)


def send_back(taxonomy: Taxonomy, builder: BuilderStore, user: str, submission: str, reason: str) -> None:
    if not reason.strip():
        raise Invalid("Say what has to change.")

    def edit(record: BuilderRecord) -> None:
        _second_person(record, user, submission)
        record.sign_off = SignOff(state="sent_back", reason=reason.strip())

    builder.change(taxonomy.taxonomy_id, taxonomy.version, edit)


def _approved_activities(taxonomy: Taxonomy, not_in_theme: list[str]) -> list[ActivityDefinition]:
    """The activities a run looks for: the approved activity boxes, each with the definition the draft already has or a new one."""
    known = {a.activity_id: a for a in taxonomy.theme.activities}
    activities = []
    with transaction() as session:
        node = ThemeGraphNodeModel
        rows = session.scalars(select(node).where(
            in_graph(node, taxonomy), node.kind == "BusinessActivity", node.status == "approved").order_by(node.proposed_at, node.node_id))
        for row in rows:
            row.activity_id = row.activity_id or row.node_id  # the next version finds the box of this activity by it
            activity = known.get(row.activity_id) or ActivityDefinition(
                activity_id=row.activity_id, name=row.name, in_scope_description=row.definition or row.name,
                out_of_scope_description="; ".join(not_in_theme), seed_keywords=[row.name])
            words = list(dict.fromkeys([*activity.seed_keywords, *row.synonyms]))
            activities.append(activity.model_copy(update={"seed_keywords": words}))
        entry = ThemeKnowledgeEntryModel
        for row in session.scalars(select(entry).where(in_graph(entry, taxonomy), entry.status == "proposed")):
            stamp_review(row, "rejected", "system", "Not checked before the theme was approved")
    return activities


def ensure_schema(taxonomy: Taxonomy, registry: SchemaRegistry, user: str) -> DataPointSchema:
    """The released schema of an approved version. A theme approved before themes got a schema, or one whose schema is a draft from
    the catalogue, gets one generated and released; a draft with a stored choice waits for its approval on the Theme Machine."""
    if taxonomy.status != TaxonomyStatus.RATIFIED:
        raise Conflict("The theme is not approved yet, so there is no schema.")
    schema_id = schema_id_for(taxonomy.taxonomy_id, taxonomy.version)
    try:
        return registry.latest_released(schema_id)
    except KeyError:
        pass
    try:
        draft = registry.get(schema_id)  # one that was generated or edited, but not released
    except KeyError:
        draft = registry.save(build_taxonomy_schema(taxonomy, graph_words(taxonomy)))
    else:
        if schema_draft.has_choice(registry, taxonomy):
            raise Conflict(schema_draft.NOT_APPROVED)
    return registry.release(draft.schema_id, draft.version, released_by=user)


def released_schema_version(taxonomy: Taxonomy, registry: SchemaRegistry) -> int | None:
    """The version of the theme's released schema; none before it is built."""
    try:
        return registry.latest_released(schema_id_for(taxonomy.taxonomy_id, taxonomy.version)).version
    except KeyError:
        return None


def approve_theme(
    taxonomies: TaxonomyStore, builder: BuilderStore, registry: SchemaRegistry, taxonomy: Taxonomy, user: str, submission: str, approves_own: bool = False,
) -> Taxonomy:
    require_writable(taxonomy)
    record = builder.get(taxonomy.taxonomy_id, taxonomy.version)
    _second_person(record, user, submission, approves_own)
    theme = taxonomy.theme.model_copy(update={"activities": _approved_activities(taxonomy, record.not_in_theme)})
    taxonomies.replace_draft(taxonomy.taxonomy_id, taxonomy.version, taxonomy.name, theme)
    approved = taxonomies.ratify(taxonomy.taxonomy_id, taxonomy.version, user)
    builder.change(taxonomy.taxonomy_id, taxonomy.version, lambda r: setattr(r, "sign_off", SignOff(submitted_by=r.sign_off.submitted_by)))
    schema_draft.start_draft(taxonomies, registry, approved)  # a person with the role approver releases it on the Theme Machine
    return approved
