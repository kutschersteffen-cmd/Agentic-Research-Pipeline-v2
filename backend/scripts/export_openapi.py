#!/usr/bin/env python3
"""Write the API's OpenAPI schema to frontend/src/api/openapi.json (the API contract snapshot), and its
`agent-semantic` routes to arp/platform/semantic/agent_semantic_openapi.json (the Code Mode SDK of a worker, which
never imports the API).

The frontend generates src/api/schema.gen.ts from that file (`npm run gen:api`), so a backend
change to a request or response shape shows up in the PR diff and, where the frontend uses the
generated types, as a type error.

Usage (from backend/):  python scripts/export_openapi.py           write the snapshot
                        python scripts/export_openapi.py --check   fail if it is out of date
"""

import enum
import json
import sys
from pathlib import Path

from pydantic import BaseModel

from arp.api.main import app
from arp.platform.semantic.openapi_sdk import PACKAGED, agent_semantic_subset

OUT = Path(__file__).resolve().parents[2] / "frontend" / "src" / "api" / "openapi.json"


def _sorted(node):
    if isinstance(node, dict):
        return {k: _sorted(node[k]) for k in sorted(node)}
    if isinstance(node, list):
        return [_sorted(x) for x in node]
    return node


def _all_subclasses(cls: type) -> set[type]:
    found: set[type] = set()
    for sub in cls.__subclasses__():
        found |= {sub} | _all_subclasses(sub)
    return found


def _module_of() -> dict[str, str]:
    """Model name -> the module that defines it (the first one, by name, when several classes share a name)."""
    classes = sorted(_all_subclasses(BaseModel) | _all_subclasses(enum.Enum), key=lambda c: c.__module__)
    found: dict[str, str] = {}
    for cls in classes:
        found.setdefault(cls.__name__, cls.__module__)
    return found


def by_module(schema: dict) -> dict:
    """Keys sorted, except the models under components.schemas: those go by (module, name).

    Two PRs from different areas then add their models in different places of the file instead of next to the same
    alphabetical neighbour, where git can only report a conflict."""
    module_of = _module_of()

    def key(name: str) -> tuple[str, str]:
        if name.startswith("arp__"):  # FastAPI's name for two classes that share a name: the module is in it
            return ".".join(name.split("__")[:-1]), name
        base = name.split("-")[0]  # `Thing-Input` and `Thing-Output` belong to Thing
        return ("~body" if base.startswith("Body_") else module_of.get(base, "~")), name

    models = schema["components"]["schemas"]
    out = _sorted({**schema, "components": {**schema["components"], "schemas": {}}})
    out["components"]["schemas"] = {name: _sorted(models[name]) for name in sorted(models, key=key)}
    return out


def render(schema: dict | None = None) -> str:
    """The snapshot; the SDK subset keeps its field order (the generated TypedDicts follow it)."""
    return json.dumps(schema or by_module(app.openapi()), indent=1, ensure_ascii=False) + "\n"


def main() -> int:
    text, sdk_text = render(), render(agent_semantic_subset(app.openapi()))
    if sys.argv[1:] == ["--check"]:
        if OUT.exists() and OUT.read_text() == text and PACKAGED.exists() and PACKAGED.read_text() == sdk_text:
            print("API contract snapshot is up to date.")
            return 0
        print(
            "The API changed but frontend/src/api/openapi.json or arp/platform/semantic/agent_semantic_openapi.json "
            "was not regenerated.\n"
            "Run: cd backend && python scripts/export_openapi.py && cd ../frontend && npm run gen:api\n"
            "then fix any frontend type errors and commit both files."
        )
        return 1
    OUT.write_text(text)
    PACKAGED.write_text(sdk_text)
    print(f"Wrote {OUT} and {PACKAGED}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
