"""The yardstick of a project: values a person checked at the report page, and what a run got right against them.

`compare` pairs the rows of a run with the checked facts one to one and names the cause of every error, so the calibration
agent knows what to change: the search, the instruction, the unit, or nothing a machine can decide. Pure: no model, no store."""

from __future__ import annotations

import math
import re
from collections import defaultdict
from collections.abc import Iterable
from typing import Literal

from pydantic import BaseModel, Field

from arp.schemas.datapoints import FieldDataType, FieldDefinition

REL_TOL = 0.005  # a value printed once rounded and once in full is the same value
SPARSE_CHARS = 300  # a page with less text is a picture page

Cause = Literal["page_not_found", "picture_page", "value_missed", "wrong_answer", "wrong_year", "unit", "wrong_value", "unsure"]
CAUSES: dict[str, str] = {
    "page_not_found": "The search did not find the page",
    "picture_page": "The page is a picture without text",
    "value_missed": "The page was read, the value was not",
    "wrong_answer": "The value is right, what it stands for is not",
    "wrong_year": "The value is right, the year is not",
    "unit": "The unit was not understood",
    "wrong_value": "The value is wrong",
    "unsure": "The value is right, but ARP is not sure and asks a person",
}


class CheckedFact(BaseModel):
    """One value a person looked up in the report. `right` False: a value ARP read that the report does not support."""

    fact_id: str
    company_id: str
    field_id: str
    name: str = Field(default="", description="The object as the report calls it.")
    value: float | bool | str
    unit: str | None = Field(default=None, description="Of a number: the canonical unit, the scale already applied.")
    year: int | None = None
    answers: dict[str, str] = Field(default_factory=dict, description="What the value stands for, e.g. level, share, timing.")
    page: int | None = None
    quote: str = ""
    right: bool = True
    held_out: bool = Field(default=False, description="Measured only: no proposal may be made from it.")
    checked_by: str


class Finding(BaseModel):
    """One error: a checked value the run does not have as the report states it, or a row the check refused. `unsure` is no
    error: it says why a right value still waits for a person."""

    cause: Cause
    company_id: str
    field_id: str
    fact_id: str
    expected: str
    read: str | None = None
    detail: str = ""
    unit_text: str | None = Field(default=None, description="`unit` only: the unit as printed.")
    unit_meant: str | None = Field(default=None, description="`unit` only: what it must mean for the value to be the checked one.")


class Tally(BaseModel):
    """`found` and `missed` count checked values, `right`, `wrong` and `unchecked` count what the run read; the `sure_` ones
    only the rows that would not go to a person."""

    found: int = 0
    missed: int = 0
    right: int = 0
    wrong: int = 0
    unchecked: int = 0
    sure_right: int = 0
    sure_wrong: int = 0
    sure_unchecked: int = 0

    def add(self, other: Tally) -> Tally:
        return Tally(**{k: v + getattr(other, k) for k, v in self.model_dump().items()})

    @property
    def found_share(self) -> float | None:
        return _share(self.found, self.missed)

    @property
    def right_share(self) -> float | None:
        return _share(self.right, self.wrong)


class Comparison(BaseModel):
    fields: dict[str, Tally]
    findings: list[Finding]
    unchecked: list[tuple[str, int]] = Field(description="(company_id, position of the row): read, but nobody checked it.")

    @property
    def total(self) -> Tally:
        out = Tally()
        for t in self.fields.values():
            out = out.add(t)
        return out


def _share(yes: int, no: int) -> float | None:
    return yes / (yes + no) if yes + no else None


def answers_of(row: dict) -> dict[str, str]:
    return dict(q.split("=", 1) for q in row.get("qualifiers") or [] if "=" in q)


def is_sure(row: dict) -> bool:
    """Nobody would look at the value: see `judged_rows`; of a row that was not judged, what the two readings left open."""
    return not row.get("to_person", row.get("review_reasons"))


def shown(value: object, unit: str | None) -> str:
    number = f"{value:,.4f}".rstrip("0").rstrip(".") if isinstance(value, (int, float)) and not isinstance(value, bool) else str(value)
    return f"{number} {unit}" if unit else number


# --- pairing ---------------------------------------------------------------------------------------------------------


def _close(a: float, b: float) -> bool:
    return math.isclose(a, b, rel_tol=REL_TOL)


def _same_value(row: dict, fact: CheckedFact) -> bool:
    canonical, value = row.get("canonical_value"), row.get("value")
    if isinstance(fact.value, bool) or isinstance(value, bool) or isinstance(fact.value, str):
        return str(value).strip().casefold() == str(fact.value).strip().casefold()
    if canonical is None:
        return fact.unit is None and isinstance(value, (int, float)) and _close(float(value), float(fact.value))
    return _close(canonical, float(fact.value)) and (fact.unit is None or fact.unit == row.get("canonical_unit"))


