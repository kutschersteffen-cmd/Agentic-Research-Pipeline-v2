"""The portfolio side records in Postgres (spec postgres-only-state, slice 3), mixed into PostgresPortfolioStore:
groups, alert rules and holders as `app_documents`; alert, governance, holdings-audit, news and risk-flag lines in
`portfolio_events`; holdings revisions in `holdings_revisions`; data-point observations in `portfolio_observations`.
"""

from __future__ import annotations

import gc
import logging
import threading
from collections.abc import Collection, Mapping
from contextlib import contextmanager
from typing import NamedTuple

from sqlalchemy import Text, cast, func, insert, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from arp.core.safe_path import safe_id
from arp.db.companies import registry_ids
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.postgres_models import HoldingsRevisionModel, PortfolioEventModel, PortfolioObservationModel
from arp.db.session import transaction
from arp.db.table_versions import kept
from arp.schemas.common import now_iso
from arp.schemas.portfolio import (
    DataPointObservation,
    HolderConfig,
    Holding,
    HoldingKind,
    NewsItem,
    NewsRiskFlag,
    PortfolioGroup,
)
from arp.schemas.portfolio_monitoring import AlertRule

logger = logging.getLogger(__name__)

_BATCH = 5000  # rows per bulk insert


def _json(model) -> dict:
    return model.model_dump(mode="json")


def company_keys(session: Session, given: Collection[str]) -> dict[str, str]:
    """The id each company is stored under: its registry id. An id no company has stays as given."""
    known = registry_ids(session, set(given))
    return {key: str(known.get(key, key)) for key in given}


def _by_registry_id(session: Session, new: list[DataPointObservation]) -> list[DataPointObservation]:
    for obs in new:
        safe_id(obs.company_id, label="company_id"), safe_id(obs.field_id, label="field_id")
    keys = company_keys(session, {obs.company_id for obs in new})
    return [obs.model_copy(update={"company_id": keys[obs.company_id]}) for obs in new]


def _obs_row(obs: DataPointObservation) -> dict:
    payload = _json(obs)
    return {"company_id": obs.company_id, "field_id": obs.field_id, "observed_at": str(payload.get("observed_at", "")),
            "source": str(payload.get("source", "")), "payload": payload}


_gc_lock, _gc_pauses, _gc_was_on = threading.Lock(), 0, False


@contextmanager
def _gc_paused():
    """No garbage collection while ~300k objects are built, none of them garbage (a third of the time at 10k companies).
    The switch is process-wide and requests run in parallel threads: parallel pauses share one, undone by the last."""
    global _gc_pauses, _gc_was_on
    with _gc_lock:
        if _gc_pauses == 0:
            _gc_was_on = gc.isenabled()
            gc.disable()
        _gc_pauses += 1
    try:
        yield
    finally:
        with _gc_lock:
            _gc_pauses -= 1
            if _gc_pauses == 0 and _gc_was_on:
                gc.enable()


class Observed(NamedTuple):
    """What a figure needs of a `DataPointObservation`; reading only this takes half the time of the full model."""

    value: float | bool | str | None
    source: str
    observed_at: str


History = Mapping[str, Mapping[str, list[Observed]]]  # company -> field -> observations in the order written


@kept
def observation_history(dsn: str) -> History:
    """Every observation of every company. Shared by all figures, so it is read once."""
    M = PortfolioObservationModel
    stmt = select(M.company_id, M.field_id, M.payload["value"], M.source, M.observed_at).order_by(M.id)
    history: dict[str, dict[str, list[Observed]]] = {}
    with transaction(dsn) as session, _gc_paused():  # about 170,000 rows for the demo pack
        for key, field_id, *observed in session.execute(stmt).all():
            history.setdefault(key, {}).setdefault(field_id, []).append(Observed(*observed))
    return history


def _latest_first(stmt, as_of: str | None):
    """`stmt` over portfolio_observations limited to `as_of` (None or "" = no limit), each pair's pick first:
    real before simulated, then the last appended."""
    M = PortfolioObservationModel
    if as_of:
        stmt = stmt.where(func.left(M.observed_at, 10) <= as_of)
    return stmt.order_by(M.source == "simulated", M.id.desc())


