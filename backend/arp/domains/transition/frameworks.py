"""Theme frameworks of Design Studio (spec design-studio-redesign, slice 2): the document, its edit rules and its life
cycle `draft` -> `to_ratify` -> `live` -> `retired`. Pure functions: they take stored documents as arguments and return
new ones, `framework_store.py` reads and writes them. Scoring is a small rule engine that part 1 stores and validates;
the engine that runs it on a company is `framework_engine.py` (part 2)."""

from __future__ import annotations

import copy
import uuid
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, SerializerFunctionWrapHandler, field_validator, model_serializer

from arp.core.auth import ROLE_RANK, Principal
from arp.domains.transition.projects import FLAGSHIP
from arp.domains.transition.ratings_engine import Metric
from arp.domains.transition.store import Conflict, Forbidden, Invalid
from arp.transition_barrier.dataset import load_criteria

PILLARS = ("regulation", "technology", "demand", "economics")
BARRIER_VALUES = ("supports", "partly", "blocks")
EDITABLE = ("name", "theme", "description", "standards", "sectors", "regions", "unit", "schema_id", "pillar_map",
            "scoring", "rule_ids", "indicators", "esma_disclosures")
CLIMATE_ID = "fw_climate_transition"
FEASIBILITY_FIELDS = ("score", "blocked_share_pct")
_PAST = {"edit": "edited", "submit": "submitted", "delete": "deleted"}


class FrameworkTheme(BaseModel):
    source: Literal["theme_lab", "blank", "copy"] = "blank"
    taxonomy_id: str | None = None
    taxonomy_version: int | None = None
    framework_id: str | None = None
    version: int | None = None


class FrameworkPillars(BaseModel):
    """The four barrier pillars the house uses, with the names of the criteria of the framework's project; read-only."""

    model_config = ConfigDict(extra="forbid")
    regulation: list[str] = Field(default_factory=list)
    technology: list[str] = Field(default_factory=list)
    demand: list[str] = Field(default_factory=list)
    economics: list[str] = Field(default_factory=list)


class ScoringComponent(BaseModel):
    """One component of the credibility score: its points are the weighted score of its `metrics` (the rating
    engine's metric, spec one-verdict-engine). A component with no metric reads the scorecard group with its id."""

    id: str
    name: str
    weight: float
    metrics: list[Metric] = Field(default_factory=list)


class RuleCondition(BaseModel):
    reads: Literal["indicator", "metric", "barrier", "feasibility"]
    field: str
    comparator: Literal["gt", "gte", "lt", "lte", "eq", "missing", "present"]
    value: str | float | None = None


class ScoringRule(BaseModel):
    """One when-then rule: reads an indicator, a catalog metric, a barrier pillar or the feasibility figures, then acts
    on the score or grade. Optional `conditions` + `logic` enable compound AND/OR rules."""

    reads: Literal["indicator", "metric", "barrier", "feasibility"]
    field: str
    comparator: Literal["gt", "gte", "lt", "lte", "eq", "missing", "present"]
    value: str | int | float | None = None
    action: Literal["cap", "floor", "add", "subtract", "set_grade"]
    amount: int | float | str
    logic: Literal["AND", "OR"] | None = None
    conditions: list[RuleCondition] | None = None

    @model_serializer(mode="wrap")
    def _serialize(self, handler: SerializerFunctionWrapHandler):
        data = handler(self)
        for k in ("logic", "conditions"):
            if data.get(k) is None:
                data.pop(k, None)
        return data


class ScoringGrade(BaseModel):
    grade: str
    min: int | float
    code: str | None = None
    color: str | None = None
    description: str | None = None

    @model_serializer(mode="wrap")
    def _serialize(self, handler: SerializerFunctionWrapHandler):
        data = handler(self)
        for k in ("code", "color", "description"):
            if data.get(k) is None:
                data.pop(k, None)
        return data


class ScaleConfig(BaseModel):
    min: float = 0.0
    max: float = 100.0
    unit: str = "%"


