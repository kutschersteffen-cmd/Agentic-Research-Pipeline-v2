"""What Ask ARP does for calculations (spec calculation-workbench, "In the chat"). ARP only prepares: the card of a formula, of a case
or of a run, with what would change. Nothing is stored or started until the person presses the button, which calls `apply`."""

from __future__ import annotations

import asyncio
import re
from typing import Any

from pydantic import BaseModel, ConfigDict, ValidationError

from arp.config import get_settings
from arp.core.auth import ROLE_RANK, Principal
from arp.core.rule_formula import FormulaError, FormulaField, fit
from arp.domains.argus.calculations import cases as case_bodies
from arp.domains.argus.calculations import compute, draft, service, store
from arp.domains.argus.calculations.agent import company_of, stores
from arp.domains.argus.calculations.model import in_base, read_way
from arp.domains.argus.calculations.solve import held
from arp.domains.argus.calculations.views import CaseBody, CaseInput, NewCase, ResultView
from arp.domains.argus.projects import results as project_results
from arp.domains.argus.projects import store as projects
from arp.domains.argus.projects.model import Project
from arp.domains.argus.projects.store import Invalid, ProjectError
from arp.extraction.formula_draft import FormulaDraftRefused
from arp.platform.llm.base import LLMClient

FORMULA, CASE, RUN = "propose_calculation", "propose_calculation_case", "run_calculations"
CHANGES = (FORMULA, CASE, RUN)
NO_PROJECT = "Open the project in Argus and ask there. ARP calculates within one project."
READ_ONLY = "Your role can read but not change records."
OTHER = "ARP can suggest a formula or a case and run the calculations. Release and approve in the tab Calculations."
READS = ("list_calculations", "explain_calculation")
NAMES_LIMIT = 50
OLDER_CHANGES = ("commitment", "next_step")


class FormulaArgs(BaseModel):
    model_config = ConfigDict(extra="ignore")
    calculation: str | None = None
    text: str | None = None


class ValueArgs(BaseModel):
    model_config = ConfigDict(extra="ignore")
    field: str | None = None
    year: int | None = None
    number: float | None = None
    unit: str | None = None
    source: str | None = None
    leave_out: bool | None = None


class CaseArgs(BaseModel):
    model_config = ConfigDict(extra="ignore")
    calculation: str | None = None
    company: str | None = None
    year: int | None = None
    values: list[ValueArgs] = []
    formula: str | None = None
    reason: str | None = None


def is_change(capability: str | None, context: dict[str, Any]) -> bool:
    """A change of calculations: one of the three, or anything but today's two changes where the person has a project open."""
    return capability in CHANGES or (bool(context.get("project_id")) and capability not in OLDER_CHANGES)


def read_args(capability: str, args: dict[str, Any], context: dict[str, Any]) -> dict[str, Any] | str | None:
    """The arguments of the two reads of calculations as the project of the page gives them: `project_id` always, `calculation`, `company` and `year`
    where the model left them out. The text says why there is no project; None: not a read of calculations, or no page asked (MCP and the
    replay of a stored read name their project themselves)."""
    if capability not in READS or not context:
        return None
    if not context.get("project_id"):
        return NO_PROJECT
    out = {**args, "project_id": context["project_id"]}
    if capability == "explain_calculation":
        for key, page in (("calculation", "calculation_id"), ("company", "company_id"), ("year", "year")):
            if out.get(key) is None and context.get(page) is not None:
                out[key] = context[page]
    return out


def names_line(context: dict[str, Any]) -> str:
    """`Calculations of the open project: <name> reads <inputs>; …` for the router prompt, '' without a project or a calculation: the model
    writes the names of the person's words, and these are the ones that count."""
    if not context.get("project_id"):
        return ""
    try:
        project = projects.get_project(context["project_id"])
        found = []
        for row in store.list_rows(project.project_id)[:NAMES_LIMIT]:
            try:
                _, _, calculation, stored = service.released_calculation(project, row.calculation_id)
                names = {f.id: f.name for f in calculation.fields}
                found.append(f"{row.name} reads {', '.join(names.get(i, i) for i in compute.field_ids(*stored['ways']))}")
            except ProjectError:
                found.append(row.name)  # not released yet: only its name
    except ProjectError:
        return ""
    return "Calculations of the open project: " + "; ".join(found) if found else ""


def failed(error: str) -> dict[str, Any]:
    return {"status": "failed", "error": error}


