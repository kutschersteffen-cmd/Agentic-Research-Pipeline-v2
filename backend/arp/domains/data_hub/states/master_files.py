"""A Security Master file against the one in use (spec `data-hub`, decision 10). A row of a load is one issuer:
`issuer_id, name, identifiers, sectors`."""

from __future__ import annotations

from collections import defaultdict
from datetime import date

from sqlalchemy.orm import Session

from arp.db.models import IdScheme
from arp.domains.data_hub.states import views
from arp.domains.data_hub.states.companies import Registry, read_registry
from arp.domains.data_hub.states.held import Snapshot
from arp.holdings.security_master import parse_rows
from arp.holdings.validate import RowError
from arp.schemas.issuer import IdentifierMap
from arp.storage.identifier_map import IdentifierIndex, IdentifierMapStore
from arp.storage.issuer_sectors import IssuerSectorStore

MOST_ROWS = 200
REGISTERED = (IdScheme.LEI, IdScheme.ISIN)  # what the registry knows a company by, next to its issuer id


def issuers_of(raw: list[dict]) -> tuple[list[dict], list[RowError]]:
    rows, errors, sectors = parse_rows(raw)
    names: dict[str, str] = {}
    for r in raw:
        issuer, name = str(r.get("issuer_id") or "").strip(), str(r.get("issuer_name") or "").strip()
        names[issuer] = names.get(issuer) or name
    return _by_issuer(rows, sectors, names), errors


def in_use(session: Session, names: dict[str, str]) -> dict[str, dict]:
    """The issuers of the Security Master in use, as rows of a load."""
    connection = session.connection()
    rows, sectors = IdentifierMapStore(connection).rows(), IssuerSectorStore(connection).rows()
    return {row["issuer_id"]: row for row in _by_issuer(rows, sectors, names)}


def _by_issuer(rows: list[IdentifierMap], sectors: dict[str, dict[str, str]], names: dict[str, str]) -> list[dict]:
    identifiers = defaultdict(list)
    for row in rows:
        identifiers[row.issuer_key].append(row.model_dump(exclude={"issuer_key"}))
    return [{"issuer_id": i, "name": names.get(i, ""), "identifiers": ids, "sectors": sectors.get(i, {})} for i, ids in identifiers.items()]


def compare(session: Session, issuers: list[dict], snapshots: list[Snapshot], today: date) -> views.MasterCheck:
    registry, before, now = read_registry(session), in_use(session, {}), {row["issuer_id"]: row for row in issuers}
    held = held_issuers(session, snapshots, today)
    kinds = {
        "gone": [i for i in before if i not in now],
        "new": [i for i in now if i not in before],
        "changed": [i for i in now if i in before and _content(before[i]) != _content(now[i])],
    }
    names = {i: (now[i]["name"] if i in now else "") or registry.name_of(registry.of_text_id(i)) for ids in kinds.values() for i in ids}
    # what a person has to look at first: an issuer that goes while a portfolio holds it
    rows = sorted(((kind, i) for kind, ids in kinds.items() for i in ids), key=lambda row: not (row[0] == "gone" and row[1] in held))
    return views.MasterCheck(
        companies=len(now), new=len(kinds["new"]), changed=len(kinds["changed"]), gone=len(kinds["gone"]),
        gone_held=sum(i in held for i in kinds["gone"]),
        rows=[views.MasterChange(issuer_id=i, name=names[i], kind=kind, held_in=held.get(i, [])) for kind, i in rows[:MOST_ROWS]],  # type: ignore[arg-type]
        conflicts=[row["name"] or row["issuer_id"] for row in issuers if len(owners(registry, row, today)) > 1])


def _content(issuer: dict) -> tuple:
    return sorted(tuple(str(v) for v in i.values()) for i in issuer["identifiers"]), issuer["sectors"]


def held_issuers(session: Session, snapshots: list[Snapshot], today: date) -> dict[str, list[str]]:
    """The issuers of the Security Master in use that a portfolio in use holds, with the portfolios' names."""
    index, held = IdentifierIndex(IdentifierMapStore(session.connection()).rows(), today.isoformat()), defaultdict(list)
    for snapshot in snapshots:
        for line in snapshot.lines if snapshot.kind == "portfolio" else ():
            for issuer in index.resolve("ISIN", line.isin or "") or index.resolve("LEI", line.lei or ""):
                if snapshot.name not in held[issuer]:
                    held[issuer].append(snapshot.name)
    return held


def keep_held(session: Session, issuers: list[dict], snapshots: list[Snapshot], today: date) -> list[dict]:
    """The file's issuers and those it leaves out although a portfolio holds them, unchanged."""
    there, registry = {row["issuer_id"] for row in issuers}, read_registry(session)
    left_out = [i for i in held_issuers(session, snapshots, today) if i not in there]
    taken = {(i["scheme"], i["value"]) for row in issuers for i in row["identifiers"]}
    before = in_use(session, {i: registry.name_of(registry.of_text_id(i)) for i in left_out})
    kept = []
    for issuer in left_out:
        # an identifier the file gives to another issuer now is no longer this one's
        identifiers = [i for i in before[issuer]["identifiers"] if (i["scheme"], i["value"]) not in taken]
        kept.append({**before[issuer], "identifiers": identifiers})
    return [*issuers, *(row for row in kept if row["identifiers"])]


def valid_identifiers(issuer: dict, on: date) -> list[tuple[str, str]]:
    day = on.isoformat()
    return [(i["scheme"], i["value"]) for i in issuer["identifiers"] if not (i["valid_from"] and day < i["valid_from"]) and not (i["valid_to"] and day >= i["valid_to"])]


def owners(registry: Registry, issuer: dict, on: date) -> set:
    """The companies that have one of the issuer's identifiers today; two of them are a conflict."""
    found = [registry.of_text_id(issuer["issuer_id"]).company_id]
    found += [registry.find(scheme, value) for scheme, value in valid_identifiers(issuer, on) if scheme in REGISTERED]
    return {company_id for company_id in found if company_id}