class FlatConfig(BaseModel):
    mode: Literal["1pt", "100pt", "pct"] = "pct"
    mandatory_policy: Literal["flag", "cap", "override"] = "flag"
    mandatory_cap: float = 45.0
    mandatory_override_grade: str | None = None


class StagedConfig(BaseModel):
    stages: int = 4
    unlock_pct: float = 75.0
    require_mandatory_per_stage: bool = True


class CanvasNode(BaseModel):
    id: str
    kind: Literal["indicator", "group", "logic", "rule", "bucket"]
    label: str
    x: float = 0.0
    y: float = 0.0
    config: dict[str, Any] = Field(default_factory=dict)


class CanvasEdge(BaseModel):
    id: str = ""
    source: str
    target: str
    port: Literal["main", "cond"] = "main"
    weight: float = 1.0


class CanvasGraph(BaseModel):
    nodes: list[CanvasNode] = Field(default_factory=list)
    edges: list[CanvasEdge] = Field(default_factory=list)


class EsmaDisclosures(BaseModel):
    objective: str = ""
    methodology_version: str = ""
    data_sources: str = ""
    limitations: str = ""
    update_frequency: str = ""
    conflict_statement: str = ""


class FrameworkIndicator(BaseModel):
    key: str
    code: str = ""
    name: str
    type: Literal["boolean", "number", "enum", "percentage", "string"] = "boolean"
    unit: str = ""
    pass_op: str = "=="
    pass_value: Any = True
    mandatory: bool = False
    pillar_id: str | None = None
    stage: int = 1
    weight: float = 1.0
    min_val: float | None = None
    max_val: float | None = None
    best: float | None = None
    worst: float | None = None
    direction: Literal["higher", "lower"] = "higher"
    enum_values: list[str] | None = None
    enum_scores: dict[str, float] | None = None
    source_fw: str = ""


class FrameworkScoring(BaseModel):
    components: list[ScoringComponent]
    rules: list[ScoringRule]
    grades: list[ScoringGrade]
    architecture: Literal["pillar", "flat", "staged", "canvas"] | None = None
    scale_config: ScaleConfig | None = None
    flat_config: FlatConfig | None = None
    staged_config: StagedConfig | None = None
    canvas_graph: CanvasGraph | None = None

    @model_serializer(mode="wrap")
    def _serialize(self, handler: SerializerFunctionWrapHandler):
        data = handler(self)
        for k in ("architecture", "scale_config", "flat_config", "staged_config", "canvas_graph"):
            if data.get(k) is None:
                data.pop(k, None)
        return data


class FrameworkEdit(BaseModel):
    """The editable fields; a field that is not sent stays as it is. `pillars` is read-only: sending it is a 422."""

    name: str | None = None
    theme: FrameworkTheme | None = None
    description: str | None = None
    standards: list[str] | None = None
    sectors: list[str] | None = None
    regions: list[str] | None = None
    unit: str | None = None
    schema_id: str | None = None
    pillars: FrameworkPillars | None = None
    pillar_map: dict[str, str] | None = None
    scoring: FrameworkScoring | None = None
    rule_ids: list[str] | None = None
    indicators: list[FrameworkIndicator] | None = None
    esma_disclosures: EsmaDisclosures | None = None

    @field_validator("name")
    @classmethod
    def _name_not_blank(cls, name: str | None) -> str | None:
        if name is not None and not name.strip():
            raise ValueError("name must not be blank")
        return name.strip() if name else name

    def sent(self) -> dict:
        """The fields the caller sent, nested defaults filled in (a sent null counts as not sent)."""
        return {k: v for k, v in self.model_dump().items() if k in self.model_fields_set and v is not None}


class FrameworkCreate(FrameworkEdit):
    name: str


