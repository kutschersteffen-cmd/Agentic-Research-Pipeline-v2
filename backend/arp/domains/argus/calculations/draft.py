"""`Write the formula` for a calculation (spec calculation-workbench, "API"): a model turns one sentence into the text of a way. Nothing is stored."""

from __future__ import annotations

from arp.core.rule_formula import FormulaError, FormulaField, write
from arp.domains.argus.calculations.model import read_way
from arp.extraction.formula_draft import MAX_SENTENCE, FormulaDraft, FormulaDraftRefused
from arp.platform.llm.base import LLMClient

_INTRO = """\
You write one calculation for values that were read from company reports. The user says in their own words what to calculate. \
Answer with a formula in the language below; its last line gives the number."""

FORMULA_LANGUAGE = """\
Field names stand in square brackets, exactly as in the list of fields: [Scope 1]. Use only fields from that list.

+ - * / ^ ( )                     arithmetic; both sides of ^ must have no unit
Total = [A] + [B]                 a named step; every line but the last is one, and a later line reads it as [Total]
sum_found(a, b)                   the sum of those parts that have a value
value_in([F], [Base year])        the value of F in the year that the second part gives; [Base year] or 2019 will do
year_before([F])                  the value of F one year earlier
total([F])                        the sum of all rows of F, such as the segments of a company
abs(a)                            a without its sign
12.5                              numbers; the decimal sign is a point, there is no thousands sign

The last line has no name and gives the result. Percent fields hold 0 to 100, so write * 100 for a share. Comparisons, yes/no values, \
and, or, not, about, falls, rises, found, answer and shares are not allowed (shares needs a group list that a person writes). Units must fit: EUR is never added to tCO2e."""

_PROMPT = f"{_INTRO}\n\n{FORMULA_LANGUAGE}\n\nformula: the lines, separated by line breaks."


def _field_line(f: FormulaField, fields: list[FormulaField]) -> str:
    written = write({"field": f.id}, fields)  # its id in brackets when its name is not enough
    parts = ["number", f.unit and f"in {f.unit}", f.percent and "percent"]
    return f"- {written}{'' if written == f'[{f.name}]' else f' ({f.name})'}: {', '.join(p for p in parts if p)}"


async def draft_way(text: str, result: FormulaField, fields: list[FormulaField], llm: LLMClient) -> str:
    """The text of a way for `text`. When the parser refuses the model's answer, the model is told why and answers once more."""
    text = text.strip()
    if not text:
        raise FormulaDraftRefused("Write a sentence first.")
    if len(text) > MAX_SENTENCE:
        raise FormulaDraftRefused(f"The sentence is limited to {MAX_SENTENCE} characters.")
    readable = [f for f in fields if f.kind == "number"]
    prompt = (f"The result is [{result.name}]{f', in {result.unit}' if result.unit else ''}.\nFields:\n"
              + "\n".join(_field_line(f, fields) for f in readable) + f"\n\nWhat to calculate, in the user's words:\n{text}")
    for _ in range(2):
        draft, _usage = await llm.complete_structured(system=_PROMPT, prompt=prompt, output_model=FormulaDraft)
        way = draft.formula.strip()
        try:
            read_way(way, result, fields, None)
            return way
        except FormulaError as exc:
            prompt += f"\n\nYour last answer was refused: {draft.formula}\nReason: {exc.message}\nAnswer again without this mistake."
    raise FormulaDraftRefused("ARP could not write a formula for this. Write it yourself or describe it differently.")
