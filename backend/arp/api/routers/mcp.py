"""ARP's reads for other agents over MCP (Model Context Protocol, spec agent-layer-parity). An agent signs in with a
person's token and sees what that person sees; it can read, never change a record. One stateless endpoint serves the
current protocol revision and, for clients that still open with `initialize`, the ones before it."""
from __future__ import annotations

import json
from typing import Any, get_args

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, Response

from arp import __version__
from arp.agent.loop import shown
from arp.agent.router import ReadCall, reads, run_read
from arp.api.auth import Principal, current_user
from arp.api.deps import settings_dep
from arp.config import Settings
from arp.platform.semantic.query_engine import TrustFloor

router = APIRouter(prefix="/api/mcp", tags=["mcp"])

CURRENT = "2026-07-28"
WITH_HANDSHAKE = ("2025-11-25", "2025-06-18", "2025-03-26")  # newest first
META = "io.modelcontextprotocol/"
SERVER = {"name": "arp", "title": "ARP", "version": __version__}
INSTRUCTIONS = ("Read-only access to ARP's stored company figures, portfolio holdings, votes, engagements, themes and reports. Companies, "
                "portfolios and metrics can be given by name. Every result carries its provenance. A value that is not stored is missing "
                "from the result: do not estimate it.")
TOOLS_FRESH_MS = 3_600_000
TRUST_FLOOR = "accepted"  # as a question in the chat, unless the client asks for another one
PARSE_ERROR, INVALID_REQUEST, METHOD_NOT_FOUND, INVALID_PARAMS = -32700, -32600, -32601, -32602
HEADER_MISMATCH, UNSUPPORTED_VERSION = -32020, -32022


class RpcError(Exception):
    def __init__(self, code: int, message: str, *, status: int = 200, data: Any = None) -> None:
        super().__init__(message)
        self.code, self.status, self.data = code, status, data


def _tools() -> list[dict[str, Any]]:
    return [{"name": c.id, "description": c.summary, "inputSchema": c.input_model.model_json_schema(),
             "annotations": {"readOnlyHint": True, "openWorldHint": False}}
            for c in sorted(reads(), key=lambda c: c.id)]


def _call(params: dict[str, Any], who: Principal) -> dict[str, Any]:
    """A read that fails is a result the calling model can act on; only an unknown tool is an error of the protocol."""
    name, args = params.get("name"), params.get("arguments") or {}
    if not any(c.id == name for c in reads()):
        raise RpcError(INVALID_PARAMS, f"Unknown tool: {name}")
    if not isinstance(args, dict):
        raise RpcError(INVALID_PARAMS, "arguments must be an object")
    floor = args.get("trust_floor", TRUST_FLOOR)
    if floor not in get_args(TrustFloor):
        return {"content": [{"type": "text", "text": f"trust_floor is one of {', '.join(get_args(TrustFloor))}"}], "isError": True}
    outcome = run_read(ReadCall(capability=name, args=args), {}, floor, who)
    if outcome["status"] != "done":
        return {"content": [{"type": "text", "text": outcome["error"]}], "isError": True}
    result = outcome["result"]
    return {"content": [{"type": "text", "text": shown(result)}], "structuredContent": result, "isError": False}


def _initialize(params: dict[str, Any]) -> dict[str, Any]:
    asked = params.get("protocolVersion")
    return {"protocolVersion": asked if asked in WITH_HANDSHAKE else WITH_HANDSHAKE[0], "capabilities": {"tools": {}},
            "serverInfo": SERVER, "instructions": INSTRUCTIONS}


def _result(method: str, params: dict[str, Any], who: Principal, *, current: bool) -> dict[str, Any]:
    fresh = {"ttlMs": TOOLS_FRESH_MS, "cacheScope": "private"} if current else {}
    if method == "tools/list":
        return {"tools": _tools(), **fresh}
    if method == "tools/call":
        return _call(params, who)
    if current and method == "server/discover":
        return {"supportedVersions": [CURRENT, *WITH_HANDSHAKE], "capabilities": {"tools": {}}, "instructions": INSTRUCTIONS, **fresh}
    if not current and method == "initialize":
        return _initialize(params)
    if not current and method == "ping":
        return {}
    raise RpcError(METHOD_NOT_FOUND, f"Method not found: {method}", status=404 if current else 200)


def _speaks_current(request: Request, method: str, params: dict[str, Any]) -> bool:
    """Whether the request follows the current revision, which names its version in the body and mirrors it in headers."""
    meta = params.get("_meta")
    said = meta.get(f"{META}protocolVersion") if isinstance(meta, dict) else None
    header = request.headers.get("MCP-Protocol-Version")
    if said is None and (header is None or header in WITH_HANDSHAKE):
        return False
    if said is not None and header != said:
        raise RpcError(HEADER_MISMATCH, "The MCP-Protocol-Version header and the request body differ", status=400)
    if (said or header) != CURRENT:
        raise RpcError(UNSUPPORTED_VERSION, "Unsupported protocol version", status=400,
                       data={"supported": [CURRENT, *WITH_HANDSHAKE], "requested": said or header})
    mirrored = {"Mcp-Method": method} | ({"Mcp-Name": params.get("name")} if method == "tools/call" else {})
    for name, value in mirrored.items():
        if request.headers.get(name) != value:
            raise RpcError(HEADER_MISMATCH, f"The {name} header and the request body differ", status=400)
    if said is None:
        raise RpcError(INVALID_PARAMS, f"_meta needs {META}protocolVersion", status=400)
    return True


def _refused(exc: RpcError, request_id: Any = None) -> JSONResponse:
    error = {"code": exc.code, "message": str(exc)} | ({"data": exc.data} if exc.data else {})
    return JSONResponse({"jsonrpc": "2.0", "id": request_id, "error": error}, status_code=exc.status)


async def _message(request: Request) -> dict[str, Any]:
    try:
        body = json.loads(await request.body())
    except ValueError as exc:
        raise RpcError(PARSE_ERROR, "The body is not JSON", status=400) from exc
    if not isinstance(body, dict) or body.get("jsonrpc") != "2.0" or not isinstance(body.get("method"), str) \
            or not isinstance(body.get("params", {}), dict):
        raise RpcError(INVALID_REQUEST, "Send one JSON-RPC 2.0 request", status=400)
    return body


@router.post("", response_model=None)
async def mcp(request: Request, who: Principal = Depends(current_user), settings: Settings = Depends(settings_dep)) -> Response:
    """One JSON-RPC message: `tools/list` and `tools/call` over ARP's read capabilities, as the signed-in person."""
    origin = request.headers.get("Origin")
    if origin is not None and origin not in settings.allowed_origins and "*" not in settings.allowed_origins:
        return _refused(RpcError(INVALID_REQUEST, "This origin is not allowed", status=403))
    request_id = None
    try:
        body = await _message(request)
        request_id, method, params = body.get("id"), body["method"], body.get("params") or {}
        if "id" not in body:  # a notification: nothing here waits for one
            return Response(status_code=202)
        current = _speaks_current(request, method, params)
        result = await run_in_threadpool(_result, method, params, who, current=current)
    except RpcError as exc:
        return _refused(exc, request_id)
    if current:
        result = {"resultType": "complete", **result, "_meta": {f"{META}serverInfo": SERVER}}
    return JSONResponse({"jsonrpc": "2.0", "id": request_id, "result": result})
