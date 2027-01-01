"""The findings book of a project: every kind of error its runs made, the strategy against it, and the rules learned from it.

Each analysis goes through all findings. A rule that worked in another project with the same field is tried first; for the
rest `strategies.py` works words out and tries them on the same case and on every value known to be right. What passes goes
live in the project's schema for the next run. What no rule settles stays open and says who can settle it, so the book is
closed only when no checked value is wrong or missing any more. Held-out values never enter the book."""

from __future__ import annotations

import logging
from collections import defaultdict
from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from arp.checks.stop_words import CHECK_ID, says
from arp.config import Settings
from arp.db.fields import SchemaRegistry
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.runs import RunStore
from arp.db.session import require_dsn
from arp.domains.argus.projects import store
from arp.domains.argus.projects.model import Project
from arp.domains.argus.projects.rules import DraftRules, FieldWording, ObjectTypeChange, save_rules
from arp.domains.argus.projects.store import Conflict, NotFound
from arp.domains.argus.projects.strategies import Known, Rule, SchemaNote, SpecialCaseCount, Trial, best, candidates, try_rule
from arp.domains.argus.projects.yardstick import Cause, Finding
from arp.job_runtime.review_queue import effective_decisions
from arp.schemas.common import new_id
from arp.schemas.datapoints import DataPointSchema
from arp.schemas.review import results_field_key

logger = logging.getLogger(__name__)

NAMESPACE = "argus_findings"
AGENT = "calibration agent"
MAX_CASES = 20  # shown of one entry; the counts are complete
MAX_PAGE_WORDS = 60  # of an object type (`ObjectType.page_words`)

STRATEGIES: dict[str, str] = {
    "page_not_found": "Find a word of the lost page that brings it back without many other pages",
    "picture_page": "Read the words in the picture, then search the page again",
    "value_missed": "Ask again for every figure with a fitting unit that nobody read, then make the instruction clearer",
    "wrong_answer": "Find a word beside the value that no right value has, and stop such values; then make the instruction clearer",
    "wrong_year": "Find a word beside the value that no right value has, and stop such values; then make the instruction clearer",
    "wrong_value": "Find a word beside the value that no right value has, and stop such values; then make the instruction clearer",
    "unit": "Learn what the printed unit means from the checked values that carry it",
    "unsure": "Ask both readers again about the point they differ on, then show the page to a person",
}

State = Literal["learned", "to_try", "ask_model", "person", "settled"]
_STATE_OF_FIX: dict[str, State] = {"proposal": "to_try", "wording": "ask_model", "person": "person"}


class LearnedRule(Rule):
    rule_id: str
    cases: list[str] = Field(description="Fact ids of the errors it was learned from; empty when it comes from another project.")
    active: bool = True
    learned_at: str
    helped: int = Field(default=0, description="Wrong values it stopped, or known values on pages only it brings.")
    fired_wrongly: int = Field(default=0, description="Right values it stopped, or reports it makes far longer.")


class ErrorCase(BaseModel):
    fact_id: str
    company: str
    expected: str
    read: str | None
    detail: str
    settled: bool = False


class ErrorKind(BaseModel):
    """One kind of error in one field."""

    field_id: str
    cause: Cause
    strategy: str
    state: State
    cases: list[ErrorCase] = Field(description="The open ones first; at most 20 are sent.")
    open: int
    settled: int
    first_seen: str


class FindingsBook(BaseModel):
    """`GET /api/argus/projects/{id}/findings`. The project is done when `open_cases` and `open_figures` are 0."""

    entries: list[ErrorKind] = []
    rules: list[LearnedRule] = []
    open_cases: int = 0
    settled_cases: int = 0
    open_figures: int = Field(default=0, description="Printed figures of the newest run on which the two readers do not agree what they are.")
    late_figures: int = Field(default=0, description="Values of the newest run found only when the loop asked again.")
    special_cases: list[SpecialCaseCount] = Field(default=[], description="The kinds of special case the newest run met, the unknown ones first.")
    schema_notes: list[SchemaNote] = Field(default=[], description="Where the critical review of the newest run found two readings of the schema.")
    updated_at: str | None = None


class RuleSwitch(BaseModel):
    """`PUT /api/argus/projects/{id}/findings/rules/{rule_id}`."""

    model_config = ConfigDict(extra="forbid")

    active: bool


# --- the stored book -------------------------------------------------------------------------------------------------


def _repo(settings: Settings) -> JsonDocumentRepo:
    return JsonDocumentRepo(require_dsn(settings), NAMESPACE)


def _load(project_id: str, settings: Settings) -> FindingsBook:
    return FindingsBook.model_validate(_repo(settings).get(project_id) or {})


