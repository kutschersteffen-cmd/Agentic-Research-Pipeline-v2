"""Turn an extractor PeriodValue (text as printed) into a typed, canonical value."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

from arp.normalise import fx
from arp.normalise.locale import Decimal, parse_number
from arp.normalise.parsing import to_number
from arp.normalise.period import (
    Qualifier,
    ResolvedPeriod,
    detect_qualifiers,
    normalise_basis,
    reported_precision,
    resolve_period,
)
from arp.normalise.units import (
    convert,
    currency_codes,
    is_known,
    is_ratio,
    lookup_scale,
    lookup_unit,
    numerator_scale,
    split_unit,
)
from arp.schemas.datapoints import FieldDataType, FieldDefinition, PeriodValue, ValueState
from arp.schemas.review import ReasonCode

COUNT_UNIT = "1"
_OF_SALARY = re.compile(r"(?:%|per\s?cent|percent)\s+of\s+(?:\w+\s+){0,3}salary", re.IGNORECASE)  # "200 % of base salary" is 2 x
_PLAIN_UNITS = {  # units a report prints in words or not at all: what may stand there; anything else ("days", "shares") waits for a person
    "year": re.compile(r"(?:(?:fiscal|financial|calendar)\s+)?year|FY", re.IGNORECASE),
    "x": re.compile(rf"(?:x|×|times)(?:\s.*)?|(?::|to)\s*1|{_OF_SALARY.pattern}", re.IGNORECASE),  # "times base salary", "303:1"
}
NUMERIC = {FieldDataType.NUMBER, FieldDataType.CURRENCY_AMOUNT, FieldDataType.PERCENTAGE}
_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
PRINTED = re.compile(r"\d[\d.,]*\d|\d")
_RAW_SCALE = re.compile(r"\d[\d,]*(?:\.\d+)?\s*([A-Za-z']+)(?![\w²³])")
_HEADER_FILLER = re.compile(r"[(),]|\b(?:in|of|en|de)\b|\bd['’]", re.IGNORECASE)
_EXCEPTION = re.compile(r"^\W*unless\b[^,]*,|\b(?:except|unless)\b.*"  # "in millions, except per share data"
                        r"|[,;]\s*(?!per\b)[^,;]*\bper\s+(?:\w+\s+)?share\b.*", re.IGNORECASE | re.DOTALL)  # "in millions of €, earnings per share in €"
_LOST_RUPEE = re.compile(r"(?<![\w₹$€£¥])[A-Za-z`](?=\s*(?:in\s+)?(?:crore|lakh)s?\b)", re.IGNORECASE)  # many PDFs give "₹ in crore" as "I in crore"
_BOOKED = re.compile(r"[-−–]?\d[\d.,]*|\((?:\d[\d.,]*|\d{1,3}(?:['’]\d{3})+)\)|[-−–]?\d{1,3}(?:['’]\d{3})+(?:\.\d+)?")  # "−5.3", "(1,234)", "1'234"
_PER = re.compile(r"/|\bper\b", re.IGNORECASE)
_DOLLAR_NAME = re.compile(r"(?:u\.?s\.?\s+)?dollars?", re.IGNORECASE)
_CURRENCY_NAME = re.compile(r"(?:u\.?s\.?\s+)?dollars?|euros?", re.IGNORECASE)
_OPEN_SIGNS = {"$", "Rs", "Rs.", "rupees"}  # which dollar or rupee only the report says
_CODES = "|".join(currency_codes())
_SCALE_BEFORE_CURRENCY = re.compile(rf"\b([TkKmM])(?=€|(?:{_CODES})\b)")  # "TEUR", "T€", "kEUR", "MSEK"
_SCALE_AFTER_CURRENCY = re.compile(rf"([$€£¥]|\b(?:{_CODES}))(?=(?:k|m|mn|mm|mln|bn|mio|mrd|mld)\b)", re.IGNORECASE)  # "$M", "€bn"
_PREFIX_SCALE = {"T": "thousand ", "k": "thousand ", "K": "thousand ", "m": "million ", "M": "million "}
_YEARLY = re.compile(r"\s*(?:/|\b(?:per|pro|par|al|a)\b)\s*(?:years?|yr|y|a|annum|an|année|jahr|año|anno)\s*\.?\s*$|"
                     r"[\s,]*(?:\bp\.?\s?a\b\.?|\bannually|\byearly|\bjährlich)\s*\.?\s*$", re.IGNORECASE)
PER_YEAR = "per year"  # the key of `unit_texts` for a field that holds a yearly amount: "tCO2e/year", "MWh p.a." are its tCO2e, MWh
MASS = "mass"  # the key of `unit_texts` for a field that holds a gas: "tonnes", "kg/tonne" are its tonnes of CO2e, kg of CO2e per tonne
_OTHER_GAS = re.compile(r"\b(?:methane|CH[4₄]|nitrous|N[2₂]O|SF[6₆]|HFCs?|PFCs?|NF[3₃]|[NS]Ox|SO[2₂])\b", re.IGNORECASE)
_PER_UNIT_FIELD = re.compile(r"share|\beps\b|dividend|aktie|\bper\b|price|\barpu\b", re.IGNORECASE)


@dataclass(frozen=True)
class TypedValue:
    value: str | float | bool | None
    value_state: ValueState
    unit: str | None
    canonical_value: float | None
    canonical_unit: str | None
    scale_applied: float | None
    period_text: str | None
    period_start: str | None
    period_end: str | None
    basis: str | None
    qualifiers: list[str]
    reported_precision: int | None
    fx_rate: float | None
    fx_rate_ref: str | None
    reasons: list[ReasonCode]
    notes: list[str]


class _CheckFailed(Exception):
    pass


def _raw_scale(raw: str | None) -> tuple[float, bool] | None:
    for m in _RAW_SCALE.finditer(raw or ""):
        if hit := lookup_scale(m[1]):
            return hit
    return None


def _unglued(text: str) -> str:
    """"TEUR" -> "thousand EUR", "$M" -> "$ M"; a ratio stays as it is: the "bn" of "FTE/€bn" is no scale of the value."""
    if _PER.search(_EXCEPTION.sub("", text)):
        return text
    text = _SCALE_BEFORE_CURRENCY.sub(lambda m: _PREFIX_SCALE[m[1]], text)
    return _SCALE_AFTER_CURRENCY.sub(r"\1 ", text)


def _split(text: str) -> tuple[float, bool, str | None]:
    """split_unit, retried without "in"/"of"/brackets/commas and an "except" clause (a header like "USD, in thousands");
    a lone scale word gives no base unit."""
    text = _LOST_RUPEE.sub("", _unglued(text)).strip()
    scale, amb, base = split_unit(text)
    if not is_known(base):
        cleaned = _HEADER_FILLER.sub(" ", _EXCEPTION.sub("", text)).strip()
        if hit := lookup_scale(cleaned):
            return hit[0], hit[1], None
        s2, a2, b2 = split_unit(cleaned)
        if is_known(b2) or _CURRENCY_NAME.fullmatch(b2):  # "Dollars in millions": the scale counts, though "Dollars" is no known unit
            return s2, a2, b2
    return scale, amb, base or None


def _is_duration(unit: str | None) -> bool:
    info = lookup_unit(unit) if unit else None
    return info is not None and info.dimension == "duration"


def unit_from_raw(raw: str | None, *, duration: bool = False) -> str | None:
    """Unit text read around a number in raw_value_text: "12.5%" -> "%", "$1.2bn" -> "$ bn",
    "1,234 thousand tonnes" -> "thousand tonnes". Longest readable run of words wins.
    A time ("over 3 years 45%") stands beside the value and is its unit only where the field holds a `duration`."""
    for m in _NUMBER.finditer(raw or ""):
        before = raw[: m.start()].split()
        info = lookup_unit(before[-1]) if before else None
        prefix = before[-1] if info is not None and info.dimension == "currency" else ""  # "USD 5 m"; not "Scope 1 1,234" or "1 500"
        words = raw[m.end() :].replace("%", " % ").split()
        for k in range(len(words), -1, -1):
            text = " ".join(([prefix] if prefix else []) + words[:k])
            if not text:
                continue
            _, _, base = _split(text)
            if not duration and _is_duration(base):
                continue
            if base is not None and is_known(base):
                return text
    return None


_COUNTED_IN_THOUSANDS = re.compile(r"\(?(?:in )?1[,.\u00a0 ]?000(?= ?[^\W\d])")  # a table's heading: "1,000 tCO2e", "(in 1,000 t)"


def _stated_scale(unit_text: str | None, raw_text: str | None) -> tuple[float, str | None]:
    """The scale word's factor and the unit without it ("$ billion" -> 1e9, "$"); raises _CheckFailed when unclear."""
    if unit_text and (m := _COUNTED_IN_THOUSANDS.match(unit_text.strip())) and "1000" not in re.sub(r"\D", "", raw_text or ""):  # else it is the value
        unit_text = "thousand " + unit_text.strip()[m.end():].removesuffix(")")
    unit_scale, unit_amb, base = _split(unit_text) if unit_text else (1.0, False, None)
    info = lookup_unit(base) if base else None
    bare = info is not None and info.dimension in ("percent", "duration")  # "cut 5 million tonnes or 15 percent"
    raw = None if bare else _raw_scale(raw_text)
    if unit_scale != 1.0 and raw and raw[0] != unit_scale:
        raise _CheckFailed("scale stated twice and differs")
    scale, amb = (unit_scale, unit_amb) if unit_scale != 1.0 else (raw or (1.0, False))
    if amb:
        raise _CheckFailed(f"ambiguous scale in {unit_text if unit_scale != 1.0 else raw_text!r}")
    return scale, base


