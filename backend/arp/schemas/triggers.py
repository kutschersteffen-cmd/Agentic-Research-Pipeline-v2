"""One trigger shape for risk alerts and stewardship monitoring."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class UnifiedTrigger(BaseModel):
    trigger_id: str
    source: Literal["risk_alert", "stewardship"]
    issuer_id: str
    type: str
    theme: str
    severity: Literal["low", "medium", "high"]
    reason: str
    status: Literal["open", "acknowledged", "resolved"] = "open"
    first_seen_month: str = ""
    is_new: bool = False
    rule: str = ""  # the monitoring rule that raised it
    demo: bool = False  # raised by demo votes alone, as the last monthly run that listed it said
