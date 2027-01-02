"""Postgres acceptance tests for 8-format deliverables, disclosure guard, chat board IDOR protection, CSV safety & UiBlocks."""
from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from arp.agent.answer_export import DisclosureBlockedError
from arp.agent.answer_files import render_answer
from arp.agent.deliverables import LensControl, UiBlock, build_ui_blocks, render_turn_csv
from arp.api.auth import current_user
from arp.api.main import app
from arp.config import get_settings
from arp.core.auth import Principal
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


def test_turn_deliverables_all_formats_csv_safety_and_disclosure_guard(client):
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
        resp = client.post(f"/api/agent/turns/deliverable/{fmt}", json=payload)
        assert resp.status_code == 200, f"{fmt} failed: {resp.text}"
        assert expected_ct in resp.headers["content-type"]
        assert resp.headers.get("x-content-type-options") == "nosniff"
        if fmt == "html":
            assert resp.headers.get("content-security-policy") == "sandbox"
        assert len(resp.content) > 20

    # Legacy 4-format endpoint keeps rejecting csv with 422
    assert client.post("/api/agent/turns/export/csv", json=payload).status_code == 422

    # CSV formula injection neutralization & empty rows guard
    evil_csv = render_turn_csv({
        "question": "Q",
        "result": {"rows": [{"company": "=cmd|' /C calc'!A0", "note": "+SUM(A1:A2)"}]},
    }).decode("utf-8")
    assert "'=cmd|" in evil_csv and "'+SUM(" in evil_csv
    empty_csv = render_turn_csv({"question": "Q", "result": {"rows": []}}).decode("utf-8")
    assert "metric,value" in empty_csv

    # Deterministic Tier-1 UiBlock derivation
    ui_blocks = build_ui_blocks(payload)
    assert any(b.kind == "data_table" for b in ui_blocks)

    blocked = {**payload, "narrative": "We are acting in concert with peer investors to force management."}
    with pytest.raises(DisclosureBlockedError):
        render_answer("md", blocked)
    assert client.post("/api/agent/turns/deliverable/md", json=blocked).status_code == 422


def test_chat_thread_board_crud_export_disclosure_and_idor_protection(client, pg):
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
    for fmt in ("md", "html", "json"):
        r_exp = client.post(f"/api/agent/boards/chat/{thr}/export/{fmt}")
        assert r_exp.status_code == 200, f"{fmt}: {r_exp.text}"
        assert r_exp.headers.get("x-content-type-options") == "nosniff"
        if fmt == "html":
            assert r_exp.headers.get("content-security-policy") == "sandbox"
        assert "Key Finding" in r_exp.text

    # Cross-user IDOR check: another user gets 404 on chat board & export
    prev_override = app.dependency_overrides.get(current_user)
    app.dependency_overrides[current_user] = lambda: Principal(user_id="other-user", name="Other", role="analyst", auth_mode="oidc")
    try:
        assert client.get(f"/api/agent/boards/chat/{thr}").status_code == 404
        assert client.post(f"/api/agent/boards/chat/{thr}/export/md").status_code == 404
    finally:
        if prev_override is None:
            app.dependency_overrides.pop(current_user, None)
        else:
            app.dependency_overrides[current_user] = prev_override

    # Disclosure guard blocks board exports containing prohibited phrases (422)
    r_bad = client.post(f"/api/agent/boards/chat/{thr}/blocks", json={
        "kind": "note", "title": "Bad", "source": "We are acting in concert with peer investors.",
    })
    assert r_bad.status_code == 201
    assert client.post(f"/api/agent/boards/chat/{thr}/export/md").status_code == 422
    assert client.post(f"/api/agent/boards/chat/{thr}/export/html").status_code == 422
    assert client.post(f"/api/agent/boards/chat/{thr}/export/json").status_code == 422

    block = UiBlock(
        block_id="b1", tier=2, kind="interactive_lens", title="Carbon Price Sensitivity",
        controls=[LensControl(key="carbon_price", label="Carbon price (EUR/t)", control_type="slider", default=80, min_value=20, max_value=200, step=10)],
    )
    assert block.tier == 2


def test_presentation_sources_and_board_block_exporters(client, pg):
    from arp.agent.deliverables import build_ui_blocks, render_board_md, render_turn_md
    from arp.agent.presentation.sources import SourceNotFound, load_source
    from arp.agent_board.store import BoardStore

    me = client.get("/api/me").json()["user_id"]
    thr = f"thr_{uuid.uuid4().hex[:8]}"
    tid = f"turn_{uuid.uuid4().hex[:8]}"
    turn_payload = {
        "turn_id": tid,
        "question": "EU Utilities Summary",
        "narrative": "Grid capex increased.",
        "result": {
            "summary": {"total_capex_eur_bn": 42.5, "companies": 3},
            "rows": [{"company": "RWE", "capex": 18.0}],
            "provenance": {"trust_floor": "accepted", "warnings": ["1 proxy figure"]},
        },
    }
    with Session(get_engine(pg)) as s, s.begin():
        s.add(AgentThreadModel(thread_id=thr, asked_by=me))
        s.add(AgentTurnModel(turn_id=tid, thread_id=thr, seq=0, asked_by=me, body=turn_payload))

    # BoardStore chat thread_data owner enforcement
    store = BoardStore(pg)
    assert len(store.thread_data("chat", thr, owner=me)["turns"]) == 1
    assert store.thread_data("chat", thr, owner="someone-else")["turns"] == []

    # Presentation sources: turn, thread, board (with cross-user IDOR refusal)
    assert load_source("turn", tid, pg, owner=me).answer == "Grid capex increased."
    assert load_source("thread", thr, pg, owner=me).answer == "Grid capex increased."
    assert load_source("board", f"chat:{thr}", pg, owner=me).kind == "board"
    with pytest.raises(SourceNotFound):
        load_source("turn", tid, pg, owner="someone-else")
    with pytest.raises(SourceNotFound):
        load_source("thread", thr, pg, owner="someone-else")
    with pytest.raises(SourceNotFound):
        load_source("board", f"chat:{thr}", pg, owner="someone-else")

    # Board markdown exporter covers table, diagram, chart, tiles, checklist
    blocks = [
        {"kind": "note", "title": "Summary", "source": "Key thesis"},
        {"kind": "table", "title": "Peer Table", "source": {"columns": ["Co", "Capex"], "rows": [["RWE", 18]]}},
        {"kind": "diagram", "title": "Flow", "source": "flowchart LR\nA-->B"},
        {"kind": "chart", "title": "Chart", "source": {"spec": {"mark": "bar"}}},
        {"kind": "tiles", "title": "KPIs", "source": {"tiles": [{"label": "Capex", "value": "42.5"}]}},
        {"kind": "checklist", "title": "Next", "source": {"items": [{"text": "Review", "done": True}]}},
    ]
    md = render_board_md("chat", thr, blocks).decode("utf-8")
    assert "Peer Table" in md and "```mermaid" in md and "- [x] Review" in md and "Capex" in md

    # Turn markdown + UiBlocks with figures & provenance warnings
    turn_md = render_turn_md(turn_payload).decode("utf-8")
    assert "Key Figures" in turn_md and "1 proxy figure" in turn_md
    ui = build_ui_blocks(turn_payload)
    assert {b.kind for b in ui} >= {"kpi_grid", "data_table"}

