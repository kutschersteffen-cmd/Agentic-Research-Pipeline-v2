"""A fact one reading found, and the row it becomes with what the other reading and the page say about it. `object_rows` builds
and checks the rows, `special_cases` names what is special about one."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from arp.extraction.object_reading import FactDraft
from arp.extraction.page_layout import Cell, Note
from arp.normalise.value import NUMERIC, TypedValue, printed_amount
from arp.schemas.common import Citation
from arp.schemas.datapoints import FieldDefinition, PeriodValue
from arp.schemas.object_types import BASIS_PREFIX, DISTINGUISH


@dataclass(frozen=True)
class Fact:
    field: FieldDefinition
    object_name: str
    slug: str
    answers: dict[str, str]
    typed: TypedValue
    printed: PeriodValue
    citation: Citation  # its `passage_id` names the block of the prompt when it is grounded
    grounded: bool
    year_missing: bool
    draft: FactDraft  # what the model answered
    also_on_page: int | None = None  # an earlier table has a row of this name with another value there

    @property
    def basis(self) -> str:
        return ":".join([f"{BASIS_PREFIX}{self.field.object_type}", self.slug, *(f"{k}={v}" for k, v in self.answers.items())])

    @property
    def row_key(self) -> tuple:
        return self.field.field_id, self.typed.period_end, self.basis

    @property
    def unanswered(self) -> list[str]:
        return [k for k in DISTINGUISH if k in self.field.distinguish and k not in self.answers]


@dataclass
class Row:
    """One fact that becomes a row, and what else was read for the same field, period and basis."""

    fact: Fact
    note: str
    source: str  # the reading its fact is from: extractor or verifier
    confirmed: bool = False
    twin: Fact | None = None  # the other reading's fact with this value, where one of the two left a distinction open
    others: list[tuple[Fact, str]] = field(default_factory=list)  # (fact with another value, the reading it is from)
    answers_read: frozenset[str] = frozenset()  # with a twin: the distinctions this row's own reading answered
    disputed: dict[str, tuple[str, str]] = field(default_factory=dict)  # distinction -> this reading's answer, the twin's
    fits_as: float | None = None  # the number with which its table adds up to the printed total, when the one read does not
    shares_total: float | None = None  # what the shares of the whole portfolio add up to, when that is more than 100 %
    is_total: bool = False  # the total of other rows, by its name or its number
    settled: bool = False  # the readings differ and the table on the page supports this one
    footnotes: list[Note] = field(default_factory=list)  # those marked at the number on its page
    contradicted: dict[str, str] = field(default_factory=dict)  # distinction -> what the page says about the number against its answer
    elsewhere: list[str] = field(default_factory=list)  # what a footnote not marked at the number says against its answers
    label: str | None = None  # the text beside the number on its page, where it names the field
    beside: str | None = None  # that text where it does not name the field
    heading: str | None = None  # the text above it in a table, where the one beside it does not
    line: str | None = None  # the printed line it stands in with other numbers
    cells: list[Cell] = field(default_factory=list)  # each place that prints the number

    @property
    def left_open(self) -> list[str]:
        """The distinctions this row's own reading did not answer, also where the twin did."""
        return self.fact.unanswered if self.twin is None else [k for k in self.fact.field.distinguish if k not in self.answers_read]

    @property
    def in_conflict(self) -> bool:
        return bool(self.others) and not self.settled and not self.is_sum_of_others

    @property
    def is_sum_of_others(self) -> bool:
        """The other values are the parts the row's own value is the sum of: a country's total beside its lines by category."""
        parts: list[Fact] = []
        for other, _ in self.others:
            if not any(same_value(other, p) for p in parts):
                parts.append(other)
        numbers = [f.typed.canonical_value for f in (self.fact, *parts)]
        return len(parts) > 1 and all(n is not None and n > 0 for n in numbers) and math.isclose(numbers[0], sum(numbers[1:]), rel_tol=1e-6)


def same_value(a: Fact, b: Fact) -> bool:
    x, y = a.typed.value, b.typed.value
    if a.field.data_type not in NUMERIC or isinstance(x, str) or isinstance(y, str):
        return str(x).strip().casefold() == str(y).strip().casefold()
    if a.typed.canonical_value is not None or b.typed.canonical_value is not None:
        return _same_amount((a.typed.canonical_value, a.typed.canonical_unit), (b.typed.canonical_value, b.typed.canonical_unit))
    return _same_amount(_printed(a), _printed(b))


def _same_amount(a: tuple[float | None, str | None], b: tuple[float | None, str | None]) -> bool:
    return a[0] is not None and b[0] is not None and a[1] == b[1] and math.isclose(a[0], b[0], rel_tol=1e-6)


def _printed(fact: Fact) -> tuple[float, str | None]:
    """The printed number after its scale word and its unit; as printed when the scale word is unclear."""
    unit, raw = fact.printed.unit_text, fact.printed.raw_value_text
    return printed_amount(float(fact.typed.value), unit, raw) or (float(fact.typed.value), unit)
