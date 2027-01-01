"""How well the check model tells printed facts from calculations and assessments (spec argus-schema-check, AC-10).

Asks the model about the fields of `tests/golden/schema_check/fields.jsonl` and compares. Calls a real model, so it costs money.
Run from backend/: python scripts/schema_check_golden.py"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

from arp.config import get_settings
from arp.domains.argus.projects.schema_check import check_schema
from arp.llm.factory import build_verifier_llm_client
from arp.runtime.container import wire
from arp.schemas.datapoints import DataPointSchema

CASES = Path(__file__).parents[1] / "tests/golden/schema_check/fields.jsonl"


def _schema(cases: list[dict]) -> DataPointSchema:
    """The cases as one schema, so that they are asked about together. Each holds the field as it was when it was labelled."""
    types = {t["type_id"]: t for c in cases if (t := c["object_type"])}
    return DataPointSchema.model_validate({"schema_id": "golden", "name": "Golden", "object_types": list(types.values()), "fields": [c["field"] for c in cases]})


async def main() -> int:
    wire()
    cases = [json.loads(line) for line in CASES.read_text().splitlines()]
    check, _, cost = await check_schema(_schema(cases), build_verifier_llm_client(get_settings()))
    named = {f.field_id for f in check.findings if f.kind != "unclear"}
    breaches = {c["field"]["field_id"] for c in cases if c["expected"] in ("calculates", "assesses")}
    facts = {c["field"]["field_id"] for c in cases if c["expected"] == "printed"}
    found, false = named & breaches, named & facts
    print(f"found {len(found)} of {len(breaches)}, missed {sorted(breaches - named)}")
    print(f"named {len(false)} of {len(facts)} facts: {sorted(false)}")
    print(f"not checked: {check.unchecked}; {cost:.3f} USD")
    return 0 if not check.unchecked and len(found) >= 0.8 * len(breaches) and len(false) <= 0.1 * len(facts) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
