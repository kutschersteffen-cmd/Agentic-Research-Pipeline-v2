"""How a company is linked to a theme (spec theme-lab-link-types, slice 1): makes it, supplies parts, runs it, holds a stake or is a
partner, develops it. One model call over the passages the matches found; the three calls that decide in or out stay as they are.

Code finds every quote in the passages the model was shown, and what is stored is the draft with where each quote was found. Which
links count is derived when the ratings are read, in `arp/domains/rd_lab/theme_builder/ratings.py`."""

from __future__ import annotations

from typing import Literal, get_args
from urllib.parse import quote as url_quote

from pydantic import BaseModel, Field

from arp.config import Settings
from arp.domains.argus.public import document_evidence, merge_evidence
from arp.grounding import ground_citations
from arp.platform.llm.base import LLMClient, LLMUsage
from arp.research.company_reading import MAX_TOKENS, Proven, Quote, format_evidence
from arp.schemas.common import Citation, DocumentChunk, SourceDocument
from arp.schemas.thematic import CompanyMatch, MatchVerdict, ThemeDefinition

MAX_PASSAGES = 60
LinkType = Literal["makes", "supplies", "uses", "holds", "develops"]
LINK_TYPES: tuple[str, ...] = get_args(LinkType)  # the order of the table below, and of every list of links
LINK_NAMES: dict[str, str] = {
    "makes": "Makes it", "supplies": "Supplies parts", "uses": "Runs it", "holds": "Holds a stake or is a partner", "develops": "Develops it"}


class Link(BaseModel):
    type: LinkType
    activity_id: str
    evidence: Quote


class CompanyLinksDraft(BaseModel):
    links: list[Link] = Field(default_factory=list, description="Every type of link the passages prove; empty if they prove none.")


class LinkDocument(BaseModel):
    title: str
    url: str | None = None


class ProvenQuote(Proven):
    document: LinkDocument | None = None  # where the quote was found; none for a quote that was not found


class ProvenLink(Link):
    evidence: ProvenQuote


class StoredLinks(BaseModel):
    """What a result row keeps under `company_links`."""

    links: list[ProvenLink] = Field(default_factory=list)


def cited_document(cited: dict) -> tuple[str, str | None]:
    """The title and the address a person opens for a grounded citation (as a dict): an uploaded file's raw address, else the source's own."""
    title = cited.get("source_filename") or cited.get("location") or str(cited["doc_type"])
    if cited.get("company_id") and cited.get("source_filename"):
        return title, f"/api/documents/{cited['company_id']}/{cited['doc_type']}/{url_quote(cited['source_filename'])}/raw"
    return title, cited.get("source_url")


# --- which passages -----------------------------------------------------------------------------------------------------


def link_passages(matches: list[CompanyMatch], documents: dict[str, SourceDocument]) -> list[DocumentChunk]:
    """The passages of the matches that have evidence, each once, at most 60: first those of the matches that include the company, then
    the others; within a group the best passage of each match in the order of the activities, then the second best of each, and so on."""
    selected = [m for m in matches if m.evidence_status == "selected"]
    included = [m for m in selected if m.verdict == MatchVerdict.INCLUDE]
    chosen: dict[str, DocumentChunk] = {}
    for group in (included, [m for m in selected if m not in included]):
        ranked = [sorted(m.evidence, key=lambda e: e.rank or len(m.evidence) + 1) for m in group]
        for position in range(max((len(refs) for refs in ranked), default=0)):
            for refs in ranked:
                ref = refs[position] if position < len(refs) else None
                doc = documents.get(ref.doc_id) if ref else None
                if ref is None or doc is None or ref.char_start is None or ref.char_end is None or ref.chunk_id in chosen:
                    continue
                chosen[ref.chunk_id] = DocumentChunk(
                    chunk_id=ref.chunk_id, doc_id=doc.doc_id, company_id=doc.company_id, doc_type=doc.doc_type, section=ref.section, page=ref.page,
                    text=doc.full_text[ref.char_start:ref.char_end], char_start=ref.char_start, char_end=ref.char_end)
    return list(chosen.values())[:MAX_PASSAGES]


def selection_passages(theme: ThemeDefinition, matches: list[CompanyMatch], documents: list[SourceDocument], settings: Settings) -> list[DocumentChunk]:
    """The passages today's selection gives for the activities of the matches that have evidence (at most `MAX_PASSAGES`), for a run whose matches
    hold only the passages a citation names: the best of each activity first, then the second best of each, and so on."""
    wanted = {m.activity_id for m in matches if m.evidence_status == "selected"}
    rankings = [document_evidence(documents, f"{a.name} {a.in_scope_description}", list(a.seed_keywords), settings)
                for a in theme.activities if a.activity_id in wanted]
    return merge_evidence(rankings, MAX_PASSAGES)


# --- the call -----------------------------------------------------------------------------------------------------------

