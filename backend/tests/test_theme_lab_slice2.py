"""Theme Lab Slice 2 tests: workspace optimistic locking (AC-1, AC-21), authority discovery (AC-27),
and ThemeGraph batch synthesis with SHACL validation (AC-28)."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from arp.api.routers import rd_lab_workspace
from arp.domains.rd_lab.theme_graph_models import EdgeIn, NodeIn, Proposer, Source
from arp.domains.rd_lab.workspace_store import (
    ThemeWorkspaceStore,
    ThemeWorkspaceUpdate,
    WorkspaceConflictError,
)
from arp.platform.llm.base import LLMUsage
from arp.runtime.schedulers import get_web_search_client
from arp.schemas.taxonomy import DerivationMethod, Taxonomy, TaxonomyStatus
from arp.schemas.taxonomy_sources import SourceCandidate, SourceCandidateType
from arp.schemas.thematic import ThemeDefinition


class _MemoryRepo:
    def __init__(self) -> None:
        self._docs: dict[str, dict] = {}

    def get(self, doc_key: str) -> dict | None:
        raw = self._docs.get(doc_key)
        return dict(raw) if raw is not None else None

    def update(self, doc_key: str, updater) -> dict:
        current = self.get(doc_key)
        updated = dict(updater(current))
        self._docs[doc_key] = updated
        return dict(updated)


class _StubSearchClient:
    async def search(self, query: str, max_results: int = 5):
        return [
            SimpleNamespace(
                title="IEA Global Hydrogen Review",
                url="https://www.iea.org/reports/global-hydrogen-review",
                snippet=f"Authoritative taxonomy for {query}.",
            )
        ]


def _make_taxonomy(status: TaxonomyStatus = TaxonomyStatus.DRAFT) -> Taxonomy:
    return Taxonomy(
        taxonomy_id="tax_h2",
        name="Clean Hydrogen",
        version=1,
        status=status,
        derivation_method=DerivationMethod.MANUAL,
        theme=ThemeDefinition(name="Clean Hydrogen", description="Electrolyser value chain", activities=[]),
    )


def _node_in(kind: str = "ProductTechnology", name: str = "PEM Stack") -> NodeIn:
    return NodeIn(
        kind=kind,  # type: ignore[arg-type]
        name=name,
        definition="Polymer electrolyte membrane electrolyser stack.",
        sources=[Source(title="IEA Hydrogen Review", quote="PEM stacks operate at high current density.")],
        proposer=Proposer(kind="model", id="synthesizer"),
        methodology_version="v1",
    )


def _edge_in(src: str = "tgn_a", dst: str = "tgn_b") -> EdgeIn:
    return EdgeIn(
        relation="USED_IN",
        from_node_id=src,
        to_node_id=dst,
        sources=[Source(title="IEA Hydrogen Review", quote="PEM stacks are used in green hydrogen.")],
        proposer=Proposer(kind="model", id="synthesizer"),
        methodology_version="v1",
    )


def test_workspace_store_defaults_saves_and_enforces_optimistic_lock():
    store = ThemeWorkspaceStore(_MemoryRepo())
    initial = store.get("tax_h2")
    assert initial.taxonomy_id == "tax_h2"
    assert initial.version == 0
    assert initial.graph_enabled is True
    assert initial.depth == 2

    saved_v1 = store.save(
        "tax_h2",
        ThemeWorkspaceUpdate(
            expected_version=0,
            sources=["IEA", "EU Taxonomy"],
            roles=["Core", "Upstream"],
            depth=3,
            descoped_activity_ids=["act_grey_h2"],
            regions_excluded=["LATAM"],
            sectors_excluded=["Tobacco"],
            market_cap_min_usd_m=250.0,
            market_cap_max_usd_m=50000.0,
            inclusion_rules=["PEM electrolyser OEM"],
            exclusion_rules=["Merchant power utility"],
        ),
        updated_by="analyst_1",
    )
    assert saved_v1.version == 1
    assert saved_v1.updated_by == "analyst_1"
    assert saved_v1.descoped_activity_ids == ["act_grey_h2"]
    assert saved_v1.market_cap_min_usd_m == 250.0

    # Stale expected_version must raise WorkspaceConflictError (AC-21) without mutating stored version.
    with pytest.raises(WorkspaceConflictError) as exc_info:
        store.save("tax_h2", ThemeWorkspaceUpdate(expected_version=0, depth=1), updated_by="analyst_2")
    assert exc_info.value.expected_version == 0
    assert exc_info.value.actual_version == 1
    assert store.get("tax_h2").version == 1
    assert store.get("tax_h2").depth == 3

    saved_v2 = store.save("tax_h2", ThemeWorkspaceUpdate(expected_version=1, depth=1), updated_by="analyst_2")
    assert saved_v2.version == 2
    assert saved_v2.depth == 1


def test_workspace_rejects_inverted_market_cap_bounds():
    with pytest.raises(ValidationError, match="market_cap_min_usd_m"):
        ThemeWorkspaceUpdate(expected_version=0, market_cap_min_usd_m=500.0, market_cap_max_usd_m=100.0)


def test_the_router_discovers_and_ranks_sources(monkeypatch):
    app = FastAPI()
    app.include_router(rd_lab_workspace.router)
    app.dependency_overrides[get_web_search_client] = lambda: _StubSearchClient()

    client = TestClient(app)

    r_disc = client.post("/api/rd-lab/authority-sources/discover", json={"theme_name": "Clean Hydrogen", "max_candidates": 5})
    assert r_disc.status_code == 200
    body = r_disc.json()
    assert body["ranked"] is False
    assert len(body["candidates"]) == 1
    assert body["candidates"][0]["name"] == "IEA Global Hydrogen Review"

    async def fake_rank(_theme, cands, _llm):
        ranked = [c.model_copy(update={"authority_score": 0.95, "authority_reasoning": "Official IEA report."}) for c in cands]
        return ranked, LLMUsage()

    monkeypatch.setattr(rd_lab_workspace, "rank_authority_sources", fake_rank)
    monkeypatch.setattr(rd_lab_workspace, "get_llm_client", lambda: MagicMock())
    r_ranked = client.post(
        "/api/rd-lab/authority-sources/discover",
        json={"theme_name": "Clean Hydrogen", "max_candidates": 5, "rank": True},
    )
    assert r_ranked.status_code == 200
    assert r_ranked.json()["ranked"] is True
    assert r_ranked.json()["candidates"][0]["authority_score"] == 0.95


def test_source_candidate_model_smoke():
    c = SourceCandidate(source_type=SourceCandidateType.AUTHORITY, name="EU Taxonomy", url="https://ec.europa.eu")
    assert c.name == "EU Taxonomy"


def test_workspace_persists_proposal_d_fields():
    store = ThemeWorkspaceStore(_MemoryRepo())
    saved = store.save(
        "tax_pd",
        ThemeWorkspaceUpdate(
            expected_version=0,
            reuse_cached_filings=False,
            thesis_text="Green hydrogen value-chain focus.",
            authority_sources=[{"id": "auth_1", "title": "EU Taxonomy", "selected": True}],
            schema_config={"status": "Released", "funnelParams": {"k1": 50}},
            scope_overrides={"co_nel": "in"},
            research_state={"selectedIds": ["Q1", "Q5"], "mwScale": 2000},
        ),
        updated_by="analyst_pd",
    )
    assert saved.reuse_cached_filings is False
    assert saved.thesis_text == "Green hydrogen value-chain focus."
    assert saved.authority_sources[0]["id"] == "auth_1"
    assert saved.schema_config["status"] == "Released"
    assert saved.scope_overrides == {"co_nel": "in"}
    assert saved.research_state["mwScale"] == 2000
