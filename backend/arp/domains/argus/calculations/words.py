"""A calculation described in words (spec calculation-workbench, "Described in words"): a model turns what a person says into a formula of the
project's inputs and says how it understood each phrase; ARP checks the answer without a model. Nothing is stored."""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, Field

from arp.core.rule_formula import FormulaError, FormulaField, write
from arp.domains.argus.calculations import compute, draft, service, store
from arp.domains.argus.calculations.fields import ProjectSchemas, project_schemas
from arp.domains.argus.calculations.model import read_way
from arp.domains.argus.calculations.numbers import in_text, numbers_in
from arp.domains.argus.projects import results as project_results
from arp.domains.argus.projects.model import Project
from arp.domains.argus.projects.store import Invalid
from arp.extraction.formula_draft import MAX_SENTENCE, FormulaDraftRefused
from arp.platform.llm.base import LLMClient

COULD_NOT = "ARP could not translate this. Describe it differently, or type the formula."
NAME_THE_NUMBER = "Name the number for this calculation. ARP does not choose one."
ALWAYS_OK = {1.0, 100.0}
WITH_A_READING = {*(float(n) for n in range(2, 13)), 0.25, 0.5, 0.75, 1e3, 1e6, 1e9}
ADDED = ", added by ARP"
NAMES_SHOWN = 100
UNCLEAR_MIN, UNCLEAR_MAX = 2, 4
NAME_MAX, DESCRIPTION_MAX = 120, 2000  # what the schema accepts for a field


class Reading(BaseModel):
    words: str
    meaning: str = Field(description="The bare name of one input, as listed, or arithmetic such as `divided by 2`.")


class NewField(BaseModel):
    name: str = ""
    unit: str | None = None
    description: str = ""


class Unclear(BaseModel):
    words: str
    fields: list[str] = Field(default_factory=list)


class CalculationWords(BaseModel):
    """What the model answers."""

    target: str | None = Field(default=None, description="Name of the calculation or number field the result belongs to; null when none fits.")
    new_field: NewField | None = Field(default=None, description="The field to add, when target is null.")
    formula: str = ""
    reading: list[Reading] = Field(default_factory=list)
    unclear: Unclear | None = None
    missing: list[str] = Field(default_factory=list)
    left_out: list[str] = Field(default_factory=list)


class Choose(Invalid):
    """The person has to pick one of several inputs; the turn ends `failed` with `choice`."""

    def __init__(self, words: str, names: list[str]) -> None:
        super().__init__(f"Which one do you mean by “{words}”? {', '.join(names)}")
        self.choice = {"typed": words, "names": names}


@dataclass(frozen=True)
class Translated:
    """A checked answer: where the result goes, the formula, and what the card says about it."""

    at: service.Located | None  # None: a new field
    new_field: NewField | None
    result: FormulaField
    formula: str
    understood: list[str] = field(default_factory=list)
    left_out: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Setting:
    """What a translation is asked and checked against."""

    project: Project
    schemas: ProjectSchemas
    chat: list[str]  # the person's own messages of this chat, oldest first
    forced: service.Located | None  # the calculation the person named, or of a case: the target whatever the model answers
    new_name: str | None = None  # a name that is no calculation and no field: the name of the new field, whatever the model calls it

    @property
    def fields(self) -> list[FormulaField]:
        """The number fields of the project, by name."""
        return _number_fields(self.schemas)

    def parsing(self, at: service.Located | None) -> list[FormulaField]:
        """The fields a formula for this result may name."""
        return self.schemas.for_parsing(at.addon_id if at else None)