def _same_digits(row: dict, fact: CheckedFact) -> bool:
    """The printed number is the checked one up to a power of ten: only its unit was read wrongly or not at all."""
    value = row.get("value")
    if isinstance(value, (bool, str)) or isinstance(fact.value, (bool, str)) or not value or not fact.value:
        return False
    power = math.log10(abs(float(fact.value) / float(value)))
    return abs(power - round(power)) < 0.002


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]{3,}", text.casefold()))


def _likeness(row: dict, fact: CheckedFact) -> float:
    a, b = _words(row.get("object_name") or ""), _words(fact.name)
    pages = {c.get("page") for c in row.get("citations") or []}
    return (len(a & b) / len(a | b) if a and b else 0.0) + (0.5 if fact.page in pages else 0.0)


def _year(row: dict) -> int | None:
    end = row.get("period_end")
    return int(end[:4]) if end and "period_assumed" not in (row.get("qualifiers") or []) else None


def _judge(row: dict, fact: CheckedFact) -> str | None:
    """`ok`, the cause that keeps the row from being the fact, or None where the two have nothing to do with each other."""
    if not _same_value(row, fact):
        return "unit" if row.get("canonical_value") is None and _same_digits(row, fact) else None
    got = answers_of(row)
    if any(got.get(k) != v for k, v in fact.answers.items()):
        return "wrong_answer"
    year = _year(row)
    return "wrong_year" if fact.year and year and year != fact.year else "ok"


def is_right(row: dict, fact: CheckedFact) -> bool:
    return _judge(row, fact) == "ok"


_ORDER = {"ok": 0, "wrong_year": 1, "wrong_answer": 2, "unit": 3}


def _pairs(rows: list[tuple[int, dict]], facts: list[CheckedFact]) -> dict[int, tuple[CheckedFact, str]]:
    """row position -> (fact, verdict), each row and each fact at most once, the best pairs first."""
    options = [(_ORDER[verdict], not is_sure(row), -_likeness(row, fact), n, i, fact, verdict)
               for n, row in rows for i, fact in enumerate(facts) if (verdict := _judge(row, fact))]
    pairs: dict[int, tuple[CheckedFact, str]] = {}
    used: set[int] = set()
    for *_, n, i, fact, verdict in sorted(options, key=lambda o: o[:5]):
        if n not in pairs and i not in used:
            pairs[n] = fact, verdict
            used.add(i)
    return pairs


def _instead_of(row: dict, missed: list[CheckedFact]) -> CheckedFact | None:
    """The missed fact in whose place the row gives another number: the same object by name, nothing else told apart, the same unit."""
    got, name = answers_of(row), _words(row.get("object_name") or "")
    if not name or row.get("canonical_value") is None:
        return None
    same = [f for f in missed if _words(f.name) == name and f.unit == row.get("canonical_unit") and not isinstance(f.value, (bool, str))
            and all(got.get(k, v) == v for k, v in f.answers.items()) and (not f.year or _year(row) in (None, f.year))]
    return same[0] if len(same) == 1 else None


def _repeats(row: dict, taken: Iterable[CheckedFact]) -> bool:
    """The same right value once more (a second reading of it, or the report's summary of it)."""
    return any(_judge(row, f) == "ok" for f in taken)


# --- comparing -------------------------------------------------------------------------------------------------------


def _missed(fact: CheckedFact, pages: set[int], texts: dict[int, int]) -> Finding:
    if fact.page is None or fact.page in pages:
        cause: Cause = "value_missed"
    else:
        cause = "picture_page" if texts.get(fact.page, SPARSE_CHARS) < SPARSE_CHARS else "page_not_found"
    return Finding(cause=cause, company_id=fact.company_id, field_id=fact.field_id, fact_id=fact.fact_id,
                   expected=shown(fact.value, fact.unit), detail=f"p. {fact.page}" if fact.page else "")


_SCALES = {0: "", 3: "thousand ", 6: "million ", 9: "billion "}


def _meant(fact: CheckedFact, row: dict) -> str | None:
    """The unit that makes the printed number the checked one: 26 "USDm" is 26,000,000 USD, so "million USD"."""
    scale = _SCALES.get(round(math.log10(abs(float(fact.value) / float(row["value"])))))
    return None if scale is None or not fact.unit else f"{scale}{fact.unit}"


def _misread(fact: CheckedFact, row: dict, verdict: str) -> Finding:
    got = answers_of(row)
    details = {
        "wrong_answer": "; ".join(f"{k}: read {got.get(k) or 'none'}, is {v}" for k, v in fact.answers.items() if got.get(k) != v),
        "wrong_year": f"read {_year(row)}, is {fact.year}", "unit": row.get("unit") or "no unit",
    }
    return Finding(cause=verdict, company_id=fact.company_id, field_id=fact.field_id, fact_id=fact.fact_id,  # type: ignore[arg-type]
                   expected=shown(fact.value, fact.unit), read=shown(row.get("value"), row.get("unit")), detail=details[verdict],
                   **({"unit_text": row.get("unit"), "unit_meant": _meant(fact, row)} if verdict == "unit" else {}))


