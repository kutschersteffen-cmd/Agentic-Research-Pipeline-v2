from __future__ import annotations

import logging
from dataclasses import asdict
from datetime import UTC, date, datetime
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from arp.api.auth import Principal, current_user, require_role
from arp.api.deps import get_llm_client, get_portfolio_store, settings_dep
from arp.api.routers.ask import ERROR_DETAIL as ASK_ERROR_DETAIL
from arp.api.routers.universe import save_universe
from arp.config import Settings
from arp.holdings.file_source import file_ref
from arp.holdings.intake import IntakeError
from arp.holdings.validate import iso_date
from arp.portfolio import aggregation, qa_agent, qa_audit
from arp.portfolio.climate import esg_intake
from arp.portfolio.mock_data import generate_demo_dataset
from arp.portfolio.monitoring import evaluator as monitoring_evaluator
from arp.portfolio.monthly_run import MonthlyRunResult, load_status, run_month
from arp.schemas.common import CompanyRef
from arp.schemas.portfolio import (
    Portfolio,
    PortfolioGroup,
)
from arp.schemas.portfolio_monitoring import Alert, AlertRule, AlertStatus, AlertTransition
from arp.storage.portfolio_store import PortfolioStore, holdings_date_label, portfolio_directories

router = APIRouter(prefix="/api/portfolio", tags=["portfolio"])
logger = logging.getLogger(__name__)


@router.post("/demo/seed")
async def seed_demo_dataset(
    store: PortfolioStore = Depends(get_portfolio_store), settings: Settings = Depends(settings_dep)
) -> dict:
    """Seeds the built-in illustrative multi-portfolio demo dataset -- see
    `arp.portfolio.mock_data` for exactly what it contains. Safe to call
    repeatedly: seeding is deterministic and snapshot-overwriting per
    date, so re-seeding always reproduces the same dataset.
    """
    summary = await generate_demo_dataset(store, today=date.today())
    return summary.__dict__


@router.post("/esg/upload")
async def upload_esg(
    file: UploadFile = File(...),
    provider: str = Form("default"),
    month: str = Form(...),
    _: Principal = Depends(current_user),
    settings: Settings = Depends(settings_dep),
    store: PortfolioStore = Depends(get_portfolio_store),
) -> dict:
    data = await file.read(settings.max_upload_bytes + 1)
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(413, f"File is larger than the {settings.max_upload_bytes // 1_000_000} MB upload limit.")

    def intake():
        return esg_intake.ingest_esg_bytes(
            store, data, file.filename or "", provider=provider, month=month, source_ref=file_ref(data))

    try:
        return asdict(await run_in_threadpool(intake))
    except IntakeError as e:
        raise HTTPException(e.status, {"message": e.message, "errors": [asdict(x) for x in e.errors]}) from None
    except ValueError as e:  # unreadable file, unknown provider, bad month
        raise HTTPException(422, {"message": str(e), "errors": []}) from None


@router.get("/esg/template")
def esg_template(fmt: Literal["csv", "xlsx"] = Query("csv", alias="format")) -> Response:
    media = "text/csv" if fmt == "csv" else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return Response(esg_intake.template(fmt), media_type=media,
                    headers={"Content-Disposition": f'attachment; filename="esg-template.{fmt}"'})


@router.get("/portfolios", response_model=list[Portfolio])
def list_portfolios(store: PortfolioStore = Depends(get_portfolio_store)) -> list[Portfolio]:
    return store.list_portfolios()


class GroupRequest(BaseModel):
    group_id: str | None = Field(default=None, description="Existing id: saves a new version.")
    name: str
    kind: Literal["portfolios", "companies", "securities"]
    members: list[str]


@router.post("/groups", response_model=PortfolioGroup)
def save_group(
    req: GroupRequest, store: PortfolioStore = Depends(get_portfolio_store), principal: Principal = Depends(require_role("analyst"))
) -> PortfolioGroup:
    group = PortfolioGroup(
        **req.model_dump(exclude_none=True), created_by=principal.name  # never the user_id
    )
    store.save_group(group)
    return group


@router.get("/groups", response_model=list[PortfolioGroup])
def list_groups(store: PortfolioStore = Depends(get_portfolio_store), _: Principal = Depends(current_user)) -> list[PortfolioGroup]:
    return store.list_groups()


@router.get("/groups/{group_id}", response_model=PortfolioGroup)
def get_group(group_id: str, store: PortfolioStore = Depends(get_portfolio_store), _: Principal = Depends(current_user)) -> PortfolioGroup:
    group = store.get_group(group_id)
    if group is None:
        raise HTTPException(404, f"Unknown group_id: {group_id}")
    return group


