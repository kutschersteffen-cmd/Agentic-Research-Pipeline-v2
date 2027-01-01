"""Step 4, Companies: which companies a run checks, whether a filing is there, and how far the run is."""

from __future__ import annotations

import re
from collections import Counter
from datetime import date, datetime
from pathlib import Path
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import distinct_on

from arp.core.nace import nace_title, normalise_nace
from arp.db.companies import normalise_identifier, registry_ids
from arp.db.company_universe import ANNUAL_DOC_TYPES
from arp.db.models import CompanyClassification, CompanyIdentifier, Document, IdScheme
from arp.db.runs import RunStore
from arp.db.session import transaction
from arp.domains.rd_lab.theme_builder.applied import AppliedCompany, AppliedList, LeftOutBy
from arp.domains.rd_lab.theme_builder.hits import index_hits
from arp.domains.rd_lab.theme_builder.ratings import CompanyRating, NotRead, without_report
from arp.domains.rd_lab.theme_builder.store import CompanyScope
from arp.domains.rd_lab.universe_companies import country_region
from arp.job_runtime.job_manager import COST_STOP
from arp.research import meaning_search
from arp.research.wide_search import Hits, Place, Way, WideSearch
from arp.schemas.common import CompanyRef, DocType, JobStatus, RunManifest
from arp.storage.document_store import files_on_disk

Action = Literal["read", "has_result", "missing"]
RowStatus = Literal["done", "unclear", "belongs", "left_out", "no_report", "failed", "waiting", "stopped"]


class Filing(BaseModel):
    title: str
    added_at: datetime | None = None


class CompanyRow(BaseModel):
    company_id: str
    name: str
    region: str | None
    sector: str | None
    filing: str | None  # what is there or where the run gets it; None: nothing
    action: Action
    new_filing: bool = False  # it came in after the company was rated


class LeftOut(BaseModel):
    company_id: str
    name: str
    by: LeftOutBy  # the first filter, in this order, that the company fails


class CodeCount(BaseModel):
    code: str  # a NACE Rev. 2.1 division
    title: str
    count: int  # companies of the whole index with this division, before any filter


class Found(BaseModel):
    """How many companies of the whole index each way that needs no report finds, whatever is chosen; null where that is not known."""

    code: int | None  # null without industry codes
    segments: int
    chain: int | None  # null while the version has no rating
    pages: int  # companies of the index with a search word in a text of their Company Page (spec theme-lab-known-data)
    earlier: int  # ... in the name of a box an earlier result of another theme put them in


class ModeModels(BaseModel):
    reads: str  # the model of the three calls about an activity
    checks: str  # the model that checks the company reading


class ThemeCompanies(BaseModel):
    scope: CompanyScope
    total: int  # in the chosen index or portfolio
    regions: list[str]
    sectors: list[str]
    rows: list[CompanyRow]  # the companies that pass the filters
    left_out: list[LeftOut]
    industry_codes: list[CodeCount]
    no_code: int  # companies of the index without an industry code
    activities: int  # of the theme: a company is read once for each
    reported_revenue_default: bool  # what "Reported revenue decides" is while the scope has no choice
    filters_changed: bool  # a rated company is left out, or not, since the filters were applied the last time
    found: Found
    search: Literal["every", "narrow", "wide"]  # which of the three searches the scope makes (spec theme-lab-three-pages)
    models: dict[str, ModeModels] = Field(default_factory=dict)  # for each of `cheap`, `normal`, `max`
    small_models_tuned: bool = False  # the thresholds of the two small models are tuned to this theme
    value_calls_per_activity: int = 0  # the model calls reading the values of the schema costs for the activity with the most (spec theme-lab-values)


def search_of(scope: CompanyScope) -> Literal["every", "narrow", "wide"]:
    """`every`: nothing narrows the companies; `narrow`: something is on "Require" (search words, industry code, a way); else `wide`."""
    if not (scope.search_words or scope.can_find or scope.must_match or scope.industry_codes):
        return "every"
    if scope.search_words or scope.must_match or (scope.industry_codes and "code" not in scope.can_find):
        return "narrow"
    return "wide"


class RunRow(BaseModel):
    company_id: str
    name: str
    status: RowStatus
    rating: str | None = None
    confidence: float | None = None
    not_read: NotRead | None = None
    error: str | None = None
    left_out_by: LeftOutBy | None = None  # an applied filter leaves the company out: it is not decided and not counted