def _field(rows: list[tuple[int, dict]], facts: list[CheckedFact], pages: set[int], texts: dict[int, int]) -> tuple[Tally, list[Finding], list[int]]:
    """One company's rows and checked facts of one field."""
    right, refused = [f for f in facts if f.right], [f for f in facts if not f.right]
    pairs = _pairs(rows, right)
    tally, findings, unchecked = Tally(), [], []
    matched = [f for f, verdict in pairs.values() if verdict == "ok"]
    missed = [f for f in right if f.fact_id not in {p.fact_id for p, _ in pairs.values()}]
    for n, row in rows:
        fact, verdict = pairs.get(n, (None, None))
        sure = is_sure(row)
        if verdict == "ok" or (fact is None and _repeats(row, matched)):
            tally = tally.add(Tally(right=1, sure_right=sure))
            if fact and row.get("review_reasons"):  # not: picked by a review rule of the project
                findings.append(Finding(cause="unsure", company_id=fact.company_id, field_id=fact.field_id, fact_id=fact.fact_id,
                                        expected=shown(fact.value, fact.unit), read=shown(row.get("value"), row.get("unit")),
                                        detail=(row.get("verifier_notes") or "")[:200]))
        elif verdict == "unit":  # nothing wrong was said: the value waits for a person
            findings.append(_misread(fact, row, verdict))
        elif verdict:
            tally = tally.add(Tally(wrong=1, sure_wrong=sure))
            findings.append(_misread(fact, row, verdict))
        elif no := next((f for f in refused if _judge(row, f) == "ok"), None):
            tally = tally.add(Tally(wrong=1, sure_wrong=sure))
            findings.append(Finding(cause="wrong_value", company_id=no.company_id, field_id=no.field_id, fact_id=no.fact_id,
                                    expected="not in the report", read=shown(row.get("value"), row.get("unit")), detail=no.quote))
        elif instead := _instead_of(row, missed):
            tally = tally.add(Tally(wrong=1, sure_wrong=sure))
            missed.remove(instead)
            findings.append(Finding(cause="wrong_value", company_id=instead.company_id, field_id=instead.field_id, fact_id=instead.fact_id,
                                    expected=shown(instead.value, instead.unit), read=shown(row.get("value"), row.get("unit"))))
        else:
            tally = tally.add(Tally(unchecked=1, sure_unchecked=sure))
            unchecked.append(n)
    findings += [_missed(f, pages, texts) for f in missed]
    return tally.add(Tally(found=len(matched), missed=len(right) - len(matched))), findings, unchecked


def comparable(field: FieldDefinition) -> bool:
    """A free text has no one right wording, so a person reads it: it is not counted."""
    return field.data_type != FieldDataType.STRING or bool(field.allowed_values)


def pages_read(trace: dict | None) -> dict[str, set[int]]:
    """field_id -> the pages the model was shown, from a company's run trace."""
    out: dict[str, set[int]] = {}
    for field_id, entry in ((trace or {}).get("fields") or {}).items():
        out[field_id] = {p for s in entry.get("passages") or [] if s.get("page_start")
                         for p in range(s["page_start"], (s.get("page_end") or s["page_start"]) + 1)}
    return out


def compare(fields: list[FieldDefinition], rows: dict[str, list[dict]], facts: list[CheckedFact], traces: dict[str, dict] | None = None,
            page_chars: dict[str, dict[int, int]] | None = None) -> Comparison:
    """What the rows (company id -> the record's fields) get right against the checked facts of the same companies.
    `page_chars`: company id -> page -> characters of text on it, to tell a picture page from a page the search missed."""
    asked = [f.field_id for f in fields if comparable(f)]
    by_key: dict[tuple[str, str], list[CheckedFact]] = defaultdict(list)
    for fact in facts:
        by_key[fact.company_id, fact.field_id].append(fact)
    tallies, findings, unchecked = {i: Tally() for i in asked}, [], []
    for company_id, record in rows.items():
        read = pages_read((traces or {}).get(company_id))
        texts = (page_chars or {}).get(company_id, {})
        for field_id in asked:
            mine = [(n, r) for n, r in enumerate(record) if r.get("field_id") == field_id and r.get("value") is not None]
            tally, found, open_rows = _field(mine, by_key[company_id, field_id], read.get(field_id, set()), texts)
            tallies[field_id] = tallies[field_id].add(tally)
            findings += found
            unchecked += [(company_id, n) for n in open_rows]
    return Comparison(fields=tallies, findings=findings, unchecked=unchecked)
