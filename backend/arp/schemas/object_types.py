"""Object types of a schema (spec page-reading-fact-vocabulary, slice 4): what a report states many times over, such as a
climate target or a named project, and the answers that tell two values of one feature apart."""

from __future__ import annotations

import re
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

from arp.schemas.common import DocType

BASIS_PREFIX = "object:"  # the basis of a fact: `object:<type_id>:<slug>[:<key>=<value>...]`
DISTINGUISH: dict[str, tuple[str, ...]] = {  # key -> its allowed answers, in the order a basis states the keys
    "level": ("group", "segment", "region", "country", "site", "product", "bond", "issue_year", "portfolio"),
    "net": ("gross", "net"),
    "gas": ("co2", "co2e"),
    "per": (),  # what a rate is divided by: any id
    "s2": ("location", "market"),
    "share": ("financed", "whole_project"),
    "timing": ("expected", "measured", "modelled", "mixed"),
    "effect": ("avoided", "stored", "emitted", "enabled"),
    "span": ("year", "total"),
}
OPTIONAL = {"timing"}  # what a report often leaves open: a value counts without it, once two readings found nothing about it
_FREE_ANSWER = re.compile(r"[a-z0-9_]+")
Query = Annotated[str, StringConstraints(min_length=1)]


class ObjectType(BaseModel):
    type_id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    name: str
    description: str = Field(description="What is one object and how it is named.")
    search_queries: list[Query] = Field(min_length=1, max_length=8)
    counter_queries: list[Query] = Field(default_factory=list, max_length=8, description="How a report says that there is none.")
    doc_types: list[DocType] = Field(default_factory=list, description="Document types to search; empty: all.")
    standard_refs: list[str] = Field(default_factory=list, description="Disclosure standards, e.g. 'ESRS E1-6'.")
    max_pages: int = Field(default=14, ge=1, le=20)
    read_wide: bool = Field(default=False, description="Also read the pages beside each page found and those with the most figures: about two thirds more pages.")
    page_units: list[Query] = Field(default_factory=list, max_length=40, description="Units as reports print them, e.g. 'tCO2' or 'EUR'.")
    page_words: list[Query] = Field(default_factory=list, max_length=60, description=(
        "Beginnings of words, in every language of the reports. With page_units, every page that prints one of the units, one of these words "
        "and some numbers is read, whatever the search finds."))
    dated: bool = Field(default=True, description="False: the facts have no reporting year of their own, as for a target.")


def distinguish_problem(distinguish: dict[str, list[str]]) -> str | None:
    """Why a field's `distinguish` is refused, or None."""
    for key, answers in distinguish.items():
        if key not in DISTINGUISH:
            return f"distinguish names unknown key {key}"
        if not answers:
            return f"distinguish {key} has no answer"
        for answer in answers:
            if not (_FREE_ANSWER.fullmatch(answer) if key == "per" else answer in DISTINGUISH[key]):
                return f"distinguish {key} has unknown answer {answer}"
    return None
