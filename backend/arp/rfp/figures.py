"""Figures of the app as a source of RFP answers (spec `rfp-live-figures`, slice 2).

The code writes the numbers: the model writes a placeholder such as `{{engagements.2026.count}}` and `fill` replaces it by the
value stored in the figure. `arp.rfp` knows nothing of where figures come from; the provider is registered in `wire()`
(`arp.platform.hooks.register_rfp_figures`)."""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date

from arp.platform import hooks

logger = logging.getLogger(__name__)

FIGURE = "figure"
SIMULATED_FIGURES = "simulated figures"
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")
_PLACEHOLDER = re.compile(r"\{\{\s*([a-z_]+)\.(\d{4})\.([a-z0-9_]+)\s*\}\}")

Key = tuple[str, int]  # (group id, year)


@dataclass(frozen=True)
class Row:
    label: str
    value: str


@dataclass(frozen=True)
class Placeholder:
    name: str  # `count`, `share`, `target`, or the name of a row
    what: str  # what it is, for the model
    text: str  # what the code writes


@dataclass(frozen=True)
class Figure:
    """One group of one year: a headline, the further rows and the placeholders the model may write."""

    group: str
    year: int
    label: str
    value: str
    of: str | None
    as_of: date
    simulated: bool
    rows: tuple[Row, ...]
    placeholders: tuple[Placeholder, ...]

    @property
    def key(self) -> Key:
        return self.group, self.year


Offer = Callable[[str, Iterable[Key]], list[Figure]]  # (question, groups the answer already uses) -> the figures to show


def long_day(day: date) -> str:
    return f"{day.day} {MONTHS[day.month - 1]} {day.year}"


def chip_text(src: dict, today: date) -> str:
    """`Engagements 286 of 400`; of an earlier year `Engagements 2025 240`."""
    return " ".join(part for part in (src["label"], None if src["year"] == today.year else str(src["year"]), src["value"],
                                      f"of {src['of']}" if src.get("of") else None) if part)


def offerer(today: date, holdings: bool) -> Offer:
    """What the figures of a run offer. A failure while they are read is logged and the question goes on without them."""
    provider = hooks.get_rfp_figures()
    if provider is None:
        return lambda question, used=(): []
    try:
        offer = provider(today, holdings)
    except Exception:  # noqa: BLE001 - the questions are drafted without figures
        logger.exception("RFP figures could not be set up")
        return lambda question, used=(): []

    failed = False

    def safe(question: str, used: Iterable[Key] = ()) -> list[Figure]:
        nonlocal failed
        if failed:  # read once per run: the other questions are drafted without figures
            return []
        try:
            return offer(question, used)
        except Exception:  # noqa: BLE001 - the question is drafted without figures
            failed = True
            logger.exception("RFP figures could not be read")
            return []

    return safe


def listing(figures: list[Figure]) -> str:
    """The figures as the model sees them, each value under its placeholder."""
    lines = []
    for f in figures:
        lines.append(f"{f.label} {f.year} (StewardIQ, as of {long_day(f.as_of)})")
        lines += [f"  {{{{{f.group}.{f.year}.{p.name}}}}} = {p.text} ({p.what})" for p in f.placeholders]
    return "\n".join(lines)


def fill(text: str, figures: list[Figure]) -> tuple[str, list[Figure]] | None:
    """`text` with every placeholder replaced, and the figures used in order of first use; None when a placeholder names a figure or
    a value that was not offered, or a `{{` is left."""
    by_key = {(f.group, f.year): f for f in figures}
    used: dict[Key, Figure] = {}

    def one(found: re.Match) -> str:
        group, year, name = found.group(1), int(found.group(2)), found.group(3)
        f = by_key.get((group, year))
        text = next((p.text for p in f.placeholders if p.name == name), None) if f else None
        if text is None:
            raise KeyError(found.group(0))
        used.setdefault(f.key, f)
        return text

    try:
        out = _PLACEHOLDER.sub(one, text)
    except KeyError:
        return None
    return None if "{{" in out else (out, list(used.values()))


def has_placeholder(text: str) -> bool:
    return bool(_PLACEHOLDER.search(text)) or "{{" in text


def without_placeholders(text: str) -> str:
    """The text a number check reads: what the model wrote itself, not what a placeholder stands for."""
    return _PLACEHOLDER.sub(" ", text)


def day_sentence(used: list[Figure]) -> str:
    days = sorted({f.as_of for f in used})
    return "Figures as of " + " and ".join(long_day(d) for d in days) + "."


def sources_of(used: list[Figure]) -> list[dict]:
    return [{"kind": FIGURE, "figure": f.group, "year": f.year, "label": f.label, "value": f.value, "of": f.of, "as_of": f.as_of.isoformat(),
             "simulated": f.simulated, "rows": [{"label": r.label, "value": r.value} for r in f.rows]} for f in used]


def is_figure(src: dict) -> bool:
    return src.get("kind") == FIGURE


def groups_used(sources: list[dict]) -> list[Key]:
    return [(s["figure"], s["year"]) for s in sources if is_figure(s)]


def simulated_in(sources: list[dict]) -> bool:
    return any(s.get("simulated") for s in sources if is_figure(s))


def support_lines(used: list[Figure]) -> list[str]:
    """The figures used as sentences, for the second model."""
    return [f"[F{i}] {f.label} in {f.year}: {f.value}" + (f" of {f.of}" if f.of else "") + f" (StewardIQ, as of {long_day(f.as_of)})."
            + "".join(f" {r.label}: {r.value}." for r in f.rows) for i, f in enumerate(used, 1)]


def inbox_text(src: dict, today: date) -> str:
    """`Engagements 3 of 400, as of 23 December 2026`."""
    return f"{chip_text(src, today)}, as of {long_day(date.fromisoformat(src['as_of']))}"
