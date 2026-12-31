"""What a run will ask for and what earlier runs cost: the dialog "Start run" and the list of runs (spec theme-lab-three-pages)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

from arp.domains.rd_lab.theme_builder.companies import CompanyRow, Rated, RunView, run_facts, run_state
from arp.domains.rd_lab.theme_builder.store import CompanyScope
from arp.schemas.common import RunManifest

DEFAULT_COST_LIMIT_USD = 25.0  # without a run, and after a run from before the limit existed
FINISHED_RUNS_COUNTED = 5
CALLS_PER_ACTIVITY = 3
NOT_READ = ("no_documents", "no_search_word", "no_matching_chunks", "not_found", "no_similar_meaning", "screened_out", "known_only", "not_assessed")
WITHOUT_REPORT = ("no_documents", "known_only")  # the model gets nothing of these companies


class ThemeRunPlan(BaseModel):
    scopes: dict[Literal["to_read", "all", "failed"], list[str]]  # the company ids each choice of the dialog reads
    calls_per_company: int  # the most model calls one company costs
    cost_per_company_usd: float | None  # of a company with a report; null: no run like this one has finished
    cost_limit_usd: float | None  # what the dialog fills in; null: the newest run had none
    schema_version: int | None


class ThemeRunSummary(BaseModel):
    run_id: str
    search: Literal["every", "narrow", "wide"] | None
    models: Literal["cheap", "normal", "max"]
    state: Literal["running", "stopping", "stopped", "failed", "finished"]
    companies: int
    read: int  # companies the model read
    schema_version: int | None
    started_at: str
    started_by: str | None
    cost_usd: float
    cost_limit_usd: float | None


def calls_per_company(activities: int, scope: CompanyScope) -> int:
    return CALLS_PER_ACTIVITY * activities + 2 * scope.company_reading + scope.link_types


def _same_kind(run: RunManifest, scope: CompanyScope, search: str) -> bool:
    params = run.params
    return (params.get("model_choice", "normal") == scope.models and bool(params.get("whole_report")) == scope.whole_report
            and params.get("search") == search)


def runs_that_count(runs: list[RunManifest], scope: CompanyScope, search: str) -> list[RunManifest]:
    """The last finished theme runs of the app that read like this one."""
    return [r for r in runs if run_state(r) == "finished" and r.estimated_cost_usd > 0 and r.completed_count > 0
            and _same_kind(r, scope, search)][:FINISHED_RUNS_COUNTED]


def cost_per_company(counted: list[RunManifest], with_report: dict[str, int]) -> float | None:
    """The cost of the runs divided by their finished companies that had a report: the page multiplies it with the companies that have one."""
    companies = sum(with_report.get(r.run_id) or r.completed_count for r in counted)
    return round(sum(r.estimated_cost_usd for r in counted) / companies, 6) if companies else None


def cost_limit(newest: RunManifest | None) -> float | None:
    """The limit of the newest run of the version; a run from before had none stored, and the dialog then offers the default."""
    if newest is None or "cost_limit_usd" not in newest.params:
        return DEFAULT_COST_LIMIT_USD
    return newest.params["cost_limit_usd"]


def scopes_of(rows: list[CompanyRow], scope: CompanyScope, rated: Rated, view: RunView | None) -> dict[str, list[str]]:
    """`to_read`: the rows to read while nothing is read again; `all`: every row with a report to read; `failed`: the newest run's failures that are still rows."""
    ids = {r.company_id for r in rows}
    again = {r.company_id for r in rows if r.action == "read" and scope.read_again and rated.of(r.company_id) is not None and not r.new_filing}
    return {
        "to_read": [r.company_id for r in rows if r.action == "read" and r.company_id not in again],
        "all": [r.company_id for r in rows if r.action != "missing"],
        "failed": [r.company_id for r in view.rows if r.status == "failed" and r.company_id in ids] if view else [],
    }


def run_summary(run: RunManifest, read: int) -> ThemeRunSummary:
    state = run_state(run)
    facts = run_facts(run, state)
    return ThemeRunSummary(run_id=run.run_id, models=run.params.get("model_choice", "normal"), state=state, companies=run.company_count, read=read,
                      **{k: facts[k] for k in ("search", "schema_version", "started_at", "started_by", "cost_usd", "cost_limit_usd")})