_SYSTEM = f"""\
You turn what a person says in their own words, in English or German, into one calculation over the number fields of a research project. \
The values were read from company reports. You never answer the question and never invent a value, a field or a number.

Answer with:
target: the name of the calculation or of the number field the result belongs to, exactly as listed; null when none of them fits.
new_field: only when target is null: name, unit (% for a share, null when there is none) and a description of what the value means, for \
the model that reads the reports. Else null. The unit is that of the formula's result: a ratio of two amounts in the same unit has none; of \
different units it has both, with the scale of the inputs, such as `tCO2e/EUR million`; an input without a unit adds none, so never `MWh per \
employee`. ARP converts scales such as million by itself: never put a factor for them in the formula. When the person names the new value, that is \
its name.
formula: the formula, in the language below. Leave it empty when you answer missing or unclear.
reading: one entry for each phrase of the person's words that stands for an input or an arithmetic step: words, copied letter for letter \
from the person's messages, and meaning: the bare name of one input as listed, or arithmetic such as `divided by 2`. A number that is not \
in the person's words, such as 2 for an average, must stand in the meaning of an entry whose words say it.
unclear: when words fit two to four inputs equally well and the person must pick one: those words and the names of these inputs.
missing: the person's words that no input stands for, such as `per year` when no field holds the target year; copied from the messages. Never \
take a similar input instead. A word for a ratio, such as profitable, dirty or \
efficient, is no missing input: build the ratio from the inputs that fit it and name them in reading.
left_out: the person's words that are no part of a number, such as the comparison `more than 20 %`; copied from the messages.

{draft.FORMULA_LANGUAGE}

Numbers other than 1 and 100 come only from the person's words. Use only the inputs listed below, with their names as listed. When the person \
corrects an earlier message, answer for the whole description put together from the messages."""


def _field_line(f: FormulaField, fields: list[FormulaField], described: dict[str, str], covered: dict[str, int], companies: int) -> str:
    written = write({"field": f.id}, fields)
    unit = f.unit and f"in {f.unit}"
    parts = [unit, f.percent and "percent", described.get(f.id), f"{covered.get(f.id, 0)} of {companies} companies have a value"]
    return f"- {written}{'' if written == f'[{f.name}]' else f' ({f.name})'}: {', '.join(p for p in parts if p)}"


def _number_fields(schemas: ProjectSchemas) -> list[FormulaField]:
    """The number fields of the project's schemas, the main schema first, a name once."""
    out: dict[str, FormulaField] = {}
    for f in schemas.for_parsing(None):
        if f.kind == "number":
            out.setdefault(f.name.strip().casefold(), f)
    return list(out.values())


def fields_line(project: Project) -> str:
    """`Number fields of the open project: <names>` for the router's prompt, at most 100, '' without one."""
    names = [f.name for f in _number_fields(project_schemas(project))][:NAMES_SHOWN]
    return "Number fields of the open project: " + "; ".join(names) if names else ""


def _prompt(setting: Setting, text: str, at: service.Located | None, run_store: Any, flows: Any) -> str:
    """The person's messages, the calculations by name, every number field and, for the calculation meant, its released formula."""
    project, fields = setting.project, setting.fields
    cells = project_results.calculation_cells(project, run_store, flows)
    covered = {f.id: sum(any(c.field_id == f.id and c.value is not None for c in found) for found in cells.values()) for f in fields}
    described = {d.field_id: d.description for s in setting.schemas.schemas for d in s.schema.fields if d.description}
    companies = len(project_results.companies_of(project))
    rows = store.list_rows(project.project_id)
    ways = service.released_ways(project, at) if at and at.row else []
    named = "belongs to" if setting.forced else "may belong to"  # a calculation the person did not name is a hint only
    new = f"\nThe person calls the new value “{setting.new_name}”: answer with target null and this name in new_field." if setting.new_name else ""
    meant = (f"\nThe result {named} {at.name}" + (f", whose released formula is:\n{chr(10).join(ways)}" if ways else ", which has no formula yet") + ".") if at else ""
    meant += new
    return ("The person's messages in this chat, oldest first:\n" + "\n".join(f"- {m}" for m in setting.chat)
            + f"\n\nCalculations of the project: {', '.join(r.name for r in rows) or 'none'}.{meant}\n\nNumber fields:\n"
            + "\n".join(_field_line(f, fields, described, covered, companies) for f in fields)
            + f"\n\nWhat to calculate, in the person's words:\n{text}")


