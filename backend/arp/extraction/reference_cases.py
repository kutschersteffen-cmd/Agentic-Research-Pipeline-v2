"""Reference cases of a schema (spec schema-workbench, slice 5): values a person confirmed, to compare a new version with.
Two sources: items of this schema's real runs that two reviewers agreed on, and cases an analyst added."""

from __future__ import annotations

import re

from arp.checks.numeric import NUMERIC_TYPES, parse_number
from arp.config import Settings
from arp.db.json_document_repo import JsonDocumentRepo
from arp.extraction.pipeline import load_run_schema
from arp.job_runtime.review_queue import item_states
from arp.schemas.review import results_field_key
from arp.storage.run_store import RunStore

NAMESPACE = "schema_reference_cases"
MAX_RUNS = 50


def _repo(settings: Settings) -> JsonDocumentRepo:
    return JsonDocumentRepo(settings.postgres_dsn, NAMESPACE)


def schema_runs(run_store: RunStore, schema_id: str) -> list:
    """Manifests of the extraction runs of any version of the schema, newest first."""
    pattern = re.compile(rf"^{re.escape(schema_id)}:v(\d+)$")
    return [m for m in run_store.list_runs("extraction") if pattern.match(str(m.params.get("schema_version") or ""))]


def _case_value(effective: dict, field: dict):
    """What the reviewers settled on: the corrected or edited value; for an approval, the extracted one."""
    if effective["decision"] in ("correct", "edit"):
        return (effective.get("corrected_value") or effective.get("edited_value") or {}).get("value")
    return field.get("value")


def _typed(value, data_type):
    """A number the review screen sent as text, in a numeric field, is the number; anything else stays as sent."""
    if isinstance(value, str) and data_type in NUMERIC_TYPES and (number := parse_number(value)) is not None:
        return number
    return value


def _run_cases(run_store: RunStore, manifest) -> list[dict]:
    """The cases of one run's items both reviewers agreed on (not a rejection), by item key."""
    states = {k: s for k, s in item_states(run_store, manifest.run_id).items() if s.state == "second_done"}
    if not states:
        return []
    registry_ids = {c.company_id: str(c.entity_id) for c in run_store.load_companies(manifest.run_id) or [] if c.entity_id}
    version = int(str(manifest.params["schema_version"]).rsplit(":v", 1)[1])
    schema = load_run_schema(run_store, manifest.run_id)
    types = {f.field_id: f.data_type for f in schema.fields} if schema else {}
    cases = {}
    for record in run_store.read_results(manifest.run_id):
        for f in record.get("fields", []):
            key = results_field_key(record, f)
            if key in states and states[key].effective["decision"] != "reject":
                cases[key] = {"company_id": registry_ids.get(record["company_id"], record["company_id"]), "field_id": f["field_id"],
                              "period_end": f.get("period_end"), "value": _typed(_case_value(states[key].effective, f), types.get(f["field_id"])),
                              "source": "second_review", "run_id": manifest.run_id, "schema_version": version, "note": None}
    return [cases[k] for k in sorted(cases)]


def reference_cases(settings: Settings, run_store: RunStore, schema_id: str) -> list[dict]:
    """Second-reviewed items of the schema's non-trial runs, oldest run first and by item key, then the analyst cases as added."""
    runs = [m for m in reversed(schema_runs(run_store, schema_id)) if not m.params.get("trial")]
    reviewed = [c for m in runs for c in _run_cases(run_store, m)]
    return reviewed + (_repo(settings).get(schema_id) or {}).get("cases", [])


def add_case(settings: Settings, schema_id: str, *, company_id: str, field_id: str, value, period_end: str | None, note: str | None) -> dict:
    case = {"company_id": company_id, "field_id": field_id, "period_end": period_end, "value": value, "source": "analyst",
            "run_id": None, "schema_version": None, "note": note}
    repo = _repo(settings)
    repo.put(schema_id, {"cases": [*(repo.get(schema_id) or {}).get("cases", []), case]})
    return case


def run_list(run_store: RunStore, schema_id: str) -> list[dict]:
    return [{"run_id": m.run_id, "version": int(str(m.params["schema_version"]).rsplit(":v", 1)[1]), "trial": bool(m.params.get("trial")),
             "status": str(m.status), "created_at": m.created_at} for m in schema_runs(run_store, schema_id)[:MAX_RUNS]]
