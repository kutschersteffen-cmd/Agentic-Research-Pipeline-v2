"""`FactSource` over Postgres facts and PostgresPortfolioStore data points, each row tagged with its trust tier by the
stored-marker table of spec agent-semantic-layer-ontology Phase 1.2 (first match wins)."""

from __future__ import annotations

import re
from dataclasses import replace
from datetime import UTC, date, datetime, time
from pathlib import PurePath
from typing import Any
from uuid import UUID

from sqlalchemy import and_, exists, or_, select

from arp.db import models as m
from arp.db.company_view import is_doubtful
from arp.db.postgres_models import PublishedFactModel
from arp.db.session import transaction
from arp.domains.data_hub.semantic.resolver import legacy_keys
from arp.normalise.fx import convert_amount
from arp.platform.semantic.ports import StoredFact
from arp.portfolio import datapoint_mapping

SIMULATED_SLUG = "simulated"
UNKNOWN_SOURCE = "unknown"  # entitlement key of a provider observation without a data source
_STATUS_TIER = {
    m.FactStatus.APPROVED: "approved", m.FactStatus.EDITED: "approved", m.FactStatus.AUTO_ACCEPTED: "auto_accepted",
    m.FactStatus.PENDING_REVIEW: "pending_review", m.FactStatus.HELD: "held",
}
_OBSERVATION_TIER = {m.SourceKind.XBRL: "xbrl", m.SourceKind.PROVIDER: "provider"}
# PostgresPortfolioStore data point source -> trust tier. `extracted` points passed grounding and checks.
DATAPOINT_TIER = {
    "simulated": "simulated", "estimated_proxy": "estimated_proxy", "extracted": "auto_accepted",
    "internal_api": "provider", "catalogue": "provider",
}


def _iso(v: date | str | None) -> str | None:
    return v.isoformat() if isinstance(v, date) else v


def _dt(v: datetime | str | None) -> datetime | None:
    if v is None or isinstance(v, datetime):
        return v
    try:
        return datetime.fromisoformat(v)
    except ValueError:
        return None


def _float(v) -> float | None:
    return None if v is None else float(v)


def _period_filter(column, period_end: str | None, snapshot_date: str | None, as_date: bool):
    conv = (lambda s: date.fromisoformat(s)) if as_date else (lambda s: s)
    clauses = []
    if period_end is not None:
        clauses.append(column == conv(period_end))
    if snapshot_date is not None:
        clauses.append(or_(column.is_(None), column <= conv(snapshot_date)) if as_date else column <= snapshot_date)
    return clauses


def _reported_currency(rate_ref: str | None) -> str | None:
    """"EUR" from "ecb:EUR->USD:average:2025-01..2025-12"."""
    found = re.search(r"\b([A-Z]{3})->", rate_ref or "")
    return found and found[1]


def _document(d: m.Document) -> dict[str, Any]:
    """What a viewer needs to name and open a cited document."""
    return {"title": d.title, "doc_type": d.doc_type, "company_id": d.universe_id or str(d.company_id),
            "filename": PurePath(d.local_path).name if d.local_path else None, "source_url": d.source_url}


