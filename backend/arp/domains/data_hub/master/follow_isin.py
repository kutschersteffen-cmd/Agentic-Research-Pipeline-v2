"""What follows an ISIN to another company: the securities with their holdings, and the shareholder meetings with their votes."""

from __future__ import annotations

from datetime import date

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from arp.db.models import Company, IdScheme
from arp.db.postgres_models import SecurityModel
from arp.domains.data_hub.states import matching
from arp.domains.data_hub.states.companies import read_finder
from arp.domains.data_hub.states.held import Line
from arp.domains.data_hub.states.store import refuse_while_writing

# A meeting before the day the ISIN ended for its company stays with that company.
_MOVE_MEETINGS = """
    UPDATE vote_meetings t SET company_uuid = :owner
    WHERE upper(regexp_replace(t.isin, '\\s', '', 'g')) = :isin AND t.company_uuid IS DISTINCT FROM :owner
      AND (CAST(:only_of AS uuid) IS NULL OR t.company_uuid = :only_of)
      AND NOT EXISTS (SELECT 1 FROM company_identifiers i WHERE i.company_id = t.company_uuid AND i.scheme = 'ISIN'
                      AND i.value = :isin AND t.meeting_date < i.valid_to)
    RETURNING t.meeting_id"""


def follow_isin(session: Session, scheme: str, value: str, company: Company, *, lost: bool = False) -> None:
    """`company` got this identifier, or `lost` it because it was never its own."""
    session.flush()
    if scheme != IdScheme.ISIN:
        return
    refuse_while_writing(session)
    _move_securities(session, value, taken_from=company if lost else None)
    _move_meetings(session, value, company, lost)


def _move_securities(session: Session, isin: str, taken_from: Company | None) -> None:
    """They go to the company the ISIN leads to now, as they will in every later file. What a person matched or set aside stays."""
    decided = matching.read_matches(session)
    securities = [s for s in session.scalars(select(SecurityModel).where(SecurityModel.isin == isin))
                  if s.security_id not in decided.companies and s.security_id not in decided.set_aside]
    if taken_from is not None:
        for security in securities:
            matching.unlink_security(session, security.security_id, taken_from.id)
    finder = read_finder(session, [s.security_id for s in securities], None)
    for security in securities:
        owner = finder.of(Line(security.security_id, isin, None, security.name, None, 0, None), date.today().isoformat())
        if owner and owner.company_id and owner.company_id != security.company_uuid:
            matching.link_security(session, security.security_id, owner.company_id)


def _move_meetings(session: Session, isin: str, company: Company, lost: bool) -> None:
    owner, only_of = (None, company.id) if lost else (company.id, None)
    moved = session.scalars(text(_MOVE_MEETINGS), {"owner": owner, "only_of": only_of, "isin": isin}).all()
    if not moved:
        return
    ids = {"owner": owner, "meetings": list(moved)}
    session.execute(text("UPDATE vote_items SET company_uuid = :owner WHERE meeting_id = ANY(:meetings)"), ids)
    session.execute(text("""UPDATE vote_decisions d SET company_uuid = :owner FROM vote_items i
                            WHERE i.item_id = d.item_id AND i.meeting_id = ANY(:meetings)"""), ids)
