"""Unit and scale normalisation over the versioned CSV tables in ``tables/``."""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass, replace
from functools import cache
from pathlib import Path

UNITS_TABLE = "units_v1"
SCALE_TABLE = "scale_v1"
_TABLES = Path(__file__).parent / "tables"


@dataclass(frozen=True)
class UnitInfo:
    canonical: str
    factor: float
    dimension: str
    ambiguous: bool


@dataclass(frozen=True)
class Conversion:
    value: float | None
    scale_applied: float
    from_canonical: str | None
    ambiguous: bool
    reason: str | None


# Subscript two and superscripts two and three read as plain digits before any lookup ("CO₂", "m²", "m³").
_DIGITS = str.maketrans("₂²³", "223")


_THOUSANDS = re.compile(r"^([$€£]|[A-Z]{3}) ?['’]?000s?$")  # "€000", "EUR '000"
# The many spellings of "CO2 equivalent" read as the table's one: "CO2 eq.", "CO2-eq", "CO2 equivalents", "CO2 e".
_CO2E = re.compile(r"\bCO2[ -]?e(?:q\b\.?|quivalents?\b|quivalente?s?\b)?(?![a-z])|(?<=[a-z]CO2)[ -]?e(?:q\b\.?|quivalents?\b)?(?![a-z])", re.IGNORECASE)


# One gas and one ton, however a report spells them: "CO 2", "tonnes of CO2", "Tonnen CO2", "kgCO2", "t-CO2". Plain "tons" stays as
# it is: a report from the United States can mean short tons.
_MASS = {"tonne": "t", "tonnes": "t", "tonnen": "t", "toneladas": "t", "tonnellate": "t", "metric ton": "t", "metric tons": "t", "metric tonne": "t",
         "metric tonnes": "t", "kilogram": "kg", "kilograms": "kg", "kilogramm": "kg", "kilotonne": "kt", "kilotonnes": "kt", "kilotonnen": "kt",
         "ktonne": "kt", "ktonnes": "kt", "megatonne": "Mt", "megatonnes": "Mt"}
_SPACED_CO2 = re.compile(r"\bCO 2(?!\d)")
_JOIN = r"(?: (?:of|de|di|d['’]) ?|-|\.)"
_MASS_OF_CO2 = re.compile(
    rf"\b(?:({'|'.join(sorted(_MASS, key=len, reverse=True))}|(?-i:k?g))(?:{_JOIN}| )?|((?-i:[Mk]?t)){_JOIN})(?=CO2)", re.IGNORECASE)
_TONS_AGAIN = re.compile(r"(?<=tCO2)(e?) (?:metric )?ton(?:ne)?s\b")  # "9,396 tCO2 tons" names its unit twice
_OF_THOUSAND = re.compile(r"^(.*CO2[a-z .]*?) ?/ ?['’]?000$", re.IGNORECASE)  # "tCO2eq/000": counted in thousands
_EDGE = re.compile(r"^[-–(\s]+|[-–(,;:\s]+$")


def _mass_of_co2(m: re.Match) -> str:
    mass = m[1] or m[2]
    return f"{_MASS.get(mass.casefold(), mass)} "


def _clean(text: str) -> str:
    text = _EDGE.sub("", re.sub(r"\s+", " ", text.translate(_DIGITS)))
    text = _MASS_OF_CO2.sub(_mass_of_co2, _SPACED_CO2.sub("CO2", text))
    text = _OF_THOUSAND.sub(r"thousand \1", _THOUSANDS.sub(r"thousand \1", text))
    return _CO2E.sub(lambda m: "CO2e" if m[0][:3].upper() == "CO2" else "e", _TONS_AGAIN.sub(r"\1", text))


def _norm(text: str) -> str:
    return _clean(text).casefold()


def _read(name: str) -> list[dict[str, str]]:
    with open(_TABLES / f"{name}.csv", encoding="utf8", newline="") as f:
        return list(csv.DictReader(f))


@cache
def _units() -> dict[str, UnitInfo]:
    return {
        _norm(r["alias"]): UnitInfo(r["canonical"], float(r["factor"]), r["dimension"], r["ambiguous"] == "1")
        for r in _read(UNITS_TABLE)
    }


