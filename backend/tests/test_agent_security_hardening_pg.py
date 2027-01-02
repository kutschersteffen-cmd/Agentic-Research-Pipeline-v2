"""Postgres acceptance tests for security, MNPI, wall_id, sandbox audit ledger & fail-closed secret."""
from __future__ import annotations

import subprocess
import uuid

import pytest
from fastapi.testclient import TestClient

from arp.agent import sandbox
from arp.api.main import app
from arp.config import get_settings
from arp.core.auth import Principal
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.models import Company
from arp.db.session import transaction
from arp.platform.semantic import registry
from arp.platform.semantic.actions import ActionForbiddenError, ActionKind, ActionProposal, propose_action
from arp.platform.semantic.ontology import EntityKind
from arp.platform.semantic.ports import StoredFact
from arp.platform.semantic.query_engine import _Picked
from arp.runtime.container import wire


@pytest.fixture
def client(monkeypatch, pg):
    monkeypatch.setenv("ARP_POSTGRES_DSN", pg)
    monkeypatch.setenv("ARP_AUTH_MODE", "dev")
    get_settings.cache_clear()
    wire()
    yield TestClient(app)
    get_settings.cache_clear()


def test_mnpi_blocks_company_target_even_without_explicit_company_id(client, pg):
    cid = uuid.uuid4()
    with transaction(pg) as s:
        s.add(Company(id=cid, name="Restricted Issuer Corp", is_restricted=True))
    store = registry.get("ActionStore")
    req = ActionProposal(
        action_kind=ActionKind.PROPOSE_FACT_CORRECTION,
        target_entity_kind=EntityKind.COMPANY,
        target_entity_id=str(cid),
        company_id=None,
        rationale="Attempt edit on restricted company without company_id field",
    )
    analyst = Principal(user_id="analyst1", name="Analyst One", role="analyst")
    with pytest.raises(ActionForbiddenError, match="MNPI"):
        propose_action(store, req, analyst)


def test_wall_id_filters_cross_wall_facts():
    facts = [
        StoredFact(company_uuid="c1", field_id="rev", period_end="2025-12-31", basis="", tier="published", value=100, source="s1", source_slug="s1", wall_id="public"),
        StoredFact(company_uuid="c2", field_id="rev", period_end="2025-12-31", basis="", tier="published", value=200, source="s1", source_slug="s1", wall_id="private_ib"),
    ]
    principal = Principal(user_id="u1", name="User One", role="analyst", wall_id="public")
    picked = _Picked(facts, "accepted", principal)
    assert len(picked.rows) == 1
    assert picked.rows[0][0].company_uuid == "c1"
    env = picked.envelope("accepted", None, missing_count=0)
    assert any("wall_id" in w for w in env.warnings)


def test_sandbox_release_archives_immutable_ledger_before_prune(client, pg):
    principal = Principal(user_id="auditor", name="Auditor", role="analyst")
    tok1 = sandbox.mint_token(["query_facts"], principal)
    released = sandbox.release(tok1)
    assert released is not None
    sandbox.mint_token(["query_facts"], principal)
    archived = JsonDocumentRepo(pg, "sandbox_audit_ledger").get(released.key)
    assert archived is not None
    assert archived["capabilities"] == ["query_facts"]


def test_sandbox_server_secret_fails_closed():
    res = subprocess.run(
        ["node", "-e", "import('./sandbox/server.mjs').then(m => { if (m.secretMatches('x', '', true)) process.exit(1); })"],
        capture_output=True, text=True, check=False,
    )
    assert res.returncode == 0, res.stderr
