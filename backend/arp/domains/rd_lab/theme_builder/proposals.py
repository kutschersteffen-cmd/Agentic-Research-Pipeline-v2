"""The model step of the Theme Builder: propose the boxes (materials, technologies, activities, uses) of a theme graph.

Every box and link enters the graph as `proposed`; a person checks each one in step 2. A box names its source: a quote
that stands word for word in an added document, else the user's own description that the model worked from.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import select

from arp.config import Settings
from arp.db.postgres_models import ThemeGraphNodeModel
from arp.db.session import transaction
from arp.domains.rd_lab.theme_builder.describe import require_built, require_editable
from arp.domains.rd_lab.theme_builder.store import BuilderRecord, BuilderSource, BuilderStore, BuildState, builder_key
from arp.domains.rd_lab.theme_graph import in_graph, insert_edge, insert_node, read_graph
from arp.domains.rd_lab.theme_graph_models import EdgeIn, Graph, NodeIn, Proposer, Source
from arp.grounding import is_grounded
from arp.ingestion.local_files import parse_file_to_text_with_pages
from arp.job_runtime.jobs import ORPHAN_AFTER_MINUTES, enqueue, has_active_job, settings_patch
from arp.platform.llm.base import LLMClient
from arp.research.taxonomy_sources.fetch import fetch_source_text
from arp.schemas.taxonomy import Taxonomy

logger = logging.getLogger(__name__)

JOB_KIND = "theme_graph_proposals"
METHODOLOGY = "theme-builder-1"
INTERRUPTED = "The step was interrupted. Start it again."
CHARS_PER_SOURCE = 20_000
MAX_NEW_WORDS = 20  # for one activity in one build

BoxKind = Literal["material", "technology", "activity", "application"]
_NODE_KIND = {"material": "InputMaterial", "technology": "ProductTechnology", "activity": "BusinessActivity", "application": "Application"}
# The one relation a link between two kinds of boxes stands for, in the direction the ontology allows.
_RELATIONS = {
    ("InputMaterial", "ProductTechnology"): "INPUT_TO",
    ("BusinessActivity", "ProductTechnology"): "PRODUCES",
    ("BusinessActivity", "InputMaterial"): "PRODUCES",
    ("ProductTechnology", "Application"): "USED_IN",
    ("InputMaterial", "InputMaterial"): "PROCESSED_INTO",
    ("ProductTechnology", "ProductTechnology"): "COMPONENT_OF",
}

_SYSTEM = """\
You build the value-chain graph of an investment theme. The graph has four kinds of boxes: material (a raw material or \
input), technology (a product or technology), activity (what a company does to belong to the theme) and application \
(what the products are used for).

Propose the boxes that are missing, at most 15, and link each one to the boxes it belongs with. A material links to \
the technologies it goes into, a technology to the activities that make it and to the applications it is used in. \
Use short names of one to five words, one thing per box. Never repeat a box that is already in the graph, and never \
propose something the user says does not belong to the theme. Propose a new activity only if the user asks for one or \
the theme has a clear gap.

For each box say in one or two sentences why it belongs. When a source excerpt supports it, copy one sentence from it \
word for word into `quote` and put the source's title into `source_title`; else leave both empty. Never invent a quote.

