"""Thin API-first HTTP tools for LangGraph agents.

Enforced by scripts/arch_guard.py: agents NEVER import domains, runtime, or DB models.
They interact strictly through the governed FastAPI boundary with X-StewardOS-Actor: agent.
"""

from __future__ import annotations

import httpx


class StewardOSAgentClient:
    def __init__(self, base_url: str = "http://localhost:8010") -> None:
        self.base_url = base_url.rstrip("/")
        self._headers = {"X-StewardOS-Actor": "agent"}

    def get_company_360(self, issuer_id: str) -> dict:
        with httpx.Client(timeout=15.0) as client:
            r = client.get(f"{self.base_url}/v1/company360/{issuer_id}", headers=self._headers)
            r.raise_for_status()
            return r.json()

    def search_public_context(self, query: str, issuer_id: str | None = None, limit: int = 5) -> list[dict]:
        with httpx.Client(timeout=15.0) as client:
            r = client.post(
                f"{self.base_url}/v1/context/search",
                json={"query": query, "issuer_id": issuer_id, "limit": limit},
                headers=self._headers,
            )
            r.raise_for_status()
            return r.json()

    def run_value_chain_shock(self, origin_node_code: str, max_hops: int = 3) -> dict:
        with httpx.Client(timeout=15.0) as client:
            r = client.post(
                f"{self.base_url}/v1/ontology/shock-analysis",
                json={"origin_node_code": origin_node_code, "max_hops": max_hops},
                headers=self._headers,
            )
            r.raise_for_status()
            return r.json()

    def stage_engagement_prep_briefing(self, issuer_id: str) -> dict:
        with httpx.Client(timeout=15.0) as client:
            r = client.post(
                f"{self.base_url}/v1/staged-actions/engagement-briefing/{issuer_id}",
                headers=self._headers,
            )
            r.raise_for_status()
            return r.json()

    def stage_outreach_draft(self, issuer_id: str, topic: str) -> dict:
        with httpx.Client(timeout=15.0) as client:
            r = client.post(
                f"{self.base_url}/v1/staged-actions/outreach-draft",
                json={"issuer_id": issuer_id, "topic": topic},
                headers=self._headers,
            )
            r.raise_for_status()
            return r.json()

    def stage_agm_research_pack(self, meeting_id: str) -> dict:
        with httpx.Client(timeout=15.0) as client:
            r = client.post(
                f"{self.base_url}/v1/proxy/meetings/{meeting_id}/research-pack",
                params={"stage": "true"},
                headers=self._headers,
            )
            r.raise_for_status()
            return r.json()

    def get_peer_benchmark(self, issuer_id: str) -> dict:
        with httpx.Client(timeout=15.0) as client:
            r = client.get(
                f"{self.base_url}/v1/proxy/issuers/{issuer_id}/peer-benchmark",
                headers=self._headers,
            )
            r.raise_for_status()
            return r.json()

    def stage_call_doc_extraction(
        self, engagement_id: str, counterparties: str, raw_notes: str
    ) -> dict:
        with httpx.Client(timeout=15.0) as client:
            r = client.post(
                f"{self.base_url}/v1/staged-actions/doc-extraction/{engagement_id}",
                json={
                    "interaction_type": "MANAGEMENT_CALL",
                    "counterparties": counterparties,
                    "raw_notes": raw_notes,
                },
                headers=self._headers,
            )
            r.raise_for_status()
            return r.json()
