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

import json
import sys
from pathlib import Path

from arp.api.main import app
from arp.platform.semantic.openapi_sdk import PACKAGED, agent_semantic_subset

OUT = Path(__file__).resolve().parents[2] / "frontend" / "src" / "api" / "openapi.json"


def render(schema: dict | None = None) -> str:
    """The snapshot, keys sorted; the SDK subset keeps its field order (the generated TypedDicts follow it)."""
    return json.dumps(schema or app.openapi(), indent=1, sort_keys=schema is None, ensure_ascii=False) + "\n"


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