def _norm(text: str) -> str:
    return " ".join(text.casefold().split())


def _in_chat(words: str, chat: list[str]) -> bool:
    return bool(_norm(words)) and any(_norm(words) in _norm(m) for m in chat)


def _target(setting: Setting, out: CalculationWords) -> service.Located | None:
    """Where the result goes; `Invalid` when it fits no calculation and no field that can get one."""
    if setting.forced is not None:
        return setting.forced
    at = service.locate(setting.project, out.target) if (out.target or "").strip() else None
    if at is not None:
        service.check_creatable(at)
    return at


def _problem(setting: Setting, out: CalculationWords) -> str | None:
    """Why the answer is refused, or None. The checks run in the order of the spec; a `missing` or `unclear` answer ends them after the first."""
    chat, known = setting.chat, {f.name.strip().casefold() for f in setting.fields}
    said = [*out.missing, *out.left_out, *([out.unclear.words] if out.unclear else [])]
    if not all(_in_chat(t, chat) for t in said):
        return COULD_NOT
    options = {n.strip().casefold() for n in out.unclear.fields} if out.unclear else set()
    if out.unclear and (not UNCLEAR_MIN <= len(options) <= UNCLEAR_MAX or len(options) != len(out.unclear.fields) or not options <= known):
        return COULD_NOT
    if out.missing or out.unclear:
        return None
    new = out.new_field
    try:
        at = _target(setting, out)
    except Invalid:
        return COULD_NOT
    if not out.formula.strip() or (at is None and not (new and new.name.strip() and new.description.strip())):
        return COULD_NOT
    if new and at is None and (len(new.name.strip()) > NAME_MAX or len(new.description.strip()) > DESCRIPTION_MAX):
        return f"The name of a new field is limited to {NAME_MAX} characters and its description to {DESCRIPTION_MAX}."
    try:
        result = at.result if at else _new_result(new)
        tree = read_way(out.formula.strip(), result, setting.parsing(at), None)
    except FormulaError as why:
        return why.message
    return _number_problem(out, chat) or _reading_problem(out, setting.parsing(at), compute.field_ids(tree))


def _new_result(new: NewField | None) -> FormulaField:
    percent = (new.unit or "").strip() == "%"
    return FormulaField("__new__", (new.name if new else "").strip(), "number", (new.unit or "").strip() or None, percent)


def _number_problem(out: CalculationWords, chat: list[str]) -> str | None:
    """Each number of the formula is 1 or 100, or in the chat, or a small one that a reading of the person's own words gives."""
    named = [n for r in out.reading if _in_chat(r.words, chat) for n in numbers_in(r.meaning)]
    bare = re.sub(r"\[[^\]]*\]", "", out.formula)
    for step in re.findall(r"^([^=\n]*?)\s*=", bare, flags=re.M):  # the name of a step is no number, where it is made or used
        bare = bare.replace(step, " ") if step.strip() else bare
    bare = re.sub(r"^[^=\n]*=", "", bare, flags=re.M)
    for token in re.findall(r"(?<![\w.])\d+(?:\.\d+)?(?!\w)", bare):
        n = float(token)
        if n in ALWAYS_OK or any(in_text(n, m) for m in chat) or (n in WITH_A_READING and n in named):
            continue
        return NAME_THE_NUMBER
    return None


def _reading_problem(out: CalculationWords, fields: list[FormulaField], read: list[str]) -> str | None:
    """No reading may name an input that the formula does not read."""
    names = {f.name.strip().casefold(): f.id for f in fields}
    for r in out.reading:
        field_id = names.get(_meaning(r).casefold())
        if field_id is not None and field_id not in read:
            return COULD_NOT
    return None