class RunSettingsUsed(BaseModel):
    search_words: bool
    passages: int
    reported_revenue: bool
    company_reading: bool
    link_types: bool  # the run also named the types of link; false for a run from before
    can_find: list[Way]  # the ways of the run (spec theme-lab-wide-search); the defaults for a run from before
    must_match: list[Way]
    meaning_top: int
    small_models: bool | None
    code_must_match: bool  # the run left out the companies without the industry codes of the scope
    find_in: list[Place]  # the places of stored data the search words were also looked up in; none for a run from before
    near_words: bool  # words that stand a little apart counted; false for a run from before
    models: Literal["cheap", "normal", "max"]  # `normal` for a run from before
    whole_report: bool  # the model got the whole report, not passages; false for a run from before
    schema_values: bool  # the run was to read the values of the schema after it; false for a run from before


class ValuesLine(BaseModel):
    """The run of values on the page of the run."""

    state: Literal["not_started", "running", "stopping", "stopped", "failed", "finished"]
    done: int | None
    total: int | None
    cost_usd: float | None


class RunView(BaseModel):
    run_id: str
    state: Literal["running", "stopping", "stopped", "failed", "finished"]
    error: str | None
    rows: list[RunRow]
    earlier: list[RunRow]  # companies of earlier runs that need or had a decision; empty while a run goes
    has_results: bool  # this run or an earlier one rated a company
    company_reading: bool  # the run also read revenue share, risks and opportunities; false for a run from before that
    settings: RunSettingsUsed
    phase: Literal["meaning"] | None  # "meaning" while the run works out which reports are close in meaning to the theme; else null
    small_models_failed: int  # companies the small models gave no score for: the large model read them
    cost_usd: float  # what the companies finished so far cost
    cost_limit_usd: float | None  # the run stops when the finished companies cost this much; null: no limit (and for a run from before)
    stopped_for_cost: bool  # the run is `stopped` because it reached its limit
    search: Literal["every", "narrow", "wide"] | None  # null for a run from before
    schema_version: int | None
    started_at: str
    started_by: str | None  # null for a run from before
    values: ValuesLine | None = None  # the run of values after it (spec theme-lab-values); null with the switch off and nothing read


_MODEL_REFUSAL = re.compile(r"[45]\d\d [\w ]+\. \{")


def latest_filings(company_ids: list[str], cut_off: str | None = None) -> dict[str, Filing]:
    """The newest stored report of each company that has one, by the company id its files are kept under: its annual report
    before any other document. `added_at` is when its last report came in. Proxy statements say nothing about a theme.
    `cut_off`: a report published after that day is not one (a report without a date is)."""
    later = () if cut_off is None else (or_(Document.published_at.is_(None), Document.published_at <= date.fromisoformat(cut_off)),)
    wanted = {normalise_identifier(IdScheme.UNIVERSE, c): c for c in company_ids}
    value, seen = CompanyIdentifier.value, Document.first_seen_at
    with transaction() as session:
        rows = session.execute(
            select(value, Document.title, func.max(seen).over(partition_by=value))
            .join(Document, Document.company_id == CompanyIdentifier.company_id)
            .where(CompanyIdentifier.scheme == str(IdScheme.UNIVERSE), CompanyIdentifier.valid_to.is_(None),
                   value.in_(list(wanted)), Document.doc_type != str(DocType.PROXY_DEF14A), *later)
            .ext(distinct_on(value)).order_by(value, Document.doc_type.in_(ANNUAL_DOC_TYPES).desc(), Document.published_at.desc().nulls_last(), seen.desc()))
        return {wanted[key]: Filing(title=title, added_at=added) for key, title, added in rows}


def _on_disk(documents_dir: Path, company_id: str) -> Filing | None:
    count = files_on_disk(documents_dir, company_id)
    return Filing(title=f"{count} uploaded document{'' if count == 1 else 's'}") if count else None


def _newer_upload(documents_dir: Path, company_id: str, stored: Filing) -> Filing | None:
    """A report uploaded after the stored one came in. A run stores it when it reads it, so until then only the file is there."""
    if stored.added_at is None or not files_on_disk(documents_dir, company_id):
        return None
    newest = max((f for f in (documents_dir / company_id).rglob("*") if f.is_file()), key=lambda f: f.stat().st_mtime)
    return Filing(title=newest.name) if newest.name != stored.title and newest.stat().st_mtime > stored.added_at.timestamp() else None


