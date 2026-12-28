"""ARP's reads for other agents: `POST /api/mcp` (spec agent-layer-parity)."""
from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from arp.agent.router import failed
from arp.api.auth import Principal, current_user
from arp.api.routers import mcp
from arp.platform.agent.catalog import catalog
from arp.runtime.container import wire

VERSION = "io.modelcontextprotocol/protocolVersion"
ANN = Principal(user_id="ann", name="Ann", role="viewer")


@pytest.fixture
def client():
    wire()
    app = FastAPI()
    app.include_router(mcp.router)
    app.dependency_overrides[current_user] = lambda: ANN
    return TestClient(app)


@pytest.fixture
def reads(monkeypatch):
    seen = []

    def run_read(call, context, floor, who):
        seen.append((call.capability, call.args, context, floor, who.user_id))
        return {"status": "done", "result": {"rows": [{"company": "BMW", "value": 153770}], "provenance": {"warnings": ["partial"]}}}

    monkeypatch.setattr(mcp, "run_read", run_read)
    return seen


def send(client, method, params=None, *, headers=None, version="2026-07-28"):
    params = {**(params or {}), "_meta": {VERSION: version}}
    sent = {"MCP-Protocol-Version": version, "Mcp-Method": method} | ({"Mcp-Name": params["name"]} if "name" in params else {}) | (headers or {})
    return client.post("/api/mcp", json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params}, headers=sent)


def before(client, method, params=None, headers=None):
    return client.post("/api/mcp", json={"jsonrpc": "2.0", "id": "a", "method": method, "params": params or {}}, headers=headers or {})


def test_an_agent_finds_the_reads_and_only_the_reads(client):
    found = send(client, "tools/list").json()["result"]
    effects = {c.id: c.effect for c in catalog()}
    names = [t["name"] for t in found["tools"]]
    assert names == sorted(names) and {effects[n] for n in names} == {"read"}
    assert {"query_companies", "aggregate_holdings", "query_votes"} <= set(names)
    assert (found["resultType"], found["cacheScope"]) == ("complete", "private")
    assert all(t["inputSchema"]["type"] == "object" and t["annotations"]["readOnlyHint"] for t in found["tools"])


def test_a_call_runs_as_the_signed_in_person(client, reads):
    result = send(client, "tools/call", {"name": "query_companies", "arguments": {"columns": [{"metric": "Revenue"}]}}).json()["result"]
    assert reads == [("query_companies", {"columns": [{"metric": "Revenue"}]}, {}, "accepted", "ann")]
    assert result["isError"] is False and result["structuredContent"]["rows"][0]["company"] == "BMW"
    assert "BMW" in result["content"][0]["text"] and "partial" in result["content"][0]["text"]


def test_a_read_that_fails_tells_the_calling_model_why(client, monkeypatch):
    monkeypatch.setattr(mcp, "run_read", lambda *_: failed("Which company do you mean? Siemens AG, Siemens Energy AG"))
    result = send(client, "tools/call", {"name": "query_facts"}).json()["result"]
    assert (result["isError"], result["content"][0]["text"][:13]) == (True, "Which company")


@pytest.mark.parametrize("name", ["nothing", "draft_plan", None])
def test_an_unknown_tool_is_an_error_of_the_protocol(client, reads, name):
    got = client.post("/api/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name}})
    assert (got.json()["error"]["code"], reads) == (-32602, [])


def test_a_client_that_opens_with_initialize_works_too(client, reads):
    opened = before(client, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {}}).json()["result"]
    assert (opened["protocolVersion"], opened["capabilities"]) == ("2025-06-18", {"tools": {}})
    assert before(client, "initialize", {"protocolVersion": "1999-01-01"}).json()["result"]["protocolVersion"] == "2025-11-25"
    noted = client.post("/api/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"})
    assert (noted.status_code, noted.content) == (202, b"")
    header = {"MCP-Protocol-Version": "2025-06-18"}
    assert "resultType" not in before(client, "tools/list", headers=header).json()["result"]
    assert before(client, "tools/call", {"name": "query_votes"}, header).json()["result"]["isError"] is False
    assert before(client, "ping").json() == {"jsonrpc": "2.0", "id": "a", "result": {}}


def test_a_client_can_ask_for_the_versions_first(client):
    found = send(client, "server/discover").json()["result"]
    assert found["supportedVersions"][0] == "2026-07-28" and found["capabilities"] == {"tools": {}}


def test_requests_that_break_the_protocol_are_refused(client):
    def told(res):
        return res.status_code, res.json()["error"]["code"]

    assert told(send(client, "tools/list", version="2031-01-01")) == (400, -32022)
    assert told(send(client, "tools/list", headers={"Mcp-Method": "tools/call"})) == (400, -32020)
    assert told(send(client, "tools/call", {"name": "query_votes"}, headers={"Mcp-Name": "query_facts"})) == (400, -32020)
    assert told(send(client, "resources/list")) == (404, -32601)
    assert told(client.post("/api/mcp", content=b"{")) == (400, -32700)
    assert told(client.post("/api/mcp", json=[{"jsonrpc": "2.0"}])) == (400, -32600)
    assert told(send(client, "tools/list", headers={"Origin": "https://elsewhere.test"})) == (403, -32600)
    assert client.get("/api/mcp").status_code == 405


def test_a_client_can_ask_for_published_values_only(client, reads):
    send(client, "tools/call", {"name": "query_facts", "arguments": {"trust_floor": "published"}})
    assert reads[0][3] == "published"
    wrong = send(client, "tools/call", {"name": "query_facts", "arguments": {"trust_floor": "any"}}).json()["result"]
    assert (wrong["isError"], len(reads)) == (True, 1)
