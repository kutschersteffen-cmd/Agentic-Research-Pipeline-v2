"""One holdings intake for file and API rows (E77): issuer identity from the security master (exact match only),
API-over-file precedence, write-once revisions, an audit row per write, and holder staleness."""

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import TYPE_CHECKING, Literal, NamedTuple

from arp.core.errors import ClientInputError
from arp.core.safe_path import UnsafeIdentifierError, safe_id
from arp.db.source_loads import LoadRecord, record_load
from arp.holdings.validate import RowError, Validated, iso_date
from arp.schemas.common import now_iso
from arp.schemas.issuer import ARP_NAMESPACE, normalise_lei
from arp.schemas.portfolio import HolderConfig, Holding, Portfolio, SecurityRef, SecurityResolution
from arp.storage.identifier_map import IdentifierIndex

if TYPE_CHECKING:
    from arp.core.auth import Principal


RESERVED_IDS = ("all", "alerts", "load")  # words of the addresses `#/portfolios/<word>`, so no portfolio may have them


class IntakeError(ClientInputError):
    def __init__(self, status: int, message: str, errors: list[RowError] | None = None) -> None:
        super().__init__(message)
        self.status, self.message, self.errors = status, message, errors or []


@dataclass
class IntakeResult:
    status: Literal["written", "unchanged"]
    revision: int
    rows: int
    unresolved: list[str] = field(default_factory=list)


def provisional_issuer_key(isin: str) -> str:
    return f"ARP:{uuid.uuid5(ARP_NAMESPACE, 'isin:' + isin)}"


def resolve_issuer(isin: str, lei: str | None, *, index: IdentifierIndex) -> tuple[str, str, bool]:
    """The security master's issuer for the ISIN, else for the row's LEI; exact matches only. Anything the master
    does not map to exactly one issuer is unmatched: a provisional key, listed in Data Hub, never guessed."""
    for scheme, value in (("ISIN", isin), ("LEI", normalise_lei(lei or ""))):
        keys = index.resolve(scheme, value) if value else []
        if len(keys) == 1:
            return keys[0], "INTERNAL", False
    return provisional_issuer_key(isin), "ARP_PROVISIONAL", True


def _precedence(store, holder: HolderConfig, kind: str, holder_id: str, as_of: str, source: str, reason: str | None) -> None:
    if source == "api" and holder.source == "file":
        raise IntakeError(409, "holder is configured for file intake")
    if source == "file" and holder.source == "api" and not (reason or "").strip():
        month = [d for d in store.list_snapshot_dates(holder_id, kind=kind) if d[:7] == as_of[:7]]
        if any(store.list_revisions(kind, holder_id, d) for d in month):
            raise IntakeError(409, "this month already has API data; an override needs a reason")


class KnownCompany(NamedTuple):
    """The company of a security as the Data Hub decided it: the id older tables use, and the registry's."""

    text_id: str
    company_id: uuid.UUID | None


