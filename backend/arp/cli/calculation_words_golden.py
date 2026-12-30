"""The golden set of "Described in words" (spec calculation-workbench): 24 descriptions posted to `POST /api/agent/turns` over a fixture project, each
scored on what the card says. The model's answers come from the configured model, or, while there is no model budget, from a file of answers that a
person (or Claude) wrote from the system prompt and prompt of each call alone: see `arp agent calculation-words`."""

from __future__ import annotations

import contextvars
import json
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from arp.api.auth import Principal, current_user
from arp.api.deps import get_llm_client, get_run_store, settings_dep
from arp.api.main import app
from arp.argus.flows import FlowStore
from arp.config import Settings
from arp.core.rule_formula import FormulaField
from arp.db.companies import ensure_universe_company, universe_key
from arp.db.fields import SchemaRegistry
from arp.db.runs import RunStore
from arp.db.session import require_dsn, transaction
from arp.domains.argus.calculations import service, step
from arp.domains.argus.projects import results as project_results
from arp.domains.argus.projects import store as projects
from arp.domains.argus.projects.schema_copy import field_prefix
from arp.platform.llm.base import LLMUsage
from arp.schemas.common import CompanyRef, RunManifest
from arp.schemas.datapoints import DataPointSchema

PROJECTS = "/api/argus/projects"
YEAR = 2025
WHO = Principal(user_id="golden-words", name="Golden", role="approver", approves_own=True)
NUMBERS = {  # name -> (unit, data type)
    "Renewable energy": ("MWh", "number"), "Fossil energy": ("MWh", "number"), "Total energy use": ("MWh", "number"), "Grid power": ("MWh", "number"),
    "Revenue": ("EUR million", "currency_amount"), "Net income": ("EUR million", "currency_amount"), "Employees": (None, "number"),
    "Scope 1 emissions": ("tCO2e", "number"), "Scope 2 emissions": ("tCO2e", "number"), "Water use": ("m3", "number"),
    "Female board members": (None, "number"), "Board members": (None, "number"), "Executive pay": ("EUR", "currency_amount"),
    "Median pay": ("EUR", "currency_amount"), "Renewable share": ("%", "percentage"), "Total emissions": ("tCO2e", "number"),
    "Women on board": ("%", "percentage"),
}
VALUES = {  # company -> field -> value; every number field has values for at least two companies
    "Alpha": {"Renewable energy": 2000, "Fossil energy": 3000, "Total energy use": 6000, "Grid power": 1500, "Revenue": 900, "Net income": 90, "Employees": 4000,
              "Scope 1 emissions": 500, "Scope 2 emissions": 300, "Water use": 1200, "Female board members": 4, "Board members": 12,
              "Executive pay": 3_000_000, "Median pay": 60_000},
    "Beta": {"Renewable energy": 1200, "Fossil energy": 3500, "Total energy use": 5300, "Grid power": 2000, "Revenue": 700, "Net income": 35, "Employees": 2500,
             "Scope 1 emissions": 800, "Scope 2 emissions": 200, "Water use": 900, "Female board members": 3, "Board members": 10,
             "Executive pay": 2_400_000, "Median pay": 55_000},
    "Gamma": {"Renewable energy": 800, "Fossil energy": 1500, "Total energy use": 2500, "Revenue": 400, "Net income": 52, "Employees": 1800,
              "Scope 1 emissions": 150, "Scope 2 emissions": 90, "Water use": 300, "Female board members": 5, "Board members": 11,
              "Executive pay": 1_800_000, "Median pay": 72_000},
    "Delta": {"Renewable energy": 300, "Fossil energy": 600, "Total energy use": 1000, "Grid power": 400, "Net income": 12, "Employees": 900,
              "Scope 1 emissions": 220, "Scope 2 emissions": 80, "Female board members": 2, "Board members": 9, "Executive pay": 900_000, "Median pay": 48_000},
}
_TOKEN = uuid.uuid4().hex[:5]  # field ids are global in the schema registry: a run must not meet the same id of another run or test


def _fid(name: str) -> str:
    return f"{name.lower().replace(' ', '_')}_{_TOKEN}"


RENEWABLE_SHARE = "[Renewable energy] / [Total energy use] * 100"


class Unanswered(Exception):
    """A call of the model has no answer in the file: it is written to the prompts and the case waits."""


_case: contextvars.ContextVar[str] = contextvars.ContextVar("golden_words_case", default="")


@dataclass
class Replay:
    """The model: answers per case and model name in call order, or none left."""

    answers: dict[str, dict[str, list[dict[str, Any]]]]
    waiting: list[dict[str, Any]] = field(default_factory=list)
    used: dict[tuple[str, str], int] = field(default_factory=dict)

    async def complete_structured(self, *, system: str, prompt: str, output_model, **_kw):
        case, name = _case.get(), output_model.__name__
        n = self.used.get((case, name), 0)
        given = self.answers.get(case, {}).get(name, [])
        if n >= len(given):
            self.waiting.append({"case": case, "model": name, "call": n + 1, "system": system, "prompt": prompt})
            raise Unanswered(f"{case}: no answer for call {n + 1} of {name}")
        self.used[case, name] = n + 1
        return output_model.model_validate(given[n]), LLMUsage(provider="golden")