def printed_amount(value: float, unit_text: str | None, raw_text: str | None) -> tuple[float, str | None] | None:
    """The number after its scale word and its unit as printed, an ambiguous "$" included; None when the scale is unclear."""
    try:
        scale, base = _stated_scale(unit_text or unit_from_raw(raw_text), raw_text)
    except _CheckFailed:
        return None
    return value * scale, base


def base_unit(unit_text: str) -> tuple[str, float] | None:
    """The base unit and the factor to it ("€ million" -> ("EUR", 1e6)): values whose units share a base can be compared.
    None where two texts could mean different things: an unknown unit, "$" (which dollar?), a ratio ("per year" and "per month"
    are not told apart), a count (employees are not sites) and a scale with an exception ("in millions, except per share")."""
    if _EXCEPTION.search(unit_text):
        return None
    scale, base = printed_amount(1.0, unit_text, None) or (1.0, None)
    info = lookup_unit(base) if base else None
    if info is None or info.ambiguous or info.dimension == "count":
        return None
    return info.canonical, scale * info.factor


_AREA_OR_VOLUME = re.compile(r"(?<![^\W\d])[a-z]{0,2}m(?:[²³]|[23](?!\d))", re.IGNORECASE)  # the "m" of "m3" is no million


def _is_currency(text: str) -> bool:
    info = lookup_unit(text)
    return info is not None and info.dimension == "currency"


