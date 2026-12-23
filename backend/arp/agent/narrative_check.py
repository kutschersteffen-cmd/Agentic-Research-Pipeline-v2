"""The narrative check (spec hardened-execution-sandbox, Phase 0 "Narrative check"): which numbers a model's narrative
states that its exploration's artifact does not contain."""
from __future__ import annotations

import re
from typing import Any

# Both notations: `1,234,567.89` and `1.234.567,89`, `43.75` and `43,75`. One comma with three digits after it ("0,305",
# "1,234") may be a thousands group or a German decimal, and one point with three digits the other way round.
# A minus is a sign only when no word character comes before it ("2019-2023" is a range); a number that follows a
# letter is part of a name ("CO2e", "Q3"). A scale word after the number multiplies it.
_NUMBER = re.compile(
    r"(?<![A-Za-z])(?:(?<!\w)-)?(?P<digits>\d{1,3}(?:\.\d{3})+,\d+|\d{1,3}(?:\.\d{3}){2,}(?!\d)|\d{1,3}(?:,\d{3})+(?:\.\d+)?(?!\d)"
    r"|\d+,\d{1,2}(?!\d)|\d{1,3},\d{4,}|\d+(?:\.\d+)?)"
    r"(?:\s*(?P<scale>trillion|billion|million|thousand|tn|bn|mn|tausend|tsd|millionen|mio|milliarden?|mrd|billionen)\b)?",
    re.IGNORECASE)
_PERCENT = re.compile(r" ?%")
_SCALES = {"trillion": 1e12, "tn": 1e12, "billion": 1e9, "bn": 1e9, "million": 1e6, "mn": 1e6, "thousand": 1e3,
           "billionen": 1e12, "milliarde": 1e9, "milliarden": 1e9, "mrd": 1e9, "millionen": 1e6, "mio": 1e6, "tausend": 1e3, "tsd": 1e3}


# A payload key such as `exposure_eur_m` stores its number in millions: the narrative may state it in full.
_KEY_SCALES = {"_k": 1e3, "_m": 1e6, "_mn": 1e6, "_bn": 1e9, "_tn": 1e12}


def _payload_numbers(value: Any, key: str = "", digits: int = 2) -> set[float]:
    if isinstance(value, bool):
        return set()
    if isinstance(value, int | float):
        scale = next((f for suffix, f in _KEY_SCALES.items() if key.casefold().endswith(suffix)), None)
        return {round(float(value), digits)} | ({round(float(value) * scale, digits)} if scale else set())
    if isinstance(value, dict):
        return set().union(*(_payload_numbers(v, str(k), digits) for k, v in value.items())) if value else set()
    if isinstance(value, list):
        return set().union(*(_payload_numbers(v, key, digits) for v in value)) if value else set()
    return set()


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


def unverified_numbers(narrative: str, payload: Any) -> list[float]:
    """The narrative's numbers, in order, that no number in `payload` equals after rounding both to 2 decimals.
    English and German notation both count (`_readings`; one reading that matches is enough). Integers 1900-2100 written
    without a separator count as years; dates (`YYYY-MM-DD`, `DD.MM.YYYY`), the numbers of list lines, UUIDs and numbers
    in a name ("SECTION 14A") are skipped. A number with a scale word ("3.1 billion", "3,1 Mrd.") is checked as the full number.
    A number followed by `%` also passes when it is 100 times a payload fraction ("8.94%" for 0.0894479, both to 4 decimals).
    A number written with fewer than 2 decimals ("11.8") passes when a payload number rounds to it ("11.765")."""
    known = _payload_numbers(payload)
    fractions = _payload_numbers(payload, digits=4)
    # rounded from the value itself too: 17.652 is 17.7, but its two decimals (17.65) round to 17.6
    known_one_decimal = {round(v, 1) for v in known} | _payload_numbers(payload, digits=1)
    text = _LIST_NUMBER.sub(" ", _ISO_DATE.sub(" ", _UUID.sub(" ", narrative or "")))
    out = []
    for match in _NUMBER.finditer(text):
        digits, scale = match.group("digits"), match.group("scale")
        sign = -1 if match.group().startswith("-") else 1
        factor = sign * (_SCALES[scale.lower()] if scale else 1)
        readings = [r * factor for r in _readings(digits)]
        is_year = not scale and digits.isdigit() and 1900 <= readings[0] <= 2100
        if is_year or _NAME_SUFFIX.match(text, match.end()):
            continue
        one_decimal = not scale and re.fullmatch(r"\d+[.,]\d", digits) is not None
        stated = any(round(r, 2) in known or (one_decimal and round(r, 1) in known_one_decimal) for r in readings)
        is_percent = _PERCENT.match(text, match.end()) is not None
        if not stated and not (is_percent and any(round(r / 100, 4) in fractions for r in readings)):
            out.append(readings[0])
    return out