_TABLE = "\n".join(f"- {t} ({LINK_NAMES[t]}): {m}" for t, m in {
    "makes": "makes or sells the product or service of the activity itself, also through a company it controls",
    "supplies": "makes parts, materials, machines or software that go into it",
    "uses": "buys, runs or uses it in its own business",
    "holds": "holds a stake in, finances or partners with a company that makes or runs it",
    "develops": "researches, develops or tests it or a part for it, without a sale in the report"}.items())

_SYSTEM = """\
You read passages of one company's reports for a theme and name how the company is linked to it.

Theme: {name}. {description}

Activities of the theme:
{activities}

The types of link:
{table}

Rules:
- Name every type the passages prove, once for each activity it concerns. Give the id of that activity.
- A plan, a market description or the statement that others do it is no link.
- A plant the company ordered, builds or runs is `uses`, not `develops`; `develops` is work on the technology itself. Running its own technology as a test or demonstration stays `develops`.
- A business, project or stake that the report says was abandoned, divested or written off is no link. A company that still sells the product keeps `makes`, also after a write-down or with a plan to stop.
- If you name `makes` for an activity, name neither `develops` nor `holds` for the same product.
- Buying from or selling to a company is no partnership.
- Every quote is copied word for word from one passage, with that passage's id.
- An empty list is a valid answer."""


def _system(theme: ThemeDefinition) -> str:
    activities = "\n".join(f"- {a.activity_id}: {a.name}. {a.in_scope_description}" for a in theme.activities)
    return _SYSTEM.format(name=theme.name, description=theme.description, activities=activities, table=_TABLE)


def _grounded(link: Link, passages: list[DocumentChunk], documents: dict[str, SourceDocument], fuzzy: float) -> tuple[Citation, SourceDocument | None]:
    """The quote checked in the document of the passage the model named, then in the documents of the other shown passages: the matches of a company can come from several reports."""
    shown = {p.chunk_id: p for p in passages}
    named = shown.get(link.evidence.passage_id)
    candidates = [documents[d] for d in dict.fromkeys(p.doc_id for p in ([named] if named else []) + passages) if d in documents]
    cited = doc = None
    for doc in candidates:
        claim = Citation(doc_id=doc.doc_id, doc_type=doc.doc_type, quote=link.evidence.quote, passage_id=link.evidence.passage_id)
        (cited,) = ground_citations([claim], {doc.doc_id: doc}, fuzzy, passages=shown)
        if cited.grounded:
            break
    if cited is None:
        (cited,) = ground_citations([Citation(doc_id="", doc_type=passages[0].doc_type, quote=link.evidence.quote, passage_id=link.evidence.passage_id)], {}, fuzzy, passages=shown)
    return cited, doc


def _proven(draft: CompanyLinksDraft, theme: ThemeDefinition, passages: list[DocumentChunk], documents: dict[str, SourceDocument], fuzzy: float) -> StoredLinks:
    """The draft without a link to an activity the theme does not have, and for every quote whether it stands in a passage the model was shown."""
    known = {a.activity_id for a in theme.activities}
    links = []
    for link in draft.links:
        if link.activity_id not in known:
            continue
        cited, doc = _grounded(link, passages, documents, fuzzy)
        document = None
        if cited.grounded and doc is not None:
            title, url = cited_document(cited.model_dump(mode="json"))
            document = LinkDocument(title=title, url=url)
        links.append(ProvenLink(type=link.type, activity_id=link.activity_id, evidence=ProvenQuote(
            quote=cited.quote, passage_id=cited.passage_id or link.evidence.passage_id, found=cited.grounded, page=cited.page, document=document)))
    return StoredLinks(links=links)


async def read_passages(
    theme: ThemeDefinition, company: str, passages: list[DocumentChunk], documents: dict[str, SourceDocument], *, llm: LLMClient, settings: Settings,
) -> tuple[StoredLinks, list[LLMUsage]]:
    """The call over given passages."""
    draft, usage = await llm.complete_structured(
        system=_system(theme), prompt=f"Company: {company}\n\nPassages:\n{format_evidence(passages)}", output_model=CompanyLinksDraft, max_tokens=MAX_TOKENS)
    return _proven(draft, theme, passages, documents, settings.grounding_fuzzy_threshold), [usage]


async def read_links(
    theme: ThemeDefinition, company: str, documents: list[SourceDocument], matches: list[CompanyMatch], *, llm: LLMClient, settings: Settings,
    whole_report: bool = False,
) -> tuple[StoredLinks | None, list[LLMUsage]]:
    """The company's links, or None: no match has passages to read. With `whole_report` the matches hold only cited passages, so the
    passages come from today's selection."""
    by_id = {d.doc_id: d for d in documents}
    passages = selection_passages(theme, matches, documents, settings) if whole_report else link_passages(matches, by_id)
    if not passages:
        return None, []
    return await read_passages(theme, company, passages, by_id, llm=llm, settings=settings)