def _scale_of(word: str) -> tuple[float, bool] | None:
    if _is_currency(word[:3]):
        word = word[3:]  # "SEKm"
    elif _is_currency(word[1:]):
        word = _PREFIX_SCALE.get(word[0], "").strip()  # "MSEK"
    return lookup_scale(word)


def _scales_in(text: str) -> set[float]:
    """The factors of all scale words, wherever they stand and with a footnote mark: "1.2 EUR billion", "€bn 1.2", "1.2 million1"."""
    words = re.findall(r"[^\W\d¹²³]+", _AREA_OR_VOLUME.sub(" ", _unglued(text)))
    return {hit[0] for word in words if (hit := _scale_of(word))}


def hides_scale(unit_text: str | None, raw_text: str | None) -> bool:
    """The raw text states a scale and the unit another one or none: "€1.2 billion" stored as 1.2 with the unit "€"."""
    stated = _scales_in(raw_text or "")
    if not stated or not unit_text:
        return False
    scale, base = printed_amount(1.0, unit_text, None) or (1.0, None)
    info = lookup_unit(base) if base else None
    printed = unit_text.casefold() in raw_text.casefold()
    if info is None and not printed:  # the scale belongs to another number of the text
        return False
    if info is not None and info.dimension in ("percent", "duration"):  # "12% of €5 billion" is 12, "by 2030, 5 million tonnes" is 2030
        return False
    of_unit = _scales_in(unit_text) | {scale}
    if info and not printed:  # "1.2 million tonnes" stored as 1.2 "Mt" fits, "1.2 thousand Mt" does not
        of_unit.add(info.factor)
    return not stated & of_unit


def _in_currency(base: str | None, currency: str | None) -> str | None:
    """The unit with the report's currency where the unit text names none ("In millions") or not which dollar ("$")."""
    return currency if currency and (base is None or base in _OPEN_SIGNS or _DOLLAR_NAME.fullmatch(base)) else base


def without_year(unit_text: str) -> str:
    return _YEARLY.sub("", unit_text)


