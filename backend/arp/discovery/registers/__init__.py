"""National filing registers (spec national-filing-registers): the official place where the listed companies of a country
file their reports. The document search asks the register of the country in a company's ISIN, after SEC EDGAR and ESEF
and before the web search. Each register is a module with a `fetch`; `client.py` holds the manners they share."""

from __future__ import annotations

import logging
from datetime import date

from arp.discovery.registers import brazil, france, japan, notes
from arp.discovery.registers.client import RegisterSession
from arp.discovery.registers.result import RegisterResult
from arp.schemas.common import CompanyRef, DocType
from arp.schemas.discovery import DiscoveredDocument

logger = logging.getLogger(__name__)

_FETCH = {france.REGISTER: france.fetch, brazil.REGISTER: brazil.fetch, japan.REGISTER: japan.fetch}
CHECKS = {france.REGISTER: france.check, brazil.REGISTER: brazil.check, japan.REGISTER: japan.check}


async def search_registers(session: RegisterSession, company: CompanyRef, doc_types: list[DocType] | None, today: date,
                           known: dict[str, DiscoveredDocument]) -> RegisterResult:
    """The register of the country in the company's ISIN, when it is in use; nothing for a company without an ISIN.
    A failure of a register never fails the search: it becomes a note."""
    if not company.isin:
        return RegisterResult()
    register = company.isin[:2].lower()
    if register not in session.settings.filing_register_names:
        return RegisterResult()
    try:
        return await _FETCH[register](session, company, company.isin.upper(), doc_types, today, known)
    except Exception:  # noqa: BLE001 -- a failed register must not fail the company
        logger.exception("The %s register failed for %s", register, company.company_id)
        return RegisterResult(notes=[notes.unavailable(register, 0)])
