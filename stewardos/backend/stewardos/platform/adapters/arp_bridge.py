"""Clean adapter interface for future integration with Agentic-Research-Pipeline-v2 (ARPv2).

When `STEWARDOS_ARP_V2_BASE_URL` is configured, StewardOS can pull canonical company identity,
XBRL facts, Transition Plan scores, and verified citations from ARPv2 over HTTP without
tight code coupling.
"""

from __future__ import annotations

from typing import Protocol

import httpx

from stewardos.platform.config import settings


class ARPv2Client(Protocol):
    def get_company_overview(self, ticker_or_lei: str) -> dict | None: ...
    def get_transition_plan_score(self, company_id: str) -> float | None: ...


class HttpARPv2Client:
    def __init__(self, base_url: str | None = None, bearer_token: str | None = None) -> None:
        self.base_url = (base_url or settings.arp_v2_base_url or "").rstrip("/")
        self.bearer_token = bearer_token

    @property
    def is_configured(self) -> bool:
        return bool(self.base_url)

    def _headers(self) -> dict[str, str]:
        if self.bearer_token:
            return {"Authorization": f"Bearer {self.bearer_token}"}
        return {}

    def get_company_overview(self, ticker_or_lei: str) -> dict | None:
        if not self.is_configured:
            return None
        with httpx.Client(timeout=10.0) as client:
            resp = client.get(
                f"{self.base_url}/api/companies",
                params={"q": ticker_or_lei},
                headers=self._headers(),
            )
            if resp.status_code != 200:
                return None
            return resp.json()

    def get_transition_plan_score(self, company_id: str) -> float | None:
        if not self.is_configured:
            return None
        with httpx.Client(timeout=10.0) as client:
            resp = client.get(
                f"{self.base_url}/api/transition/companies/{company_id}",
                headers=self._headers(),
            )
            if resp.status_code != 200:
                return None
            data = resp.json()
            score = data.get("walk_score") or data.get("overall_score")
            return float(score) if score is not None else None
