"""Postgres acceptance tests for 8-format turn export, disclosure guard, chat boards & UiBlock contracts."""
from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from arp.agent.answer_export import DisclosureBlockedError
from arp.agent.answer_files import render_answer
from arp.agent.deliverables import LensControl, UiBlock
from arp.api.main import app
from arp.config import get_settings
from arp.db.agent_models import AgentThreadModel, AgentTurnModel
from arp.db.engine import get_engine
from arp.runtime.container import wire


@pytest.fixture
def client(monkeypatch, pg):
    monkeypatch.setenv("ARP_POSTGRES_DSN", pg)
    monkeypatch.setenv("ARP_AUTH_MODE", "dev")
    get_settings.cache_clear()
    wire()
    yield TestClient(app)
    get_settings.cache_clear()


def test_turn_exports_all_formats_and_enforces_disclosure_guard(client):
    payload = {
        "question": "Compare Scope 1 emissions for RWE and EnBW",
        "narrative": "RWE reported 52 MtCO2e while EnBW reported 14 MtCO2e.",
        "result": {"rows": [{"company": "RWE", "scope1_mt": 52}, {"company": "EnBW", "scope1_mt": 14}]},
    }
    for fmt, expected_ct in (
        ("md", "text/markdown"),
        ("html", "text/html"),
        ("csv", "text/csv"),
        ("json", "application/json"),
        ("docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
        ("xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
        ("pptx", "application/vnd.openxmlformats-officedocument.presentationml.presentation"),
    ):
        resp = client.post(f"/api/agent/turns/export/{fmt}", json=payload)
        assert resp.status_code == 200, f"{fmt} failed: {resp.text}"
        assert expected_ct in resp.headers["content-type"]
        assert len(resp.content) > 20

    blocked = {**payload, "narrative": "We are acting in concert with peer investors to force management."}
    with pytest.raises(DisclosureBlockedError):
        render_answer("md", blocked)


def test_chat_thread_board_crud_and_export(client, pg):
    me = client.get("/api/me").json()["user_id"]
    thr = f"thr_{uuid.uuid4().hex[:8]}"
    tid = f"turn_{uuid.uuid4().hex[:8]}"
    with Session(get_engine(pg)) as s, s.begin():
        s.add(AgentThreadModel(thread_id=thr, asked_by=me))
        s.add(AgentTurnModel(turn_id=tid, thread_id=thr, seq=0, asked_by=me, body={"turn_id": tid, "question": "Q", "narrative": "A"}))

    r_get = client.get(f"/api/agent/boards/chat/{thr}")
    assert r_get.status_code == 200
    r_add = client.post(f"/api/agent/boards/chat/{thr}/blocks", json={
        "kind": "note", "title": "Key Finding", "source": "Hydrogen capex rose 18%.",
    })
    assert r_add.status_code == 201, r_add.text
    r_exp = client.post(f"/api/agent/boards/chat/{thr}/export/md")
    assert r_exp.status_code == 200
    assert "Key Finding" in r_exp.text and "Hydrogen capex rose 18%." in r_exp.text

    block = UiBlock(
        block_id="b1", tier=2, kind="interactive_lens", title="Carbon Price Sensitivity",
        controls=[LensControl(key="carbon_price", label="Carbon price (EUR/t)", control_type="slider", default=80, min_value=20, max_value=200, step=10)],
    )
    assert block.tier == 2