async def prepare(capability: str | None, raw: dict[str, Any] | None, question: str, context: dict[str, Any], who: Principal, llm: LLMClient) -> dict[str, Any]:
    """The turn's outcome: a card (`proposal`), or the text that says what is missing. Nothing is stored."""
    if ROLE_RANK.get(who.role, -1) < ROLE_RANK["analyst"]:
        return failed(READ_ONLY)
    if not context.get("project_id"):
        return failed(NO_PROJECT)
    try:
        project = await asyncio.to_thread(projects.get_project, context["project_id"])
        if capability == FORMULA:
            card = await _formula(project, FormulaArgs.model_validate(raw or {}), question, context, llm)
        elif capability == CASE:
            card = await asyncio.to_thread(_case, project, CaseArgs.model_validate(raw or {}), question, context)
        elif capability == RUN:
            card = await asyncio.to_thread(_run, project)
        else:
            return failed(OTHER)
    except ValidationError as exc:
        return failed(f"ARP could not read the change: {exc.errors()[0]['msg']}")
    except (ProjectError, FormulaDraftRefused) as exc:
        return failed(str(exc))
    return {"status": "done", "proposal": card}


# --- the formula --------------------------------------------------------------------------------------------------------


async def _formula(project: Project, args: FormulaArgs, question: str, context: dict[str, Any], llm: LLMClient) -> dict[str, Any]:
    reference = args.calculation or context.get("calculation_id")
    if not reference:
        raise Invalid("Say which calculation you mean.")
    text = (args.text or "").strip()
    if not text:
        raise Invalid("Say the formula, or what to calculate.")
    at = await asyncio.to_thread(service.locate, project, reference)
    service.check_creatable(at)  # before the model is asked: a field the extraction calculates gets no card
    formula = _typed(text, question) or text  # as typed, whatever the model made of the lines
    if "[" not in formula:
        formula = await draft.draft_way(formula, at.result, at.schemas.for_parsing(at.addon_id), llm)
    return await asyncio.to_thread(_formula_card, project, at, formula)


def _typed(text: str | None, question: str) -> str | None:
    """The passage of the question that is `text` apart from white space: the model may join the lines of a formula the person typed in
    several, and the formula is stored as typed."""
    words = (text or "").split()
    found = re.search(r"\s+".join(re.escape(w) for w in words), question) if words else None
    return found.group(0) if found else None


def _formula_card(project: Project, at: service.Located, formula: str) -> dict[str, Any]:
    service.formula_body(project, at, formula)  # the refusal of a formula with an error
    now = service.released_ways(project, at)
    return _card("suggestion", "Suggest a formula", f"{project.name}: {at.name}", [_row("Formula", "\n".join(now) or None, formula)],
                 {"do": "formula", "project_id": project.project_id, "calculation": at.row.calculation_id if at.row else at.field_id, "formula": formula})


# --- the case -----------------------------------------------------------------------------------------------------------


def _case(project: Project, args: CaseArgs, question: str, context: dict[str, Any]) -> dict[str, Any]:
    run_store, flows = stores()
    reference = args.calculation or context.get("calculation_id")
    if not reference:
        raise Invalid("Say which calculation you mean.")
    row, schemas, calculation, stored = service.released_calculation(project, service.find(project, reference).calculation_id)
    names = project_results.company_names(project)
    wanted = args.company or context.get("company_id")
    if not wanted:
        raise Invalid("Say which company you mean.")
    company = company_of(project, wanted)
    year = args.year or context.get("year") or project_results.default_year(project, run_store, flows)
    if not year:
        raise Invalid("Say which year you mean.")
    name = names[company]
    if not args.values and not args.formula:
        raise Invalid(f"Say what is different for {name}: a value of its own, an input to leave out, or a formula.")
    approved = next((c.body for c in store.cases_in_state([row.calculation_id], "approved") if (c.company_id, c.year) == (company, year)), None)
    base = case_bodies.body_of(approved) if approved else CaseBody()
    typed = (args.formula or "").strip()
    formula = (_typed(typed, question) or typed or base.formula or "").strip() or None
    try:
        trees = [read_way(formula, calculation.result, schemas.for_parsing(row.addon_id), calculation.group)] if formula else stored["ways"]
        reads = set(compute.field_ids(*trees))
    except FormulaError as why:
        raise Invalid(why.message) from why
    chosen = _fields(args.values, calculation.fields, reads, row.name)
    values = _values(args.values, chosen, year, question)
    body = CaseBody(values=({k: v for k, v in (base.values or {}).items() if k.partition("@")[0] in reads} | values) or None,
                    parts=base.parts, formula=formula, accepted=base.accepted)
    reason = (args.reason or "").strip()
    if not reason:
        raise Invalid(f"Say why {name} is different.")
    new = NewCase(company_id=company, year=year, body=body, reason=reason)
    return _case_card(project, row, new, name, service.preview_case(project, row.calculation_id, new, run_store, flows),
                      service.results(project, row.calculation_id, year, run_store, flows, company).rows,
                      compute.body_of(stored, schemas.all_fields()).ways)


