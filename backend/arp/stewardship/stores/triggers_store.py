"""Postgres repository for stewardship monitoring triggers (``stw_triggers``)."""

from __future__ import annotations

import hashlib
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from arp.db.session import transaction
from arp.schemas.triggers import UnifiedTrigger
from arp.stewardship.stores._common import (
    advisory_lock,
    check_actor_not_model,
    fmt_ts,
    parse_ts,
    resolve_company_uuid,
    resolve_dsn,
)
from arp.storage.stewardship_models import StwTriggerModel

STATUSES = ("open", "acknowledged", "resolved")


def trigger_id_for(issuer_id: str, rule: str) -> str:
    return hashlib.sha256(f"{issuer_id}|{rule}".encode()).hexdigest()[:16]


class PostgresTriggerStore:
    """Postgres-backed repository for monitoring and standards triggers."""

    def __init__(self, dsn: str | None = None) -> None:
        self._dsn = dsn

    @property
    def dsn(self) -> str:
        return resolve_dsn(self._dsn)

    @staticmethod
    def _recompute_is_new(rows: list[StwTriggerModel]) -> None:
        """Recompute ``is_new`` across all triggers from recorded ``run`` months (standards ignored)."""
        runs: dict[str, set[str]] = {}
        for row in rows:
            for ev in row.event_history or []:
                if ev.get("event") == "run" and ev.get("month"):
                    runs.setdefault(str(ev["month"]), set()).add(row.trigger_id)
        months = sorted(runs)
        latest = runs[months[-1]] if months else set()
        prev = runs[months[-2]] if len(months) > 1 else set()
        new_ids = latest - prev
        for row in rows:
            row.is_new = row.trigger_id in new_ids

    @staticmethod
    def _to_unified(row: StwTriggerModel) -> UnifiedTrigger:
        return UnifiedTrigger(
            trigger_id=row.trigger_id,
            source=row.source if row.source in ("stewardship", "risk_alert") else "stewardship",
            issuer_id=row.legacy_issuer_id,
            type=row.trigger_type,
            theme=row.theme,
            severity=row.severity,
            reason=row.reason,
            status=row.status,
            first_seen_month=row.first_seen_month,
            is_new=bool(row.is_new),
            rule=row.rule,
            demo=bool(row.demo),
        )

    @staticmethod
    def _runs_by_month(rows: list[StwTriggerModel]) -> dict[str, set[str]]:
        runs: dict[str, set[str]] = {}
        for row in rows:
            for ev in row.event_history or []:
                if ev.get("event") == "run" and ev.get("month"):
                    runs.setdefault(str(ev["month"]), set()).add(row.trigger_id)
        return runs

    def _upsert_run_in_session(
        self,
        session: Session,
        month: str,
        triggers: list[dict],
        *,
        at: datetime,
        source_tag: str = "stewardship",
    ) -> list[UnifiedTrigger]:
        if any(not t.get("issuer_id") or not t.get("rule") for t in triggers):
            raise ValueError("Every trigger needs issuer_id and rule")

        rows = list(session.scalars(select(StwTriggerModel)).all())
        by_id = {r.trigger_id: r for r in rows}
        runs = self._runs_by_month(rows)
        earlier = [m for m in runs if m < month]
        prev = runs[max(earlier)] if earlier else set()
        seen_this_month = set(runs.get(month, ()))
        at_iso = fmt_ts(at)

        ordered_tids: list[str] = []
        for t in triggers:
            tid = trigger_id_for(t["issuer_id"], t["rule"])
            ordered_tids.append(tid)
            existing = by_id.get(tid)
            event_entry = {"event": "run", "month": month, "at": at_iso, "trigger": dict(t)}
            if existing is None:
                row = StwTriggerModel(
                    trigger_id=tid,
                    source=source_tag,
                    external_id=tid,
                    company_uuid=resolve_company_uuid(session, t["issuer_id"]),
                    legacy_issuer_id=t["issuer_id"],
                    company_name=str(t.get("company") or ""),
                    sector=t.get("sector"),
                    trigger_type=str(t.get("type") or "monitoring"),
                    theme=str(t.get("theme") or "general"),
                    severity=str(t.get("severity") or "medium"),
                    rule=str(t["rule"]),
                    reason=str(t.get("reason") or ""),
                    status="open",
                    first_seen_month=month,
                    last_seen_month=month,
                    is_new=False,
                    demo=bool(t.get("demo")),
                    raw_payload=dict(t),
                    event_history=[event_entry],
                    created_at=at,
                    updated_at=at,
                )
                session.add(row)
                by_id[tid] = row
                rows.append(row)
            else:
                if tid not in prev and tid not in seen_this_month:
                    existing.status = "open"
                existing.demo = bool(t.get("demo"))
                existing.last_seen_month = month
                if t.get("company"):
                    existing.company_name = str(t["company"])
                if t.get("sector"):
                    existing.sector = t["sector"]
                existing.raw_payload = dict(t)
                existing.event_history = [*(existing.event_history or []), event_entry]
                existing.updated_at = at
            seen_this_month.add(tid)

        self._recompute_is_new(rows)
        return [self._to_unified(by_id[tid]) for tid in ordered_tids]

    def record_run(self, month: str, triggers: list[dict], *, at: datetime | None = None) -> list[UnifiedTrigger]:
        if any(not t.get("issuer_id") or not t.get("rule") for t in triggers):
            raise ValueError("Every trigger needs issuer_id and rule")
        ts = parse_ts(at)
        with transaction(self.dsn) as session:
            advisory_lock(session, "stw_triggers:write")
            return self._upsert_run_in_session(session, month, triggers, at=ts)

    def record_standards(
        self,
        dossier_id: str,
        checked_at: str,
        triggers: list[dict],
        *,
        at: datetime | None = None,
    ) -> None:
        ts = parse_ts(at)
        at_iso = fmt_ts(ts)
        month = checked_at[:7]
        with transaction(self.dsn) as session:
            advisory_lock(session, "stw_triggers:write")
            rows = list(session.scalars(select(StwTriggerModel)).all())
            by_id = {r.trigger_id: r for r in rows}
            for t in triggers:
                tid = trigger_id_for(t["issuer_id"], t["rule"])
                event_entry = {
                    "event": "standards",
                    "dossier_id": dossier_id,
                    "checked_at": checked_at,
                    "at": at_iso,
                    "trigger": dict(t),
                }
                existing = by_id.get(tid)
                if existing is None:
                    row = StwTriggerModel(
                        trigger_id=tid,
                        source="stewardship",
                        external_id=tid,
                        company_uuid=resolve_company_uuid(session, t["issuer_id"]),
                        legacy_issuer_id=t["issuer_id"],
                        company_name=str(t.get("company") or ""),
                        sector=t.get("sector"),
                        trigger_type=str(t.get("type") or "standards"),
                        theme=str(t.get("theme") or "general"),
                        severity=str(t.get("severity") or "medium"),
                        rule=str(t["rule"]),
                        reason=str(t.get("reason") or ""),
                        status="open",
                        first_seen_month=month,
                        last_seen_month=None,
                        is_new=False,
                        demo=False,
                        raw_payload=dict(t),
                        event_history=[event_entry],
                        created_at=ts,
                        updated_at=ts,
                    )
                    session.add(row)
                    by_id[tid] = row
                else:
                    # Standards events never alter `demo`, `is_new`, or run-month reopening.
                    if t.get("company"):
                        existing.company_name = str(t["company"])
                    existing.raw_payload = dict(t)
                    existing.event_history = [*(existing.event_history or []), event_entry]
                    existing.updated_at = ts

    def last_run_at(self, month: str) -> str | None:
        with transaction(self.dsn) as session:
            rows = list(session.scalars(select(StwTriggerModel)).all())
            hits = [
                str(ev["at"])
                for r in rows
                for ev in (r.event_history or [])
                if ev.get("event") == "run" and ev.get("month") == month and ev.get("at")
            ]
            return max(hits, default=None)

    def stored_trigger(self, tid: str) -> dict | None:
        with transaction(self.dsn) as session:
            row = session.get(StwTriggerModel, tid)
            if row is None:
                return None
            if row.raw_payload:
                return dict(row.raw_payload)
            return {
                "issuer_id": row.legacy_issuer_id,
                "company": row.company_name,
                "sector": row.sector,
                "type": row.trigger_type,
                "theme": row.theme,
                "severity": row.severity,
                "rule": row.rule,
                "reason": row.reason,
            }

    def companies(self) -> dict[str, str]:
        with transaction(self.dsn) as session:
            rows = list(session.scalars(select(StwTriggerModel)).all())
            return {r.trigger_id: (r.raw_payload or {}).get("company", r.company_name or "") for r in rows}

    def list_triggers(self, status: str | None = None) -> list[UnifiedTrigger]:
        with transaction(self.dsn) as session:
            q = select(StwTriggerModel).order_by(StwTriggerModel.created_at.asc(), StwTriggerModel.trigger_id.asc())
            if status is not None:
                q = q.where(StwTriggerModel.status == status)
            rows = list(session.scalars(q).all())
            return [self._to_unified(r) for r in rows]

    def transition(
        self,
        trigger_id: str,
        status: str,
        decided_by: str,
        reason: str = "",
        *,
        at: datetime | None = None,
    ) -> UnifiedTrigger:
        if status not in STATUSES:
            raise ValueError(f"Unknown status {status!r}")
        actor = check_actor_not_model(decided_by, error_msg="A trigger transition needs decided_by")
        ts = parse_ts(at)
        with transaction(self.dsn) as session:
            advisory_lock(session, "stw_triggers:write")
            row = session.get(StwTriggerModel, trigger_id)
            if row is None:
                raise KeyError(trigger_id)
            row.status = status
            row.decided_by = actor
            row.decision_reason = reason
            row.decided_at = ts
            row.updated_at = ts
            row.event_history = [
                *(row.event_history or []),
                {
                    "event": "transition",
                    "trigger_id": trigger_id,
                    "status": status,
                    "decided_by": actor,
                    "reason": reason,
                    "at": fmt_ts(ts),
                },
            ]
            session.flush()
            return self._to_unified(row)
