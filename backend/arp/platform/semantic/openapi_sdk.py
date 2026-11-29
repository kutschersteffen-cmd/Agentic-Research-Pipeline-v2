"""The Code Mode SDK from FastAPI's OpenAPI schema (spec agent-semantic-layer-ontology, D14).

Every route tagged `agent-semantic` (with an explicit `operation_id`) becomes one `codemode.<operation_id>(args)`
method: `build_artifacts` returns the allowed paths and the TypeScript declarations the exploration prompt shows, plus
(spec hardened-execution-sandbox D3) `am_sdk.py`, the same operations as typed Python functions for Tier B. The
caller passes the OpenAPI dict, so the platform never imports `arp.api`; the API registers its own `app.openapi` with
`register_openapi` at import, and `artifacts()` builds from it once."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from typing import Any

TAG = "agent-semantic"
_REF = "#/components/schemas/"
_PRIMITIVE = {"string": "string", "integer": "number", "number": "number", "boolean": "boolean", "null": "null"}

_provider: Callable[[], dict] | None = None
_cache: dict[str, Any] | None = None


def _ident(name: str) -> str:
    return re.sub(r"\W", "_", name)


def ts_type(schema: dict, refs: list[str] | None = None) -> str:
    """A TypeScript type for a JSON schema (the subset Pydantic and FastAPI write); `$ref`s become their schema's name,
    appended to `refs` so the caller can declare them."""
    if "$ref" in schema:
        name = schema["$ref"].rsplit("/", 1)[-1]
        if refs is not None and name not in refs:
            refs.append(name)
        return _ident(name)
    for key in ("anyOf", "oneOf"):
        if key in schema:
            return " | ".join(dict.fromkeys(ts_type(s, refs) for s in schema[key]))
    if len(schema.get("allOf", ())) == 1:
        return ts_type(schema["allOf"][0], refs)
    if "enum" in schema:
        return " | ".join(f'"{v}"' if isinstance(v, str) else str(v) for v in schema["enum"])
    if "const" in schema:
        return f'"{schema["const"]}"' if isinstance(schema["const"], str) else str(schema["const"])
    kind = schema.get("type")
    if isinstance(kind, list):
        return " | ".join(ts_type({**schema, "type": k}, refs) for k in kind)
    if kind == "array":
        item = ts_type(schema.get("items", {}), refs)
        return f"({item})[]" if "|" in item else f"{item}[]"
    if kind == "object" and "properties" in schema:
        required = set(schema.get("required", []))
        fields = "; ".join(f"{name}{'' if name in required else '?'}: {ts_type(s, refs)}"
                           for name, s in schema["properties"].items())
        return f"{{ {fields} }}"
    if kind == "object" and isinstance(schema.get("additionalProperties"), dict):
        return f"Record<string, {ts_type(schema['additionalProperties'], refs)}>"
    if kind == "object":
        return "Record<string, unknown>"
    return _PRIMITIVE.get(kind, "unknown")


def _doc(text: str, indent: str) -> list[str]:
    text = " ".join(text.split()).replace("*/", "*\\/")
    return [f"{indent}/** {text} */"] if text else []


def _declare(name: str, schema: dict, refs: list[str]) -> list[str]:
    """`type <name> = ...;`, an object one field per line with its description and default as JSDoc."""
    lines = _doc(schema.get("description", ""), "")
    if schema.get("type") != "object" or "properties" not in schema:
        return [*lines, f"type {_ident(name)} = {ts_type(schema, refs)};"]
    lines.append(f"type {_ident(name)} = {{")
    required = set(schema.get("required", []))
    for field, sub in schema["properties"].items():
        note = sub.get("description", "")
        if "default" in sub:
            note = f"{note} (default: {json.dumps(sub['default'])})".strip()
        lines += _doc(note, "  ")
        lines.append(f"  {field}{'' if field in required else '?'}: {ts_type(sub, refs)};")
    return [*lines, "};"]


def _body_ref(content: dict | None) -> str | None:
    ref = ((content or {}).get("application/json") or {}).get("schema", {}).get("$ref", "")
    return ref.rsplit("/", 1)[-1] if ref.startswith(_REF) else None


def operations(openapi: dict) -> list[dict]:
    """The `agent-semantic` operations, sorted by `operation_id`: {operation_id, path, request, response, summary}."""
    ops = []
    for path, item in openapi.get("paths", {}).items():
        for op in item.values():
            if not isinstance(op, dict) or TAG not in op.get("tags", ()):
                continue
            ok = op.get("responses", {}).get("200", {})
            ops.append({"operation_id": op["operationId"], "path": path,
                        "request": _body_ref(op.get("requestBody", {}).get("content")),
                        "response": _body_ref(ok.get("content")),
                        "summary": op.get("description") or op.get("summary") or ""})
    return sorted(ops, key=lambda o: o["operation_id"])


def build_artifacts(openapi: dict) -> dict[str, Any]:
    """`{"allowed_paths": [...], "declarations": "...", "am_sdk": "..."}` for the routes tagged `agent-semantic`."""
    ops = operations(openapi)
    schemas = openapi.get("components", {}).get("schemas", {})
    refs: list[str] = [r for o in ops for r in (o["request"], o["response"]) if r]
    refs = list(dict.fromkeys(refs))
    methods = ["declare const codemode: {"]
    for o in ops:
        methods += _doc(o["summary"], "  ")
        args = _ident(o["request"]) if o["request"] else "Record<string, never>"
        returns = _ident(o["response"]) if o["response"] else "unknown"
        methods.append(f"  {o['operation_id']}(args: {args}): Promise<{returns}>;")
    methods.append("};")
    types: list[str] = []
    i = 0
    while i < len(refs):  # declaring a type can reference more schemas, appended to `refs`
        types += _declare(refs[i], schemas.get(refs[i], {}), refs)
        i += 1
    return {"allowed_paths": sorted({o["path"] for o in ops}), "declarations": "\n".join([*types, "", *methods]),
            "am_sdk": build_am_sdk(openapi)}


_PY_PRIMITIVE = {"string": "str", "integer": "int", "number": "float", "boolean": "bool", "null": "None"}


def py_type(schema: dict, refs: list[str] | None = None) -> str:
    """A Python annotation for a JSON schema, as `ts_type` makes a TypeScript one; `$ref`s become their TypedDict's name."""
    if "$ref" in schema:
        return ts_type(schema, refs)
    for key in ("anyOf", "oneOf"):
        if key in schema:
            return " | ".join(dict.fromkeys(py_type(s, refs) for s in schema[key]))
    if len(schema.get("allOf", ())) == 1:
        return py_type(schema["allOf"][0], refs)
    if "enum" in schema or "const" in schema:
        return f"Literal[{', '.join(repr(v) for v in schema.get('enum', [schema.get('const')]))}]"
    kind = schema.get("type")
    if isinstance(kind, list):
        return " | ".join(py_type({**schema, "type": k}, refs) for k in kind)
    if kind == "array":
        return f"list[{py_type(schema.get('items', {}), refs)}]"
    if kind == "object" and isinstance(schema.get("additionalProperties"), dict):
        return f"dict[str, {py_type(schema['additionalProperties'], refs)}]"
    if kind == "object":
        return "dict[str, Any]"
    return _PY_PRIMITIVE.get(kind, "Any")