class FrameworkVersion(BaseModel):
    framework_id: str
    version: int
    name: str
    theme: FrameworkTheme
    description: str
    standards: list[str]
    sectors: list[str]
    regions: list[str]
    unit: str
    schema_id: str | None
    pillars: FrameworkPillars
    pillar_map: dict[str, str] = Field(default_factory=dict)
    scoring: FrameworkScoring
    rule_ids: list[str]
    indicators: list[FrameworkIndicator] = Field(default_factory=list)
    esma_disclosures: EsmaDisclosures = Field(default_factory=EsmaDisclosures)
    project_id: str
    status: Literal["draft", "to_ratify", "live", "retired"]
    author: str
    created_at: str
    submitted_at: str | None
    ratified_by: str | None
    ratified_at: str | None


class FrameworkSummary(FrameworkVersion):
    live_version: int | None


class FrameworkList(BaseModel):
    frameworks: list[FrameworkSummary]


def default_scoring() -> dict:
    weights = {"ambition": ("Ambition", 25), "levers": ("Levers", 25), "resources": ("Resources", 20),
               "governance": ("Governance", 15), "delivery": ("Delivery", 15)}
    return {
        "components": [{"id": key, "name": name, "weight": weight, "metrics": []} for key, (name, weight) in weights.items()],
        "rules": [
            {"reads": "barrier", "field": "any_pillar", "comparator": "eq", "value": "blocks", "action": "cap", "amount": 55},
            {"reads": "barrier", "field": "any_pillar", "comparator": "eq", "value": "partly", "action": "cap", "amount": 70},
        ],
        "grades": [{"grade": "A", "min": 75}, {"grade": "B", "min": 55}, {"grade": "C", "min": 0}],
    }


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds")


def version_key(framework_id: str, version: int) -> str:
    return f"{framework_id}@{version}"


def blank_fields() -> dict:
    return {"name": "", "theme": {"source": "blank"}, "description": "", "standards": [], "sectors": [], "regions": [],
            "unit": "", "schema_id": None, "pillars": FrameworkPillars().model_dump(), "pillar_map": {},
            "scoring": default_scoring(), "rule_ids": [], "indicators": [],
            "esma_disclosures": EsmaDisclosures().model_dump()}


def _document(fields: dict, framework_id: str, version: int, author: str, project_id: str | None) -> dict:
    return {"framework_id": framework_id, "version": version, **fields, "project_id": project_id, "status": "draft",
            "author": author, "created_at": _now(), "submitted_at": None, "ratified_by": None, "ratified_at": None}


def seed_document() -> dict:
    """`Climate transition`, the framework today's transition screens work as; live from the start."""
    fields = {**blank_fields(), "name": "Climate transition", "standards": ["ISSB S2", "ESRS E1", "TPT", "GFANZ"],
              "sectors": ["Power", "Steel", "Cement", "Oil and gas"], "regions": ["European Union", "United States"],
              "unit": "tCO2e", "schema_id": "transition_plan_indicators"}
    return {**_document(fields, CLIMATE_ID, 1, "system", FLAGSHIP), "status": "live", "ratified_by": "system",
            "ratified_at": _now()}


def check_scoring(scoring: dict) -> None:
    """The rules the types cannot state: scale bounds, barrier values, grade letters, and grades stepping down to floor."""
    scale = scoring.get("scale_config") or {"min": 0.0, "max": 100.0}
    s_min = float(scale.get("min", 0.0))
    s_max = float(scale.get("max", 100.0))
    if s_max <= s_min:
        raise Invalid("Rating scale max must be greater than min.")
    letters = {g["grade"] for g in scoring["grades"]}
    for rule in scoring["rules"]:
        _check_rule(rule, letters)
    mins = [g["min"] for g in scoring["grades"]]
    if not mins or abs(mins[-1] - s_min) > 1e-6 or any(a <= b for a, b in zip(mins, mins[1:], strict=False)):
        raise Invalid(f"Grades must step down to {s_min:g}.")
    if scoring.get("canvas_graph"):
        _check_canvas(scoring["canvas_graph"])


