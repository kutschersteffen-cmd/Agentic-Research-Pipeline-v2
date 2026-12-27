"""The sentence above a `query_companies` table, written from its numbers without a model (spec agent-layer-parity)."""
from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from arp.agent.vote_summary import language
from arp.core.fiscal_year import fiscal_year_of

_GERMAN = re.compile(r"\b(von|vom|im|zeige?|nach|umsatz|\w*gewinn|vergleiche?|unternehmen|firmen|nenne)\b", re.IGNORECASE)
NAMED_IN_TEXT = 3
MISSING_IN_TEXT = 8


def _number(value: float, german: bool) -> str:
    digits = 0 if abs(value) >= 1000 or value == int(value) else 2
    exact = Decimal(repr(value)).quantize(Decimal(1).scaleb(-digits), ROUND_HALF_UP)  # as the chart beside it rounds
    text = f"{exact:,}"
    return text.translate(str.maketrans(",.", ".,")) if german else text


def _value(row: dict[str, Any], column: dict[str, Any], german: bool) -> str:
    unit = column["unit"] or ""
    number = _number(row[column["key"]], german)
    if unit == "%":
        return f"{number} %" if german else f"{number}%"
    for word, short in (("million", "Mio."), ("billion", "Mrd.")) if german else ():
        unit = re.sub(rf"^(\w+) {word}$", rf"{short} \1", unit)
    return f"{number} {unit}".strip()


def _date(iso: str, german: bool) -> str:
    return ".".join(reversed(iso.split("-"))) if german else iso


def _and(names: list[str], german: bool) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} {'und' if german else 'and'} {names[-1]}"


def _missing(names: list[str], args: dict[str, Any], german: bool) -> str:
    if not names:
        return ""
    if year := args.get("fiscal_year"):
        none = f"Kein Wert für das Geschäftsjahr {year}" if german else f"No value for the fiscal year {year}"
    elif args.get("company_ids"):
        none = "Kein Wert" if german else "No value"
    else:  # a ranking leaves values of earlier years out
        none = "Kein aktueller Wert" if german else "No current value"
    shown = names[:MISSING_IN_TEXT]
    if len(names) > len(shown):
        more = len(names) - len(shown)
        shown.append(f"{more} weitere" if german else f"{more} more")
    return (f" {none} ist gespeichert für {_and(shown, True)}." if german
            else f" {none} is stored for {_and(shown, False)}.")


def _other_units(units: dict[str, str], german: bool) -> str:
    if not units:
        return ""
    shown = [f"{name} ({unit})" for name, unit in list(units.items())[:MISSING_IN_TEXT]]
    return (f" Nicht vergleichbar, weil in einer anderen Einheit gespeichert: {', '.join(shown)}." if german
            else f" Not compared, because the value is stored in another unit: {', '.join(shown)}.")


def _compared(result: dict[str, Any], german: bool) -> str:
    """How many companies the ranking covers; with a threshold also how many meet it."""
    have, scope, matching = result["companies_with_value"], result["companies_in_scope"], result["companies_matching"]
    if german:
        return (f"{have} von {scope} Unternehmen haben einen Wert und wurden verglichen."
                + (f" {matching} davon erfüllen die Bedingung." if matching < have else ""))
    return f"{have} of {scope} companies have a value and were compared." + (f" {matching} of them meet{'s' if matching == 1 else ''} the condition." if matching < have else "")


def _years_differ(rows: list[dict[str, Any]], german: bool) -> str:
    if len({fiscal_year_of(r["period_end"]) for r in rows if r.get("period_end")}) < 2:
        return ""
    return " Die Geschäftsjahre unterscheiden sich." if german else " The fiscal years differ."


def sentence(question: str, args: dict[str, Any], result: dict[str, Any]) -> str | None:
    """What the table shows first, and who is missing from it. None without a row and without a missing name to say."""
    german = language(question) == "German" or _GERMAN.search(question) is not None
    column = result["columns"][min(args.get("sort_column") or 0, len(result["columns"]) - 1)]
    name = column["key"].rsplit(", ", 1)[0] if column["unit"] else column["key"]
    rows, missing = result["rows"], _years_differ(result["rows"][:NAMED_IN_TEXT], german) + _missing(result["companies_without_value"], args, german)
    missing += _other_units(result.get("other_units") or {}, german)
    if result.get("groups") is not None:
        return _compared(result, german) + missing  # the table of the groups is the answer; this says what it covers
    if not rows:
        return " ".join(filter(None, (_compared(result, german) if result["companies_with_value"] else "", missing.strip()))) or None
    said = [f"{r['company']} ({_value(r, column, german)})" for r in rows]
    first = rows[0]
    if result["companies_in_scope"] == 1:
        ends = first.get("period_end")
        year = (f", Geschäftsjahr bis {_date(ends, True)}" if german else f", fiscal year to {ends}") if ends else ""
        return f"{first['company']}: {name} {_value(first, column, german)}{year}."
    if result["companies_in_scope"] <= len(rows) + len(result["companies_without_value"]) + len(result.get("other_units") or {}):
        return f"{name}: {_and(said, german)}.{missing}"
    top = ("niedrigste" if german else "lowest") if args.get("order") == "asc" else ("höchste" if german else "highest")
    behind = said[1:NAMED_IN_TEXT]
    if german:
        text = f"Der {top} Wert für {name}: {said[0]}" + (f", dahinter {_and(behind, True)}" if behind else "")
        return f"{text}. {_compared(result, german)}{missing}"
    text = f"The {top} {name}: {said[0]}" + (f", followed by {_and(behind, False)}" if behind else "")
    return f"{text}. {_compared(result, german)}{missing}"
