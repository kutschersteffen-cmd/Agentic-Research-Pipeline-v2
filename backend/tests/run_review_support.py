"""Fixtures for the run review agent (spec run-review-agent): a finished extraction run `R` of schema `S` with the
values, review decisions and trace the spec's acceptance table describes, and the model stand-in."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from arp.argus.flows import FlowStore
from arp.argus.profiles import run_params, standard_settings
from arp.core.auth import Principal
from arp.db.fields import SchemaRegistry
from arp.db.session import transaction
from arp.db.trace_models import ModelCall, RunAttempt, StageEvent
from arp.schemas.common import CompanyRef, JobStatus, RunManifest
from arp.schemas.datapoints import DataPointSchema, FieldDataType, FieldDefinition
from arp.schemas.review import results_field_key
from arp.storage.run_store import RunStore

RUN = "R"
ANALYST = Principal(user_id="u_ana", name="Ana", role="analyst")
VIEWER = Principal(user_id="u_vic", name="Vic", role="viewer")
PERIOD = "2025-12-31"


def settings_draft(**over) -> dict:
    return {"kind": "settings", "title": "Look at fewer passages", "why": "w", "evidence": ["stage:check:cost"],
            "expected_effect": "e", "settings": {"passages_per_field": 4}} | over


def standin(folder: Path, *drafts: dict, **entry) -> None:
    (folder / "model").mkdir(parents=True, exist_ok=True)
    (folder / "model" / "RunReviewDrafts.json").write_text(json.dumps({"output": {"suggestions": list(drafts)}} | entry))


def model_calls(folder: Path) -> int:
    lines = (folder / "calls.jsonl").read_text().splitlines() if (folder / "calls.jsonl").exists() else []
    return sum(json.loads(line).get("name") == "RunReviewDrafts" for line in lines)


def prompt_of(folder: Path) -> str:
    lines = [json.loads(line) for line in (folder / "calls.jsonl").read_text().splitlines()]
    return next(x["prompt"] for x in reversed(lines) if x.get("name") == "RunReviewDrafts")


def save_schema(dsn: str, schema_id: str) -> DataPointSchema:
    fields = [FieldDefinition(field_id=f"f{n}", name=f"Scope {n}", description=f"Scope {n} emissions", data_type=FieldDataType.NUMBER,
                              unit="tCO2e", extraction_instructions=f"Find scope {n}", seed_keywords=[f"scope {n}"]) for n in (1, 2)]
    return SchemaRegistry(dsn).save(DataPointSchema(schema_id=schema_id, name="Emissions", fields=fields))


def seed_run(rs: RunStore, schema: DataPointSchema, run_id: str = RUN, *, created_at: str | None = None, trace: bool = True,
             with_decisions: bool = True) -> dict[str, str]:
    """Run `run_id`: companies Alpha (a) and Beta (b); f1 has a value for both, f2 is null for both; the queue holds the two f1
    items. Returns the item key of each company's f1."""
    params = run_params(standard_settings(), "Standard")
    rs.save_manifest(RunManifest(run_id=run_id, run_type="extraction", status=JobStatus.COMPLETED, params=params, company_count=2,
                                 **({"created_at": created_at} if created_at else {})))
    rs.save_companies(run_id, [CompanyRef(company_id="a", name="Alpha"), CompanyRef(company_id="b", name="Beta")])
    (rs.run_dir(run_id)).mkdir(parents=True, exist_ok=True)
    (rs.run_dir(run_id) / "schema.json").write_text(schema.model_dump_json())
    keys = {}
    for key, name in (("a", "Alpha"), ("b", "Beta")):
        fields = [{"field_id": "f1", "field_name": "Scope 1", "value": 100.0, "confidence": 0.9, "period_end": PERIOD, "route": "review",
                   "grounded": True},
                  {"field_id": "f2", "field_name": "Scope 2", "value": None, "confidence": 0.0, "period_end": PERIOD}]
        record = {"company_id": key, "name": name, "issuer_key": f"iss-{key}", "run_id": run_id, "fields": fields}
        rs.append_result(run_id, record)
        keys[key] = results_field_key(record, fields[0])
        rs.append_review_item(run_id, {"item_key": keys[key], "issuer_key": f"iss-{key}", "company_id": key, "name": name,
                                       "run_id": run_id, "field_id": "f1", "period_end": PERIOD, "field": fields[0]})
    if with_decisions:
        base = {"reason_code": "other", "reviewer": "Rev", "user_id": "u_rev", "role": "analyst", "snapshot_id": "snap",
                "step": "first", "second_required": False}
        rs.append_decision_row(run_id, base | {"item_key": keys["a"], "decision": "reject", "comment": "wrong year",
                                               "decided_at": "2026-12-12T10:00:00+00:00"})
        rs.append_decision_row(run_id, base | {"item_key": keys["b"], "decision": "approve", "decided_at": "2026-12-12T10:05:00+00:00"})
    if trace:
        seed_trace(rs, run_id)
    return keys


def seed_trace(rs: RunStore, run_id: str) -> None:
    """Attempt 1: `read` done for a only; `extract` failed for b; calls extract 0.10/2 s and 0.20/2 s, check 0.10/1 s with an error."""
    now = datetime.now(UTC)
    with transaction(rs.dsn) as s:
        s.add(RunAttempt(run_id=run_id, attempt_no=1, status="completed"))
        s.flush()
        s.add(StageEvent(run_id=run_id, attempt_no=1, company_key="a", stage="read", status="done", started_at=now))
        s.add(StageEvent(run_id=run_id, attempt_no=1, company_key="b", stage="extract", status="failed", started_at=now, error="timeout"))
        for stage, role, cost, seconds, error in (("extract", "extractor", "0.10", 2, None), ("extract", "extractor", "0.20", 2, None),
                                                  ("check", "verifier", "0.10", 1, "bad json")):
            s.add(ModelCall(run_id=run_id, attempt_no=1, company_key="a", field_ids=["f1"], stage=stage, role=role, system="", prompt="",
                            cost_usd=Decimal(cost), seconds=seconds, error=error))


def seed_flow(dsn: str, runs_dir: Path, run_id: str = RUN, source: str = "filings") -> str:
    flow_store = FlowStore(dsn, runs_dir / "_flows")
    flow = flow_store.create(ANALYST)

    def link(f):
        f.run_id, f.source = run_id, source
        f.companies = [CompanyRef(company_id="a", name="Alpha"), CompanyRef(company_id="b", name="Beta")]

    flow_store.update(flow.flow_id, link)
    return flow.flow_id


def minutes_ago(n: int) -> str:
    return (datetime.now(UTC) - timedelta(minutes=n)).isoformat()