def _check_canvas(graph: dict) -> None:
    """A directed cycle makes a canvas unreadable: Kahn's sort leaves its nodes (and what hangs behind them) unordered."""
    ids = {n["id"] for n in graph["nodes"]}
    edges = [(e["source"], e["target"]) for e in graph["edges"] if e["source"] in ids and e["target"] in ids]
    waiting = {i: sum(1 for _, t in edges if t == i) for i in ids}
    ready = [i for i, n in waiting.items() if n == 0]
    while ready:
        done = ready.pop()
        waiting.pop(done)
        for source, target in edges:
            if source == done and target in waiting:
                waiting[target] -= 1
                if waiting[target] == 0:
                    ready.append(target)
    if waiting:
        raise Invalid(f"Cycle in the canvas: {', '.join(sorted(waiting))}.")


def unscored_settings(scoring: dict) -> list[str]:
    """What a draft saves that `framework_engine` does not read: another architecture, a scale other than 0 to 100, rules
    with several conditions. A draft with any of these can be saved but not tried, submitted or ratified."""
    found = []
    if scoring.get("architecture") not in (None, "pillar"):
        found.append(f"architecture {scoring['architecture']}")
    s_min, s_max = (scoring.get("scale_config") or {}).get("min", 0.0), (scoring.get("scale_config") or {}).get("max", 100.0)
    if (s_min, s_max) != (0.0, 100.0):
        found.append(f"rating scale {s_min:g} to {s_max:g}")
    if any(rule.get("conditions") for rule in scoring["rules"]):
        found.append("compound rule conditions")
    return found


def check_scored(scoring: dict) -> None:
    unscored = unscored_settings(scoring)
    if unscored:
        raise Invalid(f"Not scored yet: {'; '.join(unscored)}.")


def _check_rule(rule: dict, letters: set[str]) -> None:
    compares = rule["comparator"] not in ("missing", "present")
    if rule["reads"] == "barrier":
        if rule["field"] not in (*PILLARS, "any_pillar"):
            raise Invalid(f"Unknown barrier pillar: {rule['field']}.")
        if compares and rule["value"] not in BARRIER_VALUES:
            raise Invalid("A barrier rule tests supports, partly or blocks.")
    elif rule["reads"] == "feasibility":
        if rule["field"] not in FEASIBILITY_FIELDS:
            raise Invalid(f"Unknown feasibility field: {rule['field']}.")
        if compares and not isinstance(rule["value"], int | float):
            raise Invalid("A feasibility rule compares with a number.")
    elif compares and rule["value"] in (None, ""):
        raise Invalid("A rule that compares needs a value.")
    if rule["action"] == "set_grade":
        if rule["amount"] not in letters:
            raise Invalid(f"Unknown grade: {rule['amount']}.")
    elif isinstance(rule["amount"], str):
        raise Invalid(f"{rule['action']} needs a number.")


def check_pillar_map(framework_id: str, pillar_map: dict[str, str]) -> None:
    """Which pillar a bundled criterion counts for: only Climate transition has bundled criteria, and only the four pillars exist."""
    if not pillar_map:
        return
    if framework_id != CLIMATE_ID:
        raise Invalid("Only Climate transition has bundled criteria.")
    bundled = {c.code for c in load_criteria()}
    for code, pillar in pillar_map.items():
        if code not in bundled:
            raise Invalid(f"Unknown bundled criterion: {code}.")
        if pillar not in PILLARS:
            raise Invalid(f"Unknown pillar: {pillar}.")


def _no_pillars(sent: dict) -> None:
    if "pillars" in sent:
        raise Invalid("Barrier criteria are edited on the Barriers step.")


def start(sent: dict, user: Principal, copied: dict | None) -> dict:
    """Version 1 of a new framework (its project is set by the store). With `copied`, every field not sent comes from
    that version, except the barrier map, which belongs to Climate transition."""
    _no_pillars(sent)
    framework_id = f"fw_{uuid.uuid4().hex[:12]}"
    check_pillar_map(framework_id, sent.get("pillar_map", {}))
    defaults = blank_fields()
    taken = (
        {k: copy.deepcopy(copied.get(k, defaults[k])) for k in EDITABLE if k not in ("name", "theme", "pillar_map")}
        if copied
        else {}
    )
    fields = {**defaults, **taken, **sent}
    check_scoring(fields["scoring"])
    return _document(fields, framework_id, 1, user.user_id, None)