def get(project_id: str, settings: Settings) -> FindingsBook:
    book = _load(store.get_project(project_id).project_id, settings)
    return book.model_copy(update={"entries": [e.model_copy(update={"cases": e.cases[:MAX_CASES]}) for e in book.entries]})


def switch(project_id: str, rule_id: str, active: bool, by: str, settings: Settings) -> FindingsBook:
    """A person turns a learned rule off or on again. One that is off is never learned a second time."""
    project, book = store.get_project(project_id), _load(project_id, settings)
    if rule_id not in {r.rule_id for r in book.rules}:
        raise NotFound("Rule not found.")
    if project.schema_ref is None:
        raise Conflict("Copy a schema first.")
    rules = [r.model_copy(update={"active": active}) if r.rule_id == rule_id else r for r in book.rules]
    ref = project.schema_ref
    _go_live(project_id, SchemaRegistry(require_dsn(settings)).get(ref.schema_id, ref.version), rules, by)
    _repo(settings).update(project_id, lambda cur: {**(cur or {}), "rules": [
        {**r, "active": active} if r["rule_id"] == rule_id else r for r in (cur or {}).get("rules", [])]})
    return get(project_id, settings)


def _go_live(project_id: str, schema: DataPointSchema, rules: list[LearnedRule], by: str) -> None:
    """Writes the words of the active rules into the project's schema and takes those of the others out."""
    words: dict[tuple[str, str], list[str]] = {("stop_word", f.field_id): list(f.check_config.stop_words) for f in schema.fields}
    words |= {("page_word", t.type_id): list(t.page_words) for t in schema.object_types}
    before = {k: list(v) for k, v in words.items()}
    for rule in rules:
        mine = words.get((rule.kind, rule.on), [])
        if rule.active and rule.word not in mine:
            mine.append(rule.word)
        elif not rule.active and rule.word in mine:
            mine.remove(rule.word)
    changed = {k: v for k, v in words.items() if v != before[k]}
    if changed:
        save_rules(project_id, by, DraftRules(
            fields={on: FieldWording(check_config={"stop_words": v}) for (kind, on), v in changed.items() if kind == "stop_word"},
            object_types={on: ObjectTypeChange(page_words=v) for (kind, on), v in changed.items() if kind == "page_word"}))


# --- learning --------------------------------------------------------------------------------------------------------


def learn(project: Project, known: Known, fixes: dict[tuple[str, str], str], run_ids: list[str], run_store: RunStore, settings: Settings) -> FindingsBook:
    """Goes through the findings of the newest run, puts what it learned live and stores the book. `fixes`: (field id, cause)
    -> `OpenError.fix`. Blocking."""
    book = _load(project.project_id, settings)
    kept = [_still_there(r, known) for r in book.rules]
    new = _new_rules(kept, _elsewhere(project.project_id, known, settings), known)
    schema = known.schema
    try:
        _go_live(project.project_id, schema, [*kept, *new], AGENT)
    except Conflict:  # somebody changed the schema meanwhile: the next analysis learns it again
        logger.info("the rules learned for %s wait for the next analysis: its schema changed", project.project_id)
        new = []
    decided = _decisions(run_ids, run_store)
    rules = [_counted(r, known, decided) for r in [*kept, *new]]
    entries = _entries(book.entries, rules, known, fixes)
    late, open_figures = known.unread_figures()
    done = FindingsBook(entries=entries, rules=rules, open_cases=sum(e.open for e in entries), settled_cases=sum(e.settled for e in entries), open_figures=open_figures,
                late_figures=late, special_cases=known.special_cases(), schema_notes=known.schema_notes(), updated_at=_now())
    _repo(settings).put(project.project_id, done.model_dump(mode="json"))
    return done


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _still_there(rule: LearnedRule, known: Known) -> LearnedRule:
    """A rule whose word somebody took out of the schema by hand is off."""
    return rule if not rule.active or rule.word in known.words(rule) else rule.model_copy(update={"active": False})


def _elsewhere(project_id: str, known: Known, settings: Settings) -> list[Rule]:
    """The rules that work in other projects for a field or object type this project has as well."""
    here = {("stop_word", f.source_field_id or f.field_id): f.field_id for f in known.fields.values()}
    here |= {("page_word", t): t for t in known.types}
    return [Rule(kind=r["kind"], word=r["word"], on=here[r["kind"], r["source"]], source=r["source"])
            for key, doc in _repo(settings).list_items() if key != project_id for r in doc.get("rules") or []
            if r["active"] and not r["fired_wrongly"] and (r["kind"], r["source"]) in here]