def _online(ref: CompanyRef, esef: bool, cut_off: str | None = None) -> Filing | None:
    """A company the run finds a filing for by itself: the SEC by CIK, the European filing index by LEI. Before a cut-off only the SEC can
    look for an earlier report."""
    if ref.cik:
        return Filing(title="Annual report from the SEC")
    return Filing(title="Annual report from the European filing index") if esef and ref.lei and cut_off is None else None


def _is_new(filing: Filing, rating: CompanyRating) -> bool:
    if rating.not_read == "known_only":  # rated without a report: any report is news
        return True
    return filing.added_at is not None and filing.added_at.isoformat()[:19] > rating.rated_at[:19]


def new_filing_count(ratings: list[CompanyRating]) -> int:
    filings = latest_filings([r.company_id for r in ratings])
    return sum(_is_new(filings[r.company_id], r) for r in ratings if r.company_id in filings)


class Rated:
    """The ratings by company id, and by registry company for a company that a portfolio or a run names by another id."""

    def __init__(self, ratings: list[CompanyRating], company_ids: list[str]) -> None:
        self.ratings = ratings
        with transaction() as session:
            self.registry = registry_ids(session, [*company_ids, *(r.company_id for r in ratings)])
        self._by_id = {r.company_id: r for r in ratings}
        self._by_registry = {self.registry[r.company_id]: r for r in ratings if r.company_id in self.registry}
        self._ids_by_registry: dict[UUID, list[str]] = {}
        for r in ratings:
            if r.company_id in self.registry:
                self._ids_by_registry.setdefault(self.registry[r.company_id], []).append(r.company_id)

    def of(self, company_id: str) -> CompanyRating | None:
        return self._by_id.get(company_id) or self._by_registry.get(self.registry.get(company_id))

    def rating_ids(self, company_id: str) -> list[str]:
        """Every id a rating of this company stands under: a company rated from an index and again from a portfolio has two."""
        return self._ids_by_registry.get(self.registry.get(company_id), []) or [company_id]


def _divisions(registry: dict[str, UUID]) -> dict[UUID, set[str]]:
    """The NACE Rev. 2.1 divisions of each registry company: the first two digits of its current codes."""
    found: dict[UUID, set[str]] = {}
    with transaction() as session:
        rows = session.execute(select(CompanyClassification.company_id, CompanyClassification.code).where(
            CompanyClassification.scheme == "NACE2.1", CompanyClassification.valid_to.is_(None),
            CompanyClassification.company_id.in_(set(registry.values()))))
        for company, code in rows:
            if (division := normalise_nace(code)[:2]).isdigit() and len(division) == 2:
                found.setdefault(company, set()).add(division)
    return found


def hits_of(
    refs: list[CompanyRef], rated: Rated, scope: CompanyScope, words: dict[str, list[str]], taxonomy_id: str | None = None,
) -> tuple[dict[str, Hits], dict[str, set[str]]]:
    """The real hits of each company by the ways that need no report, and its industry divisions. `words` are the search words of each activity.
    `taxonomy_id`: the theme itself; its own earlier results are no hit."""
    divisions = _divisions(rated.registry)
    division_of = {c.company_id: divisions.get(rated.registry.get(c.company_id), set()) for c in refs}
    hits = index_hits(refs, rated.registry, division_of, rated.ratings, scope.industry_codes, words, near_words=scope.near_words, taxonomy_id=taxonomy_id)
    return hits, division_of


def _left_out_by(ref: CompanyRef, scope: CompanyScope, divisions: set[str], hits: Hits) -> LeftOutBy | None:
    if ref.company_id in scope.check_anyway:
        return None
    if scope.regions and country_region(ref.country) not in scope.regions:
        return "region"
    if scope.sectors and ref.sector not in scope.sectors:
        return "sector"
    if scope.industry_codes and "code" not in scope.can_find and not (divisions & set(scope.industry_codes) if divisions else scope.without_code):
        return "industry_code"
    if "segments" in scope.must_match and not hits.segments:
        return "segments"
    if "chain" in scope.must_match and not hits.chain:
        return "chain"
    return None


def _industry_codes(divisions: list[set[str]]) -> list[CodeCount]:
    counts = Counter(d for one in divisions for d in one)
    return [CodeCount(code=code, title=nace_title(code, "2.1") or code, count=counts[code]) for code in sorted(counts)]