def next_version(newest: dict, user: Principal) -> dict:
    if newest["status"] in ("draft", "to_ratify"):
        raise Conflict("This framework already has an open version.")
    defaults = blank_fields()
    fields = {k: copy.deepcopy(newest.get(k, defaults[k])) for k in EDITABLE}
    return _document(fields, newest["framework_id"], newest["version"] + 1, user.user_id, newest["project_id"])


def _own_draft(doc: dict, user: Principal, verb: str) -> None:
    if doc["status"] != "draft":
        raise Conflict(f"Only a draft can be {_PAST[verb]}.")
    if doc["author"] != user.user_id:
        raise Forbidden(f"Only the author can {verb} this draft.")


def edit(doc: dict, patch: dict, user: Principal) -> dict:
    _own_draft(doc, user, "edit")
    _no_pillars(patch)
    check_pillar_map(doc["framework_id"], patch.get("pillar_map", {}))
    changed = {**doc, **patch}
    check_scoring(changed["scoring"])
    return changed


def submit(doc: dict, user: Principal, known_schemas: set[str], scorecard_groups: set[str] | None = None) -> dict:
    """`scorecard_groups`: the group ids of the project's ratified scorecard, or None when it has none."""
    _own_draft(doc, user, "submit")
    if not doc["sectors"]:
        raise Invalid("Pick at least one sector.")
    if not doc["schema_id"]:
        raise Invalid("Pick a schema.")
    if abs(sum(c["weight"] for c in doc["scoring"]["components"]) - 100) > 1e-6:
        raise Invalid("Weights must add up to 100.")
    if doc["schema_id"] not in known_schemas:
        raise Invalid(f"Unknown schema: {doc['schema_id']}.")
    check_scored(doc["scoring"])
    if scorecard_groups is not None:
        unread = [f"{c['name']} ({c['id']})" for c in doc["scoring"]["components"]
                  if not c.get("metrics") and c["id"] not in scorecard_groups]
        if unread:
            raise Invalid(f"No scorecard group has the id of: {', '.join(unread)}. Add a group with that id in the Scorecard Builder, "
                          f"or remove the component. The ratified scorecard has: {', '.join(sorted(scorecard_groups))}.")
    return {**doc, "status": "to_ratify", "submitted_at": _now()}


def send_back(doc: dict, user: Principal) -> dict:
    if ROLE_RANK[user.role] < ROLE_RANK["approver"]:
        raise Forbidden("Only an approver can return a version.")
    if doc["status"] != "to_ratify":
        raise Conflict("Only a submitted version can be returned.")
    return {**doc, "status": "draft", "submitted_at": None}


def ratify(doc: dict, user: Principal) -> dict:
    """Four eyes: an approver who is not the author makes the version live (the store retires the old live one)."""
    if ROLE_RANK[user.role] < ROLE_RANK["approver"]:
        raise Forbidden("Only an approver can ratify.")
    if doc["author"] == user.user_id:
        raise Forbidden("A second person must ratify this framework.")
    if doc["status"] != "to_ratify":
        raise Conflict("Only a submitted version can be ratified.")
    check_scored(doc["scoring"])
    return {**doc, "status": "live", "ratified_by": user.user_id, "ratified_at": _now()}


def deletable(doc: dict, user: Principal) -> Conflict | Forbidden | None:
    """Why a delete is refused, or None."""
    try:
        _own_draft(doc, user, "delete")
    except (Conflict, Forbidden) as refusal:
        return refusal
    return None


def summary(newest: dict, versions: list[dict]) -> dict[str, Any]:
    """The newest version with the number of the live one, as the list shows it."""
    live = [v["version"] for v in versions if v["status"] == "live"]
    return {**newest, "live_version": live[0] if live else None}
