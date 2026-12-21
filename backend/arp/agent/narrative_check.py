"""The narrative check (spec hardened-execution-sandbox, Phase 0 "Narrative check"): which numbers a model's narrative
states that its exploration's artifact does not contain."""
from __future__ import annotations

import re
from typing import Any

# `43,75` (one or two digits after a comma) is a German decimal; three digits after it are a thousands group.
# A minus is a sign only when no word character comes before it ("2019-2023" is a range); a number that follows a
# letter is part of a name ("CO2e", "Q3"). A scale word after the number multiplies it.
_NUMBER = re.compile(
    r"(?<![A-Za-z])(?:(?<!\w)-)?(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+,\d{1,2}(?!\d)|\d+(?:\.\d+)?)"
    r"(?:\s*(?P<scale>trillion|billion|million|thousand|tn|bn|mn)\b)?", re.IGNORECASE)
_SCALES = {"trillion": 1e12, "tn": 1e12, "billion": 1e9, "bn": 1e9, "million": 1e6, "mn": 1e6, "thousand": 1e3}


# A payload key such as `exposure_eur_m` stores its number in millions: the narrative may state it in full.
_KEY_SCALES = {"_k": 1e3, "_m": 1e6, "_mn": 1e6, "_bn": 1e9, "_tn": 1e12}


def _payload_numbers(value: Any, key: str = "") -> set[float]:
    if isinstance(value, bool):
        return set()
    if isinstance(value, int | float):
        scale = next((f for suffix, f in _KEY_SCALES.items() if key.casefold().endswith(suffix)), None)
        return {round(float(value), 2)} | ({round(float(value) * scale, 2)} if scale else set())
    if isinstance(value, dict):
        return set().union(*(_payload_numbers(v, str(k)) for k, v in value.items())) if value else set()
    if isinstance(value, list):
        return set().union(*(_payload_numbers(v, key) for v in value)) if value else set()
    return set()


_ISO_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")


def unverified_numbers(narrative: str, payload: Any) -> list[float]:
    """The narrative's numbers, in order, that no number in `payload` equals after rounding both to 2 decimals.
    Thousands commas are removed (a trailing `%` is not part of the match); integers 1900-2100 written without a
    comma count as years and ISO dates (`YYYY-MM-DD`) are skipped. A number with a scale word ("3.1 billion") is checked as the full number."""
    known = _payload_numbers(payload)
    out = []
    for match in _NUMBER.finditer(_ISO_DATE.sub(" ", narrative or "")):
        scale = match.group("scale")
        token = match.group()[: match.start("scale") - match.start()] if scale else match.group()
        token = token.strip()
        token = token.replace(",", ".") if re.fullmatch(r"-?\d+,\d{1,2}", token) else token.replace(",", "")
        n = float(token)
        if scale:
            n *= _SCALES[scale.lower()]
        elif re.fullmatch(r"-?\d+", token) and "," not in match.group() and 1900 <= n <= 2100:
            continue
        if round(n, 2) not in known:
            out.append(n)
    return out