def _unit_as_meant(field: FieldDefinition, unit_text: str | None, pv: PeriodValue) -> str | None:
    """The unit text as this field means it: what its `unit_texts` say a printed text or a scale word in it stands for."""
    if not unit_text or not field.check_config.unit_texts:
        return unit_text
    meant = field.check_config.unit_texts
    if unit_text.strip() in meant:
        unit_text = meant[unit_text.strip()]
    else:  # a scale word counts beside any currency: "m" -> "million" reads "EUR m", "€m" and "SEKm", not "EUR/m" or "p.m."
        for word in filter(lookup_scale, meant):
            unit_text = re.sub(rf"(?<![/.])(?<!/ )(?:(?<=[$€£¥])|(?<=\b[A-Z]{{3}})|\b){re.escape(word)}(?!\w)", f" {meant[word]} ", unit_text).strip()
    unit_text = without_year(unit_text) if PER_YEAR in meant else unit_text
    other_gas = any(_OTHER_GAS.search(c.quote or "") for c in pv.citations)  # "Methane emissions (tonnes)" are no tonnes of CO2e
    return _mass_of_gas(unit_text, meant[MASS]) if MASS in meant and not other_gas else unit_text


def _mass_of_gas(unit_text: str, gas: str) -> str:
    """A plain mass, or one per something else, as that mass of the gas: "million tonnes" -> "million tonnes CO2e"."""
    above, per, below = re.split(r"(\s*/\s*|\s+per\s+)", unit_text, maxsplit=1) if _PER.search(unit_text) else (unit_text, "", "")
    info = lookup_unit(_split(above)[2] or "")
    return f"{above} {gas}{per}{below}" if info is not None and info.dimension == "mass" else unit_text


def _needs_no_conversion(unit: str, printed: str | None) -> bool:
    """A count takes any unknown unit ("sites"), a year or a multiple only its own spellings; none of them needs a printed unit."""
    if unit == COUNT_UNIT:
        return printed is None or not is_known(printed)
    if unit in _PLAIN_UNITS:
        return printed is None or bool(_PLAIN_UNITS[unit].fullmatch(printed))
    return printed is not None and printed.casefold() == unit.casefold() and not is_known(unit)  # "shares" of a field in shares


def _canonical(field: FieldDefinition, value: float, pv: PeriodValue, end: date | None, currency: str | None):
    """(canonical_value, canonical_unit, scale_applied, FxRate | None); raises _CheckFailed."""
    if field.unit is None and _is_duration(pv.unit_text):  # a year takes no scale: "cut 5 million tonnes by 2030"
        return value, pv.unit_text, 1.0, None
    unit_text = _unit_as_meant(field, pv.unit_text or unit_from_raw(pv.raw_value_text, duration=_is_duration(field.unit)), pv)
    scale, base = _stated_scale(unit_text, pv.raw_value_text)
    is_money = field.data_type == FieldDataType.CURRENCY_AMOUNT
    if scale != 1.0 and not is_money and _CURRENCY_NAME.fullmatch(base or ""):
        raise _CheckFailed(f"{unit_text!r} is the scale of the table's amounts; unclear whether it applies to {field.name}")
    plain_amount = is_money and not _PER_UNIT_FIELD.search(field.name)
    if scale != 1.0 and _EXCEPTION.search(unit_text or "") and not plain_amount:
        raise _CheckFailed(f"{unit_text!r} names an exception; unclear whether the scale applies to {field.name}")
    base = _in_currency(base, currency if is_money or base in _OPEN_SIGNS else None)
    src = lookup_unit(base) if base else None
    if src and src.ambiguous:
        raise _CheckFailed(f"ambiguous unit {base!r}")
    if base and is_ratio(base) and (inner := numerator_scale(base)) != 1.0:
        scale, amount = inner, value  # the numerator's scale words are applied by `convert`; the raw text states them again
    else:
        amount = value * scale
    if field.unit is None:  # no conversion: only a known factor-1 unit is renamed to its canonical code ("€" -> "EUR")
        return amount, src.canonical if src and src.factor == 1 else base, scale, None
    if _needs_no_conversion(field.unit, base):
        return amount / (100 if _OF_SALARY.fullmatch(base or "") else 1), field.unit, scale, None
    if base is None:
        raise _CheckFailed(f"no unit stated or readable in the raw text; cannot convert to {field.unit}")

    c = convert(amount, base, field.unit)
    rate = None
    if c.reason == "needs_fx" and (is_ratio(base) or is_ratio(field.unit)):
        raise _CheckFailed(f"{unit_text!r} to {field.unit!r} needs an exchange rate, and per-unit values are not converted")
    if c.reason == "needs_fx":
        dst = lookup_unit(split_unit(field.unit)[2])
        if end is None:
            raise _CheckFailed(f"no period end to pick an FX rate for {src.canonical}->{dst.canonical}")
        in_src = convert(amount, base, src.canonical).value
        in_dst, rate = fx.convert_amount(in_src, src.canonical, dst.canonical, end.year)
        if rate is None:
            missing = next(x for x in (src.canonical, dst.canonical) if x != "USD" and fx.rate(x, "USD", end.year) is None)
            raise _CheckFailed(f"no FX rate {missing} {end.year} in {fx.FX_TABLE}")
        c = convert(in_dst, dst.canonical, field.unit)
    if c.ambiguous:
        raise _CheckFailed(f"ambiguous unit {unit_text!r} or {field.unit!r}")
    if c.value is None:
        raise _CheckFailed(f"cannot convert {unit_text!r} to {field.unit!r} ({c.reason})")
    return c.value, field.unit, scale, rate