class PostgresFactSource:
    """Reads on every call. `store` is the PostgresPortfolioStore whose data points are read (default: the app's)."""

    def __init__(self, dsn: str | None = None, store=None) -> None:
        self.dsn = dsn
        self._store = store

    @property
    def store(self):
        if self._store is None:
            from arp.storage.factories import get_portfolio_store

            return get_portfolio_store()
        return self._store

    def facts(
        self, company_uuids: list[str] | None, field_ids: list[str], *, period_end: str | None, as_of: str | None,
        include_citations: bool, limit: int, snapshot_date: str | None = None,
    ) -> list[StoredFact]:
        ids = None if company_uuids is None else [UUID(c) for c in company_uuids]
        with transaction(self.dsn) as s:
            sources = {d.source_id: d for d in s.scalars(select(m.DataSource))}
            out = self._published(s, ids, field_ids, period_end, as_of, snapshot_date)
            out += self._company_facts(s, ids, field_ids, period_end, as_of, snapshot_date, sources)
            out += self._observations(s, ids, field_ids, period_end, as_of, snapshot_date, sources)
            if include_citations:
                out = self._with_citations(s, out)
            keys = legacy_keys(s, company_uuids) if company_uuids is not None else None
        if period_end is None:
            out += self._datapoints(company_uuids, keys, field_ids, snapshot_date or as_of)
        return out

    @staticmethod
    def _published(s, ids, field_ids, period_end, as_of, snapshot_date) -> list[StoredFact]:
        P = PublishedFactModel
        q = select(P).where(P.field_id.in_(field_ids), P.company_id.is_not(None),
                            *_period_filter(P.period_end, period_end, snapshot_date, as_date=False))
        if ids is not None:
            q = q.where(P.company_id.in_(ids))
        if as_of is None:
            q = q.where(P.valid_to.is_(None))
        else:
            q = q.where(P.valid_from <= as_of, or_(P.valid_to.is_(None), P.valid_to > as_of))
        return [
            StoredFact(company_uuid=str(r.company_id), field_id=r.field_id, period_end=r.period_end, basis=r.basis or "",
                       tier="published", value=r.value, unit=r.unit, canonical_value=r.canonical_value,
                       canonical_unit=r.canonical_unit, valid_from=_dt(r.valid_from))
            for r in s.scalars(q)
        ]

    @staticmethod
    def _company_facts(s, ids, field_ids, period_end, as_of, snapshot_date, sources) -> list[StoredFact]:
        F, Obs = m.CompanyFact, m.FieldObservation
        # columns, not rows of the mapped classes: a question about every company reads tens of thousands
        q = (select(F.company_id, F.field_id, F.period_end, F.basis, F.status, F.value, F.canonical_value, F.canonical_unit,
                    F.valid_from, Obs.id, Obs.unit, Obs.source_id, Obs.fx_rate, Obs.fx_rate_ref).join(Obs, Obs.id == F.observation_id)
             .where(F.field_id.in_(field_ids), ~is_doubtful(), *_period_filter(F.period_end, period_end, snapshot_date, as_date=True)))
        if ids is not None:
            q = q.where(F.company_id.in_(ids))
        if as_of is None:
            q = q.where(F.valid_to.is_(None))
        else:
            cut = _cutoff(as_of)
            q = q.where(F.valid_from <= cut, or_(F.valid_to.is_(None), F.valid_to > cut))
        out = []
        for cid, field_id, ends, basis, status, value, canonical, canonical_unit, valid_from, obs_id, unit, source_id, rate, rate_ref in s.execute(q):
            src = sources.get(source_id)
            out.append(StoredFact(
                company_uuid=str(cid), field_id=field_id, period_end=_iso(ends), basis=basis,
                tier="simulated" if src is not None and src.slug == SIMULATED_SLUG else _STATUS_TIER[status], value=value, unit=unit,
                canonical_value=_float(canonical), canonical_unit=canonical_unit, valid_from=valid_from,
                source=src.slug if src else None, source_slug=src.slug if src else None,
                licence=src.licence.value if src else None, observation_id=obs_id,
                fx_rate=_float(rate), reported_currency=_reported_currency(rate_ref),
            ))
        return out

    @staticmethod
    def _observations(s, ids, field_ids, period_end, as_of, snapshot_date, sources) -> list[StoredFact]:
        """Observations no `company_facts` row points at: xbrl and provider rows get their tier, a `simulated`
        source makes any row simulated, and extraction or manual rows have no tier and are never returned."""
        Obs = m.FieldObservation
        has_fact = exists().where(m.CompanyFact.observation_id == Obs.id)
        q = select(Obs).where(
            Obs.field_id.in_(field_ids), ~has_fact, Obs.value_state.in_([m.ValueState.FOUND, m.ValueState.ZERO]),
            *_period_filter(Obs.period_end, period_end, snapshot_date, as_date=True),
        )
        if ids is not None:
            q = q.where(Obs.company_id.in_(ids))
        if as_of is not None:
            q = q.where(Obs.created_at <= _cutoff(as_of))
        out = []
        for o in s.scalars(q):
            src = sources.get(o.source_id)
            tier = "simulated" if src is not None and src.slug == SIMULATED_SLUG else _OBSERVATION_TIER.get(o.source_kind)
            if tier is None:
                continue
            out.append(StoredFact(
                company_uuid=str(o.company_id), field_id=o.field_id, period_end=_iso(o.period_end), basis=o.basis,
                tier=tier, value=o.value, unit=o.unit, canonical_value=_float(o.canonical_value),
                canonical_unit=o.canonical_unit, valid_from=o.created_at,
                # a provider value with no recorded source fails closed under an entitlement filter (D15)
                source=src.slug if src else o.source_kind.value,
                source_slug=src.slug if src else (UNKNOWN_SOURCE if o.source_kind == m.SourceKind.PROVIDER else None),
                licence=src.licence.value if src else None, observation_id=o.id,
                fx_rate=_float(o.fx_rate), reported_currency=_reported_currency(o.fx_rate_ref),
            ))
        return out

    @staticmethod
    def _with_citations(s, facts: list[StoredFact]) -> list[StoredFact]:
        obs_ids = [f.observation_id for f in facts if f.observation_id is not None]
        if not obs_ids:
            return facts
        cites: dict[int, list[dict]] = {}
        C, D = m.ValueCitation, m.Document
        for c, d in s.execute(select(C, D).outerjoin(D, D.doc_id == C.doc_id).where(C.observation_id.in_(obs_ids)).order_by(C.id)):
            cites.setdefault(c.observation_id, []).append(
                {"doc_id": c.doc_id, "page": c.page, "quote": c.quote, "grounded": c.grounded, "role": c.role.value,
                 **(_document(d) if d is not None else {})})
        return [replace(f, citations=tuple(cites.get(f.observation_id, ()))) if f.observation_id else f for f in facts]

    def _datapoints(self, company_uuids, keys, field_ids, as_of: str | None) -> list[StoredFact]:
        """One PostgresPortfolioStore data point per company and field, picked by `datapoint_mapping` (the selection
        `compute_waci` uses), never a copy of it. One read per field, however many companies there are."""
        store = self.store
        if keys is None:  # every company: read every stored row of the fields, then walk their keys back to companies
            history = {fid: store.load_field_observations(None, fid) for fid in field_ids}
            keys = self._company_keys({k for by_key in history.values() for k in by_key})
        else:
            names = sorted({k for cid, legacy in keys.items() for k in legacy | {cid}})
            history = {fid: store.load_field_observations(names, fid) for fid in field_ids}
        out = []
        for cid, legacy in sorted(keys.items()):
            for key in sorted(legacy | {cid}):
                for fid in field_ids:
                    obs = datapoint_mapping.resolve_observations(history[fid].get(key, []), as_of)
                    if obs is None or obs.source not in DATAPOINT_TIER:
                        continue
                    out.append(StoredFact(
                        company_uuid=cid, field_id=fid, period_end=None, basis="", tier=DATAPOINT_TIER[obs.source],
                        value=obs.value, unit=obs.unit, valid_from=_dt(obs.observed_at), source=f"datapoint:{obs.source}",
                    ))
        return out

    def _company_keys(self, stored: set[str]) -> dict[str, set[str]]:
        """company UUID -> the stored data point keys that name it (a UUID, or a legacy universe id)."""
        company_of: dict[str, UUID] = {}
        legacy = []
        for key in stored:
            try:
                company_of[key] = UUID(key)
            except ValueError:
                legacy.append(key)
        aliases: dict[str, UUID] = {}
        if legacy:  # one query for every non-UUID key
            with transaction(self.dsn) as s:
                for cid, value in s.execute(select(m.CompanyIdentifier.company_id, m.CompanyIdentifier.value).where(and_(
                        m.CompanyIdentifier.scheme == m.IdScheme.UNIVERSE,
                        m.CompanyIdentifier.value.in_({k.upper() for k in legacy}),
                        m.CompanyIdentifier.valid_to.is_(None))).order_by(m.CompanyIdentifier.id)):
                    aliases.setdefault(value, cid)
        for key in legacy:
            if key.upper() in aliases:
                company_of[key] = aliases[key.upper()]
        out: dict[str, set[str]] = {}
        for key, cid in company_of.items():
            out.setdefault(str(cid), set()).add(key)
        return out

    def convert(self, value: float, from_unit: str, to_unit: str, period_end: str | None) -> float | None:
        year = int(period_end[:4]) if period_end else date.today().year - 1
        converted, _rate = convert_amount(value, from_unit, to_unit, year)
        return converted


def _cutoff(as_of: str) -> datetime:
    """`as_of` (a date or an ISO timestamp) as an aware timestamp for the timestamptz columns; a bare date is the end of
    that day in UTC."""
    if len(as_of) == 10:
        return datetime.combine(date.fromisoformat(as_of), time.max, UTC)
    ts = datetime.fromisoformat(as_of)
    return ts if ts.tzinfo else ts.replace(tzinfo=UTC)
