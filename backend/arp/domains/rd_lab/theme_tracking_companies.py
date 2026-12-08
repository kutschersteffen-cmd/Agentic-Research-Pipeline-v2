"""Theme tracking, slice 3: which universe companies the matching texts name, their role, and whether the company search
(the theme run of the same taxonomy) included them too (spec theme-tracking, `Companies, roles and the company search`).

`name_companies` is pure; `link_companies` reads the database; `assign_roles` calls the model. A company's entry in a
theme: `{company_id, company_uuid, name, mention_count, role, role_rationale, in_company_search, evidence}`.
"""

from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from collections.abc import Callable, Sequence
from uuid import UUID

from sqlalchemy import select

from arp.db import company_view
from arp.db.models import Run, RunResult, RunStatus
from arp.db.session import transaction
from arp.domains.rd_lab.theme_catalog import normalise
from arp.emerging_themes.company_role import classify_company_role
from arp.emerging_themes.entity_resolution import resolve_mention_companies
from arp.platform.llm.base import LLMClient
from arp.schemas.common import CompanyRef
from arp.schemas.emerging_themes import ExtractedTag, SignalItem
from arp.schemas.thematic import ActivityDefinition, ThemeDefinition

logger = logging.getLogger(__name__)

Hit = tuple[SignalItem, str, list[ActivityDefinition]]  # a matching item, its text, the activities it matches
COMPANY_EVIDENCE = 3
MIN_NAME_LENGTH = 4
ROLE_CONCURRENCY = 5


def _by_name(companies: Sequence[CompanyRef]) -> dict[str, list[CompanyRef]]:
    """The companies whose normalised name is long enough to search a text for, keyed by it (two companies can share one)."""
    by_name: dict[str, list[CompanyRef]] = defaultdict(list)
    for company in companies:
        if len(name := normalise(company.name)) >= MIN_NAME_LENGTH:
            by_name[name].append(company)
    return by_name


class Namer:
    """Finds the universe companies an item names: through its entity names, or by the company's own name as whole
    words in its text. Answers are remembered per item and entity name, since themes share items and names recur."""

    def __init__(self, companies: Sequence[CompanyRef]) -> None:
        self._companies = list(companies)
        self._by_id = {c.company_id: c for c in self._companies}
        self._by_name = _by_name(self._companies)
        self._resolved: dict[str, list[str]] = {}
        self._named: dict[str, list[CompanyRef]] = {}

    def named_in(self, item: SignalItem, text: str) -> list[CompanyRef]:
        if item.content_hash not in self._named:
            ids = set()
            for name in item.raw_entity_names:
                if name not in self._resolved:
                    self._resolved[name] = resolve_mention_companies([name], self._companies)
                ids.update(self._resolved[name])
            padded = f" {normalise(text)} "
            ids.update(c.company_id for n, same in self._by_name.items() if f" {n} " in padded for c in same)
            self._named[item.content_hash] = [self._by_id[i] for i in sorted(ids)]
        return self._named[item.content_hash]


def name_companies(hits: list[Hit], namer: Namer, evidence: Callable[[Hit], dict]) -> list[dict]:
    """The companies named in a theme's matching items (`hits`, newest first: (item, text, matched activities)), with the
    items that name each of them as evidence; most mentioned first, then by name."""
    named: dict[str, list[Hit]] = defaultdict(list)
    companies: dict[str, CompanyRef] = {}
    for hit in hits:
        item, text, _ = hit
        for company in namer.named_in(item, text):
            named[company.company_id].append(hit)
            companies[company.company_id] = company
    entries = [
        {
            "company_id": cid, "company_uuid": None, "name": companies[cid].name, "mention_count": len(items),
            "role": None, "role_rationale": None, "in_company_search": False,
            "evidence": [evidence(h) for h in items[:COMPANY_EVIDENCE]],
        }
        for cid, items in named.items()
    ]
    return sorted(entries, key=lambda e: (-e["mention_count"], e["name"]))


def _uuid_of(session, company: CompanyRef) -> UUID | None:
    uuid = company_view.resolve_ref(session, f"UNIVERSE:{company.company_id}")
    if uuid is None and company.ticker:
        uuid = company_view.resolve_ref(session, f"TICKER:{company.ticker}")
    return uuid


def _included(session, taxonomy_id: str, uuids: set[UUID]) -> set[UUID]:
    """The companies the latest completed theme run of the taxonomy included (at least one `include` verdict)."""
    run_id = session.scalar(
        select(Run.run_id)
        .where(Run.run_type == "theme", Run.status == RunStatus.COMPLETED, Run.params["taxonomy_id"].astext == taxonomy_id)
        .order_by(Run.created_at.desc(), Run.run_id.desc()).limit(1)
    )
    if run_id is None or not uuids:
        return set()
    rows = session.execute(select(RunResult.company_id, RunResult.result).where(RunResult.run_id == run_id, RunResult.company_id.in_(uuids)))
    return {cid for cid, result in rows if any(m.get("verdict") == "include" for m in result.get("company_matches") or [])}


def link_companies(dsn: str, document: dict, companies: Sequence[CompanyRef]) -> None:
    """Sets `company_uuid` and `in_company_search` on every company entry of the document."""
    by_id = {c.company_id: c for c in companies}
    entries = [(theme, e) for theme in document["themes"] for e in theme["companies"]]
    if not entries:
        return
    with transaction(dsn) as session:
        uuids = {cid: _uuid_of(session, by_id[cid]) for cid in {e["company_id"] for _, e in entries}}
        for taxonomy_id in {theme["taxonomy_id"] for theme, _ in entries}:
            included = _included(session, taxonomy_id, {u for u in uuids.values() if u})
            for theme, e in entries:
                if theme["taxonomy_id"] == taxonomy_id:
                    uuid = uuids[e["company_id"]]
                    e["company_uuid"] = str(uuid) if uuid else None
                    e["in_company_search"] = uuid in included


async def assign_roles(document: dict, definitions: dict[str, ThemeDefinition], companies: Sequence[CompanyRef], llm: LLMClient | None, max_calls: int) -> None:
    """One `classify_company_role` call per theme-company pair, most mentioned pairs first, at most `max_calls`; a
    failed or empty call leaves the role null. `definitions` maps candidate id to the tracked definition, whose name and description the model is given."""
    if llm is None or max_calls <= 0:
        return
    by_id = {c.company_id: c for c in companies}
    pairs = sorted(
        ((theme, e) for theme in document["themes"] for e in theme["companies"]),
        key=lambda p: (-p[1]["mention_count"], p[0]["name"], p[1]["company_id"]),
    )[:max_calls]
    gate = asyncio.Semaphore(ROLE_CONCURRENCY)

    async def classify(theme: dict, entry: dict) -> None:
        definition = definitions[theme["candidate_id"]]
        tags = [
            ExtractedTag(mention_id=ev["content_hash"], label=theme["name"], claim=ev["snippet"], quote=ev["snippet"])
            for ev in entry["evidence"]
        ]
        try:
            async with gate:
                result = await classify_company_role(by_id[entry["company_id"]], tags, definition.name, definition.description, llm)
        except Exception:  # noqa: BLE001 - a missing role never fails the tracking
            logger.exception("Company role failed for %s in %s", entry["company_id"], theme["name"])
            return
        if result is not None:
            entry["role"], entry["role_rationale"] = result[0].role.value, result[0].rationale

    await asyncio.gather(*(classify(theme, e) for theme, e in pairs))