@router.get("/companies", response_model=list[CompanyRef])
def list_companies(store: PortfolioStore = Depends(get_portfolio_store)) -> list[CompanyRef]:
    return store.list_companies()


class HoldingsUniverseRequest(BaseModel):
    portfolio_ids: list[str] = Field(default_factory=list, description="Empty: every portfolio.")
    as_of: str | None = Field(default=None, description="Defaults to the latest snapshot date.")


@router.post("/universe")
def holdings_universe(
    req: HoldingsUniverseRequest,
    settings: Settings = Depends(settings_dep),
    store: PortfolioStore = Depends(get_portfolio_store),
) -> dict:
    """The companies held in the selected portfolios, saved as a universe file,
    so Transition Plan, Extraction or Discovery can run on them without an
    upload. Holdings that don't resolve to a company are counted, not guessed."""
    dates = store.all_snapshot_dates()
    as_of = req.as_of or (dates[-1] if dates else None)
    holdings = store.load_holdings_as_of(as_of, req.portfolio_ids or None) if as_of else []
    if not holdings:
        raise HTTPException(404, "No holdings for that selection and date.")
    securities, companies = portfolio_directories(store)
    result = aggregation.aggregate(
        holdings, securities, companies, group_by="company_id", metric="market_value_sum",
        as_of=as_of, portfolio_filter=req.portfolio_ids or None,
    )
    held = [companies[r.group_value] for r in result.rows if r.group_value in companies]
    unresolved = sum(1 for r in result.rows if r.group_value not in companies)
    label, newest = holdings_date_label(holdings, between="_to_")
    name = "holdings_" + ("_".join(req.portfolio_ids) if req.portfolio_ids else "all") + f"_{label}"
    return {**save_universe(settings, held, name[:80]), "as_of": newest, "unresolved": unresolved}


class AskRequest(BaseModel):
    question: str
    portfolio_ids: list[str] = Field(default_factory=list, description="The screen's selection; a portfolio named in the question wins.")
    as_of: str | None = Field(default=None, description="YYYY-MM-DD; each portfolio's newest snapshot on or before it.")
    date_range: list[str] | None = Field(default=None, description="[start, end]: a trend, one point per snapshot date in it.")


def _check_ask_request(req: AskRequest, store: PortfolioStore) -> None:
    """Refuses what no answer could honour, before a model call or an audit row."""
    if not req.question or not req.question.strip():
        raise HTTPException(422, "question must not be blank")
    if req.as_of is not None and req.date_range is not None:
        raise HTTPException(422, "send as_of or date_range, not both")
    if req.as_of is not None:
        if not iso_date(req.as_of):
            raise HTTPException(422, "as_of must be YYYY-MM-DD")
        if date.fromisoformat(req.as_of) > datetime.now(UTC).date():  # same rule as a holdings upload
            raise HTTPException(422, "as_of is in the future")
    if req.date_range is not None:
        if len(req.date_range) != 2 or not all(iso_date(d) for d in req.date_range):
            raise HTTPException(422, "date_range must be two YYYY-MM-DD dates")
        if req.date_range[0] > req.date_range[1]:
            raise HTTPException(422, "date_range start is after its end")
    for pid in req.portfolio_ids:
        if store.get_portfolio(pid) is None:
            raise HTTPException(422, f"unknown portfolio_id '{pid}'")


@router.post("/ask", response_model=qa_agent.QAAnswer)
async def ask(
    req: AskRequest,
    store: PortfolioStore = Depends(get_portfolio_store),
    settings: Settings = Depends(settings_dep),
    principal: Principal = Depends(current_user),
) -> qa_agent.QAAnswer:
    """Answers a plain-language portfolio question deterministically in EUR with ChartSpec and reproducible CLI command."""
    _check_ask_request(req, store)
    from arp.db.session import require_dsn
    from arp.portfolio.monitor import answer_portfolio_question_deterministic

    answer, error = None, None
    try:
        # Use deterministic SQL-backed QA engine directly when no LLM key is configured (or for standard EUR queries)
        if not settings.anthropic_api_key:
            det = answer_portfolio_question_deterministic(
                require_dsn(settings),
                req.question,
                portfolio_ids=req.portfolio_ids,
                as_of=req.as_of,
            )
            answer = qa_agent.QAAnswer(
                question=req.question,
                resolvable=bool(det["resolvable"]),
                answer_text=str(det["answer_text"]),
                clarification=det.get("clarification"),
                vintage=det.get("vintage") or {},
                chart_spec=det.get("chart_spec"),
                cli_command=det.get("cli_command"),
                as_of_date=det.get("as_of_date"),
                coverage_pct=det.get("coverage_pct"),
                currency="EUR",
            )
            return answer

        llm = get_llm_client(settings)
        securities, companies = portfolio_directories(store)
        answer, _usage = await qa_agent.answer_question(
            req.question, llm, store, securities, companies, portfolio_ids=req.portfolio_ids, as_of=req.as_of,
            date_range=tuple(req.date_range) if req.date_range else None)
        return answer
    except HTTPException:
        raise
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
        logger.exception("portfolio ask failed")
        raise HTTPException(502, ASK_ERROR_DETAIL) from exc
    finally:
        qa_audit.record_answer(
            settings, endpoint="portfolio.ask", principal=principal, question=req.question,
            answer_text=answer.answer_text if answer else None, vintage=answer.vintage if answer else {}, error=error,
            resolvable=answer.resolvable if answer else None,
        )


