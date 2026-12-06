"""Capability catalog and the two new plan steps (spec agent-panel-code-mode AC-11 to AC-16; the sandbox lane is the
10 semantic primitives of agent-semantic-layer-ontology AC-60, AC-60b, AC-66)."""
from __future__ import annotations

from fastapi.testclient import TestClient
from typer.testing import CliRunner

from arp.api.main import app
from arp.cli import plan as plan_cli
from arp.orchestration.plan_api import steps
from arp.orchestration.plan_planner import SYSTEM, step_stubs

SANDBOX = ["aggregate_holdings", "describe_ontology", "query_facts", "query_operations", "query_stewardship",
           "query_theme_graph", "query_themes", "resolve_entities", "search_metrics", "traverse_relations"]
PLAN = ["document_discovery", "extraction", "identity_resolution",
        "report_render", "universe_build", "xbrl_facts"]


def test_route_orders_sandbox_then_plan():  # AC-66 (was AC-11, AC-12)
    resp = TestClient(app).get("/api/capabilities")
    assert resp.status_code == 200
    body = resp.json()
    assert [c["id"] for c in body] == SANDBOX + PLAN + ["query_transition_plan"]  # agent-turn-router AC-1
    assert all(c["lane"] == "sandbox" and c["effect"] == "read" and c["domain"] == "platform" for c in body[:10])
    assert all(c["lane"] == "plan" and c["effect"] == "run" for c in body[10:16])
    assert body[16]["lane"] == "router"
    ext = next(c for c in body if c["id"] == "extraction")
    assert ext["input_schema"]["required"] == ["universe_run_id", "schema_id"]
    facts = next(c for c in body if c["id"] == "query_facts")
    assert facts["input_schema"]["required"] == ["field_ids"]


def test_steps_are_the_plan_lane():
    assert sorted(steps()) == PLAN


def _check(tmp_path, script: str):
    path = tmp_path / "s.py"
    path.write_text(script)
    return CliRunner().invoke(plan_cli.plan_app, ["check", str(path)])


def test_check_refuses_a_sandbox_capability(tmp_path):  # AC-60 (was AC-13)
    result = _check(tmp_path, 'query_facts(field_ids=["x"])\n')
    assert result.exit_code == 1
    assert "line 1: call to query_facts not allowed" in result.stdout


def test_check_accepts_identity_resolution(tmp_path):  # AC-14
    result = _check(tmp_path, 'u = universe_build(taxonomy_id="t", source="s.csv")\n'
                              "identity_resolution(universe_run_id=u.run_id)\n")
    assert result.exit_code == 0
    assert result.stdout.strip() == "ok"


def test_check_refuses_unknown_step_argument(tmp_path):  # AC-15
    result = _check(tmp_path, 'identity_resolution(universe_run_id="r", foo=1)\n')
    assert result.exit_code == 1
    assert "line 1: identity_resolution: unexpected argument foo" in result.stdout


def test_planner_prompt_lists_the_plan_lane_only():  # AC-60b (was AC-16; the prompt draft_plan sends)
    system = SYSTEM.replace("{stubs}", step_stubs())
    assert "def identity_resolution(" in system and "def extraction(" in system
    assert not [cap for cap in SANDBOX if f"def {cap}(" in system]
    assert not [cap for cap in SANDBOX if f"def {cap}(" in SYSTEM]


def test_describe_ontology_capability_runs():  # its handler passed a removed neo4j_configured argument
    from arp.core.auth import Principal
    from arp.runtime.platform_capabilities import PLATFORM_CAPABILITIES

    cap = next(c for c in PLATFORM_CAPABILITIES if c.id == "describe_ontology")
    out = cap.handler(cap.input_model(), Principal(user_id="t", name="t", role="analyst"))
    assert out["ontology"]["entity_kinds"]
