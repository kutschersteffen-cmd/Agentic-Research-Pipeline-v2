"""The sentence above a `query_companies` table, written from its numbers without a model (spec agent-layer-parity)."""
from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from arp.agent.counted import counted, plain
from arp.agent.vote_summary import language
from arp.core.fiscal_year import fiscal_year_of

_GERMAN = re.compile(r"\b(von|vom|im|zeige?|nach|umsatz|\w*gewinn|vergleiche?|unternehmen|firmen|nenne)\b", re.IGNORECASE)
NAMED_IN_TEXT = 3
MISSING_IN_TEXT = 8
INPUT = "input: "  # marks a number as what went into a key figure (`arp.agent.counted`)


def shown_number(value: float, german: bool) -> str:
    digits = 0 if abs(value) >= 1000 or value == int(value) else 2
    exact = Decimal(repr(value)).quantize(Decimal(1).scaleb(-digits), ROUND_HALF_UP)  # as the chart beside it rounds
    text = f"{exact:,}"
    return text.translate(str.maketrans(",.", ".,")) if german else text


def shown_value(row: dict[str, Any], column: dict[str, Any], german: bool) -> str:
    unit = column["unit"] or ""
    number = shown_number(row[column["key"]], german)
    if unit == "%":
        return f"{number} %" if german else f"{number}%"
    if unit == "x":  # times
        return f"{number}x"
    return f"{number} {shown_unit(unit, german)}".strip()


def shown_unit(unit: str, german: bool) -> str:
    for word, short in (("million", "Mio."), ("billion", "Mrd.")) if german else ():
        unit = re.sub(rf"^(\w+) {word}$", rf"{short} \1", unit)
    return unit


def shown_date(iso: str, german: bool) -> str:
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


_WHY = {  # why a key figure has no value: German, English
    "missing": ("{} ist nicht gespeichert", "{} is not stored"),
    "other_source": ("{} ist nur aus einer anderen Quelle gespeichert als die übrigen Werte", "{} is stored only from another source than the rest"),
    "not_positive": ("{} ist null oder negativ", "{} is zero or less"),
    "too_small": ("{} ist fast null", "{} is almost zero"), "out_of_range": ("{} ist in diesem Jahr kein üblicher Wert", "{} is not a usual value in that year"),
    "different_units": ("die Eingangswerte haben verschiedene Einheiten", "the inputs are stored in different units"),
}


def _no_value(result: dict[str, Any], args: dict[str, Any], german: bool) -> str:
    """The companies without a value; for a key figure of up to MISSING_IN_TEXT named companies also why."""
    names, why = result["companies_without_value"], result.get("why_no_value") or {}
    if not why or not args.get("company_ids") or len(names) > MISSING_IN_TEXT:
        return _missing(names, args, german)
    said = [f"{name} ({_WHY[w['reason']][0 if german else 1].format(w['figure'])})" for name in names if (w := why.get(name))]
    text = f" {'Kein Wert für' if german else 'No value for'} {_and(said, german)}." if said else ""
    return text + _missing([n for n in names if n not in why], args, german)


def _formula(result: dict[str, Any], german: bool) -> str:
    """How the key figures are worked out, and for one company with which figures."""
    formulas, inputs = result.get("formulas") or [], result.get("inputs") or []
    if not formulas:
        return ""
    text = f"\n\n{'Formel' if german else 'Formula'}: {'; '.join(formulas)}."
    if result["companies_in_scope"] != 1 or not inputs:
        return text
    used = [f"{i['figure']} {counted(shown_number(i['value'], german), INPUT + i['figure'])}" for i in inputs]
    units = [shown_unit(i["unit"] or "", german) for i in inputs]
    if len(set(units)) == 1:
        return f"{text} {'Eingesetzt, in' if german else 'With, in'} {units[0]}: {'; '.join(used)}."
    return f"{text} {'Eingesetzt' if german else 'With'}: {'; '.join(f'{u} {unit}' for u, unit in zip(used, units, strict=True))}."


def _other_units(units: dict[str, str], german: bool) -> str:
    if not units:
        return ""
    shown = [f"{name} ({unit})" for name, unit in list(units.items())[:MISSING_IN_TEXT]]
    return (f" Nicht vergleichbar, weil in einer anderen Einheit gespeichert: {', '.join(shown)}." if german
            else f" Not compared, because the value is stored in another unit: {', '.join(shown)}.")


_BOUNDS = {"above": ("über", "above"), "below": ("unter", "below"), "min": ("mindestens", "at least"), "max": ("höchstens", "at most")}
_SHORT = ((10**12, "Bio.", "trillion"), (10**9, "Mrd.", "billion"), (10**6, "Mio.", "million"))


def _bound(value: float, unit: str | None, german: bool) -> str:
    """A bound counts in ones: 50000000000 on a "USD million" column is "50 billion USD"."""
    if unit == "%":
        return f"{shown_number(value, german)} %" if german else f"{shown_number(value, german)}%"
    size, word = next(((n, de if german else en) for n, de, en in _SHORT if abs(value) >= n), (1, ""))
    plain = "" if not unit or "/" in unit else re.sub(r"\s*\b(thousand|million|billion)s?\b", "", unit)
    return " ".join(filter(None, (shown_number(value / size, german), word, plain)))