@router.get("/qa-audit")
def qa_audit_log(
    limit: int = Query(200, ge=1, le=1000), settings: Settings = Depends(settings_dep), _: Principal = Depends(require_role("approver"))
) -> list[dict]:
    return qa_audit.list_audit(settings, limit=limit)


@router.get("/monitoring/rules", response_model=list[AlertRule])
def list_monitoring_rules(store: PortfolioStore = Depends(get_portfolio_store)) -> list[AlertRule]:
    return store.list_rules()


@router.post("/monitoring/rules", response_model=AlertRule)
def create_monitoring_rule(rule: AlertRule, store: PortfolioStore = Depends(get_portfolio_store)) -> AlertRule:
    store.save_rule(rule)
    return rule


@router.delete("/monitoring/rules/{rule_id}", status_code=204)
def delete_monitoring_rule(rule_id: str, store: PortfolioStore = Depends(get_portfolio_store)) -> None:
    """Removes the rule only. Its alerts stay in the log, so they have to be closed first."""
    if store.get_rule(rule_id) is None:
        raise HTTPException(404, f"Unknown rule {rule_id}")
    live = len(monitoring_evaluator.live_alerts_of_rule(store, rule_id))
    if live:
        raise HTTPException(409, f"Rule has {live} live alerts: clear them first.")
    store.delete_rule(rule_id)


class ClearAlertsRequest(BaseModel):
    status: Literal["resolved", "false_positive"]
    reason: str = ""


@router.post("/monitoring/rules/{rule_id}/clear-alerts")
def clear_monitoring_rule_alerts(
    rule_id: str,
    req: ClearAlertsRequest,
    store: PortfolioStore = Depends(get_portfolio_store),
    principal: Principal = Depends(current_user),
) -> dict:
    """Closes every live alert of one rule in one human decision. The rule need not exist any more."""
    transition = AlertTransition(status=AlertStatus(req.status), decided_by=principal.name, reason=req.reason)
    return {"cleared": monitoring_evaluator.clear_rule_alerts(store, rule_id, transition)}


@router.get("/monitoring/alerts", response_model=list[Alert])
def list_monitoring_alerts(status: AlertStatus | None = None, store: PortfolioStore = Depends(get_portfolio_store)) -> list[Alert]:
    return monitoring_evaluator.named_alerts(store, monitoring_evaluator.list_alerts(store, status=status))


class AlertTransitionRequest(BaseModel):
    status: AlertStatus
    reason: str = ""
    owner: str | None = None


@router.post("/monitoring/alerts/{scope_id}/{alert_id}/transition", response_model=Alert)
def transition_monitoring_alert(
    scope_id: str,
    alert_id: str,
    req: AlertTransitionRequest,
    store: PortfolioStore = Depends(get_portfolio_store),
    principal: Principal = Depends(current_user),
) -> Alert:
    """A human-decided status change -- `decided_by` required, mirrors the
    engagement router's escalate-issue route exactly (see
    engagement_store.py::set_escalation_stage)."""
    try:
        alert = monitoring_evaluator.transition_alert(
            store, scope_id, alert_id, AlertTransition(status=req.status, decided_by=principal.name, reason=req.reason, owner=req.owner)
        )
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    return monitoring_evaluator.named_alerts(store, [alert])[0]


