"""Green revenue, CapEx and OpEx (spec nine-fact-schemas): the core of 12 and one row per activity the report itself calls green.

Nothing is sorted into our categories here: `load_green_categories` holds them for the step that does it later. Amounts stay in the
company's reporting currency (no FX)."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from arp.presets.fact_vocabulary import schema_beside
from arp.presets.green_core import core_fields
from arp.schemas.datapoints import DataPointSchema

GREEN_TABLE = "green_categories_v1"
SCHEMA_ID = "sch_green_lowcarbon"


@dataclass(frozen=True)
class GreenCategory:
    category_id: str
    label: str
    kind: str  # "green" | "transition"
    description: str
    include: str
    exclude: str
    eu_objective: str  # EU environmental objectives, ";"-separated: ccm, cca, wtr, ce, ppc, bio


@cache
def load_green_categories() -> list[GreenCategory]:
    with open(Path(__file__).parents[1] / "normalise" / "tables" / f"{GREEN_TABLE}.csv", encoding="utf8", newline="") as f:
        return [GreenCategory(**row) for row in csv.DictReader(f)]


def build_green_schema() -> DataPointSchema:
    return schema_beside("facts_green.json", core_fields())