def _fields(values: list[ValueArgs], fields: list[FormulaField], reads: set[str], calculation: str) -> list[FormulaField]:
    """The field each value is for: the name as given, among those the formula reads."""
    out = []
    for v in values:
        given = (v.field or "").strip().casefold()
        found = next((f for f in fields if f.id in reads and given in (f.id.casefold(), f.name.casefold())), None)
        if found is None:
            raise Invalid(f"{calculation} does not read “{v.field}”.")
        out.append(found)
    return out


def _values(values: list[ValueArgs], fields: list[FormulaField], year: int, question: str) -> dict[str, CaseInput]:
    """What each value asks, one kind of mistake at a time in the order of the spec: the number, its unit, its source."""
    own = [(v, f) for v, f in zip(values, fields, strict=True) if not v.leave_out]
    for v, f in own:
        if v.number is None or not _in_question(v.number, question):
            raise Invalid(f"Write the value of {f.name} as a number, for example 12,000.")
    converted = [(v, f, _in_unit_of(v.number, v.unit, f)) for v, f in own]
    for v, f, _ in converted:
        if not (v.source or "").strip():
            raise Invalid(f"Say where the value of {f.name} comes from, for example the report and its page.")
    out = {_key(v, f, year): CaseInput(own=n, source=v.source.strip()) for v, f, n in converted}
    return out | {_key(v, f, year): CaseInput(leave_out=True) for v, f in zip(values, fields, strict=True) if v.leave_out}


def _key(v: ValueArgs, f: FormulaField, year: int) -> str:
    return f"{f.id}@{v.year}" if v.year and v.year != year else f.id


def _in_unit_of(number: float, unit: str | None, f: FormulaField) -> float:
    """The number in the field's unit; without a unit it is in the field's unit already."""
    if not unit or not unit.strip():
        return number
    given, by = in_base(unit.strip())
    wanted, wanted_by = in_base(f.unit, percent=f.percent)
    if given is None or wanted is None:
        return number
    if not fit(given, wanted):
        raise Invalid(f"{unit.strip()} does not fit {f.name}, which is in {f.unit or '%'}.")
    return float(f"{number * by / wanted_by:.12g}")


_NUMBER = re.compile(r"(?:(?<!\w)([-\u2212]))?(\d[\d.,]*\d|\d)")  # a sign only where no word or digit stands before it: `2024-2025` is no -2025


def _in_question(number: float, question: str) -> bool:
    """Whether the question holds the number, in English or German notation: `12,000` and `12.000` are twelve thousand, `0,4` and `0.4` are 0.4;
    a minus sign (`-` or `−`) before the digits makes it negative."""
    return any(abs(number - n) <= 1e-9 * max(1.0, abs(number))
               for sign, token in _NUMBER.findall(question) for n in _readings(token, -1.0 if sign else 1.0))


def _readings(token: str, sign: float = 1.0) -> list[float]:
    return [sign * n for n in _digits(token)]


def _digits(token: str) -> list[float]:
    separators = [c for c in token if c in ".,"]
    if not separators:
        return [float(token)]
    groups, kinds = re.split(r"[.,]", token), set(separators)
    out = []
    if len(kinds) == 2 or len(separators) == 1:  # the last separator is the decimal sign
        out.append(float("".join(groups[:-1]) + "." + groups[-1]))
    if len(kinds) == 1 and all(len(g) == 3 for g in groups[1:]):  # `12,000` and `1.234.567` are thousands
        out.append(float("".join(groups)))
    return out


# --- the card of a case -------------------------------------------------------------------------------------------------


def _value_text(value: Any, unit: str | None) -> str | None:
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, (int, float)):
        return (f"{value:,.0f}" if abs(value) >= 1000 else f"{value:,.1f}") + (f" {unit}" if unit else "")
    return value