@router.post("/monitoring/evaluate-now")
def evaluate_monitoring_now(store: PortfolioStore = Depends(get_portfolio_store), settings: Settings = Depends(settings_dep)) -> dict:
    """Manual trigger for demo/testing -- runs the exact same entrypoints
    the scheduler uses (see monitoring/scheduler.py), same discipline as
    discovery's manual-vs-scheduled split."""
    threshold_alerts = monitoring_evaluator.evaluate_threshold_rules(store)
    news_alerts = monitoring_evaluator.evaluate_news_triggers(store, min_severity=settings.portfolio_monitoring_news_min_severity)
    return {"threshold_alerts_raised": len(threshold_alerts), "news_alerts_raised": len(news_alerts)}


class MonthlyRunRequest(BaseModel):
    month: str
    portfolio_ids: list[str] | None = None
    esg_provider: str | None = None  # none: `default`, or `simulated` for a month with only a simulated ESG load


@router.get("/monthly-run/status")
def get_monthly_run_status(
    month: str, portfolio_ids: list[str] | None = Query(None), esg_provider: str | None = None,
    store: PortfolioStore = Depends(get_portfolio_store),
) -> dict:
    """Read-only: the month's load statuses and what would block its run."""
    ids = portfolio_ids if portfolio_ids is not None else [p.portfolio_id for p in store.list_portfolios()]
    try:
        return load_status(store, month, ids, esg_provider)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/monthly-run/last")
def get_last_monthly_run(store: PortfolioStore = Depends(get_portfolio_store)) -> dict | None:
    """The newest monthly run that ran (a blocked one is not recorded), or null."""
    runs = [e for e in store.list_governance_events() if e.get("event_type") == "monthly_run_recorded"]
    return {k: runs[-1][k] for k in ("month", "at", "alerts", "triggers")} if runs else None


@router.post("/monthly-run", response_model=MonthlyRunResult)
def post_monthly_run(
    body: MonthlyRunRequest, store: PortfolioStore = Depends(get_portfolio_store), settings: Settings = Depends(settings_dep)
) -> MonthlyRunResult:
    ids = body.portfolio_ids if body.portfolio_ids is not None else [p.portfolio_id for p in store.list_portfolios()]
    try:
        return run_month(store, settings, body.month, portfolio_ids=ids, esg_provider=body.esg_provider)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


# --- StewardIQ M2: Cross-Portfolio Risk Monitor & Unified ChartSpec API ------


_VALID_ASSET_CLASSES = {
    "all": None,
    "equity": "equity",
    "fixed_income": "fixed_income",
    "fixed income": "fixed_income",
    "corporate_bond": "corporate_bond",
    "government_bond": "government_bond",
    "bond": "fixed_income",
    "fund": "fund",
    "etf": "etf",
}
_VALID_RISK_LENSES = {
    "all",
    "climate",
    "nature",
    "governance",
    "ai",
    "supply_chain",
    "norm_violations",
    "emissions",
    "walk_talk",
    "walktalkgap",
    "walk_talk_gap",
    "waci",
    "govnorms",
    "gov_norms",
    "composite",
}
_VALID_SLICES = {
    "all",
    "sector",
    "region",
    "portfolio",
    "issuer",
    "equity",
    "fixed_income",
    "hotspots",
    "assetclass",
    "asset_class",
    "programme",
    "tier",
    "barrier",
}


def _normalize_asset_class(raw: str | None) -> str | None:
    if raw is None or not raw.strip():
        return None
    key = raw.strip().lower()
    if key not in _VALID_ASSET_CLASSES:
        raise HTTPException(422, f"Unsupported asset_class {raw!r}")
    return _VALID_ASSET_CLASSES[key]


@router.get("/monitor")
def get_portfolio_monitor(
    portfolio_id: str | None = None,
    asset_class: str | None = None,
    sector: str | None = None,
    region: str | None = None,
    hotspots_only: bool = False,
    risk_lens: str | None = None,
    slice: str | None = None,  # noqa: A002
    sort_by: str | None = None,
    top_n: int = Query(10, ge=1, le=200),
    as_of: str | None = None,
    settings: Settings = Depends(settings_dep),
    _: Principal = Depends(current_user),
) -> dict:
    """Deterministic EUR Cross-Portfolio Risk Monitor backed by ``v_portfolio_issuer_risk_hotspots`` (Feature F20)."""
    from arp.db.session import require_dsn
    from arp.portfolio.monitor import compute_portfolio_monitor

    if as_of is not None and not iso_date(as_of):
        raise HTTPException(422, "as_of must be YYYY-MM-DD")
    norm_ac = _normalize_asset_class(asset_class)
    if risk_lens is not None and risk_lens.strip().lower() not in _VALID_RISK_LENSES:
        raise HTTPException(422, f"Unsupported risk_lens {risk_lens!r}")
    if slice is not None and slice.strip().lower() not in _VALID_SLICES:
        raise HTTPException(422, f"Unsupported slice {slice!r}")
    dsn = require_dsn(settings)
    return compute_portfolio_monitor(
        dsn,
        portfolio_id=portfolio_id,
        asset_class=norm_ac,
        sector=sector,
        region=region,
        hotspots_only=hotspots_only,
        top_n=top_n,
        as_of=as_of,
        sort_by=sort_by,
    )


