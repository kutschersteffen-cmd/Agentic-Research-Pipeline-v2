"""Postgres repository for FIR VOICE assessments, validation events, escalations, and objective-vote links."""

from __future__ import annotations

from datetime import UTC, date, datetime

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from arp.db.session import transaction
from arp.schemas.common import new_id
from arp.stewardship.stores._common import (
    advisory_lock,
    check_actor_not_model,
    fmt_ts,
    resolve_dsn,
)
from arp.storage.stewardship_models import (
    StwEscalationChangeModel,
    StwEvidenceAssessmentModel,
    StwObjectiveVoteLinkModel,
    StwValidationEventModel,
)


class PostgresVoiceStore:
    """Postgres repository for FIR VOICE assessments, Four-Eyes validations, escalations, and vote links."""

    def __init__(self, dsn: str | None = None) -> None:
        self._dsn = dsn

    @property
    def dsn(self) -> str:
        return resolve_dsn(self._dsn)

    def create_assessment(
        self,
        *,
        objective_id: str,
        engagement_id: str,
        assessment_date: date,
        assessed_by: str,
        investor_described_outputs: str,
        verifiable_outcomes: str,
        supporting_artifact_ref: str,
        influence_level: int,
        influence_rationale: str,
        company_acknowledgment: str | None = None,
        external_confounders: str = "",
        grounded_document_id: str | None = None,
        extension_metadata: dict | None = None,
    ) -> dict:
        actor = check_actor_not_model(assessed_by)
        if not 1 <= influence_level <= 5:
            raise ValueError("influence_level must be between 1 and 5")
        if influence_level >= 3 and not (external_confounders or "").strip():
            raise ValueError("external_confounders is required for L3+ FIR VOICE assessments")
        validation_status = "Pending Review" if influence_level >= 3 else "Not Required"
        with transaction(self.dsn) as session:
            row = StwEvidenceAssessmentModel(
                assessment_id=new_id("va"),
                objective_id=objective_id,
                engagement_id=engagement_id,
                assessment_date=assessment_date,
                assessed_by=actor,
                investor_described_outputs=investor_described_outputs,
                company_acknowledgment=company_acknowledgment,
                verifiable_outcomes=verifiable_outcomes,
                external_confounders=external_confounders,
                supporting_artifact_ref=supporting_artifact_ref,
                grounded_document_id=grounded_document_id,
                influence_level=influence_level,
                influence_rationale=influence_rationale,
                validation_status=validation_status,
                extension_metadata=dict(extension_metadata or {}),
            )
            session.add(row)
            session.flush()
            session.refresh(row)
            return self._assessment_dict(row)

    def validate_assessment(
        self,
        *,
        assessment_id: str,
        decision: str,
        validator_name: str,
        validator_comment: str | None = None,
    ) -> dict:
        if decision not in ("Approved", "Revision Requested"):
            raise ValueError("decision must be 'Approved' or 'Revision Requested'")
        validator = check_actor_not_model(validator_name)
        with transaction(self.dsn) as session:
            advisory_lock(session, f"stw_voice_validate:{assessment_id}")
            row = session.get(StwEvidenceAssessmentModel, assessment_id)
            if row is None:
                raise KeyError(assessment_id)
            if row.assessed_by.strip().lower() == validator.lower():
                raise ValueError("Four-eyes violation: validator cannot match assessed_by")
            prev_status = row.validation_status
            now = datetime.now(UTC)
            row.validation_status = decision
            row.validator_name = validator
            row.validation_date = now
            row.validator_comment = validator_comment
            session.add(
                StwValidationEventModel(
                    event_id=new_id("ve"),
                    assessment_id=assessment_id,
                    from_status=prev_status,
                    to_status=decision,
                    actor=validator,
                    comment=validator_comment,
                    occurred_at=now,
                )
            )
            session.flush()
            return self._assessment_dict(row)

    def record_escalation(
        self,
        *,
        engagement_id: str,
        from_step: int,
        to_step: int,
        escalation_label: str,
        decided_by: str,
        rationale_note: str,
        trigger_event_ids: list[str] | None = None,
        policy_evaluation_id: str | None = None,
    ) -> dict:
        actor = check_actor_not_model(decided_by)
        with transaction(self.dsn) as session:
            advisory_lock(session, f"stw_escalation:{engagement_id}")
            max_seq = session.scalar(
                select(func.max(StwEscalationChangeModel.seq)).where(
                    StwEscalationChangeModel.engagement_id == engagement_id
                )
            )
            next_seq = int(max_seq or 0) + 1
            row = StwEscalationChangeModel(
                escalation_id=new_id("esc"),
                engagement_id=engagement_id,
                seq=next_seq,
                from_step=from_step,
                to_step=to_step,
                escalation_label=escalation_label,
                trigger_event_ids=list(trigger_event_ids or []),
                policy_evaluation_id=policy_evaluation_id,
                decided_by=actor,
                decided_at=datetime.now(UTC),
                rationale_note=rationale_note,
            )
            session.add(row)
            session.flush()
            return {
                "escalation_id": row.escalation_id,
                "engagement_id": row.engagement_id,
                "seq": row.seq,
                "from_step": row.from_step,
                "to_step": row.to_step,
                "escalation_label": row.escalation_label,
                "decided_by": row.decided_by,
                "decided_at": fmt_ts(row.decided_at),
                "rationale_note": row.rationale_note,
            }

    def link_objective_vote(
        self,
        *,
        objective_id: str,
        item_id: str,
        link_type: str,
        link_note: str | None = None,
    ) -> dict:
        with transaction(self.dsn) as session:
            stmt = (
                pg_insert(StwObjectiveVoteLinkModel)
                .values(
                    objective_id=objective_id,
                    item_id=item_id,
                    link_type=link_type,
                    link_note=link_note,
                )
                .on_conflict_do_update(
                    index_elements=["objective_id", "item_id"],
                    set_={"link_type": link_type, "link_note": link_note},
                )
            )
            session.execute(stmt)
        return {"objective_id": objective_id, "item_id": item_id, "link_type": link_type, "link_note": link_note}

    @staticmethod
    def _assessment_dict(row: StwEvidenceAssessmentModel) -> dict:
        return {
            "assessment_id": row.assessment_id,
            "objective_id": row.objective_id,
            "engagement_id": row.engagement_id,
            "assessment_date": row.assessment_date.isoformat(),
            "assessed_by": row.assessed_by,
            "investor_described_outputs": row.investor_described_outputs,
            "company_acknowledgment": row.company_acknowledgment,
            "verifiable_outcomes": row.verifiable_outcomes,
            "external_confounders": row.external_confounders,
            "supporting_artifact_ref": row.supporting_artifact_ref,
            "grounded_document_id": row.grounded_document_id,
            "influence_level": row.influence_level,
            "influence_rationale": row.influence_rationale,
            "validation_required": bool(row.validation_required),
            "validation_status": row.validation_status,
            "validator_name": row.validator_name,
            "validation_date": fmt_ts(row.validation_date),
            "validator_comment": row.validator_comment,
            "created_at": fmt_ts(row.created_at),
        }
