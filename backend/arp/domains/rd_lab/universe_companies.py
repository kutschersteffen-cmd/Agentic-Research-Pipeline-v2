"""The companies behind one Theme Lab universe source (spec theme-lab-real-data, slice 1).

`collect_universe_sources` (universe_sources.py) lists the sources and their ids; this turns one id into the
`CascadeCompany` rows a theme starts from. Holdings reach a company through the
security's resolution (else the company the security itself names), as the stewardship universe does.
"""

from __future__ import annotations

from pathlib import Path

from arp.core.errors import ClientInputError
from arp.domains.rd_lab.universe_sources import CascadeCompany
from arp.schemas.common import CompanyRef
from arp.schemas.portfolio import Holding, HoldingKind
from arp.storage.postgres_portfolio_store import PostgresPortfolioStore, as_run_companies
from arp.universe import UniverseRejected, load_company_universe


class UnknownUniverseSource(LookupError):
    """No source has this id; `str(e)` is the user-facing message."""

    def __init__(self, source_id: str) -> None:
        super().__init__(f"Unknown universe source: {source_id}")


def _latest_holdings(store: PostgresPortfolioStore, kind: HoldingKind, holder_id: str) -> list[Holding]:
    latest = store.latest_snapshot_date(holder_id, kind=kind)
    return store.load_snapshot(holder_id, latest, kind=kind) if latest else []


def _holdings_companies(store: PostgresPortfolioStore, holdings: list[Holding]) -> list[CompanyRef]:
    resolutions = store.list_resolutions()
    securities = {s.security_id: s for s in store.list_securities()}
    companies = {c.company_id: c for c in store.list_companies()}
    out: dict[str, CompanyRef] = {}
    for h in holdings:
        resolution, security = resolutions.get(h.security_id), securities.get(h.security_id)
        if security is not None and security.asset_class in ("cash", "derivative"):
            continue  # a fund's currency lines are no companies
        company_id = resolution.company_id if resolution is not None else (security.company_id if security else None)
        if not company_id or company_id in out:
            continue
        company = companies.get(company_id)
        name = company.name if company else (security.name if security else company_id)
        out[company_id] = company or CompanyRef(company_id=company_id, name=name)
    return as_run_companies(store, list(out.values()))


def _is_known_holder(store: PostgresPortfolioStore, kind: HoldingKind, holder_id: str) -> bool:
    if store.get_holder(kind, holder_id) is not None:
        return True
    return kind == "portfolio" and store.get_portfolio(holder_id) is not None


def source_companies(store: PostgresPortfolioStore, universes_dir: Path, source_id: str) -> list[CompanyRef]:
    """The companies of one source, as a run takes them."""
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


_EUROPE = (
    "AL AD AT BY BE BA BG HR CY CZ DK EE FI FR DE GR HU IS IE IT XK LV LI LT LU MT MD MC ME NL MK NO PL PT RO RU SM RS SK SI ES SE CH UA GB UK VA"
)
_NORTH_AMERICA = "US CA BM"
_APAC_DEVELOPED = "JP AU NZ HK SG KR TW"
_NAMES = {
    "UNITED STATES": "US", "USA": "US", "UNITED STATES OF AMERICA": "US", "CANADA": "CA", "BERMUDA": "BM",
    "UNITED KINGDOM": "GB", "GREAT BRITAIN": "GB", "ENGLAND": "GB", "GERMANY": "DE", "FRANCE": "FR", "NORWAY": "NO",
    "SWEDEN": "SE", "DENMARK": "DK", "FINLAND": "FI", "NETHERLANDS": "NL", "BELGIUM": "BE", "SPAIN": "ES", "ITALY": "IT",
    "PORTUGAL": "PT", "SWITZERLAND": "CH", "AUSTRIA": "AT", "IRELAND": "IE", "LUXEMBOURG": "LU", "POLAND": "PL",
    "GREECE": "GR", "CZECH REPUBLIC": "CZ", "CZECHIA": "CZ", "HUNGARY": "HU", "ICELAND": "IS", "ROMANIA": "RO",
    "JAPAN": "JP", "AUSTRALIA": "AU", "NEW ZEALAND": "NZ", "HONG KONG": "HK", "SINGAPORE": "SG",
    "SOUTH KOREA": "KR", "KOREA": "KR", "TAIWAN": "TW",
}
_BUCKETS = {
    **dict.fromkeys(_EUROPE.split(), "Europe"),
    **dict.fromkeys(_NORTH_AMERICA.split(), "North America"),
    **dict.fromkeys(_APAC_DEVELOPED.split(), "APAC Developed"),
}


def country_region(country: str | None) -> str | None:
    """The Step 1 region bucket of a country (ISO code or English name); unknown stays None, other countries are EM / RoW."""
    key = (country or "").strip().upper()
    if not key:
        return None
    return _BUCKETS.get(_NAMES.get(key, key), "EM / RoW")


def universe_source_companies(store: PostgresPortfolioStore, universes_dir: Path, source_id: str) -> list[CascadeCompany]:
    """The companies of one source in file order, each once; region is the Step 1 bucket of its country. Market cap is not known here."""
    return [
        CascadeCompany(company_id=c.company_id, name=c.name, region=country_region(c.country), sector=c.sector)
        for c in source_companies(store, universes_dir, source_id)
    ]