def _filters_changed(refs: list[CompanyRef], by: dict[str, LeftOutBy | None], rated: Rated, applied: AppliedList | None, scope: CompanyScope) -> bool:
    """A rated company's `left_out_by` in the applied list differs from the one the filters give it now; without a list it was never left out.
    So does the choice of links, if a rating has links to count: without a list they count as the theme says."""
    earlier = applied.left_out() if applied else {}
    if (applied.scope.links if applied else None) != scope.links and any(r.links is not None for r in rated.ratings):
        return True
    return any(earlier.get(rating.company_id) != by[ref.company_id] for ref in refs if (rating := rated.of(ref.company_id)))


def company_list(
    refs: list[CompanyRef], scope: CompanyScope, rated: Rated, applied: AppliedList | None, *,
    documents_dir: Path, esef: bool, activities: int, reported_revenue_default: bool, words: dict[str, list[str]], cut_off: str | None = None,
    taxonomy_id: str | None = None, models: dict[str, ModeModels] | None = None, small_models_tuned: bool = False,
) -> ThemeCompanies:
    """The companies of the index: the ones that pass the analyst's filters as rows, the others as `left_out`. `words` are the search words
    of each activity of the theme, by activity id. `cut_off`: a review's day; a later filing is no filing here (spec theme-lab-quarterly-review)."""
    hits, division_of = hits_of(refs, rated, scope, words, taxonomy_id)
    by = {c.company_id: _left_out_by(c, scope, division_of[c.company_id], hits[c.company_id]) for c in refs}
    chosen = [c for c in refs if by[c.company_id] is None]
    stored = latest_filings([c.company_id for c in chosen], cut_off)
    known = latest_filings([c.company_id for c in chosen]) if cut_off else stored  # with the reports after the cut-off
    rows = []
    for ref in chosen:
        filing = stored.get(ref.company_id) or (None if ref.company_id in known else _on_disk(documents_dir, ref.company_id)) or _online(ref, esef, cut_off)
        rating = rated.of(ref.company_id)
        new = bool(filing and rating and _is_new(filing, rating))
        again = scope.read_again and filing is not None
        known_hit = filing is None and ref.company_id not in known and bool(
            (scope.search_words or "words" in scope.can_find) and hits[ref.company_id].stored(scope.find_in))  # no report at all, but ARP stores a hit
        if scope.without_report == "leave_out" and not (filing or known_hit or rating or ref.company_id in known):
            by[ref.company_id] = "no_report"  # the last filter
            continue
        action: Action = "has_result" if rating and not new and not again else "read" if filing or known_hit else "missing"
        if action == "read" and ref.company_id in stored:
            filing = _newer_upload(documents_dir, ref.company_id, known[ref.company_id]) or filing
        rows.append(CompanyRow(company_id=ref.company_id, name=ref.name, region=country_region(ref.country), sector=ref.sector,
                               filing=filing.title if filing else None, action=action, new_filing=new))
    left_out = sorted((LeftOut(company_id=c.company_id, name=c.name, by=by[c.company_id]) for c in refs if by[c.company_id]),
                      key=lambda c: c.name.casefold())
    return ThemeCompanies(
        scope=scope, total=len(refs), regions=sorted({r for c in refs if (r := country_region(c.country))}),
        sectors=sorted({c.sector for c in refs if c.sector}), rows=rows, left_out=left_out,
        industry_codes=_industry_codes(list(division_of.values())), no_code=sum(not d for d in division_of.values()), activities=activities,
        reported_revenue_default=reported_revenue_default, filters_changed=_filters_changed(refs, by, rated, applied, scope),
        found=Found(code=sum(h.code for h in hits.values()) if scope.industry_codes else None, segments=sum(bool(h.segments) for h in hits.values()),
                    chain=sum(h.chain for h in hits.values()) if rated.ratings else None,
                    pages=sum(bool(h.pages) for h in hits.values()), earlier=sum(bool(h.earlier) for h in hits.values())),
        search=search_of(scope), models=models or {}, small_models_tuned=small_models_tuned)


def applied_entries(listed: ThemeCompanies, rated: Rated) -> list[AppliedCompany]:
    """The list as the applied list keeps it: a company that has a rating stands under the id of each of its ratings."""
    return [
        *(AppliedCompany(company_id=rating_id, name=r.name, has_report=r.filing is not None, left_out_by=None) for r in listed.rows for rating_id in rated.rating_ids(r.company_id)),
        *(AppliedCompany(company_id=rating_id, name=c.name, has_report=None, left_out_by=c.by) for c in listed.left_out for rating_id in rated.rating_ids(c.company_id))]


