"""Postgres repository for worklist selections and Selection Workbench reviews (``stw_selection_reviews``)."""

from __future__ import annotations

import re
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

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
from arp.storage.stewardship_models import StwSelectionReviewModel

CYCLE_RE = re.compile(r"\d{4}-Q[1-4]")


def cycle_of_date(today: date) -> str:
    return f"{today.year}-Q{(today.month - 1) // 3 + 1}"


def _validate_cycle(cycle: str) -> None:
    if not CYCLE_RE.fullmatch(cycle):
        raise ValueError(f"A cycle looks like 2026-Q4, not {cycle!r}")


class PostgresSelectionStore:
    """Postgres-backed repository for worklist cycle/scope selections and Selection Workbench reviews."""

    def __init__(self, dsn: str | None = None) -> None:
        self._dsn = dsn

    @property
    def dsn(self) -> str:
        return resolve_dsn(self._dsn)

    @staticmethod
    def _row_to_worklist(r: StwSelectionReviewModel) -> dict:
        meta = r.extension_metadata or {}
        iid = r.legacy_issuer_id or (str(r.company_uuid) if r.company_uuid else "")
        status = "confirmed" if r.review_status == "Ratified" else "proposed"
        return {
            "issuer_id": iid,
            "company": meta.get("company") or iid,
            "status": status,
            "proposed_by": r.analyst_id,
            "proposed_at": fmt_ts(r.created_at),
            "confirmed_by": r.ratified_by if status == "confirmed" else None,
            "confirmed_at": fmt_ts(r.ratified_at) if status == "confirmed" else None,
            "weights_version": r.weights_version if r.weights_version is not None else 0,
        }

    def _active_rows_in_session(self, session: Session, cycle: str, scope: str) -> list[StwSelectionReviewModel]:
        rows = list(
            session.scalars(
                select(StwSelectionReviewModel)
                .where(
                    StwSelectionReviewModel.cycle == cycle,
                    StwSelectionReviewModel.scope == scope,
                    StwSelectionReviewModel.review_status.in_(("Staged", "Ratified")),
                )
                .order_by(StwSelectionReviewModel.created_at.asc(), StwSelectionReviewModel.review_id.asc())
            ).all()
        )
        rows.sort(
            key=lambda r: (
                int((r.extension_metadata or {}).get("seq", 0)),
                parse_ts(r.created_at),
                r.review_id,
            )
        )
        return rows

    def all_rows(self, cycle: str) -> dict[str, dict[str, dict]]:
        """scope key -> issuer id -> row, for every scope with active selections in ``cycle``."""
        _validate_cycle(cycle)
        with transaction(self.dsn) as session:
            rows = list(
                session.scalars(
                    select(StwSelectionReviewModel)
                    .where(
                        StwSelectionReviewModel.cycle == cycle,
                        StwSelectionReviewModel.review_status.in_(("Staged", "Ratified")),
                    )
                    .order_by(
                        StwSelectionReviewModel.scope.asc(),
                        StwSelectionReviewModel.created_at.asc(),
                        StwSelectionReviewModel.review_id.asc(),
                    )
                ).all()
            )
            rows.sort(
                key=lambda r: (
                    r.scope,
                    int((r.extension_metadata or {}).get("seq", 0)),
                    parse_ts(r.created_at),
                    r.review_id,
                )
            )
            out: dict[str, dict[str, dict]] = {}
            for r in rows:
                item = self._row_to_worklist(r)
                out.setdefault(r.scope, {})[item["issuer_id"]] = item
            return out

    def rows(self, cycle: str, scope: str = "house") -> list[dict]:
        _validate_cycle(cycle)
        with transaction(self.dsn) as session:
            return [self._row_to_worklist(r) for r in self._active_rows_in_session(session, cycle, scope)]

    def change(
        self,
        cycle: str,
        today: date,
        names: dict[str, str],
        add: list[str],
        remove: list[str],
        by: str,
        weights_version: int,
        scope: str = "house",
        in_scope: set[str] | None = None,
    ) -> None:
        _validate_cycle(cycle)
        current = cycle_of_date(today)
        if cycle != current:
            raise ValueError(f"only {current} can be changed")
        allowed_scope = names.keys() if in_scope is None else in_scope
        with transaction(self.dsn) as session:
            advisory_lock(session, f"stw_selection:{cycle}:{scope}")
            active = self._active_rows_in_session(session, cycle, scope)
            by_iid = {r.legacy_issuer_id or str(r.company_uuid): r for r in active}
            state = {iid: ("confirmed" if r.review_status == "Ratified" else "proposed") for iid, r in by_iid.items()}

            if unknown := [i for i in dict.fromkeys(add + remove) if i not in names and (i in add or i not in state)]:
                raise ValueError(f"unknown company: {', '.join(unknown)}")
            if outside := [i for i in dict.fromkeys(add) if i not in allowed_scope]:
                raise ValueError(f"not in scope {scope}: {', '.join(outside)}")
            if any(state.get(i) == "confirmed" for i in remove):
                raise ValueError("confirmed selections cannot be removed")

            to_add = [i for i in dict.fromkeys(add) if i not in state]
            to_remove = [i for i in dict.fromkeys(remove) if state.get(i) == "proposed" and i not in add]
            actor = check_actor_not_model(by, error_msg="A selection change needs the signed-in user")
            if not (to_add or to_remove):
                return

            now = datetime.now(UTC)
            seq = int(session.scalar(select(func.count()).select_from(StwSelectionReviewModel)) or 0) + 1
            for iid in to_add:
                session.add(
                    StwSelectionReviewModel(
                        review_id=new_id("sel"),
                        source="worklist",
                        company_uuid=resolve_company_uuid(session, iid),
                        legacy_issuer_id=iid,
                        cycle=cycle,
                        scope=scope,
                        review_type="initial_inclusion",
                        exposure_eur_snapshot=Decimal("0.00"),
                        policy_version=f"v{weights_version}",
                        weights_version=weights_version,
                        analyst_id=actor,
                        four_eyes_required=False,
                        review_status="Staged",
                        created_at=now,
                        extension_metadata={
                            "company": names[iid],
                            "seq": seq,
                            "events": [{"event": "added", "by": actor, "at": fmt_ts(now), "weights_version": weights_version}],
                        },
                    )
                )
                seq += 1
            for iid in to_remove:
                row = by_iid[iid]
                row.review_status = "Rejected"
                meta = dict(row.extension_metadata or {})
                meta["events"] = [
                    *(meta.get("events") or []),
                    {"event": "removed", "by": actor, "at": fmt_ts(now), "weights_version": weights_version},
                ]
                row.extension_metadata = meta

    def confirm(
        self,
        cycle: str,
        today: date,
        by: str,
        weights_version: int,
        scope: str = "house",
        in_scope: set[str] | None = None,
    ) -> tuple[int, list[str]]:
        _validate_cycle(cycle)
        current = cycle_of_date(today)
        if cycle != current:
            raise ValueError(f"only {current} can be changed")
        actor = check_actor_not_model(by, error_msg="A selection change needs the signed-in user")
        with transaction(self.dsn) as session:
            advisory_lock(session, f"stw_selection:{cycle}:{scope}")
            active = self._active_rows_in_session(session, cycle, scope)
            proposed = [r for r in active if r.review_status == "Staged"]
            if not proposed:
                return 0, []
            now = datetime.now(UTC)
            kept = 0
            dropped: list[str] = []
            for row in proposed:
                iid = row.legacy_issuer_id or str(row.company_uuid)
                meta = dict(row.extension_metadata or {})
                if in_scope is None or iid in in_scope:
                    row.review_status = "Ratified"
                    row.ratified_by = actor
                    row.ratified_at = now
                    meta["events"] = [
                        *(meta.get("events") or []),
                        {"event": "confirmed", "by": actor, "at": fmt_ts(now), "weights_version": weights_version},
                    ]
                    row.extension_metadata = meta
                    kept += 1
                else:
                    row.review_status = "Rejected"
                    meta["events"] = [
                        *(meta.get("events") or []),
                        {"event": "removed", "by": actor, "at": fmt_ts(now), "weights_version": weights_version},
                    ]
                    row.extension_metadata = meta
                    dropped.append(str(meta.get("company") or iid))
            return kept, sorted(dropped)

    # --- Selection Workbench (M1C / M3) methods ---

    def stage_review(
        self,
        *,
        company_uuid: uuid.UUID,
        analyst_id: str,
        review_type: str = "initial_inclusion",
        exposure_eur_snapshot: Decimal = Decimal("0.00"),
        policy_version: str = "v0",
        proposed_tier: str = "monitor",
        interaction_class: str = "Engagement",
        coalition_role: str = "N/A (Individual)",
        gorules_recommendation: dict | None = None,
        capacity_impact_json: dict | None = None,
        overlay_conflict_flags: list | None = None,
        rationale_memo: str = "",
        four_eyes_required: bool = False,
        cycle: str | None = None,
        scope: str = "house",
        extension_metadata: dict | None = None,
    ) -> dict:
        actor = check_actor_not_model(analyst_id)
        with transaction(self.dsn) as session:
            review = StwSelectionReviewModel(
                review_id=new_id("rev"),
                source="app",
                company_uuid=company_uuid,
                cycle=cycle or cycle_of_date(datetime.now(UTC).date()),
                scope=scope,
                review_type=review_type,
                exposure_eur_snapshot=exposure_eur_snapshot,
                policy_version=policy_version,
                gorules_recommendation=dict(gorules_recommendation or {}),
                proposed_tier=proposed_tier,
                interaction_class=interaction_class,
                coalition_role=coalition_role,
                capacity_impact_json=dict(capacity_impact_json or {}),
                overlay_conflict_flags=list(overlay_conflict_flags or []),
                rationale_memo=rationale_memo,
                analyst_id=actor,
                four_eyes_required=four_eyes_required,
                review_status="Staged",
                created_at=datetime.now(UTC),
                extension_metadata=dict(extension_metadata or {}),
            )
            session.add(review)
            session.flush()
            return self._review_to_dict(review)

    def get_latest_review(self, company_uuid: uuid.UUID) -> dict | None:
        with transaction(self.dsn) as session:
            row = session.scalar(
                select(StwSelectionReviewModel)
                .where(StwSelectionReviewModel.company_uuid == company_uuid)
                .order_by(StwSelectionReviewModel.created_at.desc(), StwSelectionReviewModel.review_id.desc())
                .limit(1)
            )
            return self._review_to_dict(row) if row is not None else None

    @staticmethod
    def _review_to_dict(row: StwSelectionReviewModel) -> dict:
        return {
            "review_id": row.review_id,
            "company_uuid": str(row.company_uuid) if row.company_uuid else None,
            "legacy_issuer_id": row.legacy_issuer_id,
            "cycle": row.cycle,
            "scope": row.scope,
            "review_type": row.review_type,
            "exposure_eur_snapshot": float(row.exposure_eur_snapshot),
            "policy_version": row.policy_version,
            "proposed_tier": row.proposed_tier,
            "interaction_class": row.interaction_class,
            "coalition_role": row.coalition_role,
            "gorules_recommendation": dict(row.gorules_recommendation or {}),
            "capacity_impact_json": dict(row.capacity_impact_json or {}),
            "overlay_conflict_flags": list(row.overlay_conflict_flags or []),
            "rationale_memo": row.rationale_memo,
            "analyst_id": row.analyst_id,
            "four_eyes_required": bool(row.four_eyes_required),
            "ratified_by": row.ratified_by,
            "ratified_at": fmt_ts(row.ratified_at),
            "review_status": row.review_status,
            "created_at": fmt_ts(row.created_at),
            "extension_metadata": dict(row.extension_metadata or {}),
        }
