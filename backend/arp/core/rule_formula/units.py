"""Numbers as text, and what a number is counted in."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal


def number_text(value: float, digits: int | None = None) -> str:
    """The number without exponent and thousands sign; `digits`: at most so many of them count."""
    exact = Decimal(repr(float(value)) if digits is None else f"{value:.{digits}g}")
    text = format(exact, "f")
    return (text.rstrip("0").rstrip(".") if "." in text else text) or "0"


@dataclass(frozen=True)
class Unit:
    """What a number is counted in: `EUR/tCO2e` is EUR once and tCO2e minus once. Without parts it has no unit, as a percentage or
    a share. A number that fits every unit has None in place of a `Unit`."""

    parts: dict[str, int] = field(default_factory=dict)
    percent: bool = False

    def short(self) -> str:
        above = [name if n == 1 else f"{name}^{n}" for name, n in self.parts.items() if n > 0]
        below = [name if n == -1 else f"{name}^{-n}" for name, n in self.parts.items() if n < 0]
        if not self.parts:
            return "%" if self.percent else "no unit"
        return "/".join(["·".join(above) or "1", *below])

    def phrase(self) -> str:
        return "has no unit" if self.short() == "no unit" else f"is in {self.short()}"


def read_unit(text: str | None, *, percent: bool = False) -> Unit | None:
    if percent or (text or "").strip() == "%":
        return Unit(percent=True)
    if not text or not text.strip():
        return None
    first, *rest = (part.strip() for part in re.split(r"/| per ", text))
    unit = Unit({first: 1} if first != "1" else {})
    for part in rest:
        unit = times(unit, Unit({part: 1}), -1)
    return unit


def fit(a: Unit | None, b: Unit | None) -> bool:
    return a is None or b is None or a.parts == b.parts


def times(a: Unit | None, b: Unit | None, sign: int) -> Unit | None:
    """The unit of a × b (`sign` 1) or a ÷ b (-1)."""
    if b is None:
        return a
    if a is None and sign == 1:
        return b
    parts = dict(a.parts if a else {})
    for name, n in b.parts.items():
        parts[name] = parts.get(name, 0) + sign * n
    return Unit({name: n for name, n in parts.items() if n})
