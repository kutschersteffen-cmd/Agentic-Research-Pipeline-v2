"""Carries out an approved change of an engagement that was prepared in Agent ARP (spec agent-layer-parity)."""
from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import select

from arp.config import get_settings
from arp.core.auth import Principal
from arp.db.models import Company
from arp.db.postgres_models import StwEngagementModel
from arp.db.session import require_dsn, transaction
from arp.domains.stewardiq.case_studies.store import CaseStudies
from arp.domains.stewardiq.contact_log import EngagementClosed
from arp.platform.semantic.actions import ActionReceipt
from arp.schemas.engagement import Commitment, MilestoneStage
from arp.storage.postgres_engagement_store import PostgresEngagementStore


def record_engagement_change(receipt: ActionReceipt, _approver: Principal) -> dict[str, Any]:
    """Writes the commitment or the next step. It refuses when the engagement was closed, or its next step changed,
    after the person looked at the proposal: an approval covers only what was shown."""
    dsn, engagement_id, asked = require_dsn(get_settings()), receipt.target_entity_id, receipt.payload
    due = date.fromisoformat(asked["due"]) if asked.get("due") else None
    with transaction(dsn) as s:
        engagement = s.get_one(StwEngagementModel, engagement_id)
        company_id = engagement.company_id
        if engagement.company_uuid is None or str(engagement.company_uuid) != receipt.company_id:
            raise ValueError("The change names another company than the engagement's.")
        if s.scalar(select(Company.is_restricted).where(Company.id == engagement.company_uuid)):
            raise ValueError("This company is restricted. Its records are not changed from the chat.")
    store = PostgresEngagementStore(dsn)
    with store.lock(company_id) as s:
        if not store.is_open(company_id, engagement_id):
            raise EngagementClosed("This engagement is closed.")
        if asked["change"] == "next_step":
            now = ((s.get_one(StwEngagementModel, engagement_id).extension_metadata or {}).get("next_step") or {})
            if (now.get("text"), now.get("due")) != (asked.get("replaces"), asked.get("replaces_due")):
                raise ValueError(f"The next step was changed meanwhile: {now.get('text') or 'none'}, due {now.get('due') or 'on no date'}")
            store.set_next_step(company_id, engagement_id, asked["text"], due)
        else:
            store.add_commitment(company_id, engagement_id, Commitment(
                text=asked["text"], target_date=due and due.isoformat(), recorded_by=receipt.proposed_by))
            store.set_milestone_stage(company_id, engagement_id, MilestoneStage.COMMITMENT_MADE, reason=asked["text"], forward_only=True)
    CaseStudies(dsn, store).after_change(engagement_id, asked["text"])
    return {"engagement_id": engagement_id, "change": asked["change"], "applied": True}
