"""The values of an ESG file against those in use (spec `data-hub`, decisions 10 and 19). A row of a load is one company with its
values by field."""

from __future__ import annotations

from typing import NamedTuple

from sqlalchemy import text
from sqlalchemy.orm import Session

from arp.domains.data_hub.states import views
from arp.holdings.validate import RowError
from arp.portfolio.climate.esg_intake import FIELD_IDS, validate_esg
from arp.portfolio.climate.schemas import build_climate_schema

JUMP = 5  # times the value in use, or a fifth of it


class InUse(NamedTuple):
    company_id: str
    name: str
    field_id: str
    value: float


def check(session: Session, raw: list[dict], month: str, decimal: str, new_issuers: set[str]) -> tuple[list[dict], list[RowError]]:
    """`new_issuers`: those only the Security Master file of the new state names."""
    checked = validate_esg(raw, month=month, known_company_ids=_known_ids(session) | new_issuers, decimal=decimal)
    return checked.rows, checked.errors


def _known_ids(session: Session) -> set[str]:
    """The ids today's intake accepts: the companies, and the issuers securities were resolved to."""
    return set(session.scalars(text("""
        SELECT company_id FROM legacy_companies UNION SELECT company_id FROM securities WHERE company_id IS NOT NULL
        UNION SELECT r.company_id FROM security_resolutions r JOIN securities s USING (security_id)
        WHERE NOT r.needs_review AND r.company_id IS NOT NULL""")))


def jumps(session: Session, rows: list[dict], new_issuers: dict[str, str]) -> list[views.EsgJump]:
    """Values far from the last one that is not simulated, for a person to keep or leave out."""
    fields = {f.field_id: f for f in build_climate_schema().fields}
    by_company, found = {row["company_id"]: row for row in rows}, []
    for old in _last_values(session, list(by_company)):
        now = by_company[old.company_id].get(old.field_id)
        if now is None or not _jumped(old.value, now):
            continue
        field = fields[old.field_id]
        found.append(views.EsgJump(
            company_id=old.company_id, name=new_issuers.get(old.company_id) or old.name, field_id=old.field_id, field=field.name, unit=field.unit or "", before=old.value, now=now))
    return found


def _jumped(before: float, now: float) -> bool:
    return before > 0 and (now >= JUMP * before or now <= before / JUMP)


def _last_values(session: Session, company_ids: list[str]) -> list[InUse]:
    rows = session.execute(text("""
        SELECT DISTINCT ON (o.company_id, o.field_id) o.company_id, COALESCE(c.name, o.company_id), o.field_id, o.payload->'value'
        FROM portfolio_observations o LEFT JOIN legacy_companies c ON c.company_id = o.company_id
        WHERE o.source <> 'simulated' AND o.field_id = ANY(:fields) AND o.company_id = ANY(:ids)
        ORDER BY o.company_id, o.field_id, o.id DESC"""), {"fields": FIELD_IDS, "ids": company_ids})
    return [InUse(*row) for row in rows if isinstance(row[3], (int, float)) and not isinstance(row[3], bool)]
