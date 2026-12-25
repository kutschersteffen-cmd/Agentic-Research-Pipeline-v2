from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query

from arp.api.auth import Principal, current_user
from arp.api.deps import get_portfolio_store, settings_dep
from arp.config import Settings
from arp.db import company_view as view
from arp.db.company_ledger import ledger
from arp.db.company_ledger_models import CompanyList, LedgerOut, Tab, TrackedThemeLine
from arp.db.company_list import SortKey, list_companies
from arp.db.session import require_dsn, transaction
from arp.domains.rd_lab import public as rd_lab
from arp.transition_plan.indicators import load_indicators

router = APIRouter(prefix="/api", tags=["companies"])


@router.get("/company-list")
def get_company_list(
    q: str = Query("", max_length=200), country: str | None = None, nace: str | None = Query(None, max_length=20),
    portfolio: str | None = None, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
    sort: SortKey | None = None, desc: bool = False,
) -> CompanyList:
    """Companies by `sort`, else by revenue (provider facts), largest first, with the figures the Company Ledger list shows."""
    with transaction() as s:
        return list_companies(s, q=q, country=country, nace=nace, portfolio=portfolio, limit=limit, offset=offset, sort=sort, desc=desc)


@router.get("/companies/{ref}/ledger", response_model_by_alias=True)
def get_company_ledger(
    ref: str, tab: Tab = "profile", store=Depends(get_portfolio_store), settings: Settings = Depends(settings_dep),
    user: Principal = Depends(current_user),
) -> LedgerOut:
    """The Company Ledger head and one tab of it."""
    with transaction() as s:
        company_id = view.resolve_ref(s, ref)
        if company_id is None:
            raise HTTPException(404, "Company not found")
        questions = {f"tp_{i.identifier.lower()}": i.question for i in load_indicators()}
        holders_store = store if "holdings_reader" in user.roles else None  # weights are holdings: no grant, no holders
        out = ledger(s, company_id, tab, today=date.today(), store=holders_store, questions=questions)
    if tab == "activities":  # the ledger module may not import a domain, so the router adds the tracked themes
        dsn = require_dsn(settings)
        lines = rd_lab.ledger_themes(rd_lab.load_records(dsn), rd_lab.load_documents(dsn), str(company_id))
        out.content.tracked_themes = [TrackedThemeLine(**line) for line in lines]
        out.content.drivers = rd_lab.company_drivers(company_id).drivers
    return out
