"""`Write the formula`: a model turns one sentence of an analyst into a rule formula (spec rule-formulas). Nothing is stored; the
analyst sees the formula, its sentence and its examples before adding the rule."""

from __future__ import annotations

from pydantic import BaseModel, Field

from arp.core.errors import ClientInputError
from arp.core.rule_formula import FormulaError, FormulaField, parse, write
from arp.platform.llm.base import LLMClient
from arp.schemas.datapoints import DataPointSchema

MAX_SENTENCE = 1_000

_PROMPT = """\
You write one check rule for values that were read from company reports. The user says in their own words what must be true. \
Answer with a formula in the language below that is true when the values are right.

Field names stand in square brackets, exactly as in the list of fields: [Scope 1]. Use only fields from that list.
Several rows of one field exist only for fields such as segments.

+ - * / ^ ( )                     arithmetic; both sides of ^ must have no unit
<= < >= > = !=                    comparison; 20 <= [X] <= 300 means both; yes/no and texts allow only = and !=
and, or, not                      not binds tighter than and, and tighter than or
yes, no, "text", 12.5             values; the decimal sign is a point, there is no thousands sign
about(a, b, 2 %)                  the gap between a and b is at most 2 % of the size of b
about(a, b, 0.5)                  the gap between a and b is at most 0.5
year_before([F])                  the value of F one year earlier
sum_found(a, b)                   the sum of those parts that have a value
total([F])                        the sum of all rows of F
falls([F], 5), rises([F], 5)      F has a value in each of the last 5 years and the last is lower (higher) than the first; 2 to 10 years
found([F])                        F has a value
abs(a)                            a without its sign
answer("Is the exit firm?")       the report's answer to a question, yes or no; for what no field holds; at most 3 questions, 300 characters each

% stands only as the last part of about(...). Percent fields hold 0 to 100. Dates and fields made from other fields cannot be used. \
Units must fit: EUR is never compared with tCO2e.

formula: what must be true. It has to be a comparison or a yes/no statement, never a bare number.
only_if: a second formula, when the user says that the rule counts only under a condition ("if the company claims ..."); else null.
sectors: ISIC Rev. 4 codes as digits, such as "351" for electricity, when the user limits the rule to a sector; else empty."""


class FormulaDraft(BaseModel):
    """What the model answers."""

    formula: str
    only_if: str | None = None
    sectors: list[str] = Field(default_factory=list)


class FormulaDraftRefused(ClientInputError):
    """The sentence cannot be sent, or no usable formula came back."""

    status_code = 422


_KINDS = {"number": "number", "yes_no": "yes or no", "text": "text", "date": "date, not usable", "made": "made from other fields, not usable"}


def _field_line(f: FormulaField, fields: list[FormulaField]) -> str:
    written = write({"field": f.id}, fields)  # its id in brackets when its name is not enough
    parts = [_KINDS[f.kind], f.unit and f"in {f.unit}", f.percent and "percent", f.choices and "one of " + ", ".join(f.choices)]
    return f"- {written}{'' if written == f'[{f.name}]' else f' ({f.name})'}: {', '.join(p for p in parts if p)}"


def _checked(draft: FormulaDraft, fields: list[FormulaField]) -> FormulaDraft:
    """The draft without empty parts and without sectors that are no codes. Raises the parser's `FormulaError`."""
    only_if = (draft.only_if or "").strip() or None
    test = parse(draft.formula, fields)
    if only_if:
        parse(only_if, fields, beside=test)
    return FormulaDraft(formula=draft.formula.strip(), only_if=only_if, sectors=[s for s in draft.sectors if s.isdecimal()])


async def draft_formula(schema: DataPointSchema, text: str, llm: LLMClient) -> FormulaDraft:
    """The formula for `text`. When the parser refuses the model's answer, the model is told why and answers once more."""
    text = text.strip()
    if not text:
        raise FormulaDraftRefused("Write a sentence first.")
    if len(text) > MAX_SENTENCE:
        raise FormulaDraftRefused(f"The sentence is limited to {MAX_SENTENCE} characters.")
    fields = schema.formula_fields()
    prompt = "Fields:\n" + "\n".join(_field_line(f, fields) for f in fields) + f"\n\nThe rule, in the user's words:\n{text}"
    draft, _ = await llm.complete_structured(system=_PROMPT, prompt=prompt, output_model=FormulaDraft)
    try:
        return _checked(draft, fields)
    except FormulaError as exc:
        prompt += f"\n\nYour last answer was refused: {draft.model_dump_json()}\nReason: {exc.message}\nAnswer again without this mistake."
    draft, _ = await llm.complete_structured(system=_PROMPT, prompt=prompt, output_model=FormulaDraft)
    try:
        return _checked(draft, fields)
    except FormulaError as exc:
        raise FormulaDraftRefused("ARP could not write a formula for this. Write it yourself or describe it differently.") from exc
