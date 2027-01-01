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
from arp.presets.registry import PRESETS
from arp.runtime.container import wire
from arp.schemas.datapoints import DataPointSchema

CASES = Path(__file__).parents[1] / "tests/golden/schema_check/fields.jsonl"


def _schema(cases: list[dict]) -> DataPointSchema:
    """The cases as one schema, so that they are asked about together."""
    shipped = {i: PRESETS[i]() for i in {c["schema_id"] for c in cases}}
    by_id = {(i, f.field_id): f for i, s in shipped.items() for f in s.fields}
    types = {t.type_id: t for s in shipped.values() for t in s.object_types}
    fields = [by_id[c["schema_id"], c["field_id"]].model_copy(update={"rules": []}) for c in cases]  # rules read fields that are no case
    used = list(dict.fromkeys(f.object_type for f in fields if f.object_type))
    return DataPointSchema(schema_id="golden", name="Golden", object_types=[types[i] for i in used], fields=fields)


async def main() -> int:
    wire()
    cases = [json.loads(line) for line in CASES.read_text().splitlines()]
    check, _, cost = await check_schema(_schema(cases), build_verifier_llm_client(get_settings()))
    named = {f.field_id for f in check.findings if f.kind != "unclear"}
    breaches = {c["field_id"] for c in cases if c["expected"] in ("calculates", "assesses")}
    facts = {c["field_id"] for c in cases if c["expected"] == "printed"}
    found, false = named & breaches, named & facts
    print(f"found {len(found)} of {len(breaches)}, missed {sorted(breaches - named)}")
    print(f"named {len(false)} of {len(facts)} facts: {sorted(false)}")
    print(f"not checked: {check.unchecked}; {cost:.3f} USD")
    return 0 if not check.unchecked and len(found) >= 0.8 * len(breaches) and len(false) <= 0.1 * len(facts) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
