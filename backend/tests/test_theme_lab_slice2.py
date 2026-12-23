"""Theme Lab Slice 2 tests: workspace optimistic locking (AC-1, AC-21), authority discovery (AC-27),
and ThemeGraph batch synthesis with SHACL validation (AC-28)."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from arp.api.auth import Principal, current_user
from arp.api.deps import get_taxonomy_store
from arp.api.routers import rd_lab_workspace
from arp.domains.rd_lab import theme_graph_synthesize as synth_mod
from arp.domains.rd_lab.theme_graph import Conflict, Invalid
from arp.domains.rd_lab.theme_graph_check import CheckResult
from arp.domains.rd_lab.theme_graph_models import EdgeIn, NodeIn, Proposer, Source
from arp.domains.rd_lab.theme_graph_turtle import MissingExtra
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


def test_workspace_router_returns_409_on_conflict_and_discovers_sources(monkeypatch):
    store = ThemeWorkspaceStore(_MemoryRepo())
    app = FastAPI()
    app.include_router(rd_lab_workspace.router)
    app.dependency_overrides[rd_lab_workspace.get_workspace_store] = lambda: store
    app.dependency_overrides[get_taxonomy_store] = lambda: SimpleNamespace(get=lambda *_: None)
    app.dependency_overrides[current_user] = lambda: Principal(user_id="u_analyst", name="Analyst", role="analyst")
    app.dependency_overrides[get_web_search_client] = lambda: _StubSearchClient()

    client = TestClient(app)

    r0 = client.get("/api/rd-lab/workspaces/tax_h2")
    assert r0.status_code == 200
    assert r0.json()["version"] == 0

    r1 = client.put("/api/rd-lab/workspaces/tax_h2", json={"expected_version": 0, "sources": ["IEA"], "depth": 3})
    assert r1.status_code == 200
    assert r1.json()["version"] == 1
    assert r1.json()["sources"] == ["IEA"]

    r_conflict = client.put("/api/rd-lab/workspaces/tax_h2", json={"expected_version": 0, "depth": 1})
    assert r_conflict.status_code == 409
    assert "expected version 0, current version 1" in r_conflict.json()["detail"]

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


def test_synthesize_graph_proposes_nodes_skips_duplicate_edges_and_runs_shacl(monkeypatch):
    @contextmanager
    def fake_tx():
        yield object()

    now = datetime.now(UTC)

    def fake_insert_node(_session, _tax, body: NodeIn):
        return SimpleNamespace(
            node_id="tgn_new",
            kind=body.kind,
            name=body.name,
            definition=body.definition,
            synonyms=body.synonyms,
            abbreviations=body.abbreviations,
            translations=body.translations,
            industry_codes=[c.model_dump() for c in body.industry_codes],
            external_ids=[e.model_dump() for e in body.external_ids],
            activity_id=body.activity_id,
            sources=[s.model_dump() for s in body.sources],
            status="proposed",
            proposer=body.proposer.model_dump(),
            proposed_at=now,
            reviewed_by=None,
            reviewed_at=None,
            review_reason=None,
            methodology_version=body.methodology_version,
            effective_from=body.effective_from,
            effective_to=body.effective_to,
        )

    edge_calls = 0

    def fake_insert_edge(_session, _tax, body: EdgeIn):
        nonlocal edge_calls
        edge_calls += 1
        if edge_calls == 2:
            raise Conflict("edge exists")
        return SimpleNamespace(
            edge_id="tge_new",
            relation=body.relation,
            from_node_id=body.from_node_id,
            to_node_id=body.to_node_id,
            specificity=body.specificity,
            dependency=body.dependency,
            substitutability=body.substitutability,
            geography=body.geography,
            sources=[s.model_dump() for s in body.sources],
            status="proposed",
            proposer=body.proposer.model_dump(),
            proposed_at=now,
            reviewed_by=None,
            reviewed_at=None,
            review_reason=None,
            methodology_version=body.methodology_version,
            effective_from=body.effective_from,
            effective_to=body.effective_to,
        )

    monkeypatch.setattr(synth_mod, "transaction", fake_tx)
    monkeypatch.setattr(synth_mod, "require_graph", lambda _s, _t: None)
    monkeypatch.setattr(synth_mod, "insert_node", fake_insert_node)
    monkeypatch.setattr(synth_mod, "insert_edge", fake_insert_edge)
    monkeypatch.setattr(synth_mod, "check_graph", lambda _t: CheckResult(["checked 2 nodes, 1 edges; violations: 0; warnings: 0"], 0))

    req = synth_mod.SynthesizeRequest(nodes=[_node_in()], edges=[_edge_in(), _edge_in("tgn_a", "tgn_dup")])
    result = synth_mod.synthesize_graph(_make_taxonomy(), req)
    assert len(result.created_nodes) == 1
    assert result.created_nodes[0].status == "proposed"
    assert len(result.created_edges) == 1
    assert result.skipped_edges == ["tgn_a->USED_IN->tgn_dup"]
    assert result.shacl_violations == 0
    assert result.shacl_skipped_reason is None

    # Missing rdf extra degrades cleanly without failing synthesis
    monkeypatch.setattr(synth_mod, "check_graph", lambda _t: (_ for _ in ()).throw(MissingExtra("install arp[rdf]")))
    edge_calls = 0
    result_no_rdf = synth_mod.synthesize_graph(_make_taxonomy(), synth_mod.SynthesizeRequest(nodes=[_node_in()]))
    assert result_no_rdf.shacl_skipped_reason == "install arp[rdf]"


def test_synthesize_graph_rejects_ratified_taxonomy_and_theme_nodes(monkeypatch):
    with pytest.raises(Conflict, match="ratified"):
        synth_mod.synthesize_graph(_make_taxonomy(TaxonomyStatus.RATIFIED), synth_mod.SynthesizeRequest(nodes=[_node_in()]))

    @contextmanager
    def fake_tx():
        yield object()

    monkeypatch.setattr(synth_mod, "transaction", fake_tx)
    monkeypatch.setattr(synth_mod, "require_graph", lambda _s, _t: None)
    with pytest.raises(Invalid, match="theme node"):
        synth_mod.synthesize_graph(_make_taxonomy(), synth_mod.SynthesizeRequest(nodes=[_node_in(kind="Theme")]))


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

