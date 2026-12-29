"""The standard rules: the activities with their definitions and search words, and the wording that leaves room."""

from __future__ import annotations

import hashlib
import json
from functools import cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

_FILE = Path(__file__).parent / "data" / "standard_rules.json"


class Activity(BaseModel):
    id: str
    name: str
    definition: str
    search_words: list[str]
    related_nace: list[str]  # prefixes of NACE Rev. 2 classes the activity could be part of
    published_ids: dict[str, Literal["proves", "covers"]]  # activity ids of `sch_segment_revenue`

    @property
    def content_hash(self) -> str:
        """Changes when the evidence must be collected again."""
        return hashlib.sha256(json.dumps([self.definition, self.search_words]).encode()).hexdigest()


class Rules(BaseModel):
    nli_threshold: float
    open_wording: list[str]
    activities: list[Activity]


@cache
def standard_rules() -> Rules:
    return Rules.model_validate_json(_FILE.read_text(encoding="utf-8"))
