"""What the values of a theme's schema look like to a reader (spec theme-lab-values): the state of their reading, the fields and the rows."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from arp.db.runs import RunStore
from arp.domains.argus.public import rule_sentence
from arp.domains.rd_lab.theme_builder import values_check
from arp.domains.rd_lab.theme_builder.companies import ValuesLine, run_state
from arp.domains.rd_lab.theme_builder.ratings import CompanyRating
from arp.domains.rd_lab.theme_builder.values import (
    Plan,
    Stored,
    StoredValue,
    ThemeValues,
    at_the_limit,
    is_error,
    key_of,
    owner_of,
    values_runs,
)
from arp.domains.rd_lab.theme_builder.values_decisions import ValueDoc, decision_for
from arp.job_runtime.job_manager import COST_STOP
from arp.research.taxonomy_schema import GROUPS, VALUE_OF
from arp.schemas.common import CompanyRef, RunManifest
from arp.schemas.datapoints import DataPointSchema, ValueState

Status = Literal["not_stated", "error", "doubtful", "clear"]
SENTENCES = {
    "not_grounded": "The quote was not found in the report.", "verifier_disagrees": "The second model does not agree.",
    "conflict": "The sources contradict each other.", "low_confidence": "ARP is not sure.", "auto_corrected": "ARP corrected the unit or the period."}
OTHER = "ARP marks this value for a check."


class ThemeValueDecision(BaseModel):
    """What a person decided about one value (slice 2)."""

    state: Literal["approved", "corrected", "rejected"]
    value: str | float | bool | None
    by: str
    at: str
    note: str | None


class ThemeValueField(BaseModel):
    field_id: str
    key: str | None  # the key of a value ARP generates; null for an own value
    name: str
    activity_id: str | None  # null for an "other value"
    activity: str | None
    type: str
    unit: str | None
    allowed_values: list[str] = []  # the answers of a field of the type `enum`
    group: str | None = None  # the group of the window "Draft Schema" (`GROUPS`); null for an own value


class ThemeValueRow(BaseModel):
    company_id: str
    name: str
    field_id: str
    status: Status
    value: str | float | bool | None
    text: str | None
    unit: str | None
    period: str | None
    quote: str | None
    title: str | None
    page: int | None
    url: str | None
    confidence: float | None
    reasons: list[str]
    warnings: list[str] = Field(default_factory=list, description="Plain sentences about a big change from the year before or the report before; they do not make the value doubtful.")
    decision: ThemeValueDecision | None = None
    approved_by: str | None = None  # who approved this clear value, and when; null for any other
    approved_at: str | None = None


class ThemeValuesView(BaseModel):
    state: Literal["off", "not_started", "running", "stopping", "stopped", "failed", "finished"]
    reason: Literal["limit", "cost"] | None
    done: int | None
    total: int | None
    cost_usd: float | None
    cost_limit_usd: float | None
    missing: int  # companies of the theme with at least one value that is not read yet
    schema_version: int | None
    fields: list[ThemeValueField]
    rows: list[ThemeValueRow]
    profiles: list[str] = Field(default_factory=list, description="The profiles the rows were read with, by their labels.")
    profile_changed: bool = Field(default=False, description="The settings of the theme's profile differ from those of a row.")
    read_at: str | None = Field(default=None, description="When the newest of the values was read.")
    old_rows: int = Field(default=0, description="Companies that a reading of everything, which was stopped, has not reached: their old rows count.")


def group_name(key: str | None) -> str | None:
    """The name of the group a generated value stands in, from its key. `FieldDefinition.group` is not it: there it names the activity."""
    names = {group_id: name for group_id, name, _question in GROUPS}
    return names[VALUE_OF[key].group] if key else None


def rule_names(schema: DataPointSchema) -> dict[tuple[str, str], str]:
    """What each rule of the schema says, by its field and the id of its check. The id alone is made by the app and means nothing to a reader."""
    return {(f.field_id, f"rule.{r.rule_id}"): rule_sentence(r, f.field_id, schema).rstrip(".") for f in schema.fields for r in f.rules}


def status_of(value: StoredValue, threshold: float, rules: dict[tuple[str, str], str] | None = None) -> tuple[Status, list[str]]:
    """Whether a stored answer is not stated, failed, doubtful or clear, and why it is doubtful. Only the answer decides: the routing of the extraction plays no part.
    `rules`: `rule_names` of the schema; a rule that is not in it any more keeps its id."""
    if is_error(value):
        return "error", []
    if value.value is None or value.value is False or value.state in (ValueState.NOT_FOUND.value, ValueState.NOT_APPLICABLE.value):
        return "not_stated", []
    reasons = [SENTENCES.get(code, OTHER) for code in value.review_reasons]
    reasons += [] if value.grounded else [SENTENCES["not_grounded"]]
    reasons += [SENTENCES["conflict"]] if value.conflicting else []
    reasons += [f"A rule is broken: {(rules or {}).get((value.field_id, c.check_id), c.check_id.removeprefix('rule.'))}." if c.check_id.startswith("rule.") else c.detail if c.check_id == "critical_review" else OTHER for c in value.checks]
    reasons += [SENTENCES["low_confidence"]] if value.confidence < (threshold if value.send_below is None else value.send_below) else []  # the row is judged by the reading it comes from
    reasons = list(dict.fromkeys(reasons))
    return ("doubtful", reasons) if reasons else ("clear", [])


def values_line(run_store: RunStore, taxonomy_id: str, version: int, switch: bool, theme_runs: list[RunManifest]) -> ValuesLine | None:
    """The run of values for the page of the run: the newest one of the version; with the switch on and none for the newest theme run, `not_started`."""
    newest = next(iter(values_runs(run_store, taxonomy_id, version)), None)
    if newest is None or at_the_limit(theme_runs, newest):
        return ValuesLine(state="not_started", done=None, total=None, cost_usd=None) if switch else None
    return ValuesLine(state=run_state(newest), done=newest.completed_count, total=newest.company_count, cost_usd=round(newest.estimated_cost_usd, 6))


def row_of(rating: CompanyRating, value: StoredValue, judged: tuple[Status, list[str]], doc: ValueDoc) -> ThemeValueRow:
    """One row: the answer as read, then what a person decided about it. A rejected value counts as not stated, a corrected one as clear;
    its `text` stays what the report prints."""
    (status, reasons), company_id = judged, rating.company_id
    decided = decision_for(doc, company_id, value.field_id, value.read_at)
    shown, text = value.value, value.text
    if decided is not None and decided.state == "rejected":
        status, reasons = "not_stated", []
    elif decided is not None and decided.state == "corrected":
        status, reasons, shown = "clear", [], decided.value
    elif status in ("not_stated", "error"):
        shown = None
    approval = decided if status == "clear" and decided is not None and decided.state == "approved" else None  # the group "Approve all" is a decision like the others
    blank = status in ("not_stated", "error")
    return ThemeValueRow(
        company_id=company_id, name=rating.name, field_id=value.field_id, status=status, value=None if blank else shown, text=None if blank else text,
        unit=value.unit, period=value.period, quote=value.quote, title=value.title, page=value.page, url=value.url,
        confidence=None if status == "not_stated" else value.confidence, reasons=reasons, warnings=[] if blank else value.warnings,
        decision=ThemeValueDecision(state=decided.state, value=decided.value if decided.state == "corrected" else shown, by=decided.by, at=decided.at, note=decided.note)
        if decided is not None else None,
        approved_by=approval.by if approval else None, approved_at=approval.at if approval else None)


def values_and_plan(reading: ThemeValues, switch: bool, doc: ValueDoc | None = None) -> tuple[ThemeValuesView, Plan]:
    """The values of the newest released schema for the companies that are in the theme now, with what a person decided about them (`doc`),
    and the plan with the companies they were made for."""
    run_store, taxonomy_id = reading.run_store, reading.taxonomy_id
    runs = values_runs(run_store, taxonomy_id)
    theme_runs = reading.runs()
    newest = next((r for r in runs if r.params.get("taxonomy_version") == reading.version), None)
    if newest is None and runs and run_state(runs[0]) == "finished":  # read for another version of the theme, whose rows count here too; only its own page can stop or continue one
        newest = runs[0]
    schema = reading.schema()
    if newest is None or at_the_limit(theme_runs, newest):
        reason = "limit" if at_the_limit(theme_runs, newest) else None
        header = {"state": "not_started" if switch else "off", "reason": reason, "done": None, "total": None, "cost_usd": None, "cost_limit_usd": None}
    else:
        state = run_state(newest)
        header = {"state": state, "reason": "cost" if state == "stopped" and newest.params.get("stop_reason") == COST_STOP else None,
                  "done": newest.completed_count, "total": newest.company_count, "cost_usd": round(newest.estimated_cost_usd, 6),
                  "cost_limit_usd": newest.params.get("cost_limit_usd")}
    if schema is None:
        return ThemeValuesView(**header, missing=0, schema_version=None, fields=[], rows=[]), Plan({}, {}, [])
    stored = Stored.of(run_store, runs)
    plan = reading.plan(schema, stored)
    names = {a.activity_id: a.name for a in reading.taxonomy.theme.activities}
    fields, order = [], {}
    for definition in schema.fields:
        owner = owner_of(definition.field_id, taxonomy_id, reading.activity_ids)
        order[definition.field_id] = len(order)
        fields.append(ThemeValueField(
            field_id=definition.field_id, key=key_of(definition.field_id, taxonomy_id, owner), name=definition.name, activity_id=owner,
            activity=names.get(owner) if owner else None, type=definition.data_type.value, unit=definition.unit, allowed_values=definition.allowed_values or [],
            group=group_name(key_of(definition.field_id, taxonomy_id, owner))))
    threshold, rules = reading.settings.confidence_review_threshold, rule_names(schema)
    by_company: dict[str, list[str]] = {}
    for company_id, field_id in stored.rows:
        if field_id in order:
            by_company.setdefault(company_id, []).append(field_id)
    doc = doc or ValueDoc()
    checked = values_check.shown(schema, {r.company_id: CompanyRef(company_id=r.company_id, name=r.name) for r in plan.ratings}, stored)
    specs = {f.field_id: f for f in schema.fields}
    rows = []
    for rating in sorted(plan.ratings, key=lambda r: r.name.casefold()):
        for field_id in sorted(by_company.get(rating.company_id, ()), key=order.__getitem__):
            key = (rating.company_id, field_id)
            decision = decision_for(doc, rating.company_id, field_id, stored.rows[key].read_at)
            row = values_check.decided(checked[key], specs[field_id], stored.before.get(key), decision.state if decision else None, decision.value if decision else None)
            rows.append(row_of(rating, row, status_of(row, threshold, rules), doc))
    read = [stored.rows[(r.company_id, f)] for r in plan.ratings for f in by_company.get(r.company_id, ()) if f in order]
    now = reading.chosen().run_params(reading.settings)["settings_hash"]
    return ThemeValuesView(
        **header, missing=len(plan.wanted), schema_version=schema.version, fields=fields, rows=rows, profiles=sorted({v.profile for v in read if v.profile}),
        profile_changed=any(v.settings_hash not in (None, now) for v in read), read_at=max((v.read_at for v in read), default=None),
        old_rows=_old_rows(run_store, newest)), plan


def _old_rows(run_store: RunStore, newest: RunManifest | None) -> int:
    """The companies a reading of everything has not reached yet, while it is stopped or failed (a running one is still on its way)."""
    if newest is None or not newest.params.get("again_all") or run_state(newest) in ("running", "stopping", "finished"):
        return 0
    return len(set(newest.params.get("wanted") or {}) - {r["company_id"] for r in run_store.read_results(newest.run_id)})