@router.get("/ledger.csv")
def get_portfolio_ledger_csv(
    portfolio_id: str | None = None,
    asset_class: str | None = None,
    sector: str | None = None,
    region: str | None = None,
    hotspots_only: bool = False,
    as_of: str | None = None,
    settings: Settings = Depends(settings_dep),
    _: Principal = Depends(current_user),
) -> Response:
    """RFC-4180 EUR-only CSV export of the Portfolio Monitor issuer ledger (Feature F20, Rule R5)."""
    from arp.db.session import require_dsn
    from arp.portfolio.monitor import compute_portfolio_monitor, export_ledger_csv

    if as_of is not None and not iso_date(as_of):
        raise HTTPException(422, "as_of must be YYYY-MM-DD")
    norm_ac = _normalize_asset_class(asset_class)
    dsn = require_dsn(settings)
    data = compute_portfolio_monitor(
        dsn,
        portfolio_id=portfolio_id,
        asset_class=norm_ac,
        sector=sector,
        region=region,
        hotspots_only=hotspots_only,
        as_of=as_of,
    )
    return Response(
        content=export_ledger_csv(data["issuers"]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="portfolio_ledger_eur.csv"'},
    )


class CliChartRequest(BaseModel):
    command: str | None = None
    chart_type: str = "bar"
    group_by: str = "issuer"
    metric: str = "exposure_eur"
    top: int = 10
    filters: list[str] = Field(default_factory=list)
    export: Literal["json", "svg"] = "json"


_SHELL_METACHARS = (";", "|", "&", "`", "$(", "\n", "\r", ">", "<")


def _parse_cli_chart_command(command: str) -> dict:
    """Safely parse an ``arp portfolio chart ...`` string without ever invoking a shell."""
    import shlex

    if any(tok in command for tok in _SHELL_METACHARS):
        raise ValueError("Shell metacharacters are forbidden in cli-chart commands")
    tokens = shlex.split(command)
    if tokens[:3] != ["arp", "portfolio", "chart"]:
        raise ValueError("Only 'arp portfolio chart ...' commands are permitted")
    args: dict = {"chart_type": "bar", "group_by": "issuer", "metric": "exposure_eur", "top": 10, "filters": [], "export": "json"}
    i = 3
    while i < len(tokens):
        flag = tokens[i]
        if i + 1 >= len(tokens):
            raise ValueError(f"Missing value for flag {flag}")
        val = tokens[i + 1]
        if flag == "--type":
            args["chart_type"] = val
        elif flag == "--group-by":
            args["group_by"] = val
        elif flag == "--metric":
            args["metric"] = val
        elif flag == "--top":
            args["top"] = int(val)
        elif flag == "--filter":
            args["filters"].append(val)
        elif flag == "--export":
            if val not in ("json", "svg"):
                raise ValueError("API cli-chart supports --export json or svg")
            args["export"] = val
        else:
            raise ValueError(f"Unsupported flag {flag!r}")
        i += 2
    return args


@router.post("/cli-chart")
def post_cli_chart(
    req: CliChartRequest,
    settings: Settings = Depends(settings_dep),
    _: Principal = Depends(current_user),
) -> dict:
    """Execute a safe, shell-free ``arp portfolio chart`` specification and return ChartSpec + optional SVG (Feature F19)."""
    from arp.db.session import require_dsn
    from arp.portfolio.chart_engine import render_json, render_svg
    from arp.portfolio.monitor import build_portfolio_chart_spec

    try:
        params = _parse_cli_chart_command(req.command) if req.command else {
            "chart_type": req.chart_type,
            "group_by": req.group_by,
            "metric": req.metric,
            "top": req.top,
            "filters": req.filters,
            "export": req.export,
        }
        spec = build_portfolio_chart_spec(
            require_dsn(settings),
            chart_type=params["chart_type"],
            group_by=params["group_by"],
            metric=params["metric"],
            top=params["top"],
            filters=params["filters"],
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

    payload = render_json(spec)
    if params["export"] == "svg":
        payload["svg"] = render_svg(spec)
    return payload
