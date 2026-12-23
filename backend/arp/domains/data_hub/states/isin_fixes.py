"""The ISIN a file probably meant: the one known ISIN that differs from the given text by one character."""

from __future__ import annotations

from collections.abc import Iterator
from string import ascii_uppercase, digits

from sqlalchemy import select
from sqlalchemy.orm import Session

from arp.db.models import Company, CompanyIdentifier, IdScheme
from arp.db.postgres_models import SecurityModel
from arp.domains.data_hub.states.store import Load
from arp.holdings.validate import isin_is_valid
from arp.storage.identifier_map import IdentifierMapStore

_LONGEST = 13  # an ISIN has 12 characters: one more, one less or one other
_ENOUGH = 200  # wrong ISINs explained; a file with more of them has another problem


def isin_fixes(session: Session, wrong: set[str], state_loads: list[Load]) -> dict[str, str]:
    """`Probably DE0007236101, Siemens` by the text given, only where exactly one known ISIN fits."""
    candidates = {text: set(_one_character_away(text)) for text in sorted(wrong)[:_ENOUGH] if 11 <= len(text) <= _LONGEST}
    names = _names(session, set().union(*candidates.values()), state_loads) if candidates else {}
    fixes = {}
    for text, possible in candidates.items():
        known = possible & names.keys()
        if len(known) == 1:
            isin = known.pop()
            fixes[text] = f"Probably {isin}, {names[isin]}"
    return fixes


def _one_character_away(text: str) -> Iterator[str]:
    letters = ascii_uppercase + digits
    if len(text) == 13:
        tries = (text[:i] + text[i + 1 :] for i in range(13))
    elif len(text) == 11:
        tries = (text[:i] + letter + text[i:] for i in range(12) for letter in letters)
    else:
        tries = (text[:i] + letter + text[i + 1 :] for i in range(12) for letter in letters)
    return (isin for isin in tries if isin != text and isin_is_valid(isin))


def _names(session: Session, isins: set[str], state_loads: list[Load]) -> dict[str, str]:
    """Those of `isins` ARP knows, with a name: the Security Master's, else the security's, else the company's."""
    companies = session.execute(select(CompanyIdentifier.value, Company.name).join(Company, Company.id == CompanyIdentifier.company_id).where(
        CompanyIdentifier.scheme == str(IdScheme.ISIN), CompanyIdentifier.valid_to.is_(None), CompanyIdentifier.value.in_(isins)))
    securities = session.execute(select(SecurityModel.isin, SecurityModel.name).where(SecurityModel.isin.in_(isins)))
    in_master = {row.value: row.issuer_key for row in IdentifierMapStore(session.connection()).rows() if row.scheme == "ISIN" and row.value in isins}
    in_file = {i["value"]: row["name"] or row["issuer_id"] for load in state_loads if load.feed == "security_master" for row in load.rows
               for i in row["identifiers"] if i["scheme"] == "ISIN" and i["value"] in isins}
    return {**in_master, **in_file, **{isin: name for isin, name in securities}, **{isin: name for isin, name in companies}}