For every activity, those already in the graph included, also give its search words: the terms at least one of which \
stands in the report of any company in this activity. ARP does not read a report that has none of them. Give the plain \
single words in every form a report uses (electrolyser, electrolysis), the British and the American spelling, the \
wording of a report that avoids the technical word (hydrogen generation, hydrogen generator), and the German, French \
and Japanese word. Leave out words that most reports use, such as water or technology."""


class ProposedBox(BaseModel):
    kind: BoxKind
    name: str
    definition: str = Field(description="What this box is, in one sentence.")
    synonyms: list[str] = Field(default_factory=list, description="Other words a company filing uses for it.")
    why: str
    quote: str = ""
    source_title: str = ""
    links_to: list[str] = Field(default_factory=list, description="Names of the boxes it is directly linked to.")


class ActivityWords(BaseModel):
    activity: str = Field(description="The name of the activity box.")
    words: list[str]


class ProposedBoxes(BaseModel):
    boxes: list[ProposedBox]
    search_words: list[ActivityWords] = Field(default_factory=list, description="The search words of every activity.")


def _prompt(taxonomy: Taxonomy, record: BuilderRecord, graph: Graph, texts: list[tuple[BuilderSource, str]]) -> str:
    boxes = "\n".join(f"- {n.name} ({n.kind})" for n in graph.nodes if n.kind != "Theme")
    outside = "\n".join(f"- {name}" for name in record.not_in_theme) or "- nothing named"
    excerpts = "\n\n".join(f"Source: {s.title}\n{text}" for s, text in texts) or "none"
    return (
        f"Theme: {taxonomy.name}\nWhat it is about: {taxonomy.theme.description}\n\n"
        f"Does not belong to the theme:\n{outside}\n\nAlready in the graph:\n{boxes or '- nothing'}\n\n"
        f"What the user wants added: {record.build.instruction or 'everything that is missing around the activities'}\n\n"
        f"Source excerpts:\n{excerpts}"
    )


async def _text_of(source: BuilderSource, user_agent: str) -> str:
    if source.url:
        return (await fetch_source_text(source.url, user_agent) or "")[:CHARS_PER_SOURCE]
    if source.file:
        text, _, _ = await asyncio.to_thread(parse_file_to_text_with_pages, Path(source.file))
        return text[:CHARS_PER_SOURCE]
    return ""


def _source_of(box: ProposedBox, taxonomy: Taxonomy, texts: list[tuple[BuilderSource, str]]) -> Source:
    """The document the quote really stands in; without one the box rests on the description of the theme."""
    for source, text in texts:
        if box.quote.strip() and is_grounded(box.quote, text, fuzzy_threshold=1.0):
            return Source(title=source.title, url=source.url, quote=box.quote.strip())
    return Source(title="Description of the theme", quote=taxonomy.theme.description)


def _definition(box: ProposedBox) -> str:
    """What the box is and why it is proposed; an activity's definition goes into the schema, so it stays without the reason."""
    if box.kind == "activity" and box.definition.strip():
        return box.definition.strip()
    return f"{box.definition.strip()} {box.why.strip()}".strip()


def add_boxes(taxonomy: Taxonomy, graph: Graph, proposed: list[ProposedBox], texts: list[tuple[BuilderSource, str]], model: str) -> int:
    """Writes the boxes and links as proposals; returns the number of new boxes. A name the graph knows, rejected ones included, is skipped."""
    ids = {n.name.casefold(): (n.node_id, n.kind) for n in graph.nodes}
    theme_id = next(n.node_id for n in graph.nodes if n.kind == "Theme")
    proposer = Proposer(kind="model", id=model)
    added: list[tuple[ProposedBox, Source]] = []
    with transaction() as session:
        for box in proposed:
            key = box.name.strip().casefold()
            if not key or key in ids:
                continue
            source = _source_of(box, taxonomy, texts)
            node = insert_node(session, taxonomy, NodeIn(
                kind=_NODE_KIND[box.kind], name=box.name.strip()[:200], definition=_definition(box),
                synonyms=[s for s in dict.fromkeys(box.synonyms) if s.strip()][:8],
                sources=[source], proposer=proposer, methodology_version=METHODOLOGY))
            ids[key] = (node.node_id, node.kind)
            added.append((box, source))
        links = {(e.relation, e.from_node_id, e.to_node_id) for e in graph.edges}

        def link(relation: str, start: str, end: str, source: Source) -> None:
            if (relation, start, end) in links:
                return
            links.add((relation, start, end))
            insert_edge(session, taxonomy, EdgeIn(relation=relation, from_node_id=start, to_node_id=end, sources=[source],
                                                  proposer=proposer, methodology_version=METHODOLOGY))

        for box, source in added:
            node_id, kind = ids[box.name.strip().casefold()]
            if kind == "BusinessActivity":
                link("INCLUDES_ACTIVITY", theme_id, node_id, source)
            for name in box.links_to:
                other_id, other_kind = ids.get(name.strip().casefold(), (node_id, ""))
                if other_id == node_id:
                    continue
                if relation := _RELATIONS.get((kind, other_kind)):
                    link(relation, node_id, other_id, source)
                elif relation := _RELATIONS.get((other_kind, kind)):
                    link(relation, other_id, node_id, source)
    return len(added)


