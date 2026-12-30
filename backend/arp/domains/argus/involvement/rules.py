"""The rules a verdict follows, in versions that never change once saved. Version 1 is bundled with the code."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, field_validator

from arp.db.json_document_repo import JsonDocumentRepo
from arp.domains.argus.involvement.model import Level

NAMESPACE = "involvement_rules"
_FILE = Path(__file__).parent / "data" / "standard_rules.json"


# What a published amount says about the activity: an id as wide as the definition `proves` it, also with a 0; for a narrower one
# (`proves_part`) a 0 says nothing; one that `includes` the whole activity among others only denies it, with a 0; one that `covers`
# just a part of it among others settles nothing.
Meaning = Literal["proves", "proves_part", "includes", "covers"]


# A blank text would be found everywhere.
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
SearchWord = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, pattern=r'^[^"]*$')]  # searched in quotation marks
Percent = Annotated[float, Field(ge=0, le=100)]


class Activity(BaseModel):
    id: str = Field(pattern=r"^[a-z0-9_]+$")
    name: Text
    definition: Text
    search_words: list[SearchWord] = Field(min_length=1)  # without one the search would be complete and empty
    related_nace: list[Text]  # prefixes of NACE Rev. 2 classes the activity could be part of
    published_ids: dict[str, Meaning] = {}  # activity ids of `sch_segment_revenue`; not a rule, `save` keeps the stored ones

    @property
    def content_hash(self) -> str:
        """Changes when the evidence must be collected again."""
        return hashlib.sha256(json.dumps([self.definition, self.search_words, sorted(self.published_ids.items())]).encode()).hexdigest()


class VerdictRules(BaseModel):
    involved_above_pct: Percent
    accept_denial: bool
    denial_max_age_years: int = Field(ge=0, le=100)
    max_unexplained_pct: Percent
    min_confidence: Level
    use_profile: bool
    require_search: bool
    nli_threshold: float | None = Field(ge=0, le=1)  # None: the entailment score is ignored
    open_wording: list[Text]
    activities: list[Activity] = Field(min_length=1)

    @field_validator("activities")
    @classmethod
    def _one_of_each(cls, activities: list[Activity]) -> list[Activity]:
        ids = [a.id for a in activities]
        if twice := sorted({i for i in ids if ids.count(i) > 1}):
            raise ValueError(f"Duplicate activity id: {', '.join(twice)}")
        return activities


class RulesVersion(VerdictRules):
    version: int
    saved_by: str | None = None  # None for the bundled version
    saved_at: str | None = None


class RulesChanged(ValueError):
    pass


@cache
def standard_rules() -> VerdictRules:
    return VerdictRules.model_validate_json(_FILE.read_text(encoding="utf-8"))


def newest_rules(dsn: str) -> RulesVersion:
    repo = JsonDocumentRepo(dsn, NAMESPACE)
    version = max((int(key.removeprefix("standard:")) for key in repo.list_keys()), default=1)
    if version == 1:
        return RulesVersion(version=1, **standard_rules().model_dump())
    return RulesVersion.model_validate(repo.get(f"standard:{version}"))


def save_rules(dsn: str, base_version: int, rules: VerdictRules, by: str) -> RulesVersion:
    """`rules` as the next version, when `base_version` is still the newest one."""
    newest = newest_rules(dsn)
    published = {a.id: a.published_ids for a in newest.activities}
    activities = [a.model_copy(update={"published_ids": published.get(a.id, {})}) for a in rules.activities]
    saved = RulesVersion(**{name: getattr(rules, name) for name in VerdictRules.model_fields if name != "activities"}, activities=activities,
                         version=base_version + 1, saved_by=by, saved_at=datetime.now(UTC).isoformat())
    if base_version != newest.version or not JsonDocumentRepo(dsn, NAMESPACE).put_if_absent(f"standard:{saved.version}", saved.model_dump(mode="json")):
        raise RulesChanged("The rules were changed meanwhile.")
    return saved