def _new_rules(kept: list[LearnedRule], elsewhere: list[Rule], known: Known) -> list[LearnedRule]:
    """Rules of other projects that do no harm here, then one for each finding that no rule settles yet."""
    seen = {_key(r) for r in kept}  # one a person turned off as well
    settled = {i for r in kept if r.active for i in try_rule(r, known).fixed}
    new: list[LearnedRule] = []

    def add(rule: Rule, trial: Trial) -> None:
        if _key(rule) in seen or (rule.kind == "page_word" and len(known.words(rule)) + sum(n.on == rule.on for n in new) >= MAX_PAGE_WORDS):
            return
        seen.add(_key(rule))
        settled.update(trial.fixed)
        new.append(LearnedRule(**rule.model_dump(), rule_id=new_id("rule"), cases=sorted(trial.fixed), learned_at=_now()))

    for rule in elsewhere:
        if (trial := try_rule(rule, known)).harmless:
            add(rule, trial)
    for finding in known.findings:
        if finding.fact_id not in settled and (found := best([r for r in candidates(finding, known) if _key(r) not in seen], known)):
            add(*found)
    return new


def _key(rule: Rule) -> tuple[str, str, str]:
    return rule.kind, rule.on, rule.word


# --- counting --------------------------------------------------------------------------------------------------------


def _decisions(run_ids: list[str], run_store: RunStore) -> list[tuple[dict, str]]:
    """The decided rows that a learned word had stopped, with the decision."""
    out = []
    for run_id in run_ids:
        decisions = effective_decisions(run_store, run_id)
        for record in run_store.read_results(run_id) if decisions else []:
            out += [(row, str(decision.get("decision"))) for row in record.get("fields") or []
                    if any(c.get("check_id") == CHECK_ID and c.get("outcome") == "fail" for c in row.get("checks") or [])
                    and (decision := decisions.get(results_field_key(record, row)))]
    return out


def _counted(rule: LearnedRule, known: Known, decided: list[tuple[dict, str]]) -> LearnedRule:
    trial = try_rule(rule, known)
    if rule.kind == "page_word":
        only = known.pages_of_word(rule.on, rule.word)
        return rule.model_copy(update={"fired_wrongly": trial.harmed, "helped": sum(
            f.page in only.get(f.company_id, ()) and known.fields[f.field_id].object_type == rule.on for f in known.facts.values())})
    mine = [decision for row, decision in decided if row.get("field_id") == rule.on and says(row, [rule.word])]
    right = mine.count("approve")
    return rule.model_copy(update={"helped": max(len(mine) - right, len(trial.fixed)), "fired_wrongly": max(right, trial.harmed)})


# --- the entries -----------------------------------------------------------------------------------------------------


def _entries(before: list[ErrorKind], rules: list[LearnedRule], known: Known, fixes: dict[tuple[str, str], str]) -> list[ErrorKind]:
    """The entries of the book with this run's findings: a case is settled once a run that read its report has it right."""
    old = {(e.field_id, e.cause): e for e in before if e.field_id in known.fields}
    now: dict[tuple[str, str], dict[str, Finding]] = defaultdict(dict)
    for f in known.findings:
        now[f.field_id, f.cause][f.fact_id] = f
    wrong_now = {f.fact_id for f in known.findings}
    stopped = {i for r in rules if r.active for i in try_rule(r, known).fixed}
    out = []
    for key in dict.fromkeys([*now, *old]):
        entry, found = old.get(key), now.get(key, {})
        cases = [_case(f, known) for f in found.values()]
        cases += [c.model_copy(update={"settled": c.settled or (c.fact_id in known.facts and c.fact_id not in wrong_now)})
                  for c in (entry.cases if entry else []) if c.fact_id not in found and (c.settled or c.fact_id not in wrong_now)]
        if cases:
            cases.sort(key=lambda c: c.settled)
            n_open = sum(not c.settled for c in cases)
            out.append(ErrorKind(field_id=key[0], cause=key[1], strategy=STRATEGIES[key[1]], cases=cases,  # type: ignore[arg-type]
                             state=_state(cases, stopped, fixes.get(key), entry), open=n_open, settled=len(cases) - n_open,
                                 first_seen=entry.first_seen if entry else _now()))
    return sorted(out, key=lambda e: (e.state == "settled", e.cause == "unsure", -e.open))


def _state(cases: list[ErrorCase], stopped: set[str], fix: str | None, before: ErrorKind | None) -> State:
    still = [c for c in cases if not c.settled]
    if not still:
        return "settled"
    if all(c.fact_id in stopped for c in still):
        return "learned"
    return _STATE_OF_FIX[fix] if fix else before.state if before else "person"


def _case(f: Finding, known: Known) -> ErrorCase:
    return ErrorCase(fact_id=f.fact_id, company=known.company(f.company_id), expected=f.expected, read=f.read, detail=f.detail)