def _number(text: str, decimal: Decimal | None) -> float | None:
    """A number the reader returned as text, also in the spellings of a balance sheet: "(1,234)", "−5.3", "1'234"."""
    return parse_number(text.replace("–", "-"), decimal)[0] if _BOOKED.fullmatch(text.strip()) else to_number(text, decimal=decimal)


def typed_value(
    field: FieldDefinition, pv: PeriodValue, *, fiscal_year_end: str | None, planned: set[str] | None = None,
    decimal: Decimal | None = None, currency: str | None = None,
) -> TypedValue:
    """`currency`: what the report prints beside the amount (`printed_currency`), used where the unit text leaves it open."""
    period = resolve_period(pv.period_text, fiscal_year_end=fiscal_year_end)
    if period.end is None and planned and pv.planned_period_end in planned:
        end = date.fromisoformat(pv.planned_period_end)
        period = ResolvedPeriod(None, end)
    qualifiers = [str(q) for q in detect_qualifiers(pv.raw_value_text, pv.period_text, pv.basis_text)]
    if period.fye_assumed:
        qualifiers.append(str(Qualifier.FISCAL_YEAR_END_ASSUMED))

    value, state = pv.value, pv.state
    if state == ValueState.ZERO and value is None:
        value = 0.0
    if state == ValueState.FOUND and value is None:
        state = ValueState.NOT_FOUND
    reasons: list[ReasonCode] = []
    notes: list[str] = []
    if field.data_type in NUMERIC and isinstance(value, str):
        # A numeric field returned as text ("1,234"): parse it, or say why not -- never skip silently.
        if (parsed := _number(value, decimal)) is None:
            reasons.append(ReasonCode.CHECK_FAILED)
            notes.append(f"numeric field returned non-numeric text {value!r}")
        else:
            value = parsed
    text = pv.value if isinstance(pv.value, str) else pv.raw_value_text
    # The string as printed: the typed float no longer shows whether "1,234" was 1234 or 1.234.
    m = PRINTED.search(text) if field.data_type in NUMERIC and text else None
    if m and parse_number(m[0], decimal)[1]:
        reasons.append(ReasonCode.NUMBER_LOCALE_AMBIGUOUS)
        notes.append(f"{m[0]!r} is a thousands group or a decimal; read under the point convention")
    numeric = isinstance(value, (int, float)) and not isinstance(value, bool)
    if state == ValueState.FOUND and numeric and value == 0:
        state = ValueState.ZERO

    canonical = canonical_unit = scale = rate = None
    if field.data_type in NUMERIC and numeric:
        try:
            canonical, canonical_unit, scale, rate = _canonical(field, float(value), pv, period.end, currency)
        except _CheckFailed as e:
            reasons.append(ReasonCode.CHECK_FAILED)
            notes.append(str(e))

    return TypedValue(
        value=value,
        value_state=state,
        unit=pv.unit_text,
        canonical_value=canonical,
        canonical_unit=canonical_unit,
        scale_applied=scale,
        period_text=pv.period_text,
        period_start=period.start.isoformat() if period.start else None,
        period_end=period.end.isoformat() if period.end else None,
        basis=normalise_basis(pv.basis_text) or pv.basis_text,
        qualifiers=qualifiers,
        reported_precision=reported_precision(pv.raw_value_text),
        fx_rate=rate.rate if rate else None,
        fx_rate_ref=rate.ref if rate else None,
        reasons=reasons,
        notes=notes,
    )
