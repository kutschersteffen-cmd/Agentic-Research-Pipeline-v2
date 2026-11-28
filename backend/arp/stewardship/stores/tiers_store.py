"""Postgres repositories for coverage tier assignments and bilateral picks (``stw_tier_assignments``)."""

from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from arp.db.session import transaction
from arp.schemas.common import new_id
from arp.stewardship.stores._common import (
    advisory_lock,
    check_actor_not_model,
    fmt_ts,
    parse_ts,
    resolve_company_uuid,
    resolve_dsn,
)
from arp.storage.stewardship_models import StwTierAssignmentModel

RETIRED_TIER = "thematic_collaborative"
OLD_TIERS = {
    "priority_bilateral": "bilateral",
    "scaled_baseline": "letter",
    "systemic": "monitor",
    RETIRED_TIER: "letter",
}
_TIER_LOCK = threading.RLock()
_PICK_LOCK = threading.RLock()


def map_tier(tier: object) -> object:
    """Map legacy coverage-rule tier keys to current 3-tier keys."""
    return OLD_TIERS.get(tier, tier) if isinstance(tier, str) else tier


def _next_seq(session: Session) -> int:
    return int(session.scalar(select(func.count()).select_from(StwTierAssignmentModel)) or 0) + 1


class PostgresTierStore:
    """Append-only Postgres store of confirmed coverage tier assignments."""

    def __init__(self, dsn: str | None = None) -> None:
        self._dsn = dsn

    @property
    def dsn(self) -> str:
        return resolve_dsn(self._dsn)

    @contextmanager
    def lock(self) -> Iterator[None]:
        """Serialize check-then-confirm calls across threads without filesystem lockfiles."""
        with _TIER_LOCK:
            yield

    def all(self) -> list[dict]:
        """Every assignment row with its tier mapped to current keys; retired thematic rows read as tier None."""
        with transaction(self.dsn) as session:
            rows = list(
                session.scalars(
                    select(StwTierAssignmentModel)
                    .where(StwTierAssignmentModel.record_kind == "assignment")
                    .order_by(StwTierAssignmentModel.assigned_at.asc(), StwTierAssignmentModel.assignment_id.asc())
                ).all()
            )
            rows.sort(
                key=lambda r: (
                    parse_ts(r.assigned_at),
                    int((r.extension_metadata or {}).get("seq", 0)),
                    r.assignment_id,
                )
            )
            out = []
            for r in rows:
                mapped_tier = None if r.tier == RETIRED_TIER else map_tier(r.tier)
                extra = {k: v for k, v in (r.extension_metadata or {}).items() if k not in ("seq",)}
                item = {
                    **extra,
                    "issuer_id": r.legacy_issuer_id,
                    "name": r.company_name if r.company_name is not None else extra.get("name", r.legacy_issuer_id),
                    "tier": mapped_tier,
                    "rule": r.rule,
                    "reason": r.reason or "",
                    "inputs": r.inputs_json or {},
                    "confirmed_by": r.decided_by,
                    "assigned_at": fmt_ts(r.assigned_at),
                }
                if r.validator_by:
                    item["validator_by"] = r.validator_by
                out.append(item)
            return out

    def latest(self) -> dict[str, dict]:
        """Confirmed tier per issuer; an issuer whose latest row is retired has none."""
        latest: dict[str, dict] = {}
        for row in self.all():
            latest[row["issuer_id"]] = row
        return {i: r for i, r in latest.items() if r["tier"] is not None}

    def confirm(
        self,
        proposal: dict,
        decided_by: str,
        *,
        validator_by: str | None = None,
        assigned_at: datetime | None = None,
        source: str = "app",
        external_id: str | None = None,
    ) -> dict:
        actor = check_actor_not_model(decided_by, error_msg="A tier confirmation needs decided_by")
        validator = check_actor_not_model(validator_by) if validator_by is not None else None
        issuer_id = str(proposal["issuer_id"])
        ts = parse_ts(assigned_at)
        extra_keys = {
            k: v
            for k, v in proposal.items()
            if k not in ("issuer_id", "name", "tier", "rule", "reason", "inputs", "confirmed_by", "assigned_at", "validator_by")
        }
        with transaction(self.dsn) as session:
            advisory_lock(session, f"stw_tier_assignments:{issuer_id}")
            seq = _next_seq(session)
            meta = {**extra_keys, "seq": seq}
            model = StwTierAssignmentModel(
                assignment_id=new_id("tier"),
                source=source,
                external_id=external_id,
                company_uuid=resolve_company_uuid(session, issuer_id),
                legacy_issuer_id=issuer_id,
                company_name=proposal.get("name"),
                record_kind="assignment",
                tier=proposal.get("tier"),
                rule=proposal.get("rule"),
                reason=proposal.get("reason", ""),
                inputs_json=proposal.get("inputs") or {},
                decided_by=actor,
                validator_by=validator,
                assigned_at=ts,
                extension_metadata=meta,
            )
            session.add(model)
        return {**proposal, "confirmed_by": actor, "assigned_at": fmt_ts(ts)}


