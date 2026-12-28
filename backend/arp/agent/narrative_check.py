"""The narrative check (spec hardened-execution-sandbox, Phase 0 "Narrative check"): which numbers a model's narrative
states that its exploration's artifact does not contain."""
from __future__ import annotations

import math
import re
from collections.abc import Iterator
from typing import Any

# Both notations: `1,234,567.89` and `1.234.567,89`, `43.75` and `43,75`. One comma with three digits after it ("0,305",
# "1,234") may be a thousands group or a German decimal, and one point with three digits the other way round.
# A minus (also U+2212, also before "$") is a sign only when no word character comes before it ("2019-2023" is a range); a number that follows a
# letter is part of a name ("CO2e", "Q3"). A scale word after the number multiplies it.
_NUMBER = re.compile(
    r"(?<![A-Za-z])(?:(?<!\w)[-\u2212][$€£]?)?(?P<digits>\d{1,3}(?:\.\d{3})+,\d+|\d{1,3}(?:\.\d{3}){2,}(?!\d)|\d{1,3}(?:,\d{3})+(?:\.\d+)?(?!\d)"
    r"|\d+,\d{1,2}(?!\d)|\d{1,3},\d{4,}|\d+(?:\.\d+)?)"
    r"(?:\s*(?P<scale>trillion|billion|million|thousand|tn|bn|mn|tausend|tsd|millionen|mio|milliarden?|mrd|billionen)\b)?",
    re.IGNORECASE)
_PERCENT = re.compile(r" ?%")
_SCALES = {"trillion": 1e12, "tn": 1e12, "billion": 1e9, "bn": 1e9, "million": 1e6, "mn": 1e6, "thousand": 1e3,
           "billionen": 1e12, "milliarde": 1e9, "milliarden": 1e9, "mrd": 1e9, "millionen": 1e6, "mio": 1e6, "tausend": 1e3, "tsd": 1e3}


# A payload key such as `exposure_eur_m` stores its number in millions: the narrative may state it in full.
_UNIT_SCALE = re.compile(r"\b(thousand|million|billion)\b")  # "USD million", as a unit or in a column's name
_KEY_SCALES = {"_k": 1e3, "_m": 1e6, "_mn": 1e6, "_bn": 1e9, "_tn": 1e12}


def _scale_of(key: str, unit: str) -> float | None:
    """The factor to the full number for a value stored in thousands, millions or billions, by its key or its unit."""
    word = _UNIT_SCALE.search(key.casefold()) or _UNIT_SCALE.search(unit.casefold())
    return _SCALES[word.group()] if word else next((f for suffix, f in _KEY_SCALES.items() if key.casefold().endswith(suffix)), None)


def _payload_values(value: Any, key: str = "", unit: str = "") -> Iterator[float]:
    """Every number in the payload, and the full number behind one stored in millions."""
    if isinstance(value, bool):
        return
    if isinstance(value, int | float):
        yield float(value)
        if scale := _scale_of(key, unit):
            yield float(value) * scale
    elif isinstance(value, dict):
        own = value.get("unit") or value.get("canonical_unit")
        for k, v in value.items():
            yield from _payload_values(v, str(k), own if isinstance(own, str) else unit)
    elif isinstance(value, list):
        for v in value:
            yield from _payload_values(v, key, unit)


_ISO_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}\.\d{1,2}\.\d{4}\b")  # 2026-05-14 and 14.05.2026
_LIST_NUMBER = re.compile(r"^\s*\d{1,2}[.)]\s", re.MULTILINE)  # "1. RWE", the number of a list line
_NAME_SUFFIX = re.compile(r"(?![KMBT])[A-Z]\b")  # "SECTION 14A", not the amount "500M"
_UUID = re.compile(r"\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b")


def _readings(digits: str) -> list[float]:
    """The values a written number may mean, the likelier first: "1,234" is 1234 or 1.234, "43,75" only 43.75."""
    if re.fullmatch(r"\d{1,3}(\.\d{3})+,\d+|\d{1,3}(\.\d{3}){2,}", digits):  # 1.234.567,89
        return [float(digits.replace(".", "").replace(",", "."))]
    if re.fullmatch(r"\d{1,3},\d{3}", digits):
        both = [float(digits.replace(",", "")), float(digits.replace(",", "."))]
        return both[::-1] if digits.startswith("0") else both
    if re.fullmatch(r"\d{1,3}\.\d{3}", digits):
        return [float(digits), float(digits.replace(".", ""))]
    if re.fullmatch(r"\d+,(\d{1,2}|\d{4,})", digits):
        return [float(digits.replace(",", "."))]
    return [float(digits.replace(",", ""))]


