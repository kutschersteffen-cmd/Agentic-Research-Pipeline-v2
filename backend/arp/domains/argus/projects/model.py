"""The shapes of an Argus project and of the changes the API accepts (spec argus-projects)."""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from arp.argus.profiles import ProfileOverrides
from arp.schemas.common import DocType
from arp.schemas.datapoints import SchemaRef

PROJECTS = {"proxy-usa": "Proxy USA", "esg": "ESG", "green-bonds": "Green Bonds", "themes": "Themes"}

Name = Annotated[str, Field(min_length=1, max_length=60)]


class ReviewRules(BaseModel):
    """Which auto-accepted values still go to a person: a share of them, and fields that are never auto-accepted."""

    sample_pct: float = Field(default=0, ge=0, le=100)
    always_review_fields: list[str] = Field(default_factory=list)


class Project(BaseModel):
    project_id: str
    name: str
    universe: list[str] = Field(default_factory=list, description="Registry company ids (companies.id).")
    document_kinds: list[DocType] = Field(default_factory=list)
    settings: ProfileOverrides = Field(default_factory=ProfileOverrides, description="Deviations from the default profile.")
    schema_ref: SchemaRef | None = Field(default=None, description="The project's own schema and the version runs use.")
    source_schema_ref: SchemaRef | None = Field(default=None, description="What the schema was copied from.")
    review: ReviewRules = Field(default_factory=ReviewRules)
    rev: int = Field(default=1, ge=1, description="Rises by 1 whenever settings, schema_ref or review change.")


class ProjectSettings(ProfileOverrides):
    """`settings` replaces the stored object whole, so a mistyped key must be an error, not a silent reset."""

    model_config = ConfigDict(extra="forbid")


class ProjectPatch(BaseModel):
    """`PATCH /api/argus/projects/{id}`: only the given keys change; `settings` replaces the stored object whole."""

    model_config = ConfigDict(extra="forbid")

    name: Name | None = None
    universe: list[str] | None = None
    document_kinds: list[DocType] | None = None
    settings: ProjectSettings | None = None