class PostgresPickStore:
    """Append-only Postgres store of manual bilateral picks and withdrawals."""

    def __init__(self, dsn: str | None = None) -> None:
        self._dsn = dsn

    @property
    def dsn(self) -> str:
        return resolve_dsn(self._dsn)

    @contextmanager
    def lock(self) -> Iterator[None]:
        """Serialize check-then-pick calls across threads without filesystem lockfiles."""
        with _PICK_LOCK:
            yield

    def _standing_in_session(self, session: Session) -> list[dict]:
        rows = list(
            session.scalars(
                select(StwTierAssignmentModel)
                .where(
                    StwTierAssignmentModel.record_kind.in_(
                        ("bilateral_pick", "bilateral_withdraw", "assignment")
                    )
                )
                .order_by(StwTierAssignmentModel.assigned_at.asc(), StwTierAssignmentModel.assignment_id.asc())
            ).all()
        )
        rows = [
            r
            for r in rows
            if r.record_kind in ("bilateral_pick", "bilateral_withdraw")
            or (r.extension_metadata or {}).get("bilateral_pick_ext_id")
        ]
        rows.sort(
            key=lambda r: (
                parse_ts(r.assigned_at),
                int((r.extension_metadata or {}).get("seq", 0)),
                r.assignment_id,
            )
        )
        picks: dict[str, dict] = {}
        for r in rows:
            if r.record_kind == "bilateral_withdraw":
                picks.pop(r.legacy_issuer_id, None)
            else:
                picks[r.legacy_issuer_id] = {
                    "issuer_id": r.legacy_issuer_id,
                    "reason": r.reason or "",
                    "by": r.decided_by,
                    "at": fmt_ts(r.assigned_at),
                }
        return list(picks.values())

    def standing(self) -> list[dict]:
        """Standing bilateral picks, oldest first."""
        with transaction(self.dsn) as session:
            return self._standing_in_session(session)

    def pick(self, issuer_id: str, reason: str, by: str, universe: set[str]) -> None:
        reason = reason.strip()
        if not reason:
            raise ValueError("A bilateral pick needs a reason")
        if len(reason) > 500:
            raise ValueError("A bilateral pick reason has at most 500 characters")
        if issuer_id not in universe:
            raise ValueError(f"Not in the house universe: {issuer_id}")
        actor = check_actor_not_model(by, error_msg="A bilateral pick needs a user")
        with transaction(self.dsn) as session:
            advisory_lock(session, "stw_tier_assignments:picks")
            if any(p["issuer_id"] == issuer_id for p in self._standing_in_session(session)):
                raise ValueError(f"{issuer_id} is already picked for bilateral")
            seq = _next_seq(session)
            session.add(
                StwTierAssignmentModel(
                    assignment_id=new_id("pick"),
                    source="app",
                    company_uuid=resolve_company_uuid(session, issuer_id),
                    legacy_issuer_id=issuer_id,
                    record_kind="bilateral_pick",
                    tier="bilateral",
                    rule="manual",
                    reason=reason,
                    decided_by=actor,
                    assigned_at=datetime.now(UTC),
                    extension_metadata={"seq": seq},
                )
            )

    def withdraw(self, issuer_id: str, by: str) -> None:
        actor = check_actor_not_model(by, error_msg="A bilateral withdrawal needs a user")
        with transaction(self.dsn) as session:
            advisory_lock(session, "stw_tier_assignments:picks")
            if not any(p["issuer_id"] == issuer_id for p in self._standing_in_session(session)):
                raise ValueError(f"{issuer_id} has no bilateral pick")
            seq = _next_seq(session)
            session.add(
                StwTierAssignmentModel(
                    assignment_id=new_id("pick"),
                    source="app",
                    company_uuid=resolve_company_uuid(session, issuer_id),
                    legacy_issuer_id=issuer_id,
                    record_kind="bilateral_withdraw",
                    tier=None,
                    rule="manual",
                    reason="",
                    decided_by=actor,
                    assigned_at=datetime.now(UTC),
                    extension_metadata={"seq": seq},
                )
            )
