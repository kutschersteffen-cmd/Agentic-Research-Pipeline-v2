"""Stand-in until slice 2 brings its own `held.py`: the securities of the state in use with their company."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Literal
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from arp.db.companies import normalise_identifier
from arp.db.models import CompanyIdentifier, IdScheme
from arp.domains.data_hub.portfolios.facts import portfolio_heads
from arp.domains.data_hub.states.matching import merge_aliases, read_matches


@dataclass
class HeldIn:
    holder_id: str
    name: str
    kind: Literal["portfolio", "index"]
    value_eur: float | None


@dataclass
class HeldSecurity:
    security_id: str
    isin: str | None
    name: str
    asset_class: str
    country: str | None
    company_id: UUID | None
    set_aside: bool
    held_in: list[HeldIn] = field(default_factory=list)


def held_securities(session: Session) -> list[HeldSecurity]:
    matches, merged = read_matches(session), merge_aliases(session)
    by_isin = dict(session.execute(select(CompanyIdentifier.value, CompanyIdentifier.company_id).where(
        CompanyIdentifier.scheme == str(IdScheme.ISIN), CompanyIdentifier.valid_to.is_(None))).all())
    heads = [h for h in portfolio_heads(session) if h.as_of]
    rows = session.execute(text("""
        SELECT h.portfolio_id, s.security_id, s.isin, s.name, s.asset_class, COALESCE(s.company_uuid, h.company_id), COALESCE(h.market_value_eur, 0)
        FROM unnest(CAST(:ids AS text[]), CAST(:days AS text[])) AS snap(portfolio_id, as_of)
        JOIN holdings h ON h.kind = 'portfolio' AND h.portfolio_id = snap.portfolio_id AND h.as_of_date = snap.as_of
        JOIN securities s ON s.security_id = h.security_id ORDER BY s.security_id, h.portfolio_id"""),
        {"ids": [h.portfolio_id for h in heads], "days": [h.as_of for h in heads]}).all()
    names = {h.portfolio_id: h.name for h in heads}
    held_in: dict[str, list[HeldIn]] = defaultdict(list)
    found: dict[str, HeldSecurity] = {}
    for portfolio_id, security_id, isin, name, asset_class, stored, value in rows:
        held_in[security_id].append(HeldIn(portfolio_id, names[portfolio_id], "portfolio", value))
        company = matches.companies.get(security_id) or by_isin.get(normalise_identifier("ISIN", isin or "")) or stored
        aside = security_id in matches.set_aside or asset_class == "cash"
        found[security_id] = HeldSecurity(security_id, isin, name, asset_class, None, merged.get(company, company), aside, held_in[security_id])
    return list(found.values())
