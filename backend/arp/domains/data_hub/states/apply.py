"""Writing a released data state (spec `data-hub`, decision 24): Security Master, companies of the securities, holdings, index
weights, ESG values and dataset versions, in the caller's transaction and as one change of the journal, so that going back takes
all of it back."""

from __future__ import annotations

from datetime import date
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from arp.core.auth import Principal
from arp.db.change_journal import RELEASE, recording
from arp.db.companies import resolve
from arp.db.models import IdScheme
from arp.db.postgres_models import CompanyModel
from arp.domains.data_hub.states import master_files
from arp.domains.data_hub.states.companies import REGISTERED, CompanyFinder, Owner, read_registry
from arp.domains.data_hub.states.held import KIND_OF_FEED, HeldSecurity, Snapshot, finder_for, master_of, securities_in
from arp.domains.data_hub.states.matching import text_keys
from arp.domains.data_hub.states.picture import Picture
from arp.domains.data_hub.states.released_values import store_dataset
from arp.domains.data_hub.states.store import Load, name_in_text, newest_day, state_date, state_name
from arp.holdings import security_master
from arp.holdings.intake import KnownCompany, ingest
from arp.holdings.validate import Validated
from arp.portfolio.climate.esg_intake import ValidatedEsg, ingest_esg
from arp.schemas.portfolio import HolderConfig
from arp.storage.identifier_map import IdentifierMapStore
from arp.storage.postgres_portfolio_store import PostgresPortfolioStore

BY_THE_HUB = "Released in the Data Hub"  # the audit's reason why a file replaces rows of the API


class ReleaseStore(PostgresPortfolioStore):
    """Marks the load records of a release, which the history of the Data Hub shows as its own loads already."""

    load_id = ""

    def append_governance_event(self, event_type: str, payload: dict) -> None:
        super().append_governance_event(event_type, {**payload, "load_id": self.load_id})


def write_state(session: Session, picture: Picture, by: Principal, today: date) -> UUID:
    """The change that holds everything written."""
    store = ReleaseStore(session.connection())  # type: ignore[arg-type]  # a connection works as the DSN: same transaction
    master = next((load for load in picture.loads if load.feed == "security_master"), None)
    payload = {"master": _numbers(session, master, picture.in_use, today)} if master else {}
    with recording(session, RELEASE, f"Released the {name_in_text(state_name(state_date(picture.loads, newest_day(session)), today.isoformat()))}", by, payload) as change:
        if master:
            _write_master(session, store, master, today)
        snapshots = [*picture.after, *(s for s in picture.loaded if s not in picture.after)]
        finder = finder_for(session, snapshots, [])  # the Security Master of the state is in use now
        securities = securities_in(snapshots, finder)
        companies = _known_companies(session, securities, finder)
        for load in picture.loads:
            store.load_id = load.load_id
            if load.feed in KIND_OF_FEED:
                _write_holdings(store, load, companies, by)
            elif load.feed == "esg":
                _write_esg(session, store, load, _text_ids(securities, companies), finder)
            elif load.feed == "dataset":
                store_dataset(session, load)
        _link(session, companies, snapshots)
    return change.change_id


# --- Security Master ---


def _numbers(session: Session, load: Load, in_use: list[Snapshot], today: date) -> dict[str, int]:
    return master_files.compare(session, load.rows, in_use, today).model_dump(include={"new", "changed", "gone"})


def _write_master(session: Session, store: ReleaseStore, load: Load, today: date) -> None:
    store.load_id = load.load_id
    _register_issuers(session, load.rows, today)
    sectors = {row["issuer_id"]: row["sectors"] for row in load.rows if row["sectors"]}
    security_master.write(store, IdentifierMapStore(session.connection()), master_of([load]) or [], sectors, load.file_ref or "")  # type: ignore[arg-type]


def _register_issuers(session: Session, issuers: list[dict], today: date) -> None:
    """Every issuer is a company of the registry afterwards, but one whose identifiers belong to two companies: a person has to
    merge those first."""
    registry = read_registry(session)
    for issuer in issuers:
        owners = master_files.owners(registry, issuer, today)
        ids = [(IdScheme.UNIVERSE, issuer["issuer_id"])]
        ids += [(IdScheme(scheme), value) for scheme, value in master_files.valid_identifiers(issuer, today) if scheme in REGISTERED]
        if len(owners) > 1 or (owners and all(registry.find(scheme, value) for scheme, value in ids)):
            continue
        name = issuer["name"] or issuer["issuer_id"]
        found = resolve(session, ids, name=name, allow_create=True, attrs={"isic_code": issuer["sectors"].get("isic_code")})
        if found.created and session.get(CompanyModel, issuer["issuer_id"]) is None:
            session.add(CompanyModel(company_id=issuer["issuer_id"], name=name, **issuer["sectors"]))