@cache
def _scales() -> dict[str, tuple[float, bool]]:
    return {_norm(r["word"]): (float(r["factor"]), r["ambiguous"] == "1") for r in _read(SCALE_TABLE)}


# Megatonnes are told from metric tons by the case of "M": "Mt" is megatonnes, "MT" and "mt" (the US "metric ton")
# are not. A spelling that differs from the table's in case is ambiguous, never a million times too big.
# "ML" is megalitres, "ml" millilitres; "Mm3" is a million cubic metres, "mm3" a cubic millimetre.
_CASE_GUARDED = {"mt", "mtco2e", "ml", "mm3", "mt co2", "mtco2", "mt co2e"}


def lookup_unit(text: str) -> UnitInfo | None:
    key = _norm(text)
    info = _units().get(key)
    if info is not None and key in _CASE_GUARDED and _clean(text) not in _guarded_spellings():
        return replace(info, ambiguous=True)
    return info


_NO_PHYSICAL_UNIT = {"currency", "percent", "count", "dimension", "duration"}
_CO2 = re.compile(r"CO ?2", re.IGNORECASE)
_INTENSITY = re.compile(r"\S+ ?(?:/|\bper\b) ?(?!(?:year|yr|annum|a|an|año|jahr)\b)[^\W\d_]+\d?", re.IGNORECASE)  # "gCO2/kWh", not "t CO2/year"


@cache
def _unit_words() -> re.Pattern:
    """Every physical unit of the table as a whole word, the longest first."""
    aliases = sorted((a for a, u in _units().items() if u.dimension not in _NO_PHYSICAL_UNIT and not u.ambiguous), key=len, reverse=True)
    return re.compile(rf"(?<![^\W\d_])(?:{'|'.join(map(re.escape, aliases))})(?![\w])", re.IGNORECASE)


def dimensions_in(text: str) -> set[str]:
    """The physical dimensions a text names a unit of, "emissions" also for the bare gas: "GHG avoided (kt of CO2)". A unit per
    another one ("gCO2/kWh") is neither."""
    text = _INTENSITY.sub(" ", _clean(text))
    found = {_units()[m.casefold()].dimension for m in _unit_words().findall(text)}
    return found - {"mass"} | {"emissions"} if _CO2.search(text) else found


def names_money(text: str) -> bool:
    """Whether a text names a currency, as in "EUR m" or "€"."""
    return _money_words().search(_clean(text)) is not None


@cache
def _money_words() -> re.Pattern:
    names = [a for a, u in _units().items() if u.dimension == "currency"]
    signs, codes = "".join(n for n in names if len(n) == 1), "|".join(n for n in names if n.isalpha())  # "US$" has the sign "$"
    return re.compile(rf"[{re.escape(signs)}]|(?<![^\W\d_])(?:{codes})(?:k|m|mn|bn)?(?![^\W\d_])", re.IGNORECASE)  # "EURm" too


@cache
def currency_codes() -> tuple[str, ...]:
    return tuple(sorted({u.canonical for u in _units().values() if u.dimension == "currency"}))


@cache
def _guarded_spellings() -> frozenset[str]:
    return frozenset(_clean(r["alias"]) for r in _read(UNITS_TABLE) if _norm(r["alias"]) in _CASE_GUARDED)


def lookup_scale(word: str) -> tuple[float, bool] | None:
    """(factor, ambiguous) for a scale word such as "bn" or "thousands"."""
    return _scales().get(_norm(word))


def split_unit(text: str) -> tuple[float, bool, str]:
    """Split a leading or trailing scale word off ``text``: (scale, scale_ambiguous, base_text)."""
    text = _clean(text)
    if not is_known(text):
        words = text.split(" ")
        if len(words) > 1:
            for scale_word, base in ((words[0], words[1:]), (words[-1], words[:-1])):
                hit = _scales().get(_norm(scale_word))
                if hit:
                    return hit[0], hit[1], " ".join(base)
    return 1.0, False, text