def ingest(
    store, validated: Validated, *, kind, holder_id: str, as_of: str, source, source_ref: str | None,
    principal: Principal | None, override_reason: str | None, idmap, known_holders_only: bool = False,
    companies: Mapping[str, KnownCompany | None] | None = None, always_write: bool = False,
) -> IntakeResult:
    """`known_holders_only` (the upload route sets it): a rejected file records a failed load only for a holder
    that exists, so a mistyped holder id leaves no load behind.
    `companies`: what was decided for a security (None: it needs no company); it counts before the security master.
    `always_write` (a release sets it): writes the snapshot also when the newest revision holds the same rows."""
    _refuse_bad_address(holder_id, as_of)
    if validated.errors:
        if not known_holders_only or store.get_holder(kind, holder_id) or (kind == "portfolio" and store.get_portfolio(holder_id)):
            record_load(store, LoadRecord(kind="holdings", source_id=holder_id, month=as_of[:7], status="failed", content_hash="",
                                          detail=f"{len(validated.errors)} row errors"))
        raise IntakeError(422, "file rejected", validated.errors)
    holder = store.get_holder(kind, holder_id) or HolderConfig(holder_id=holder_id, kind=kind, source=source)
    _precedence(store, holder, kind, holder_id, as_of, source, override_reason)

    common = {"holder_id": holder_id, "kind": kind, "as_of_date": as_of, "source": source, "source_ref": source_ref}
    holdings: list[Holding] = []
    unresolved: list[str] = []
    decided = companies or {}
    index = idmap.index(as_of)  # the master is read once, not once per holding
    for r in validated.rows:
        isin = r["isin"]
        key, scheme, open_ = resolve_issuer(isin, r.get("lei"), index=index)
        if company := decided.get(isin):
            key, scheme, open_ = company.text_id, "INTERNAL", False
        holdings.append(_holding(r, key, scheme, common))
        if store.get_security(isin) is None:  # the holdings row's security_id FK
            store.save_security(SecurityRef(
                security_id=isin, isin=isin, name=r.get("name") or isin, asset_class=r.get("asset_class") or "other", currency=r.get("currency") or "",
                company_id=company.text_id if company and company.company_id else None,
            ))
        if isin in decided and company is None:
            continue
        if open_:
            unresolved.append(isin)
        _save_company_of(store, isin, None if open_ else key)

    revisions = store.list_revisions(kind, holder_id, as_of)
    unchanged = bool(revisions) and _content(store.load_revision(kind, holder_id, as_of, revisions[-1])) == _content(holdings)
    revision = revisions[-1] if unchanged else len(revisions) + 1
    digest = hashlib.sha256(json.dumps(_content(holdings), sort_keys=True, default=str).encode()).hexdigest()
    load = LoadRecord(kind="holdings", source_id=holder_id, month=as_of[:7], status="ok", content_hash=digest, detail=f"{len(holdings)} rows, revision {revision}")
    if unchanged and not always_write:
        record_load(store, load)
        return IntakeResult("unchanged", revision, len(holdings), unresolved)
    if not unchanged:
        store.save_revision(kind, holder_id, as_of, revision, holdings)
    store.save_snapshot(holder_id, as_of, holdings, kind=kind, companies={i: c.company_id for i, c in decided.items() if c and c.company_id})

    store.append_holdings_audit({
        "at": now_iso(), "kind": kind, "holder_id": holder_id, "as_of": as_of, "revision": revision, "source": source,
        "source_ref": source_ref, "rows": len(holdings), "user_id": principal.user_id if principal else "system",
        "role": principal.role if principal else "system", "override_reason": override_reason,
    })
    if kind == "portfolio" and store.get_portfolio(holder_id) is None:  # file-store analytics read the registry
        store.save_portfolio(Portfolio(portfolio_id=holder_id, name=holder.name or holder_id))
    store.save_holder(holder.model_copy(update={"as_of": max(holder.as_of or "", as_of), "last_error": None}))
    record_load(store, load)
    return IntakeResult("written", revision, len(holdings), unresolved)


def _refuse_bad_address(holder_id: str, as_of: str) -> None:
    try:
        safe_id(holder_id, label="holder_id")
    except UnsafeIdentifierError as e:
        raise IntakeError(422, str(e)) from None
    if holder_id in RESERVED_IDS:
        raise IntakeError(422, f"'{holder_id}' is an address of the Portfolios page; use another id.")
    if not iso_date(as_of):
        raise IntakeError(422, "as_of must be YYYY-MM-DD")


def _holding(r: dict, issuer_key: str, issuer_scheme: str, common: dict) -> Holding:
    currency = r.get("currency")
    fx = r.get("fx_rate_to_eur") if r.get("fx_rate_to_eur") is not None else (1.0 if currency == "EUR" else None)
    mv = r.get("market_value")
    return Holding(
        **common, security_id=r["isin"], isin=r["isin"], issuer_key=issuer_key, issuer_scheme=issuer_scheme,
        quantity=r.get("quantity"), price=r.get("price"), market_value=mv,
        market_value_eur=mv * fx if mv is not None and fx is not None else None,
        shares=r.get("shares"), free_float=r.get("free_float"), weight_pct=r.get("weight"), currency=currency, fx_rate_to_eur=fx,
    )


def _save_company_of(store, isin: str, company: str | None) -> None:
    """Analytics read a security's company from its resolution (portfolio_directories). None: it is open, also when the
    master no longer names the issuer it once did."""
    res = store.get_resolution(isin)
    if company is None:
        if res is None or res.company_id:
            store.save_resolution(SecurityResolution(security_id=isin, company_id=None, confidence=0.0, method="isin_exact", needs_review=True))
    elif res is None or res.needs_review or res.company_id != company:
        store.save_resolution(SecurityResolution(security_id=isin, company_id=company, confidence=1.0, needs_review=False))


def _content(holdings: list[Holding]) -> list[dict]:
    return [h.model_dump(exclude={"source_ref"}) for h in holdings]


def previous_month_end(today: date) -> str:
    return (today.replace(day=1) - timedelta(days=1)).isoformat()


def is_stale(as_of: str | None, today: date) -> bool:
    """Older than last month. Holdings rarely carry the month's very last day, so only the month counts."""
    return as_of is None or as_of[:7] < previous_month_end(today)[:7]


def holder_status(store, today: date) -> list[dict]:
    expected = previous_month_end(today)
    return [{
        "holder_id": h.holder_id, "kind": h.kind, "name": h.name, "source": h.source, "as_of": h.as_of,
        "last_pull_at": h.last_pull_at, "last_error": h.last_error, "expected_as_of": expected,
        "stale": is_stale(h.as_of, today),
        "age_days": (today - date.fromisoformat(h.as_of)).days if h.as_of else None,
    } for h in store.list_holders()]
