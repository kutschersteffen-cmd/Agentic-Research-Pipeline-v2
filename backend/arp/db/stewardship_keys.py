"""Stewardship company and meeting key helpers used by `stewardship.intake`."""

from __future__ import annotations

from arp.core.safe_path import UnsafeIdentifierError, safe_id
from arp.db.companies import company_for
from arp.db.postgres_models import StwCompanyModel


def _safe(key: str) -> bool:
    try:
        safe_id(key, label="company_id")
    except UnsafeIdentifierError:
        return False
    return True


def _company(s, company_id: str | None, isin: str | None) -> str | None:
    """The stewardship company this row names by `company_id`, else by its ISIN: a stored one, under the registry id of the
    company or under the key as given (`isin_<ISIN>`), else the registry company it will be stored under."""
    isin = "".join((isin or "").split()).upper()
    for key, found in ((company_id, company_for(s, universe_id=company_id)), (isin and f"isin_{isin}", isin and company_for(s, isin=isin))):
        if not key or not _safe(key):
            continue
        ids = [str(found), key] if found else [key]
        if stored := next((i for i in ids if s.get(StwCompanyModel, i)), None):
            return stored
        if found:
            return ids[0]
    return None


def meeting_key(company_id: str | None, isin: str | None, cusip: str | None) -> str:
    """The listing part of a vote meeting's key: `isin`, else `cusip`, else the company id, one namespace each, so two
    listings of one company (share and ADR) are two meetings (owner, 15 Nov 2026). A company keyed `isin_<ISIN>`
    shares the `isin:` namespace with ISIN-only rows, so both reach one meeting."""
    if not isin and company_id and company_id.startswith("isin_"):
        isin = company_id[5:].upper()
    return next(f"{ns}:{v}" for ns, v in (("isin", isin), ("cusip", cusip), ("cid", company_id)) if v)