_PER = re.compile(r"\s*/\s*|\s+per\s+", re.IGNORECASE)


@dataclass(frozen=True)
class _Side:
    info: UnitInfo
    scale: float
    scale_ambiguous: bool

    @property
    def ambiguous(self) -> bool:
        return self.scale_ambiguous or self.info.ambiguous


def _side(text: str, *, prefix: bool = False) -> _Side | None:
    """One side of "<a>/<b>". With `prefix`, words after a known unit are ignored ("t of cementitious material")."""
    words = _clean(text).split(" ")
    for k in range(len(words), 0, -1) if prefix else [len(words)]:
        scale, amb, base = split_unit(" ".join(words[:k]))
        info = lookup_unit(base)
        if info is not None:
            return _Side(info, scale, amb)
    return None


def _ratio(text: str) -> tuple[_Side, _Side] | None:
    """The numerator and denominator of "<a>/<b>" or "<a> per <b>", each a known unit; None for anything else."""
    m = _PER.search(_clean(text))
    if m is None:
        return None
    text = _clean(text)
    num, den = _side(text[: m.start()]), _side(text[m.end() :], prefix=True)
    if num is None or den is None or den.info.dimension == "duration":  # a yearly rate ("t per year") is no unit of the table
        return None
    return num, den


def is_known(text: str) -> bool:
    """A unit of the table, or a per-unit built from two of them."""
    return lookup_unit(text) is not None or _ratio(text) is not None


def is_ratio(text: str) -> bool:
    return lookup_unit(text) is None and _ratio(text) is not None


def numerator_scale(text: str) -> float:
    """The scale words written before a per-unit's numerator ("million USD/MW" -> 1e6); 1 for any other text."""
    parts = _ratio(text)
    return parts[0].scale if parts else 1.0


def _plain(text: str) -> _Side | None:
    scale, amb, base = split_unit(text)
    info = lookup_unit(base)
    return _Side(info, scale, amb) if info is not None else None


def _convert_ratio(value: float, a: tuple[_Side, _Side], b: tuple[_Side, _Side]) -> Conversion:
    (n1, d1), (n2, d2) = a, b
    ambiguous = any(s.ambiguous for s in (n1, d1, n2, d2))
    from_scale = n1.scale / d1.scale
    from_canonical = f"{n1.info.canonical}/{d1.info.canonical}"

    def fail(reason: str) -> Conversion:
        return Conversion(None, from_scale, from_canonical, ambiguous, reason)

    if n1.info.dimension != n2.info.dimension or d1.info.dimension != d2.info.dimension:
        return fail("dimension_mismatch")
    if any(x.info.dimension == "currency" and x.info.canonical != y.info.canonical for x, y in ((n1, n2), (d1, d2))):
        return fail("needs_fx")
    out = value * from_scale * (n1.info.factor / d1.info.factor) / ((n2.scale / d2.scale) * (n2.info.factor / d2.info.factor))
    return Conversion(out, from_scale, from_canonical, ambiguous, None)


def convert(value: float, from_text: str, to_text: str) -> Conversion:
    a, b = _plain(from_text), _plain(to_text)
    if a is None or b is None:
        ra = _ratio(from_text) if a is None else None
        rb = _ratio(to_text) if b is None else None
        if (a is None and ra is None) or (b is None and rb is None):
            return Conversion(None, split_unit(from_text)[0], None, False, "unknown_unit")
        if ra is not None and rb is not None:
            return _convert_ratio(value, ra, rb)
        return Conversion(None, split_unit(from_text)[0], None, False, "dimension_mismatch")  # a per-unit against a plain unit
    src, dst = a.info, b.info
    ambiguous = a.ambiguous or b.ambiguous

    def fail(reason: str) -> Conversion:
        return Conversion(None, a.scale, src.canonical, ambiguous, reason)

    if src.dimension != dst.dimension:
        return fail("dimension_mismatch")
    if src.dimension == "currency" and src.canonical != dst.canonical:
        return fail("needs_fx")
    out = value * a.scale * src.factor / (b.scale * dst.factor)
    return Conversion(out, a.scale, src.canonical, ambiguous, None)
