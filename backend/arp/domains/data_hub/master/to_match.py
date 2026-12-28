"""Securities without a company: the list, matching one to a company, setting some aside (spec `data-hub`, decision 28)."""

from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from arp.core.auth import Principal
from arp.core.errors import ClientInputError
from arp.db.change_journal import recording
from arp.db.companies import lookup, normalise_identifier
from arp.db.company_merge import merged_into, not_merged_away
from arp.db.company_view import named_by_people
from arp.db.models import Company, DataChange, IdScheme
from arp.db.postgres_models import SecurityModel
from arp.db.session import transaction
from arp.db.table_versions import kept
from arp.domains.data_hub.master.suggest import KnownCompany, MatchSuggestion, Suggester
from arp.domains.data_hub.states import matching
from arp.domains.data_hub.states.held import HeldSecurity, held_securities
from arp.domains.data_hub.states.picture import picture_now

MATCH, SET_ASIDE = "match", "set_aside"
CASH_ID = "_CURRENCY"  # a cash line's security id starts with it, the currency follows


class UnknownSecurity(ClientInputError):
    status_code = 404


class Holder(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    portfolio: str = Field(validation_alias="name")
    value_eur: float | None


class UnmatchedSecurity(BaseModel):
    security_id: str
    isin: str | None
    name: str
    asset_class: str
    held_in: list[Holder]
    suggestion: MatchSuggestion | None


class AsideSecurity(BaseModel):
    security_id: str
    isin: str | None
    name: str
    asset_class: str
    held_in: list[Holder]


class CashLines(BaseModel):
    lines: int
    currencies: list[str]


class ToMatch(BaseModel):
    rows: list[UnmatchedSecurity]
    cash: CashLines  # set aside by ARP
    set_aside: list[AsideSecurity]  # set aside by a person


@kept
def read_to_match(dsn: str) -> ToMatch:
    held = picture_now(dsn).securities_to_match
    with transaction(dsn) as session:
        return _to_match(session, held)


def _to_match(session: Session, held: list[HeldSecurity]) -> ToMatch:
    open_ones = [s for s in held if s.unmatched]
    suggester = Suggester(known_companies(session), held) if open_ones else None
    cash = [s for s in held if s.set_aside and s.asset_class == "cash"]
    return ToMatch(
        rows=[UnmatchedSecurity(**_shown(s), suggestion=suggester.suggest(s) if suggester else None) for s in open_ones],
        cash=CashLines(lines=sum(len(s.held_in) for s in cash), currencies=sorted({_currency(s) for s in cash})),
        set_aside=[AsideSecurity(**_shown(s)) for s in held if s.set_aside and s.asset_class != "cash"],
    )


def match(session: Session, security_id: str, company_id: UUID, by: Principal) -> DataChange:
    security = next((s for s in held_securities(session) if s.security_id == security_id), None)
    if security is None:
        raise UnknownSecurity("Unknown security.")
    company = session.get(Company, merged_into(session, company_id) or company_id)
    if company is None:
        raise matching.UnknownCompany("Unknown company.")
    # The older id is the company's, not the match's: written inside, one match could not be undone while another uses it.
    matching.text_key(session, company.id)
    payload = {"security_id": security_id, "company_ids": [str(company.id)]}
    with recording(session, MATCH, f"Matched {security.name} to {company.name}", by, payload) as change:
        matching.match(session, security_id, company.id, by.name)
    return change


def set_aside(session: Session, security_ids: list[str], by: Principal) -> DataChange:
    names = {s.security_id: s.name for s in held_securities(session)}
    ids = list(dict.fromkeys(security_ids))
    if any(i not in names for i in ids):
        raise UnknownSecurity("Unknown security.")
    what = names[ids[0]] if len(ids) == 1 else f"{len(ids)} securities"
    with recording(session, SET_ASIDE, f"Set aside {what}", by, {"security_ids": ids}) as change:
        matching.set_aside(session, ids, by.name)
    return change


def after_undo(session: Session, change: DataChange, by: Principal) -> None:
    """A release after the match may have written the company on rows of its own. They lose it too, as a change of its own:
    going back to the state before that release would otherwise meet rows nobody can account for."""
    if change.kind != MATCH:
        return
    security_id, company_id = change.payload["security_id"], UUID(change.payload["company_ids"][0])
    if matching.read_matches(session).companies.get(security_id) == company_id or not matching.is_linked(session, security_id, company_id):
        return
    if _has_its_isin(session, security_id, company_id):  # it belongs to the company without the match
        return
    title = f"Cleared the company of later files: {change.title.removeprefix('Matched ')}"
    with recording(session, "clear_match", title, by, change.payload):
        matching.unlink_security(session, security_id, company_id)


def _has_its_isin(session: Session, security_id: str, company_id: UUID) -> bool:
    security = session.get(SecurityModel, security_id)
    return bool(security and security.isin and lookup(session, IdScheme.ISIN, normalise_identifier("ISIN", security.isin)) == company_id)


def known_companies(session: Session) -> list[KnownCompany]:
    """Every company a person can pick."""
    c = Company
    return [KnownCompany(*row) for row in session.execute(select(c.id, c.name, c.country).where(named_by_people(), not_merged_away()).order_by(c.name, c.id))]


def _shown(security: HeldSecurity) -> dict:
    return {"security_id": security.security_id, "isin": security.isin, "name": security.name, "asset_class": security.asset_class,
            "held_in": [Holder.model_validate(h) for h in security.held_in]}


def _currency(security: HeldSecurity) -> str:
    return security.security_id.removeprefix(CASH_ID) if security.security_id.startswith(CASH_ID) else security.name
