"""A random sample of a run's facts for a person to check (spec page-reading-fact-vocabulary, slice 5)."""

from __future__ import annotations

import csv
import random
from collections.abc import Iterable
from pathlib import Path
from typing import NamedTuple

from arp.core.csv_safe import csv_row
from arp.core.stats import wilson
from arp.schemas.object_types import DISTINGUISH
from arp.schemas.review import results_field_key

COLUMNS = ["company", "object", "feature", "year", "value", "unit", "distinction", "quote", "page", "item_key", "right"]
_ANSWERS = {"yes": True, "no": False}


class SampleScore(NamedTuple):
    right: int
    checked: int
    lower_bound: float  # of the share right: the lower end of the two-sided 95 % Wilson interval


def sample_facts(records: Iterable[dict], size: int, seed: int) -> list[dict]:
    """`size` facts drawn at random from the run's results, all of them when there are fewer."""
    facts = [_sample_row(record, f) for record in records for f in record.get("fields", [])
             if f.get("object_type") and f.get("value") is not None]
    return random.Random(seed).sample(facts, min(size, len(facts)))  # noqa: S311 - a sample, no secret


def _sample_row(record: dict, f: dict) -> dict:
    cite = next(iter(f.get("citations") or []), {})
    return {
        "company": record["name"], "object": f["object_name"], "feature": f["field_name"], "year": (f.get("period_end") or "")[:4],
        "value": f["value"], "unit": f.get("unit"),
        "distinction": ", ".join(q for q in f.get("qualifiers") or [] if q.split("=")[0] in DISTINGUISH),
        "quote": cite.get("quote"), "page": cite.get("page"), "item_key": results_field_key(record, f), "right": "",
    }


def write_sample(rows: list[dict], path: Path) -> None:
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(COLUMNS)
        writer.writerows(csv_row(row[c] for c in COLUMNS) for row in rows)


def score_sample(path: Path) -> SampleScore:
    """Counts the answers in `right`; raises ValueError naming the first row that is neither yes nor no."""
    with path.open(encoding="utf-8-sig", newline="") as file:
        header = file.readline()
        file.seek(0)
        rows = list(csv.DictReader(file, delimiter=";" if ";" in header else ","))  # a German Excel saves with semicolons
    if not rows:
        raise ValueError("the file has no rows")
    for number, row in enumerate(rows, start=2):  # line 1 is the header
        if _answer(row) not in _ANSWERS:
            raise ValueError(f"row {number} ({row.get('item_key')}): `right` is {row.get('right')!r}, not yes or no")
    right = sum(_ANSWERS[_answer(row)] for row in rows)
    return SampleScore(right, len(rows), wilson(right, len(rows))[0])


def _answer(row: dict) -> str:
    return (row.get("right") or "").strip().lower()