def run_state(run: RunManifest) -> str:
    if run.status in (JobStatus.RUNNING, JobStatus.PENDING):
        return "stopping" if run.cancel_requested else "running"
    if run.status == JobStatus.CANCELLED:
        return "stopped"
    return "failed" if run.status == JobStatus.FAILED else "finished"


def _plain_error(error: str | None) -> str:
    """A refusal of the model service comes as "500 Internal Server Error. {'message': ...}"."""
    if not error:
        return "The filing could not be read."
    return "The model service did not answer. Try it again later." if _MODEL_REFUSAL.match(error) else error


def _rated_row(rating: CompanyRating, left_out_by: LeftOutBy | None = None) -> RunRow:
    status: RowStatus = {None: "done", "open": "unclear"}.get(rating.decision, rating.decision)
    return RunRow(company_id=rating.company_id, name=rating.name, status="done" if left_out_by else status, rating=rating.rating,
                  confidence=rating.confidence, not_read=rating.not_read, left_out_by=left_out_by)


def run_settings(run: RunManifest, default_passages: int) -> RunSettingsUsed:
    """What the run used; a run from before these settings used the defaults of its time."""
    params, wide = run.params, WideSearch.from_params(run.params)
    return RunSettingsUsed(
        search_words=params.get("search_words", True), passages=params.get("passages") or default_passages,
        reported_revenue=bool(params.get("theme_revenue_share")), company_reading=bool(params.get("company_reading")),
        link_types=bool(params.get("link_types")), can_find=wide.can_find, must_match=wide.must_match, meaning_top=wide.meaning_top,
        small_models=wide.small_models, code_must_match=wide.code_must_match, find_in=wide.find_in, near_words=wide.near_words,
        models=params.get("model_choice", "normal"), whole_report=wide.whole_report,
        schema_values=bool(params.get("schema_values")))


def run_view(
    run_store: RunStore, run: RunManifest, ratings: list[CompanyRating], default_passages: int, left_out: dict[str, LeftOutBy],
) -> RunView:
    """The companies of a run in its order, each with what is known about it now. `ratings` are the ones before the applied filter:
    a company it leaves out is not a row, and shows under `earlier` when a person had to decide on it."""
    state = run_state(run)
    ended = state not in ("running", "stopping")
    rated = {r.company_id: r for r in ratings if r.run_id == run.run_id}
    errors = {e.get("key"): _plain_error(e.get("error")) for e in run_store.read_errors(run.run_id)}
    stored = run_store.read_results(run.run_id)
    without = {matches[0]["company_id"] for r in stored if without_report(matches := r.get("company_matches") or [])}
    rows = []
    # A run from before its companies were stored is told by its results.
    companies = run_store.load_companies(run.run_id) or [CompanyRef(company_id=r.company_id, name=r.name) for r in rated.values()]
    for ref in (c for c in companies if c.company_id not in left_out):
        rating = rated.get(ref.company_id)
        if rating is not None:
            rows.append(_rated_row(rating))
        elif ref.company_id in errors:
            rows.append(RunRow(company_id=ref.company_id, name=ref.name, status="failed", error=errors[ref.company_id]))
        elif ref.company_id in without:
            rows.append(RunRow(company_id=ref.company_id, name=ref.name, status="no_report"))
        else:
            rows.append(RunRow(company_id=ref.company_id, name=ref.name, status="stopped" if ended else "waiting"))
    earlier = [_rated_row(r, left_out.get(r.company_id)) for r in ratings
               if ended and r.decision is not None and (r.run_id != run.run_id or r.company_id in left_out)]
    return RunView(run_id=run.run_id, state=state, error=run.error, rows=rows, earlier=earlier, has_results=bool(ratings),
                   company_reading=bool(run.params.get("company_reading")), settings=run_settings(run, default_passages),
                   phase="meaning" if not ended and meaning_search.working(run_store.dsn, run.run_id) else None,
                   small_models_failed=sum(bool(r.get("small_models_failed")) for r in stored), **run_facts(run, state))


def run_facts(run: RunManifest, state: str) -> dict:
    """What a run cost, what limit it had, and who started it and when: the part of `RunView` and `RunSummary` that is the same."""
    params = run.params
    return {"cost_usd": run.estimated_cost_usd, "cost_limit_usd": params.get("cost_limit_usd"), "search": params.get("search"),
            "stopped_for_cost": state == "stopped" and params.get("stop_reason") == COST_STOP,
            "schema_version": params.get("extraction_schema_version"), "started_at": run.created_at,
            "started_by": params.get("started_by_name") or params.get("started_by")}
