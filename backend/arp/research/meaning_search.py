"""Similar meaning, the way of a run that needs a report (spec theme-lab-wide-search, slice 2).

At the start of a run, the reports of every company the list ranks are indexed with vectors. A company's score for an activity is the
highest cosine similarity between the vector of one of its passages and the vector of "{name} {in_scope_description}"; the `meaning_top`
companies with the highest score per activity have a hit. The scores are stored per run, so a continued run does not work them out again."""

from __future__ import annotations

import asyncio
import json
import logging

from arp.config import Settings
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.runs import RunStore
from arp.db.session import require_dsn
from arp.ingestion.base import filed_by_day
from arp.ingestion.edgar import without_later_documents, without_stale_filings
from arp.ingestion.registry import DocumentSourceRegistry
from arp.job_runtime.batch_runner import until_stopped
from arp.platform.llm.base import BatchRequestFailed
from arp.research.wide_search import WideSearch
from arp.retrieval import embeddings
from arp.retrieval.evidence import best_chunk_per_document
from arp.retrieval.index import index_documents
from arp.schemas.common import CompanyRef, SourceDocument
from arp.schemas.thematic import ActivityDefinition, ThemeDefinition

logger = logging.getLogger(__name__)

NAMESPACE = "theme_lab_meaning"
STAND_IN = "meaning.json"
UNAVAILABLE = "Similar meaning needs the embedding model, and it could not be loaded. Turn this way off or try again."
_AT_ONCE = 4  # reports fetched, indexed and scored at the same time


class MeaningUnavailable(RuntimeError):
    """The vectors cannot be worked out: the run fails with this text."""


def query_text(activity: ActivityDefinition) -> str:
    return f"{activity.name} {activity.in_scope_description}"


def standin_scores(settings: Settings) -> dict[str, dict[str, float]] | None:
    """Company id -> activity id -> score from `meaning.json` of the stand-in folder (tests); None without that file."""
    if settings.standins_dir is None or not (path := settings.standins_dir / STAND_IN).exists():
        return None
    return json.loads(path.read_text())


def _repo(dsn: str) -> JsonDocumentRepo:
    return JsonDocumentRepo(dsn, NAMESPACE)


def working(dsn: str, run_id: str) -> bool:
    """Whether the run is working out the scores now."""
    return _repo(dsn).exists(f"{run_id}/working")


def save_companies(settings: Settings, run_id: str, companies: list[CompanyRef]) -> None:
    """The companies the run ranks, kept for the run: only their ids are in its params."""
    _repo(require_dsn(settings)).put(f"{run_id}/companies", {"companies": [c.model_dump(mode="json") for c in companies]})


def saved_companies(dsn: str, run_id: str) -> list[CompanyRef]:
    saved = _repo(dsn).get(f"{run_id}/companies")
    return [CompanyRef.model_validate(c) for c in saved["companies"]] if saved else []


def _ranked(rows: list[dict]) -> list[dict]:
    """The rows with their rank within the activity: the highest score first, equal scores by company id."""
    ranked: list[dict] = []
    for activity_id in dict.fromkeys(r["activity_id"] for r in rows):
        own = sorted((r for r in rows if r["activity_id"] == activity_id), key=lambda r: (-r["score"], r["company_id"]))
        ranked += [{**r, "rank": rank} for rank, r in enumerate(own, start=1)]
    return ranked


def _standin_rows(scores: dict[str, dict[str, float]], wanted: set[str], theme: ThemeDefinition) -> list[dict]:
    return [{"company_id": company, "activity_id": a.activity_id, "score": float(by_activity[a.activity_id]), "chunk_id": None}
            for company, by_activity in scores.items() if company in wanted for a in theme.activities if a.activity_id in by_activity]


def _score_documents(company_id: str, documents: list[SourceDocument], theme: ThemeDefinition, settings: Settings) -> list[dict]:
    """One row per activity for a company whose reports have vectors by now (they are worked out here when they have none)."""
    index_documents(documents, settings, embed=True)  # what is indexed already is not worked out again
    versions = {d.doc_id: d.parser_version or "none" for d in documents}
    rows = []
    for activity in theme.activities:
        best = best_chunk_per_document(settings, versions, query_text(activity))
        if best:
            chunk_id, score = max(best.values(), key=lambda b: b[1])
            rows.append({"company_id": company_id, "activity_id": activity.activity_id, "score": score, "chunk_id": chunk_id})
    return rows