def _plain_text(narrative: str) -> str:
    return _LIST_NUMBER.sub(" ", _ISO_DATE.sub(" ", _UUID.sub(" ", narrative or "")))


def _checked(text: str) -> Iterator[tuple[re.Match, list[float]]]:
    """Each number of `text` that has to stand in the data, with the values it may mean."""
    for match in _NUMBER.finditer(text):
        digits, scale = match.group("digits"), match.group("scale")
        factor = (-1 if match.group().startswith(("-", "\u2212")) else 1) * (_SCALES[scale.lower()] if scale else 1)
        readings = [r * factor for r in _readings(digits)]
        is_year = not scale and digits.isdigit() and 1900 <= readings[0] <= 2100
        if not is_year and not _NAME_SUFFIX.match(text, match.end()):
            yield match, readings


def checked_numbers(narrative: str) -> list[tuple[str, float]]:
    """The numbers `unverified_numbers` looks at, each as written (scale word and percent sign included) with its value."""
    text = _plain_text(narrative)
    return [(m.group() + ("%" if _PERCENT.match(text, m.end()) else ""), readings[0]) for m, readings in _checked(text)]


def _rounded_to(match: re.Match) -> list[float | None]:
    """For each reading the step a large number was rounded to, None when it has to stand as it is: "86.5 billion" to
    0.1 billion, "157,242" to 1. "1.234 billion" is rounded to 0.001 billion as a decimal and to 1 billion as 1,234."""
    digits, scale = match.group("digits"), match.group("scale")
    written, last = float(re.sub(r"[.,]", "", digits)), re.split(r"[.,]", digits)[-1]
    if scale:
        return [_SCALES[scale.lower()] * (1 if r == written else 10 ** -len(last)) for r in _readings(digits)]
    whole = re.search(r"[.,]\d{1,2}$", digits) is None and _readings(digits)[0] >= 1000
    return [1.0 if whole and r >= 1000 else None for r in _readings(digits)]  # "3,120" read as 3.12 is not rounded


class Figures:
    """The numbers of a payload, prepared once for any number of texts."""

    def __init__(self, payload: Any) -> None:
        self.values = [v for v in _payload_values(payload) if math.isfinite(v)]
        self.known = {round(v, 2) for v in self.values}
        self.fractions = {round(v, 4) for v in self.values}
        # rounded from the value itself too: 17.652 is 17.7, but its two decimals (17.65) round to 17.6
        self.known_one_decimal = {round(v, 1) for v in self.known} | {round(v, 1) for v in self.values}

    def missing(self, narrative: str) -> list[float]:
        """As `unverified_numbers`."""
        text = _plain_text(narrative)
        out = []
        for match, readings in _checked(text):
            digits, scale = match.group("digits"), match.group("scale")
            one_decimal = not scale and re.fullmatch(r"\d+[.,]\d", digits) is not None
            steps = _rounded_to(match)
            stated = any(round(r, 2) in self.known or (one_decimal and round(r, 1) in self.known_one_decimal)
                         or (step is not None and any(abs(r - v) <= step / 2 for v in self.values))
                         for r, step in zip(readings, steps, strict=True))
            is_percent = _PERCENT.match(text, match.end()) is not None
            if not stated and not (is_percent and any(round(r / 100, 4) in self.fractions for r in readings)):
                out.append(readings[0])
        return out


def unverified_numbers(narrative: str, payload: Any) -> list[float]:
    """The narrative's numbers, in order, that no number in `payload` equals after rounding both to 2 decimals.
    English and German notation both count (`_readings`; one reading that matches is enough). Integers 1900-2100 written
    without a separator count as years; dates (`YYYY-MM-DD`, `DD.MM.YYYY`), the numbers of list lines, UUIDs and numbers
    in a name ("SECTION 14A") are skipped. A number with a scale word ("3.1 billion", "3,1 Mrd.") is checked as the full number.
    A number followed by `%` also passes when it is 100 times a payload fraction ("8.94%" for 0.0894479, both to 4 decimals).
    A number written with fewer than 2 decimals ("11.8") passes when a payload number rounds to it ("11.765"); a number with a scale word, or a whole number from 1,000, passes
    when a payload number rounds to it at the digits written."""
    return Figures(payload).missing(narrative)