def _meaning(r: Reading) -> str:
    """The meaning of a reading without the brackets a model may put round an input."""
    return " ".join(r.meaning.replace("[", " ").replace("]", " ").split())


def _inputs_in(meaning: str, by_id: dict[str, str]) -> list[str]:
    """The inputs a meaning names: a name inside a longer name of another input (`Grid power` in `Unverified grid power`) is not named."""
    found = {i: n.strip().casefold() for i, n in by_id.items() if n.strip() and n.strip().casefold() in meaning.casefold()}
    return [i for i, n in found.items() if not any(n != m and n in m for m in found.values())]


def _understood(out: CalculationWords, fields: list[FormulaField], chat: list[str], read: list[str]) -> list[str]:
    """`“words” = meaning` for each reading that stands in the chat, then each input the formula reads that no reading names."""
    kept = [r for r in out.reading if _in_chat(r.words, chat) and _meaning(r)]
    by_id = {f.id: f.name for f in fields}
    named = {i for r in kept for i in _inputs_in(_meaning(r), by_id) if i in read}
    return [*(f"“{r.words.strip()}” = {_meaning(r)}" for r in kept), *(f"{by_id[i]}{ADDED}" for i in read if i in by_id and i not in named)]


async def translate(project: Project, text: str, *, forced: service.Located | None, hint: service.Located | None, chat: list[str], llm: LLMClient,
                    stores: tuple[Any, Any], new_name: str | None = None) -> Translated:
    """The formula for `text`. The model answers at most twice: the first answer that fails a check is sent back with the reason. Raises `Invalid` with
    the text for the person, or `Choose` where an input is unclear."""
    text = text.strip()
    if len(text) > MAX_SENTENCE:
        raise FormulaDraftRefused(f"The sentence is limited to {MAX_SENTENCE} characters.")
    setting = Setting(project, await asyncio.to_thread(project_schemas, project), chat, forced, new_name)
    prompt = await asyncio.to_thread(_prompt, setting, text, forced or hint, *stores)
    problem = COULD_NOT
    for _ in range(2):
        out, _usage = await llm.complete_structured(system=_SYSTEM, prompt=prompt, output_model=CalculationWords)
        _carry_name(setting, out)
        problem = await asyncio.to_thread(_problem, setting, out)
        if problem is None:
            break
        prompt += f"\n\nYour last answer was refused: {out.model_dump_json()}\nReason: {problem}\nAnswer again without this mistake."
    else:
        raise Invalid(problem)
    return await asyncio.to_thread(_outcome, setting, out)


def _carry_name(setting: Setting, out: CalculationWords) -> None:
    """A name the person gave to a value that does not exist yet is the name of the new field, whatever the model calls it."""
    if setting.new_name:
        out.target = None
        if out.new_field is not None:
            out.new_field.name = setting.new_name


def _outcome(setting: Setting, out: CalculationWords) -> Translated:
    """What a checked answer says: the words it misses, the input to choose, or the formula with its readings."""
    if out.missing:
        raise Invalid("This project has no input for " + ", ".join(f"“{w.strip()}”" for w in out.missing) + ". Add it in the tab Calculations, then ask again.")
    if out.unclear:
        raise Choose(out.unclear.words.strip(), [n.strip() for n in out.unclear.fields])
    at = _target(setting, out) or _existing(setting, out.new_field)
    formula = out.formula.strip()
    result = at.result if at else _new_result(out.new_field)
    parsing = setting.parsing(at)
    read = compute.field_ids(read_way(formula, result, parsing, None))
    return Translated(at, None if at else out.new_field, result, formula, _understood(out, parsing, setting.chat, read), [w.strip() for w in out.left_out])


def _existing(setting: Setting, new: NewField | None) -> service.Located | None:
    """The field a new field's name already has in the schema: that field, not a second one. `Invalid` when it cannot get a calculation."""
    try:
        at = service.locate(setting.project, (new.name if new else "").strip())
    except Invalid:
        return None
    service.check_creatable(at)
    return at