def _py_declare(name: str, schema: dict, refs: list[str]) -> list[str]:
    """A functional-syntax TypedDict (field names need not be identifiers) with quoted annotations, so declaration
    order does not matter; a schema that is not an object becomes a quoted type alias."""
    if schema.get("type") != "object" or "properties" not in schema:
        return [f"{_ident(name)} = {py_type(schema, refs)!r}"]
    required = set(schema.get("required", []))
    lines = [f"{_ident(name)} = TypedDict({_ident(name)!r}, {{"]
    for field, sub in schema["properties"].items():
        kind = py_type(sub, refs)
        lines.append(f"    {field!r}: {(kind if field in required else f'NotRequired[{kind}]')!r},")
    return [*lines, "})"]


def build_am_sdk(openapi: dict) -> str:
    """`am_sdk.py` for Tier B: one function per `agent-semantic` operation calling `_bridge.invoke_op(op_id, args)`,
    which the Deno runner turns into one JSON line to the proxy. Takes the arguments as a dict, keywords or both."""
    ops = operations(openapi)
    schemas = openapi.get("components", {}).get("schemas", {})
    refs: list[str] = list(dict.fromkeys(r for o in ops for r in (o["request"], o["response"]) if r))
    lines = ['"""ARP\'s semantic operations for Tier B code, generated from the agent-semantic OpenAPI routes."""',
             "from typing import Any, Literal, NotRequired, TypedDict", "", "import _bridge", ""]
    i = 0
    while i < len(refs):  # declaring a type can reference more schemas, appended to `refs`
        lines += _py_declare(refs[i], schemas.get(refs[i], {}), refs)
        i += 1
    for o in ops:
        args = repr(f"{_ident(o['request']) if o['request'] else 'dict[str, Any]'} | None")
        returns = repr(_ident(o["response"])) if o["response"] else "Any"
        doc = " ".join(o["summary"].split())
        lines += ["", "", f"def {o['operation_id']}(args: {args} = None, /, **kwargs: Any) -> {returns}:",
                  *([f"    {doc!r}"] if doc else []),
                  f"    return _bridge.invoke_op({o['operation_id']!r}, {{**(args or {{}}), **kwargs}})"]
    return "\n".join(lines) + "\n"


def register_openapi(provider: Callable[[], dict]) -> None:
    """The API's `app.openapi`; `artifacts()` calls it once, on first use."""
    global _provider, _cache
    _provider, _cache = provider, None


def artifacts() -> dict[str, Any]:
    """`build_artifacts` of the registered OpenAPI schema; RuntimeError when none is registered."""
    global _cache
    if _provider is None:
        raise RuntimeError("no OpenAPI schema registered: import arp.api.main (it calls openapi_sdk.register_openapi)")
    if _cache is None:
        _cache = build_artifacts(_provider())
    return _cache