def load_cases(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _store_runs(run_store: RunStore, project_id: str, schema: DataPointSchema, ids: dict[str, str]) -> None:
    """One run over the companies with every value approved, as a person's review leaves it."""
    prefix, run_id, now = field_prefix(project_id), f"golden-words-{uuid.uuid4().hex[:8]}", datetime.now(UTC)
    with transaction() as session:
        universe = {c: universe_key(session, uuid.UUID(i)) for c, i in ids.items()}
    run_store.save_manifest(RunManifest(run_id=run_id, run_type="extraction", status="completed", company_count=len(ids), completed_count=len(ids),
                                        estimated_cost_usd=0.0, created_at=now.isoformat(),
                                        params={"project_id": project_id, "schema_version": f"{schema.schema_id}:v{schema.version}"}))
    run_store.save_companies(run_id, [CompanyRef(company_id=universe[c], entity_id=uuid.UUID(i), name=c) for c, i in ids.items()])
    for company, values in VALUES.items():
        fields = [{"field_id": prefix + _fid(name), "field_name": name, "value": v, "value_state": "found", "unit": NUMBERS[name][0],
                   "period_end": f"{YEAR}-12-31", "route": "auto_accept", "confidence": 0.9} for name, v in values.items()]
        run_store.append_result(run_id, {"company_id": universe[company], "name": company, "issuer_key": ids[company], "fields": fields, "documents": []})
        for f in fields:
            run_store.append_decision_row(run_id, {
                "item_key": f"{ids[company]}:{f['field_id']}:{YEAR}-12-31", "decision": "approve", "reason_code": "confirmed", "reviewer": "Ana", "user_id": "u_ana",
                "role": "analyst", "step": "first", "snapshot_id": "s", "decided_at": now.isoformat()})


def build(client: TestClient, settings: Settings, run_store: RunStore) -> str:
    """The fixture project: four companies, the schema, the values approved, `Renewable share` released and calculated. Its id."""
    made = client.post(PROJECTS, json={"name": f"Calculation words {uuid.uuid4().hex[:6]}"})
    made.raise_for_status()
    project_id = made.json()["project_id"]
    with transaction() as session:
        ids = {c: str(ensure_universe_company(session, f"words-{c.lower()}", name=c)) for c in VALUES}
    client.patch(f"{PROJECTS}/{project_id}", json={"universe": list(ids.values())}).raise_for_status()
    fields = [{"field_id": _fid(n), "name": n, "unit": u, "data_type": t, "description": f"{n} as the report prints it.",
               "extraction_instructions": "Look"} for n, (u, t) in NUMBERS.items()]
    registry = SchemaRegistry(require_dsn(settings))
    saved = registry.save(DataPointSchema.model_validate({"schema_id": f"sch_words_{uuid.uuid4().hex[:6]}", "name": "Words", "fields": fields}))
    source = registry.release(saved.schema_id, saved.version, "approver")
    client.post(f"{PROJECTS}/{project_id}/schema", json={"from": {"schema_id": source.schema_id, "version": source.version}}).raise_for_status()
    copied = projects.get_project(project_id).schema_ref
    _store_runs(run_store, project_id, registry.get(copied.schema_id, copied.version), ids)
    calc = client.post(f"{PROJECTS}/{project_id}/calculations", json={"field_id": field_prefix(project_id) + _fid("Renewable share")}).json()
    base = f"{PROJECTS}/{project_id}/calculations/{calc['calculation_id']}"
    draft = client.put(f"{base}/draft", json={"rev": calc["rev"], "body": {"ways": [RENEWABLE_SHARE], "scope": None, "group": None}}).json()
    client.post(f"{base}/release", json={"rev": draft["rev"]}).raise_for_status()
    step.run(project_id, settings)
    return project_id


def _same_results(project_id: str, formula: str, expected: dict[str, Any], companies: list[str] | None, stores: tuple[RunStore, FlowStore]) -> bool:
    """Whether `formula` gives every company the result the expected formula gives, in the context of the expected result field."""
    project = projects.get_project(project_id)
    new = expected["result"] if isinstance(expected["result"], dict) else None
    at = None if new else service.locate(project, expected["result"])
    result = FormulaField("__new__", new["name"], "number", new.get("unit"), new.get("unit") == "%") if new else at.result
    found = service.formula_gives(project, at, result, formula, *stores)
    wanted = service.formula_gives(project, at, result, expected["formula"], *stores)
    if found is None or wanted is None:
        return False
    names = {r.company_id for r in wanted.rows}
    pick = lambda g: {r.company_id: (r.state, r.value) for r in g.rows if r.company_id in names}  # noqa: E731
    return all(_close(pick(found).get(c), v) for c, v in pick(wanted).items() if companies is None or c in companies)


def _close(a: tuple[str, Any] | None, b: tuple[str, Any]) -> bool:
    if a is None or a[0] != b[0]:
        return False
    return a[1] == b[1] or (isinstance(a[1], (int, float)) and isinstance(b[1], (int, float)) and abs(a[1] - b[1]) <= 1e-6 * max(1.0, abs(b[1])))


def _expected_works(project_id: str, case: dict[str, Any], stores: tuple[RunStore, FlowStore]) -> None:
    """A golden case whose expected formula is `calculated` for fewer than two companies is a fault of the golden file."""
    expected = case.get("expected")
    if not expected:
        return
    project = projects.get_project(project_id)
    new = expected["result"] if isinstance(expected["result"], dict) else None
    at = None if new else service.locate(project, expected["result"])
    result = FormulaField("__new__", new["name"], "number", new.get("unit"), new.get("unit") == "%") if new else at.result
    gives = service.formula_gives(project, at, result, expected["formula"], *stores)
    if gives is None or sum(r.state == "calculated" for r in gives.rows) < (1 if case["kind"] == "case" else 2):
        raise ValueError(f"{case['id']}: the expected formula is calculated for fewer companies than the golden file needs.")


def _score(case: dict[str, Any], turns: list[dict[str, Any]], project_id: str, stores: tuple[RunStore, FlowStore], company_ids: dict[str, str]) -> str | None:
    """None when the case passed, else why not."""
    last, kind = turns[-1], case["kind"]
    card = last.get("proposal")
    if kind in ("missing", "number"):
        if card:
            return "a card was made"
        text = last.get("error") or ""
        wanted = ("This project has no input for",) if kind == "missing" else ("Name the number", "This project has no input for")
        return None if text.startswith(wanted) else f"answered {text!r}"
    if kind == "unclear":
        names = (last.get("choice") or {}).get("names")
        return None if set(case["names"]) <= set(names or []) else f"choice {names!r}"
    if kind == "stored":
        return None if last.get("capability") == "explain_calculation" and last.get("status") == "done" else f"{last.get('route')} {last.get('capability')} {last.get('error')}"
    if not card:
        return f"no card: {last.get('error')}"
    command = card.get("command") or {}
    if kind == "case":
        formula = (command.get("body") or {}).get("formula")
        only = [company_ids[case["expected"]["company"]]]
    else:
        formula, only = command.get("formula"), None
    if not formula:
        return "the card holds no formula"
    if case.get("unit_check") and (command.get("field") or {}).get("unit") != case["expected"]["result"]["unit"]:
        return f"the new field's unit is {(command.get('field') or {}).get('unit')!r}"
    if case.get("new_name") and (command.get("field") or {}).get("name") != case["new_name"]:
        return f"the new field is called {(command.get('field') or {}).get('name')!r}"
    return None if _same_results(project_id, formula, case["expected"], only, stores) else f"formula {formula!r} differs from {case['expected']['formula']!r}"


@dataclass
class Report:
    results: dict[str, str | None] = field(default_factory=dict)
    waiting: list[dict[str, Any]] = field(default_factory=list)
    broke: list[str] = field(default_factory=list)  # a missing input or a number nobody gave got a card

    @property
    def passed(self) -> int:
        return sum(why is None for why in self.results.values())


def run(cases: list[dict[str, Any]], answers: dict[str, dict[str, list[dict[str, Any]]]], settings: Settings, llm: Any = None) -> Report:
    """Post every case; with `llm` it answers, else `answers`; the calls without an answer end their case and are in `waiting`."""
    run_store = RunStore(require_dsn(settings), settings.runs_dir)
    flows = FlowStore(require_dsn(settings), settings.runs_dir / "_flows")
    replay = Replay(answers)
    app.dependency_overrides[current_user] = lambda: WHO
    app.dependency_overrides[get_llm_client] = lambda: llm or replay
    app.dependency_overrides[get_run_store] = lambda: run_store
    app.dependency_overrides[settings_dep] = lambda: settings
    report = Report()
    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            project_id = build(client, settings, run_store)
            ids = {name: rid for rid, name in project_results.company_names(projects.get_project(project_id)).items()}
            for case in cases:
                _expected_works(project_id, case, (run_store, flows))
                token, turns, thread = _case.set(case["id"]), [], None
                try:
                    for question in case.get("questions") or [case["question"]]:
                        body = {"question": question, "context": {"workspace": "argus", "project_id": project_id}, **({"thread_id": thread} if thread else {})}
                        res = client.post("/api/agent/turns", json=body)
                        if res.status_code != 200 or any(w["case"] == case["id"] for w in replay.waiting):
                            break
                        turns.append(res.json())
                        thread = turns[-1]["thread_id"]
                finally:
                    _case.reset(token)
                if any(w["case"] == case["id"] for w in replay.waiting):
                    continue
                why = _score(case, turns, project_id, (run_store, flows), ids) if turns and len(turns) == len(case.get("questions") or [1]) else "the turn failed"
                report.results[case["id"]] = why
                if why and case["kind"] in ("missing", "number") and why == "a card was made":
                    report.broke.append(case["id"])
    finally:
        for dep in (current_user, get_llm_client, get_run_store, settings_dep):
            app.dependency_overrides.pop(dep, None)
    report.waiting = replay.waiting
    return report