def _condition(args: dict[str, Any], result: dict[str, Any], german: bool) -> str:
    """The bounds as they were read, so that a misread one shows: "Revenue above 50 billion USD"."""
    said = []
    for asked, column in zip(args.get("columns") or [], result["columns"], strict=False):
        name = column["key"].rsplit(", ", 1)[0] if column["unit"] else column["key"]
        said += [f"{name} {words[0 if german else 1]} {_bound(asked[key], column['unit'], german)}"
                 for key, words in _BOUNDS.items() if asked.get(key) is not None]
    return _and(said, german) if said else ""


def _compared(args: dict[str, Any], result: dict[str, Any], german: bool) -> str:
    """How many companies the ranking covers; with a threshold also how many meet it."""
    have, scope, matching = result["companies_with_value"], result["companies_in_scope"], result["companies_matching"]
    if condition := _condition(args, result, german):
        met = (f"**{matching} Unternehmen** erfüllen: {condition}." if german else f"**{matching} compan{'y' if matching == 1 else 'ies'}** with {condition}.")
        return f"{met} " + (f"{have} von {scope} Unternehmen haben einen Wert und wurden verglichen." if german
                            else f"{have} of {scope} companies have a value and were compared.")
    if german:
        return (f"{have} von {scope} Unternehmen haben einen Wert und wurden verglichen."
                + (f" {matching} davon erfüllen die Bedingung." if matching < have else ""))
    return f"{have} of {scope} companies have a value and were compared." + (f" {matching} of them meet{'s' if matching == 1 else ''} the condition." if matching < have else "")


def _years_differ(rows: list[dict[str, Any]], german: bool) -> str:
    if len({fiscal_year_of(r["period_end"]) for r in rows if r.get("period_end")}) < 2:
        return ""
    return " Die Geschäftsjahre unterscheiden sich." if german else " The fiscal years differ."


def _other_currency(args: dict[str, Any], result: dict[str, Any], german: bool) -> str:
    for asked, column in zip(args.get("columns") or [], result["columns"], strict=False):
        want, have = (asked.get("currency") or "").strip().upper(), (column["unit"] or "")[:3]
        if want and want != have and have.isupper() and any(asked.get(key) is not None for key in _BOUNDS):
            return (f" Die Werte sind in {have} gespeichert; die Grenze in {want} wurde nicht umgerechnet." if german
                    else f" The values are stored in {have}; the limit in {want} was not converted.")
    return ""


def _also_that_year(result: dict[str, Any], year: int | None, german: bool) -> str:
    said = [f"{o['company']} {shown_value({'v': o['value']}, {'key': 'v', 'unit': o['unit']}, german)} ({shown_date(o['period_end'], german)})"
            for o in result.get("also_that_year") or []]
    if not said:
        return ""
    return (f" Manche Unternehmen nennen das Jahr {year}, das erst im Folgejahr endet: {', '.join(said)}." if german
            else f" Some companies call {year} the year that ends early in {(year or 0) + 1}: {', '.join(said)}.")


def sentence(question: str, args: dict[str, Any], result: dict[str, Any]) -> str | None:
    """What the table shows first, who is missing from it, and the formula of a key figure. None without a row and without a missing name to say."""
    text = with_figures(question, args, result)
    return text and plain(text)


def with_figures(question: str, args: dict[str, Any], result: dict[str, Any]) -> str | None:
    """`sentence` with a mark at each input of a key figure, for the audit trail."""
    german = language(question) == "German" or _GERMAN.search(question) is not None
    text = _first_words(args, result, german)
    return text and text + _formula(result, german)


def _first_words(args: dict[str, Any], result: dict[str, Any], german: bool) -> str | None:
    column = result["columns"][min(args.get("sort_column") or 0, len(result["columns"]) - 1)]
    name = column["key"].rsplit(", ", 1)[0] if column["unit"] else column["key"]
    rows, missing = result["rows"], _years_differ(result["rows"][:NAMED_IN_TEXT], german) + _no_value(result, args, german)
    missing += _other_units(result.get("other_units") or {}, german) + _other_currency(args, result, german)
    missing += _also_that_year(result, args.get("fiscal_year"), german)
    if result.get("groups") is not None:
        return _compared(args, result, german) + missing  # the table of the groups is the answer; this says what it covers
    if not rows:
        return " ".join(filter(None, (_compared(args, result, german) if result["companies_with_value"] else "", missing.strip()))) or None
    said = [f"{r['company']} ({shown_value(r, column, german)})" for r in rows]
    first = rows[0]
    if result["companies_in_scope"] == 1:
        ends = first.get("period_end")
        year = (f", Geschäftsjahr bis {shown_date(ends, True)}" if german else f", fiscal year to {ends}") if ends else ""
        return f"{first['company']}: {name} {shown_value(first, column, german)}{year}." + _also_that_year(result, args.get("fiscal_year"), german)
    if result["companies_in_scope"] <= len(rows) + len(result["companies_without_value"]) + len(result.get("other_units") or {}):
        return f"{name}: {_and(said, german)}.{missing}"
    top = ("niedrigste" if german else "lowest") if args.get("order") == "asc" else ("höchste" if german else "highest")
    behind = said[1:NAMED_IN_TEXT]
    if german:
        text = f"Der {top} Wert für {name}: {said[0]}" + (f", dahinter {_and(behind, True)}" if behind else "") + "."
    else:
        text = f"The {top} {name}: {said[0]}" + (f", followed by {_and(behind, False)}" if behind else "") + "."
    compared = _compared(args, result, german)
    return " ".join([compared, text] if _condition(args, result, german) else [text, compared]) + missing