# --- holdings and ESG values ---


def _write_holdings(store: ReleaseStore, load: Load, companies: dict[str, KnownCompany | None], by: Principal) -> None:
    rows = [{**row, "isin": row["security_id"]} for row in load.rows]
    kind = KIND_OF_FEED[load.feed]
    if store.get_holder(kind, load.source_id) is None:  # a new one keeps the name it was given
        store.save_holder(HolderConfig(holder_id=load.source_id, kind=kind, name=load.name))
    ingest(store, Validated(rows=rows), kind=kind, holder_id=load.source_id, as_of=load.as_of or "", source="file", source_ref=load.file_ref,
           principal=by, override_reason=BY_THE_HUB, idmap=IdentifierMapStore(store.dsn), companies=companies, always_write=True)  # fmt: skip


def _write_esg(session: Session, store: ReleaseStore, load: Load, text_ids: dict[Owner, str], finder: CompanyFinder) -> None:
    """Under the id the company's securities have."""
    rows = [{**row, "company_id": text_ids.get(finder.registry.of_text_id(row["company_id"]), row["company_id"])} for row in load.kept_rows()]
    ingest_esg(store, ValidatedEsg(rows=rows), provider=load.source_id, month=(load.as_of or "")[:7], source_ref=load.file_ref, session=session)


# --- the company of every security ---


def _known_companies(session: Session, securities: list[HeldSecurity], finder: CompanyFinder) -> dict[str, KnownCompany | None]:
    """By security id; None: it needs no company, or has none."""
    found: dict[str, KnownCompany | None] = {}
    without_id: dict[str, UUID] = {}
    for security in securities:
        owner, today = security.owner, finder.today.get(security.security_id)
        if owner is None or security.set_aside:
            found[security.security_id] = None
        elif owner.company_id is None:
            found[security.security_id] = KnownCompany(owner.issuer_id or "", None)
        elif today and today.text_id in finder.registry.text_names and finder.registry.of_text_id(today.text_id) == owner:
            found[security.security_id] = KnownCompany(today.text_id, owner.company_id)  # it keeps the id its observations are filed under
        else:
            without_id[security.security_id] = owner.company_id
    keys = text_keys(session, set(without_id.values()))
    return found | {security_id: KnownCompany(keys[company_id], company_id) for security_id, company_id in without_id.items()}


def _text_ids(securities: list[HeldSecurity], companies: dict[str, KnownCompany | None]) -> dict[Owner, str]:
    return {s.owner: known.text_id for s in securities if s.owner and (known := companies[s.security_id])}


_LINKED = "FROM unnest(CAST(:ids AS text[]), CAST(:keys AS text[]), CAST(:companies AS uuid[])) AS v(security_id, key, company_id)"


def _link(session: Session, companies: dict[str, KnownCompany | None], snapshots: list[Snapshot]) -> None:
    """The company on every security of these snapshots, its resolution and its holdings rows; only rows that change are written,
    because going back restores them one by one."""
    session.flush()
    linked = [(security_id, *known) for security_id, known in companies.items() if known]
    ids, keys, company_ids = (list(column) for column in zip(*linked, strict=True)) if linked else ([], [], [])
    values = {"ids": ids, "keys": keys, "companies": company_ids}
    session.execute(text(f"""
        UPDATE securities s SET company_uuid = v.company_id, company_id = c.company_id {_LINKED}
        LEFT JOIN legacy_companies c ON c.company_id = v.key
        WHERE s.security_id = v.security_id AND (s.company_uuid, s.company_id) IS DISTINCT FROM (v.company_id, c.company_id)"""), values)
    session.execute(text(f"""
        UPDATE security_resolutions r SET company_uuid = v.company_id, company_id = v.key, needs_review = false {_LINKED}
        WHERE r.security_id = v.security_id AND (r.company_uuid, r.company_id, r.needs_review) IS DISTINCT FROM (v.company_id, v.key, false)"""), values)
    for snapshot in snapshots:
        session.execute(text(f"""
            UPDATE holdings h SET company_id = v.company_id {_LINKED}
            WHERE h.kind = :kind AND h.portfolio_id = :holder AND h.as_of_date = :as_of AND h.security_id = v.security_id
              AND h.company_id IS DISTINCT FROM v.company_id"""), {**values, "kind": snapshot.kind, "holder": snapshot.holder_id, "as_of": snapshot.as_of})