def add_search_words(taxonomy: Taxonomy, proposed: list[ActivityWords]) -> None:
    """Adds the words to the synonyms of the activity boxes, where the Activities step shows them and the run finds them."""
    # The prompt lists a box as "Name (BusinessActivity)", so a model may answer with that.
    words = {entry.activity.strip().removesuffix("(BusinessActivity)").strip().casefold(): entry.words for entry in proposed}
    with transaction() as session:
        for node in session.scalars(select(ThemeGraphNodeModel).where(
                in_graph(ThemeGraphNodeModel, taxonomy), ThemeGraphNodeModel.kind == "BusinessActivity")):
            given = dict.fromkeys(w.strip() for w in words.pop(node.name.casefold(), []))
            new = [w for w in given if w and w not in node.synonyms][:MAX_NEW_WORDS]
            node.synonyms = [*node.synonyms, *new]
    if words:
        logger.warning("Search words for activities that are not in the graph of %s: %s", taxonomy.taxonomy_id, ", ".join(words))


def begin(builder: BuilderStore, taxonomy: Taxonomy, instruction: str) -> None:
    """Marks the graph as being built; a second start while it runs is refused."""
    require_editable(taxonomy, builder)

    def edit(record: BuilderRecord) -> None:
        require_built(record)
        record.build = BuildState(state="running", instruction=instruction.strip(), started_at=datetime.now(UTC).isoformat())

    builder.change(taxonomy.taxonomy_id, taxonomy.version, edit)


def finish(builder: BuilderStore, taxonomy_id: str, version: int, error: str | None = None) -> None:
    def edit(record: BuilderRecord) -> None:
        if record.build.state == "running":
            record.build.state, record.build.error = ("failed", error[:500]) if error else ("idle", None)

    builder.change(taxonomy_id, version, edit)


def start(dsn: str, builder: BuilderStore, taxonomy: Taxonomy, instruction: str, settings: Settings) -> None:
    """Starts the background step that proposes boxes."""
    begin(builder, taxonomy, instruction)
    try:
        enqueue(dsn, JOB_KIND, {
            "theme": builder_key(taxonomy.taxonomy_id, taxonomy.version),  # the sweep finds the job by it
            "taxonomy_id": taxonomy.taxonomy_id, "version": taxonomy.version, "settings": settings_patch(settings)})
    except Exception as exc:
        finish(builder, taxonomy.taxonomy_id, taxonomy.version, f"Could not start: {exc}")
        raise


def sweep(dsn: str) -> int:
    """Builds that say `running` with no job behind them: failed, so that a person can start them again."""
    builder, cutoff, ended = BuilderStore(dsn), datetime.now(UTC) - timedelta(minutes=ORPHAN_AFTER_MINUTES), 0
    for key, record in builder.all().items():
        build = record.build
        if (build.state == "running" and build.started_at and datetime.fromisoformat(build.started_at) < cutoff
                and not has_active_job(dsn, JOB_KIND, "theme", key)):
            taxonomy_id, _, version = key.rpartition(":v")
            finish(builder, taxonomy_id, int(version), INTERRUPTED)
            ended += 1
    return ended


async def run_proposals(builder: BuilderStore, taxonomy: Taxonomy, llm: LLMClient, settings: Settings) -> None:
    """The background part. Never raises: a failure is shown on the Theme Graph step."""
    try:
        record = builder.get(taxonomy.taxonomy_id, taxonomy.version)
        read = await asyncio.gather(*(_text_of(s, settings.discovery_user_agent) for s in record.sources))
        texts = [(s, text) for s, text in zip(record.sources, read, strict=True) if text.strip()]
        graph = read_graph(taxonomy)
        answer, _ = await llm.complete_structured(
            system=_SYSTEM, prompt=_prompt(taxonomy, record, graph, texts), output_model=ProposedBoxes)
        add_boxes(taxonomy, graph, answer.boxes, texts, settings.llm_model)
        add_search_words(taxonomy, answer.search_words)
    except Exception as exc:  # noqa: BLE001 - whatever went wrong is told on the screen
        finish(builder, taxonomy.taxonomy_id, taxonomy.version, str(exc) or type(exc).__name__)
        return
    finish(builder, taxonomy.taxonomy_id, taxonomy.version)