def _result_text(r: ResultView | None) -> str:
    """As the table of the tab: the value of a calculated result, else the reason of its state."""
    if r is None:
        return "No result yet"
    if r.state != "calculated":
        return r.reason or r.state
    if r.parts:
        return ", ".join(f"{p.name} {_value_text(p.share, '%')}" for p in r.parts[:2]) + (f" +{len(r.parts) - 2}" if len(r.parts) > 2 else "")
    return _value_text(r.value, r.unit) or ""


def _case_card(project: Project, row: store.Row, new: NewCase, company: str, preview: service.CasePreview, stored: list[ResultView],
               now_ways: list[str]) -> dict[str, Any]:
    body, year = new.body, new.year
    fields = {f.id: f for f in preview.calculation.fields}
    single = held(preview.cells).single
    changes = []
    if body.formula:
        changes.append(_row(f"Formula for {company}", "\n".join(now_ways) or None, body.formula))
    for key, x in (body.values or {}).items():
        field_id, _, at = key.partition("@")
        f, slot = fields[field_id], (field_id, int(at) if at else year)
        unit = f.unit or ("%" if f.percent else None)
        cell = single.get(slot)
        label = f"{f.name} {slot[1]}" if at else f.name
        if x.own is not None:
            after = _value_text(x.own, unit)
        elif x.leave_out:
            after = "Left out"
        else:
            picked = next((c for c in preview.alternatives.get(slot, ()) if x.pick and (c.run_id, c.item_key) == (x.pick.run_id, x.pick.item_key)), None)
            after = _value_text(picked.value, picked.unit) if picked else "Another stored value"
        changes.append(_row(label, _value_text(cell.value, cell.unit) if cell and cell.value is not None else None, after or ""))
        if x.own is not None:
            changes.append(_row(f"Source of {label}", None, x.source or ""))
    changes += [_row(part, None, choice) for part, choice in (body.parts or {}).items()]
    if body.accepted:
        changes.append(_row("Accepted check", None, body.accepted))
    now = next((r for r in stored if (r.company_id, r.year) == (new.company_id, year)), None)
    changes += [_row("Result", _result_text(now), _result_text(preview.result)), _row("Reason", None, new.reason)]
    command = {"do": "case", "project_id": project.project_id, "calculation_id": row.calculation_id, "company_id": new.company_id, "year": year,
               "body": body.model_dump(exclude_none=True), "reason": new.reason}
    return _card("suggestion", "Suggest a case", f"{project.name}: {row.name}, {company}, {year}", changes, command)


# --- the run ------------------------------------------------------------------------------------------------------------


def _run(project: Project) -> dict[str, Any]:
    released = sum(r.released_version is not None for r in store.list_rows(project.project_id))
    if not released:
        raise Invalid("This project has no released formula to run yet.")
    return _card("run", "Run the calculations", project.name, [_row("Released calculations", None, str(released))],
                 {"do": "run", "project_id": project.project_id})


# --- the card and its button --------------------------------------------------------------------------------------------


def _row(label: str, before: str | None, after: str) -> dict[str, Any]:
    return {"label": label, "before": before, "after": after}


def _card(kind: str, title: str, subject: str, changes: list[dict[str, Any]], command: dict[str, Any]) -> dict[str, Any]:
    return {"kind": kind, "title": title, "subject": subject, "changes": changes, "request": None, "command": command}


def _href(project_id: str, *more: str | int) -> str:
    return "#/argus/projects/" + "/".join([project_id, "calculations", *(str(m) for m in more)])


def apply(command: dict[str, Any], who: Principal) -> dict[str, Any]:
    """The button of a card: `{state, link}`. Needs an analyst now, whatever the role was when the card was made; the errors of the
    calculations API (`ProjectError`) are for the caller to answer."""
    if ROLE_RANK.get(who.role, -1) < ROLE_RANK["analyst"]:
        raise PermissionError(READ_ONLY)
    project, settings = projects.get_project(command["project_id"]), get_settings()
    if command["do"] == "formula":
        view = service.propose_formula(project, command["calculation"], command["formula"], who.name, settings)
        return {"state": "SAVED", "link": _href(project.project_id, view.calculation_id)}
    if command["do"] == "case":
        run_store, flows = stores()
        new = NewCase.model_validate({k: command[k] for k in ("company_id", "year", "body", "reason")})
        service.save_case(project, command["calculation_id"], new, who, run_store, flows, "suggested")
        return {"state": "SAVED", "link": _href(project.project_id, command["calculation_id"], command["company_id"]) + f"?year={command['year']}"}
    started = service.run(project, settings).queued
    return {"state": "STARTED" if started else "ALREADY_WAITING", "link": _href(project.project_id)}
