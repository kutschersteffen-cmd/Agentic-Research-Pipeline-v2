"""Postgres repository for Client Overlay exceptions (``stw_client_exceptions``) and report runs (``stw_report_runs``)."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime

from sqlalchemy import select

from arp.db.session import transaction
from arp.schemas.common import new_id
from arp.stewardship.stores._common import (
    check_actor_not_model,
    fmt_ts,
    resolve_company_uuid,
    resolve_dsn,
)
from arp.storage.stewardship_models import StwClientExceptionModel, StwReportRunModel


class PostgresOverlayStore:
    """Postgres repository for Rule R6 client exceptions and compliance-stamped report runs."""

    def __init__(self, dsn: str | None = None) -> None:
        self._dsn = dsn

    @property
    def dsn(self) -> str:
        return resolve_dsn(self._dsn)

    def create_exception(
        self,
        *,
        client_id: str,
        exception_type: str = "escalation_override",
        client_name: str | None = None,
        portfolio_id: str | None = None,
        company_uuid: uuid.UUID | None = None,
        legacy_company_id: str | None = None,
        engagement_id: str | None = None,
        theme: str | None = None,
        house_step: str | None = None,
        client_step: str | None = None,
        decision: str = "pending",
        rule_payload: dict | None = None,
        note: str = "",
        decided_by: str | None = None,
    ) -> dict:
        actor = check_actor_not_model(decided_by) if decided_by is not None else None
        now = datetime.now(UTC)
        with transaction(self.dsn) as session:
            resolved_uuid = company_uuid or resolve_company_uuid(session, legacy_company_id)
            row = StwClientExceptionModel(
                exception_id=new_id("cexc"),
                source="app",
                client_id=client_id,
                client_name=client_name,
                portfolio_id=portfolio_id,
                company_uuid=resolved_uuid,
                legacy_company_id=legacy_company_id,
                engagement_id=engagement_id,
                exception_type=exception_type,
                theme=theme,
                house_step=house_step,
                client_step=client_step,
                decision=decision,
                rule_payload=dict(rule_payload or {}),
                note=note,
                decided_by=actor,
                decided_at=now if actor else None,
                created_at=now,
            )
            session.add(row)
            session.flush()
            return self._exception_dict(row)

    def list_exceptions(self, client_id: str | None = None) -> list[dict]:
        with transaction(self.dsn) as session:
            q = select(StwClientExceptionModel).order_by(StwClientExceptionModel.created_at.desc())
            if client_id is not None:
                q = q.where(StwClientExceptionModel.client_id == client_id)
            return [self._exception_dict(r) for r in session.scalars(q).all()]

    def record_report_run(
        self,
        *,
        report_layer: str,
        generated_by: str,
        audience: str = "external",
        client_id: str | None = None,
        portfolio_ids: list[str] | None = None,
        as_of_date: date | None = None,
        framework: str | None = None,
        anonymised: bool = False,
        toggles_json: dict | None = None,
        row_count: int = 0,
        masked_l3_count: int = 0,
        e8_style_status: str = "not_applicable",
        e8_style_flags: list | None = None,
        export_format: str = "json",
        content_sha256: str | None = None,
        ratified_by: str | None = None,
    ) -> dict:
        actor = check_actor_not_model(generated_by)
        ratifier = check_actor_not_model(ratified_by) if ratified_by is not None else None
        now = datetime.now(UTC)
        with transaction(self.dsn) as session:
            row = StwReportRunModel(
                report_run_id=new_id("reprun"),
                client_id=client_id,
                portfolio_ids=list(portfolio_ids or []),
                as_of_date=as_of_date,
                report_layer=report_layer,
                framework=framework,
                audience=audience,
                anonymised=anonymised,
                toggles_json=dict(toggles_json or {}),
                row_count=row_count,
                masked_l3_count=masked_l3_count,
                e8_style_status=e8_style_status,
                e8_style_flags=list(e8_style_flags or []),
                export_format=export_format,
                content_sha256=content_sha256,
                generated_by=actor,
                ratified_by=ratifier,
                ratified_at=now if ratifier else None,
                created_at=now,
            )
            session.add(row)
            session.flush()
            return {
                "report_run_id": row.report_run_id,
                "client_id": row.client_id,
                "report_layer": row.report_layer,
                "audience": row.audience,
                "e8_style_status": row.e8_style_status,
                "row_count": row.row_count,
                "masked_l3_count": row.masked_l3_count,
                "generated_by": row.generated_by,
                "ratified_by": row.ratified_by,
                "created_at": fmt_ts(row.created_at),
            }

    @staticmethod
    def _exception_dict(row: StwClientExceptionModel) -> dict:
        return {
            "exception_id": row.exception_id,
            "client_id": row.client_id,
            "client_name": row.client_name,
            "portfolio_id": row.portfolio_id,
            "company_uuid": str(row.company_uuid) if row.company_uuid else None,
            "legacy_company_id": row.legacy_company_id,
            "engagement_id": row.engagement_id,
            "exception_type": row.exception_type,
            "theme": row.theme,
            "house_step": row.house_step,
            "client_step": row.client_step,
            "decision": row.decision,
            "rule_payload": dict(row.rule_payload or {}),
            "note": row.note,
            "decided_by": row.decided_by,
            "decided_at": fmt_ts(row.decided_at),
            "created_at": fmt_ts(row.created_at),
        }
