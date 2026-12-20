"""The companies behind one Theme Lab universe source (spec theme-lab-real-data, slice 1).

`collect_universe_sources` (prefilter_cascade.py) lists the sources and their ids; this turns one id into the
`CascadeCompany` rows that `prefilter-cascade` and `preflight` take. Holdings reach a company through the
security's resolution (else the company the security itself names), as the stewardship universe does.
"""

from __future__ import annotations

from pathlib import Path

from arp.core.errors import ClientInputError
from arp.domains.rd_lab.prefilter_cascade import CascadeCompany
from arp.schemas.common import CompanyRef
from arp.schemas.portfolio import Holding, HoldingKind
from arp.storage.portfolio_store import PortfolioStore
from arp.universe import UniverseRejected, load_company_universe


class UnknownUniverseSource(LookupError):
    """No source has this id; `str(e)` is the user-facing message."""

    def __init__(self, source_id: str) -> None:
        super().__init__(f"Unknown universe source: {source_id}")


def _latest_holdings(store: PortfolioStore, kind: HoldingKind, holder_id: str) -> list[Holding]:
    latest = store.latest_snapshot_date(holder_id, kind=kind)
    return store.load_snapshot(holder_id, latest, kind=kind) if latest else []


def _holdings_companies(store: PortfolioStore, holdings: list[Holding]) -> list[CompanyRef]:
    resolutions = store.list_resolutions()
    securities = {s.security_id: s for s in store.list_securities()}
    out: dict[str, CompanyRef] = {}
    for h in holdings:
        resolution, security = resolutions.get(h.security_id), securities.get(h.security_id)
        company_id = resolution.company_id if resolution is not None else (security.company_id if security else None)
        if not company_id or company_id in out:
            continue
        company = store.get_company(company_id)
        name = company.name if company else (security.name if security else company_id)
        out[company_id] = company or CompanyRef(company_id=company_id, name=name)
    return list(out.values())


def _is_known_holder(store: PortfolioStore, kind: HoldingKind, holder_id: str) -> bool:
    if store.get_holder(kind, holder_id) is not None:
        return True
    return kind == "portfolio" and store.get_portfolio(holder_id) is not None


def _source_companies(store: PortfolioStore, universes_dir: Path, source_id: str) -> list[CompanyRef]:
    kind, _, key = source_id.partition(":")
    if kind in ("index", "portfolio") and _is_known_holder(store, kind, key):
        return _holdings_companies(store, _latest_holdings(store, kind, key))
    if source_id == "portfolio_union:all":
        holdings = [h for p in store.list_portfolios() for h in _latest_holdings(store, "portfolio", p.portfolio_id)]
        return _holdings_companies(store, holdings)
    path = universes_dir / key
    if kind == "universe" and key and "/" not in key and "\\" not in key and path.is_file():
        try:
            return load_company_universe(path)
        except UniverseRejected as exc:
            raise ClientInputError(str(exc)) from None
    raise UnknownUniverseSource(source_id)


def universe_source_companies(store: PortfolioStore, universes_dir: Path, source_id: str) -> list[CascadeCompany]:
    """The companies of one source in file order, each once; region is the country. Market cap is not known here."""
    return [
        CascadeCompany(company_id=c.company_id, name=c.name, region=c.country, sector=c.sector)
        for c in _source_companies(store, universes_dir, source_id)
    ]