async def _score_company(
    company: CompanyRef, theme: ThemeDefinition, registry: DocumentSourceRegistry, settings: Settings, gate: asyncio.Semaphore, cut_off: str | None,
) -> list[dict]:
    async with gate:
        try:
            with filed_by_day(cut_off):  # as the matching reads it
                fetched = await registry.fetch_all(company)
            documents = without_later_documents(without_stale_filings(fetched), cut_off)
        except Exception:  # noqa: BLE001 - a report that cannot be read leaves its company without a score
            logger.warning("Similar meaning: the report of %s could not be read", company.company_id, exc_info=True)
            return []
        try:
            return await asyncio.to_thread(_score_documents, company.company_id, documents, theme, settings) if documents else []
        except Exception as exc:  # without its vector a company would look like one that is far down
            raise MeaningUnavailable(UNAVAILABLE) from exc


async def _score_all(
    companies: list[CompanyRef], theme: ThemeDefinition, registry: DocumentSourceRegistry, settings: Settings, cut_off: str | None,
) -> list[dict]:
    try:
        vectors = await asyncio.to_thread(embeddings.embed_texts, [query_text(a) for a in theme.activities])
    except Exception as exc:  # noqa: BLE001 - whatever stops the model from loading
        raise MeaningUnavailable(UNAVAILABLE) from exc
    if len(vectors) == 0:
        raise MeaningUnavailable(UNAVAILABLE)
    gate = asyncio.Semaphore(_AT_ONCE)
    tasks = [asyncio.ensure_future(_score_company(c, theme, registry, settings, gate, cut_off)) for c in companies]
    try:
        return [row for rows in await asyncio.gather(*tasks) for row in rows]
    finally:  # one that failed ends the run: the others do not go on without it
        for task in tasks:
            task.cancel()


async def _scores(
    run_id: str, theme: ThemeDefinition, wide: WideSearch, registry: DocumentSourceRegistry, settings: Settings, cut_off: str | None,
) -> list[dict]:
    repo = _repo(require_dsn(settings))
    if (stored := repo.get(run_id)) is not None:
        return stored["scores"]
    earlier = repo.get(wide.meaning_from) if wide.meaning_from else None
    rows = earlier["scores"] if earlier else []  # a repeated run keeps the scores of the run it repeats
    wanted = set(wide.meaning_companies) - {r["company_id"] for r in rows}  # and scores the companies whose report could not be read then
    if (standin := standin_scores(settings)) is not None:
        rows = [*rows, *_standin_rows(standin, wanted, theme)]
    elif wanted:
        companies = [c for c in saved_companies(require_dsn(settings), run_id) if c.company_id in wanted]
        rows = [*rows, *await _score_all(companies, theme, registry, settings, cut_off)]
    ranked = _ranked(rows)
    repo.put(run_id, {"scores": ranked})
    return ranked


async def meaning_hits(
    run_id: str, theme: ThemeDefinition, wide: WideSearch, *, registry: DocumentSourceRegistry, settings: Settings, run_store: RunStore,
    cut_off: str | None = None,
) -> dict[str, list[str]]:
    """Company id -> the ids of the activities it has a hit by meaning for. Empty when a person stopped the run meanwhile."""
    repo = _repo(require_dsn(settings))
    repo.put(f"{run_id}/working", {})  # RunView.phase is "meaning" while this is there
    try:
        rows = await until_stopped(_scores(run_id, theme, wide, registry, settings, cut_off), run_store, run_id)
    except BatchRequestFailed:
        logger.info("run %s was stopped while it worked out the similar meaning", run_id)
        return {}
    finally:
        repo.delete(f"{run_id}/working")
    hits: dict[str, list[str]] = {}
    for row in rows:
        if row["rank"] <= wide.meaning_top:
            hits.setdefault(row["company_id"], []).append(row["activity_id"])
    return hits

