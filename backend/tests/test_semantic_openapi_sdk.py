"""OpenAPI-driven Code Mode SDK and the sandbox secret at startup (spec agent-semantic-layer-ontology AC-28, AC-50)."""
from __future__ import annotations

import os
import subprocess
import sys
import types
from unittest import mock

from fastapi import FastAPI
from pydantic import BaseModel

from arp.api.routers import semantic
from arp.platform.semantic import openapi_sdk

THIRTEEN = ["/api/semantic/query/aggregate-holdings", "/api/semantic/query/companies", "/api/semantic/query/company-graph", "/api/semantic/query/describe-ontology", "/api/semantic/query/driver-impact",
        "/api/semantic/query/facts", "/api/semantic/query/ontology-context", "/api/semantic/query/operations", "/api/semantic/query/resolve-entities",
        "/api/semantic/query/search-metrics", "/api/semantic/query/search-sections", "/api/semantic/query/stewardship",
        "/api/semantic/query/stewardship-brief", "/api/semantic/query/stewardship-policy", "/api/semantic/query/theme-graph", "/api/semantic/query/themes",
        "/api/semantic/query/traverse-relations",
        "/api/semantic/query/valuation-figures", "/api/semantic/query/value-company", "/api/semantic/query/voice-ledger", "/api/semantic/query/votes"]
PAIRS = {"aggregate_holdings": "AggregateHoldings", "describe_ontology": "DescribeOntology", "driver_impact": "DriverImpact", "ontology_context": "OntologyContext", "query_companies": "QueryCompanies",
         "query_facts": "QueryFacts",
         "query_operations": "QueryOperations", "query_stewardship": "QueryStewardship",
         "query_stewardship_brief": "QueryStewardshipBrief",
         "query_stewardship_policy": "QueryStewardshipPolicy", "query_theme_graph": "QueryThemeGraph",
         "query_themes": "QueryThemes",
         "query_voice_ledger": "QueryVoiceLedger", "query_votes": "QueryVotes",
         "resolve_entities": "ResolveEntities", "search_metrics": "SearchMetrics", "search_sections": "SearchSections",
         "traverse_relations": "TraverseRelations", "valuation_figures": "ValuationFigures", "value_company": "ValueCompany", "query_company_graph": "CompanyGraph"}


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


def test_artifacts_cover_exactly_the_thirteen_agent_semantic_routes():  # AC-28, AC-19
    out = openapi_sdk.build_artifacts(_app().openapi())
    assert set(out) == {"allowed_paths", "am_sdk"}
    assert out["allowed_paths"] == THIRTEEN
    assert "/api/x" not in out["allowed_paths"] and "x_op" not in out["am_sdk"]


def test_the_app_registers_its_schema_and_the_catalog_matches_it():
    from arp.api.main import app
    from arp.platform.agent.catalog import catalog

    openapi_sdk.register_openapi(app.openapi)
    ops = [o["operation_id"] for o in openapi_sdk.operations(app.openapi())]
    assert ops == sorted(c.id for c in catalog() if c.lane == "sandbox")
    assert openapi_sdk.artifacts()["allowed_paths"] == THIRTEEN


def test_am_sdk_has_the_same_thirteen_operations_and_compiles(tmp_path):  # hardened-execution-sandbox AC-4
    out = openapi_sdk.build_artifacts(_app().openapi())
    path = tmp_path / "am_sdk.py"
    path.write_text(out["am_sdk"])
    assert subprocess.run([sys.executable, "-m", "py_compile", str(path)]).returncode == 0
    defs = sorted(line.split("(")[0][4:] for line in out["am_sdk"].splitlines() if line.startswith("def "))
    assert defs == sorted(PAIRS)
    for op, model in PAIRS.items():
        assert f"def {op}(args: '{model}Request | None' = None, /, **kwargs: Any) -> '{model}Response':" in out["am_sdk"]
    assert "x_op" not in out["am_sdk"]


def test_am_sdk_functions_call_the_bridge_with_dict_and_keyword_arguments():
    calls = []
    bridge = types.ModuleType("_bridge")
    bridge.invoke_op = lambda op_id, args: calls.append((op_id, args)) or {"ok": True}
    namespace: dict = {}
    with mock.patch.dict(sys.modules, {"_bridge": bridge}):
        exec(openapi_sdk.build_artifacts(_app().openapi())["am_sdk"], namespace)
    assert namespace["query_facts"]({"metric_ids": ["m"]}, as_of="2025") == {"ok": True}
    assert namespace["resolve_entities"](names=["x"]) == {"ok": True}
    assert calls == [("query_facts", {"metric_ids": ["m"], "as_of": "2025"}), ("resolve_entities", {"names": ["x"]})]


def test_py_type_names_refs_literals_and_optionals():
    refs: list[str] = []
    assert openapi_sdk.py_type({"$ref": "#/components/schemas/Foo"}, refs) == "Foo"
    assert refs == ["Foo"]
    assert openapi_sdk.py_type({"enum": ["a", "b"]}) == "Literal['a', 'b']"
    assert openapi_sdk.py_type({"anyOf": [{"type": "array", "items": {"type": "integer"}}, {"type": "null"}]}) == "list[int] | None"
    assert openapi_sdk.py_type({"type": "object", "additionalProperties": {"type": "number"}}) == "dict[str, float]"


def _start_api(env: dict) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", "uvicorn", "arp.api.main:app", "--port", "0"], env=env,
                          capture_output=True, text=True, timeout=120)


def test_local_auth_without_the_sandbox_secret_does_not_start(tmp_path):  # AC-50
    env = {k: v for k, v in os.environ.items() if k != "ARP_SANDBOX_SHARED_SECRET"}
    env.update(ARP_AUTH_MODE="local", ARP_USERS_FILE=str(tmp_path / "users.json"))
    res = _start_api(env)
    assert res.returncode != 0
    assert "ARP_SANDBOX_SHARED_SECRET must be set when ARP_AUTH_MODE=local" in res.stderr


def test_the_packaged_subset_builds_the_same_sdk_as_the_whole_schema():  # spec job-engine-completion slice 2
    import json

    from arp.api.main import app

    whole = openapi_sdk.build_artifacts(app.openapi())
    assert openapi_sdk.build_artifacts(json.loads(openapi_sdk.PACKAGED.read_text())) == whole
    assert openapi_sdk.PACKAGED.read_text() == json.dumps(openapi_sdk.agent_semantic_subset(app.openapi()), indent=1,
                                                         ensure_ascii=False) + "\n"


def test_a_process_that_never_imports_the_api_still_has_the_sdk():  # what `arp worker run` does for a code turn
    import subprocess
    import sys

    code = ("import sys\nfrom arp.runtime import job_handlers  # noqa: F401\nfrom arp.platform.semantic import openapi_sdk\n"
            "a = openapi_sdk.artifacts()\nassert 'arp.api.main' not in sys.modules\n"
            "print(len(a['allowed_paths']), 'def ' in a['am_sdk'])")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr[-800:]
    assert out.stdout.split() == [str(len(THIRTEEN)), "True"]
