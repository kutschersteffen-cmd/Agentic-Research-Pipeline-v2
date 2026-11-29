"""OpenAPI-driven Code Mode SDK and the sandbox secret at startup (spec agent-semantic-layer-ontology AC-28, AC-50)."""
from __future__ import annotations

import os
import subprocess
import sys

from fastapi import FastAPI
from pydantic import BaseModel

from arp.api.routers import semantic
from arp.platform.semantic import openapi_sdk

NINE = ["/api/semantic/query/aggregate-holdings", "/api/semantic/query/describe-ontology",
        "/api/semantic/query/facts", "/api/semantic/query/operations", "/api/semantic/query/resolve-entities",
        "/api/semantic/query/search-metrics", "/api/semantic/query/stewardship", "/api/semantic/query/themes",
        "/api/semantic/query/traverse-relations"]
PAIRS = {"aggregate_holdings": "AggregateHoldings", "describe_ontology": "DescribeOntology", "query_facts": "QueryFacts",
         "query_operations": "QueryOperations", "query_stewardship": "QueryStewardship", "query_themes": "QueryThemes",
         "resolve_entities": "ResolveEntities", "search_metrics": "SearchMetrics",
         "traverse_relations": "TraverseRelations"}


class XIn(BaseModel):
    a: int


def _app() -> FastAPI:
    app = FastAPI()
    app.include_router(semantic.router)
    app.include_router(semantic.query_router)

    @app.post("/api/x", operation_id="x_op")
    def x(body: XIn) -> XIn:
        return body

    return app


def test_artifacts_cover_exactly_the_nine_agent_semantic_routes():  # AC-28
    out = openapi_sdk.build_artifacts(_app().openapi())
    assert set(out) == {"allowed_paths", "declarations"}
    assert out["allowed_paths"] == NINE
    for op, model in PAIRS.items():
        assert f"  {op}(args: {model}Request): Promise<{model}Response>;" in out["declarations"]
    assert "/api/x" not in out["allowed_paths"] and "x_op" not in out["declarations"]
    assert "/api/x" not in out["declarations"]


def test_declarations_declare_every_referenced_type_with_its_docs():
    text = openapi_sdk.build_artifacts(_app().openapi())["declarations"]
    for model in PAIRS.values():
        assert f"type {model}Request = " in text and f"type {model}Response = " in text
    assert "type ProvenanceEnvelope = {" in text  # reached through the responses
    assert '/** (default: "accepted") */' in text or '(default: "accepted")' in text  # trust_floor default


def test_the_app_registers_its_schema_and_the_catalog_matches_it():
    from arp.api.main import app
    from arp.orchestration.capabilities import CATALOG

    openapi_sdk.register_openapi(app.openapi)
    ops = [o["operation_id"] for o in openapi_sdk.operations(app.openapi())]
    assert ops == sorted(c.id for c in CATALOG if c.lane == "sandbox")
    assert openapi_sdk.artifacts()["allowed_paths"] == NINE


def test_ts_type_names_refs_and_records():
    refs: list[str] = []
    assert openapi_sdk.ts_type({"$ref": "#/components/schemas/Foo"}, refs) == "Foo"
    assert refs == ["Foo"]
    assert openapi_sdk.ts_type({"type": "object", "additionalProperties": {"type": "integer"}}) == "Record<string, number>"
    assert openapi_sdk.ts_type({"type": ["string", "null"]}) == "string | null"


def _start_api(env: dict) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", "uvicorn", "arp.api.main:app", "--port", "0"], env=env,
                          capture_output=True, text=True, timeout=120)


def test_local_auth_without_the_sandbox_secret_does_not_start(tmp_path):  # AC-50
    env = {k: v for k, v in os.environ.items() if k != "ARP_SANDBOX_SHARED_SECRET"}
    env.update(ARP_AUTH_MODE="local", ARP_USERS_FILE=str(tmp_path / "users.json"))
    res = _start_api(env)
    assert res.returncode != 0
    assert "ARP_SANDBOX_SHARED_SECRET must be set when ARP_AUTH_MODE=local" in res.stderr
