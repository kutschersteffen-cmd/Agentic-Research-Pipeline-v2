"""What the API answers about a company: every activity with its verdict and the trail behind it. No model call."""

from __future__ import annotations

from collections import Counter
from datetime import datetime
from typing import Literal, get_args
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import Row

from arp.db.json_document_repo import JsonDocumentRepo
from arp.domains.argus.involvement.collect import JOB, NAMESPACE
from arp.domains.argus.involvement.facts import published
from arp.domains.argus.involvement.model import (
    Block,
    DroppedCorrection,
    Evidence,
    Fit,
    Item,
    Level,
    RevenueAmount,
    SearchedDocument,
)
from arp.domains.argus.involvement.review import VerdictConfirmation, confirmations, load, newest_year
from arp.domains.argus.involvement.rules import Activity, VerdictRules, newest_rules
from arp.domains.argus.involvement.verdict import Verdict, VerdictName, denial, judged_fits, unexplained_pct, verdict_of
from arp.job_runtime.jobs import latest_job


class JudgedFit(Fit):
    """A fit as the rules read it: `answer` is the one after the signals, `level` how sure an `unlikely` is."""

    level: Level | None


class SortCounts(BaseModel):
    """How many passages the model gave each sort. A person's rejection does not change them."""

    sells: int = 0
    denied: int = 0
    own_use: int = 0
    mention: int = 0
    unsorted: int = 0


class SearchSummary(BaseModel):
    words: list[str]
    documents: int
    passages: int
    sorts: SortCounts  # add up to `passages`
    uncleared: int  # passages with a sale or without a sort that no person rejected
    search_complete: bool


class ActivityVerdict(Verdict):
    activity: str
    name: str
    fits: list[JudgedFit]
    items: list[Item]
    denial_counts: bool
    denial_reasons: list[str]  # why a denial does not count; empty when there is none
    search: SearchSummary | None
    confirmed: VerdictConfirmation | None
    changed_since_confirmed: bool


class InvolvementOverview(BaseModel):
    year: int | None
    newer_year_available: bool  # a newer year has published revenue by segment; without evidence: any year has
    collection: Literal["none", "running", "failed", "done"]
    collection_error: str | None = None
    collected_at: str | None = None
    evidence_version: int | None
    rules_version: int
    unexplained_pct: float | None
    group_revenue: RevenueAmount | None
    documents: list[SearchedDocument] | None  # None for evidence collected before this was recorded
    blocks: list[Block]
    dropped_corrections: list[DroppedCorrection]
    activities: list[ActivityVerdict]


class RulesPreview(BaseModel):
    """Number of verdicts per kind over the newest year of every company with evidence."""

    before: dict[VerdictName, int]
    after: dict[VerdictName, int]


def _collection(job: Row | None, evidence: Evidence | None) -> dict:
    if job and job.status in ("queued", "running"):
        return {"collection": "running"}
    if job and job.status == "failed" and (evidence is None or job.created_at > datetime.fromisoformat(evidence.collected_at)):
        return {"collection": "failed", "collection_error": job.error}
    return {"collection": "done" if evidence else "none"}


def _search(evidence: Evidence, activity: str) -> SearchSummary | None:
    found = next((s for s in evidence.searches if s.activity == activity), None)
    if not found:
        return None
    sorts = SortCounts(**Counter(p.sort or "unsorted" for p in found.passages))
    doubtful = Counter((p.source.doc_id, p.quote or p.text) for p in found.passages if p.sort in ("sells", None))
    rejected = Counter((i.doc_id, i.quote) for i in evidence.items if i.activity == activity and i.kind == "passage" and i.rejected_by)
    uncleared = (doubtful - rejected).total()  # a rejection from an earlier collection may have no passage any more, and clears no other
    return SearchSummary(words=found.words, documents=found.documents, passages=len(found.passages), sorts=sorts, uncleared=uncleared,
                         search_complete=found.search_complete)


def _activity(evidence: Evidence | None, activity: Activity, rules: VerdictRules, confirmed: VerdictConfirmation | None) -> ActivityVerdict:
    verdict = verdict_of(evidence, activity, rules)
    fits = judged_fits(evidence, activity, rules) if evidence else []
    denial_counts, denial_reasons = denial(evidence, activity, rules) if evidence else (False, [])
    return ActivityVerdict(
        **verdict.model_dump(), activity=activity.id, name=activity.name,
        fits=[JudgedFit(**fit.model_dump(), level=level) for _, fit, level in fits],
        items=[i for i in evidence.items if i.activity == activity.id] if evidence else [],
        denial_counts=denial_counts, denial_reasons=denial_reasons,
        search=_search(evidence, activity.id) if evidence else None,
        confirmed=confirmed, changed_since_confirmed=confirmed is not None and confirmed.verdict != verdict.verdict)


def overview(dsn: str, company_id: UUID, year: int | None) -> InvolvementOverview:
    rules = newest_rules(dsn)
    job = latest_job(dsn, JOB, "company_id", str(company_id))  # before the evidence: one that ends in between is still "running", so the screen reads again
    year = year or newest_year(dsn, company_id)
    evidence, version = load(dsn, company_id, year)
    confirmed = confirmations(dsn, company_id, year, [a.id for a in rules.activities])
    facts = published(company_id)
    return InvolvementOverview(
        year=year, newer_year_available=facts is not None and (year is None or facts.year > year),
        **_collection(job, evidence), collected_at=evidence and evidence.collected_at,
        evidence_version=version, rules_version=rules.version, unexplained_pct=evidence and unexplained_pct(evidence),
        group_revenue=evidence and evidence.group_revenue,
        documents=evidence and evidence.documents, blocks=evidence.blocks if evidence else [], dropped_corrections=evidence.dropped_corrections if evidence else [],
        activities=[_activity(evidence, a, rules, confirmed.get(a.id)) for a in rules.activities])


def preview(dsn: str, rules: VerdictRules) -> RulesPreview:
    """The verdicts with the newest rules and with `rules`. Saves nothing."""
    repo, newest = JsonDocumentRepo(dsn, NAMESPACE), newest_rules(dsn)
    before: Counter[VerdictName] = Counter(dict.fromkeys(get_args(VerdictName), 0))
    after = before.copy()
    keys = {key.partition(":")[0]: key for key in repo.list_keys()}  # sorted, so the newest year of a company stays
    for key in keys.values():  # one by one: a document with all its passages is large
        if stored := repo.get(key):
            evidence = Evidence.model_validate(stored)
            before.update(verdict_of(evidence, a, newest).verdict for a in newest.activities)
            after.update(verdict_of(evidence, a, rules).verdict for a in rules.activities)
    return RulesPreview(before=before, after=after)
