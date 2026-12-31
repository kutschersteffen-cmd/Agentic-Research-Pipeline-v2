"""How a theme's list came about (spec theme-lab-stages): for every company of the version's runs, the stage where it stopped and why, or its outcome.

One entry per registry company over all runs of the version, built from the same ratings the list shows (`ratings_now`), so the graphic and the list agree.
A company that waits for a person has not dropped out."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel

from arp.db.companies import registry_ids
from arp.db.runs import RunStore
from arp.db.session import transaction
from arp.domains.rd_lab.theme_builder.applied import AppliedList, LeftOutBy
from arp.domains.rd_lab.theme_builder.companies import _plain_error
from arp.domains.rd_lab.theme_builder.ratings import CompanyRating, NotRead, link_names, without_report
from arp.domains.rd_lab.theme_builder.store import CompanyScope
from arp.schemas.common import CompanyRef, RunManifest

Stage = Literal["filters", "report", "words", "models", "theme"]
Reason = Literal[
    "region", "sector", "industry_code", "segments", "chain", "no_report", "no_usable_report", "failed", "not_read_yet", "no_search_word",
    "no_matching_chunks", "not_found", "no_similar_meaning", "screened_out", "not_in_theme", "not_judged", "left_out", "link", "kept_out"]
Outcome = Literal["High", "Medium", "Low", "needs_person"]

_FILTER_DETAIL: dict[LeftOutBy, str] = {
    "region": "You did not choose its region.", "sector": "You did not choose its sector.",
    "industry_code": "Its industry code is not among the ones you chose.",
    "segments": "None of its reported segments has a search word in its name.", "chain": "ARP knows no supplier or customer of it that is in the theme.",
    "no_report": "ARP has no report of this company, and you left these out."}


class StageCompany(BaseModel):
    company_id: str
    name: str
    stopped_at: Stage | None  # exactly one of `stopped_at` and `outcome` is set
    reason: Reason | None
    outcome: Outcome | None
    detail: str | None
    not_read: NotRead | None = None  # why no model read the company's report; null where one did (spec nine-medium-ux-findings, slice 4)


class Stages(BaseModel):
    list_stored: bool  # the theme version has an applied list
    scope: CompanyScope | None
    companies: list[StageCompany]


def _stopped(company_id: str, name: str, stage: Stage, reason: Reason, detail: str | None) -> StageCompany:
    return StageCompany(company_id=company_id, name=name, stopped_at=stage, reason=reason, outcome=None, detail=detail)


def _passed(company_id: str, name: str, outcome: Outcome) -> StageCompany:
    return StageCompany(company_id=company_id, name=name, stopped_at=None, reason=None, outcome=outcome, detail=None)


def _rated(r: CompanyRating) -> StageCompany:
    company = _first_rule(r)
    company.not_read = r.not_read
    return company


def _first_rule(r: CompanyRating) -> StageCompany:
    """The first rule that fits a company with a rating."""
    if r.kept and r.rating == "None":  # a review keeps a company out of the list that joins (spec theme-lab-quarterly-review)
        return _stopped(r.company_id, r.name, "theme", "kept_out", "It is not taken up in this review.")
    if r.decision == "left_out":
        return _stopped(r.company_id, r.name, "theme", "left_out", "A person decided that it does not belong to the theme.")
    if r.decision == "open" or r.rating == "Unclear" or (r.decision == "belongs" and r.rating == "None"):
        return _passed(r.company_id, r.name, "needs_person")
    if r.rating != "None":
        return _passed(r.company_id, r.name, r.rating)
    if r.correction is not None:
        return _stopped(r.company_id, r.name, "theme", "left_out", r.correction.reason)
    if r.not_read:
        return _stopped(r.company_id, r.name, "models" if r.not_read == "screened_out" else "words", r.not_read, r.rationale)
    if r.left_out_by_link:
        proven = link_names(link.type for link in r.links or [])
        return _stopped(r.company_id, r.name, "theme", "link", f"{proven}. You did not choose this type of link." if proven else "No type of link was proven.")
    return _stopped(r.company_id, r.name, "theme", "not_judged" if r.verdict == "uncertain" else "not_in_theme", r.rationale)


@dataclass
class _Run:
    """What one run knows about its companies, read once."""

    refs: dict[str, CompanyRef]
    results: dict[str, dict] = field(default_factory=dict)
    errors: dict[str, str | None] = field(default_factory=dict)

    def knows(self, company_id: str) -> bool:
        return company_id in self.refs or company_id in self.results or company_id in self.errors


def _read(store: RunStore, run: RunManifest) -> _Run:
    seen = _Run({c.company_id: c for c in store.load_companies(run.run_id) or []})
    for row in store.read_results(run.run_id):
        matches = row.get("company_matches") or []
        if key := matches[0]["company_id"] if matches else row.get("company_id") or row.get("_key"):
            seen.results[key] = row
    seen.errors = {e.get("key"): e.get("error") for e in store.read_errors(run.run_id)}
    return seen


_OUTCOME_RANK: dict[str, int] = {"High": 0, "Medium": 1, "Low": 2, "needs_person": 3}


def _rank(c: StageCompany) -> int:
    """A company that goes on comes before one that stopped."""
    return _OUTCOME_RANK.get(c.outcome or "", len(_OUTCOME_RANK))


def _unrated(ids: list[str], name: str, run: _Run | None, has_report: bool | None) -> StageCompany:
    """A company without a rating: the newest run that knows it decides; without one, the applied list."""
    if run is None:
        if has_report is False:
            return _stopped(ids[0], name, "report", "no_report", "ARP has no report of this company.")
        return _stopped(ids[0], name, "report", "not_read_yet", "The run did not get to this company.")
    known = [i for i in ids if run.knows(i)]
    company_id = next((i for i in known if i in run.errors), known[0])  # a failure comes before an old report
    if company_id in run.errors:
        return _stopped(company_id, name, "report", "failed", _plain_error(run.errors[company_id]))
    row = next((run.results[i] for i in known if i in run.results), None)
    if row is not None and without_report(row.get("company_matches") or []):
        older = row.get("older_report")
        return _stopped(company_id, name, "report", "no_usable_report", f"The newest report is too old: {older}." if older else "The run found no report it could use.")
    return _stopped(company_id, name, "report", "not_read_yet", "The run did not get to this company.")


def theme_stages(
    store: RunStore, runs: list[RunManifest], ratings: list[CompanyRating], applied: AppliedList | None, *, only_index: bool = False,
) -> Stages | None:
    """Null if the version has no run. `runs` come newest first; `ratings` are `ratings_now`. `only_index`: a review's list holds only the companies of
    the applied list, and a company a review keeps."""
    if not runs:
        return None
    read_runs = [_read(store, run) for run in runs]  # once per run, however many companies there are
    in_applied = {c.company_id: c for c in applied.companies} if applied else {}
    run_names: dict[str, str] = {}
    for read in reversed(read_runs):  # the newest run's name counts
        run_names |= {i: c.name for i, c in read.refs.items()}
    ids = [*in_applied, *(r.company_id for r in ratings), *run_names, *(i for read in read_runs for i in (*read.results, *read.errors))]
    with transaction() as session:
        registry = registry_ids(session, set(ids))
    groups: dict[object, list[str]] = {}
    for i in dict.fromkeys(ids):
        groups.setdefault(registry.get(i, i), []).append(i)

    rating_of = {r.company_id: r for r in ratings}
    left_out = applied.left_out() if applied else {}
    companies = []
    for members in groups.values():
        if only_index and applied and not any(i in in_applied or (i in rating_of and rating_of[i].kept) for i in members):
            continue
        rated = [_rated(rating_of[i]) for i in members if i in rating_of]
        if rated:
            companies.append(min(rated, key=_rank))  # two ratings of one company: the better one
            continue
        run = next((read for read in read_runs if any(read.knows(i) for i in members)), None)
        name = next((run_names[i] for i in members if i in run_names), None) or next((in_applied[i].name for i in members if i in in_applied), members[0])
        if by := next((left_out[i] for i in members if i in left_out), None):  # before every other rule
            companies.append(_stopped(next((i for i in members if run and run.knows(i)), members[0]), name, "filters", by, _FILTER_DETAIL[by]))
            continue
        reports = [in_applied[i].has_report for i in members if i in in_applied and in_applied[i].has_report is not None]
        companies.append(_unrated(members, name, run, reports[0] if reports else None))
    companies.sort(key=lambda c: c.name.casefold())
    return Stages(list_stored=applied is not None, scope=applied.scope if applied else None, companies=companies)