class PortfolioRecords:
    """Needs `_dsn` and `_session()` from its host."""

    def _docs(self, namespace: str) -> JsonDocumentRepo:
        return JsonDocumentRepo(self._dsn, namespace)

    # --- groups (versioned: latest save of an id wins) ---

    def save_group(self, group: PortfolioGroup) -> None:
        if group.kind == "companies":
            group = PortfolioGroup.model_validate({**group.model_dump(), "members": self._keys(group.members)})
        self._docs("portfolio_groups").update(
            group.group_id, lambda cur: {"versions": [*(cur or {"versions": []})["versions"], _json(group)]}
        )

    def list_groups(self) -> list[PortfolioGroup]:
        return [PortfolioGroup.model_validate(doc["versions"][-1]) for _key, doc in self._docs("portfolio_groups").list_items()]

    def get_group(self, group_id: str) -> PortfolioGroup | None:
        doc = self._docs("portfolio_groups").get(group_id)
        return PortfolioGroup.model_validate(doc["versions"][-1]) if doc else None

    # --- alert rules ---

    def save_rule(self, rule: AlertRule) -> None:
        self._docs("alert_rules").put(rule.rule_id, _json(rule) | {"company_ids": self._keys(rule.company_ids)})

    def delete_rule(self, rule_id: str) -> bool:
        """Removes the rule; its alerts stay in the event log. False when no such rule is stored."""
        return self._docs("alert_rules").delete(rule_id)

    def get_rule(self, rule_id: str) -> AlertRule | None:
        doc = self._docs("alert_rules").get(rule_id)
        return AlertRule.model_validate(doc) if doc else None

    def list_rules(self, enabled_only: bool = False) -> list[AlertRule]:
        rules = [AlertRule.model_validate(doc) for _key, doc in self._docs("alert_rules").list_items()]
        return [r for r in rules if r.enabled] if enabled_only else rules

    # --- holders ---

    def save_holder(self, cfg: HolderConfig) -> None:
        self._docs("holders").put(f"{cfg.kind}:{cfg.holder_id}", _json(cfg))

    def get_holder(self, kind: HoldingKind, holder_id: str) -> HolderConfig | None:
        doc = self._docs("holders").get(f"{kind}:{holder_id}")
        return HolderConfig.model_validate(doc) if doc else None

    def list_holders(self) -> list[HolderConfig]:
        return [HolderConfig.model_validate(doc) for _key, doc in self._docs("holders").list_items()]

    # --- append-only logs ---

    def _append(self, stream: str, payload: dict, *, scope_id: str | None = None, company_id: str | None = None) -> None:
        with self._session() as session:
            session.add(PortfolioEventModel(stream=stream, scope_id=scope_id, company_id=company_id, payload=payload))
            session.commit()

    def _lines(self, stream: str, *, scope_id: str | None = None, company_id: str | None = None) -> list[dict]:
        stmt = select(PortfolioEventModel.payload).where(PortfolioEventModel.stream == stream)
        if scope_id is not None:
            stmt = stmt.where(PortfolioEventModel.scope_id == scope_id)
        if company_id is not None:
            stmt = stmt.where(PortfolioEventModel.company_id == company_id)
        with self._session() as session:
            return [dict(p) for p in session.scalars(stmt.order_by(PortfolioEventModel.id))]

    def append_alert_event(self, scope_id: str, event_type: str, payload: dict) -> None:
        self._append("alert", {"event_type": event_type, "at": now_iso(), **payload}, scope_id=safe_id(scope_id, label="scope_id"))

    def list_alert_events(self, scope_id: str) -> list[dict]:
        return self._lines("alert", scope_id=safe_id(scope_id, label="scope_id"))

    def list_all_alert_scope_ids(self) -> list[str]:
        with self._session() as session:
            return list(session.scalars(
                select(PortfolioEventModel.scope_id).where(PortfolioEventModel.stream == "alert").distinct().order_by(PortfolioEventModel.scope_id)
            ))

    def append_governance_event(self, event_type: str, payload: dict) -> None:
        self._append("governance", {"event_type": event_type, "at": now_iso(), **payload})

    def list_governance_events(self) -> list[dict]:
        return self._lines("governance")

    def append_holdings_audit(self, row: dict) -> None:
        self._append("holdings_audit", row)

    def _keys(self, company_ids: list[str]) -> list[str]:
        if not company_ids:
            return []
        with self._session() as session:
            keys = company_keys(session, company_ids)
        return list(dict.fromkeys(keys[i] for i in company_ids))

    def _key(self, company_id: str | None) -> str | None:
        return self._keys([company_id])[0] if company_id is not None else None

    def _append_about(self, stream: str, item: NewsItem | NewsRiskFlag) -> None:
        item = item.model_copy(update={"company_id": self._key(item.company_id)})
        self._append(stream, _json(item), company_id=item.company_id)

    def append_news(self, item: NewsItem) -> None:
        self._append_about("news", item)

    def list_news(self, company_id: str | None = None) -> list[NewsItem]:
        return [NewsItem.model_validate(p) for p in self._lines("news", company_id=self._key(company_id))]

    def append_flag(self, flag: NewsRiskFlag) -> None:
        self._append_about("risk_flag", flag)

    def list_flags(self, company_id: str | None = None) -> list[NewsRiskFlag]:
        return [NewsRiskFlag.model_validate(p) for p in self._lines("risk_flag", company_id=self._key(company_id))]

    # --- holdings revisions (write-once) ---

    @staticmethod
    def _revision_key(kind: str, holder_id: str, as_of_date: str) -> tuple[str, str, str]:
        return safe_id(kind, label="kind"), safe_id(holder_id, label="holder_id"), safe_id(as_of_date, label="as_of_date")

    def save_revision(self, kind: HoldingKind, holder_id: str, as_of_date: str, revision: int, holdings: list[Holding]) -> None:
        key = self._revision_key(kind, holder_id, as_of_date)
        stmt = (
            pg_insert(HoldingsRevisionModel)
            .values(kind=key[0], holder_id=key[1], as_of_date=key[2], revision=int(revision), holdings=[_json(h) for h in holdings])
            .on_conflict_do_nothing()
            .returning(HoldingsRevisionModel.revision)
        )
        with self._session() as session:
            written = session.execute(stmt).scalar_one_or_none()
            session.commit()
        if written is None:
            raise FileExistsError(f"{kind}/{holder_id}/{as_of_date}.r{int(revision)}")

    def load_revision(self, kind: HoldingKind, holder_id: str, as_of_date: str, revision: int) -> list[Holding]:
        key = self._revision_key(kind, holder_id, as_of_date)
        with self._session() as session:
            row = session.get(HoldingsRevisionModel, (*key, int(revision)))
            return [Holding.model_validate(h) for h in row.holdings] if row else []

    def list_revisions(self, kind: HoldingKind, holder_id: str, as_of_date: str) -> list[int]:
        key = self._revision_key(kind, holder_id, as_of_date)
        with self._session() as session:
            return list(session.scalars(
                select(HoldingsRevisionModel.revision)
                .where(HoldingsRevisionModel.kind == key[0], HoldingsRevisionModel.holder_id == key[1],
                       HoldingsRevisionModel.as_of_date == key[2])
                .order_by(HoldingsRevisionModel.revision)
            ))

    # --- data-point observations (append-only; the latest one per pair is a `real before simulated` pick) ---

    def append_observation(self, obs: DataPointObservation) -> None:
        self.append_observations([obs])

    def append_observations(self, new: list[DataPointObservation]) -> None:
        """In the order given: of two for one company and field the later one counts."""
        with self._session() as session:
            rows = [_obs_row(obs) for obs in _by_registry_id(session, new)]
            for start in range(0, len(rows), _BATCH):
                session.execute(insert(PortfolioObservationModel), rows[start:start + _BATCH])
            session.commit()

    def append_new_observations(self, new: list[DataPointObservation]) -> int:
        """Appends the observations whose (company, field, source, period, value) is not stored yet, 5,000 rows per
        insert, and returns how many; a re-run adds nothing."""
        M = PortfolioObservationModel
        stored = select(M.company_id, M.field_id, M.source, func.coalesce(M.payload["period"].astext, ""), M.payload["value"])
        with self._session() as session:
            new = _by_registry_id(session, new)
            have = {tuple(row) for row in session.execute(stored.where(M.field_id.in_({o.field_id for o in new})))}
            fresh = [o for o in new if (o.company_id, o.field_id, o.source, o.period, o.value) not in have]
            rows = [_obs_row(o) for o in fresh]
            for start in range(0, len(rows), _BATCH):
                session.execute(insert(M), rows[start:start + _BATCH])
            session.commit()
        return len(fresh)

    def load_observations(self, company_id: str, field_id: str) -> list[DataPointObservation]:
        M = PortfolioObservationModel
        with self._session() as session:
            key = company_keys(session, [company_id])[company_id]
            stmt = select(M.payload).where(M.company_id == key, M.field_id == field_id).order_by(M.id)
            return [DataPointObservation.model_validate(p) for p in session.scalars(stmt)]

    def load_field_observations(self, company_ids: Collection[str] | None, field_id: str) -> dict[str, list[DataPointObservation]]:
        """`load_observations` of one field for many companies in one query; a company without any is absent,
        the others are under their registry id.
        `company_ids` None: every company that has any."""
        M = PortfolioObservationModel
        # the payload as text, parsed once by pydantic-core, is faster than psycopg's JSON decode plus validation
        stmt = select(M.company_id, cast(M.payload, Text)).where(M.field_id == field_id).order_by(M.id)
        out: dict[str, list[DataPointObservation]] = {}
        with self._session() as session:
            if company_ids is not None:
                stmt = stmt.where(M.company_id.in_(set(company_keys(session, company_ids).values())))
            rows = session.execute(stmt).all()
        with _gc_paused():
            for company_id, payload in rows:
                out.setdefault(company_id, []).append(DataPointObservation.model_validate_json(payload))
        return out

    def list_observation_keys(self, field_ids: Collection[str] | None = None) -> list[tuple[str, str]]:
        cols = (PortfolioObservationModel.company_id, PortfolioObservationModel.field_id)
        stmt = select(*cols).distinct().order_by(*cols)
        if field_ids is not None:
            stmt = stmt.where(PortfolioObservationModel.field_id.in_(list(field_ids)))
        with self._session() as session:
            return [(c, f) for c, f in session.execute(stmt)]

    def latest_observation(self, company_id: str, field_id: str, as_of: str | None = None) -> DataPointObservation | None:
        """The latest observation on or before `as_of` (None or "" = no limit), a real one before a simulated one."""
        M = PortfolioObservationModel
        with self._session() as session:
            key = company_keys(session, [company_id])[company_id]
            stmt = select(M.payload).where(M.company_id == key, M.field_id == field_id)
            payload = session.scalar(_latest_first(stmt, as_of).limit(1))
        return None if payload is None else DataPointObservation.model_validate(payload)

    def latest_observations(
        self, as_of: str | None = None, field_ids: Collection[str] | None = None
    ) -> dict[tuple[str, str], DataPointObservation]:
        """`latest_observation` of every recorded pair (only `field_ids` when given), in one query."""
        M = PortfolioObservationModel
        picked = select(M.company_id, M.field_id, M.payload).ext(distinct_on(M.company_id, M.field_id)).order_by(M.company_id, M.field_id)
        if field_ids is not None:
            picked = picked.where(M.field_id.in_(list(field_ids)))
        picked = _latest_first(picked, as_of).subquery()
        # cast after the pick: sorting every row with its payload as text is slower than casting the picked rows only
        stmt = select(picked.c.company_id, picked.c.field_id, cast(picked.c.payload, Text))
        with self._session() as session:
            rows = session.execute(stmt).all()
        # the payload as text, parsed once by pydantic-core, is faster than psycopg's JSON decode plus validation
        with _gc_paused():
            return {(c, f): DataPointObservation.model_validate_json(p) for c, f, p in rows}

    def seed_latest_observations(self) -> dict[tuple[str, str], tuple]:
        """There is no observation cache; nothing to seed."""
        return {}

    def warm_observations(self, as_of: str) -> None:
        """There is no observation cache; nothing to fill."""

    def save_latest_observations(self, keys) -> bool:
        return False
