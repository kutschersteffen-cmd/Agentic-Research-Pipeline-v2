"""The shapes of an Argus project and of the changes the API accepts (spec argus-projects)."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from arp.argus.profiles import ProfileOverrides
from arp.schemas.common import DocType
from arp.schemas.datapoints import SchemaRef

PROJECTS = {"proxy-usa": "Proxy USA", "esg": "ESG", "green-bonds": "Green Bonds", "themes": "Themes"}

# What a project asks for before anyone edits it (spec argus-annual-report); an empty list means every kind.
DEFAULT_KINDS = {"esg": [DocType.ANNUAL_REPORT, DocType.SUSTAINABILITY_REPORT], "green-bonds": [DocType.ANNUAL_REPORT, DocType.SUSTAINABILITY_REPORT]}

Name = Annotated[str, Field(min_length=1, max_length=60)]


class ReviewRules(BaseModel):
    """Which auto-accepted values still go to a person: a share of them, and fields that are never auto-accepted."""

    sample_pct: float = Field(default=0, ge=0, le=100)
    always_review_fields: list[str] = Field(default_factory=list)
    require_ready: bool = Field(
        default=False, exclude_if=lambda v: not v,
        description="Every found or zero value of a field that was not `ready` when the run started goes to review (spec sector-schemas, slice 5).")


class Addon(BaseModel):
    """One more schema copy of a project (spec argus-projects-extras). The API lists only the add-ons not removed."""

    addon_id: str = Field(description="`a<n>`, n one above the highest number the project ever used.")
    label: Name
    schema_ref: SchemaRef
    source_schema_ref: SchemaRef


OWN_LIST = "Own list"  # the label of single companies nobody named


class ThemeRating(BaseModel):
    """One company's rating in a theme, as Theme Lab sent it; a later run there does not change it."""

    company_id: str
    rating: str
    rated_at: str
    source: dict[str, Any] | None = Field(default=None, description="The passage behind the rating: quote, title, page, url.")


class Source(BaseModel):
    """Where companies of a project come from (spec argus-project-screens, decision 1)."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["list", "theme", "companies"]
    id: str | None = Field(default=None, description="`list`: its id in `/api/argus/company-lists`; `theme`: `<taxonomy_id>:<version>`.")
    label: str = ""
    company_ids: list[str] = Field(default_factory=list, description="Registry company ids; empty for a `list`, whose companies are looked up.")
    ratings: list[ThemeRating] = Field(default_factory=list, description="`theme` only.")
    schema_ref: SchemaRef | None = Field(default=None, exclude_if=lambda v: v is None, description="`theme` only: the theme's schema; the project copies it when it takes the theme.")
    sent_at: str | None = Field(default=None, exclude_if=lambda v: v is None, description="`theme` only: when Theme Lab sent it.")


class SetupPatch(BaseModel):
    """`PUT /api/argus/projects/{id}/setup`: only the given keys change. `themes_taken` and `reports_accepted` have their own routes."""

    model_config = ConfigDict(extra="forbid")

    sources: list[Source] = Field(default_factory=list)
    auto_run: bool = Field(default=False, description="The worker reads new reports by itself; off by default, because a run costs money.")
    prior_years: int = Field(default=2, ge=1, le=4)
    report_due_months: int = Field(default=9, ge=1, le=24)
    evidence_months: int = Field(default=12, ge=1, le=60)
    revenue_share_fields: dict[str, str] = Field(default_factory=dict, description="Theme (`<taxonomy_id>`, any version) -> the field Results shows as its revenue share.")
    bonds: list[str] = Field(default_factory=list, description="Security ids; their issuers join the project's companies.")


class ProjectSetup(SetupPatch):
    model_config = ConfigDict(extra="ignore")  # a stored key this version does not know is not an error

    themes_taken: list[str] = Field(default_factory=list, description="Ids of the theme sources that count in the project `themes`.")
    reports_accepted: dict[str, int] = Field(default_factory=dict, description="Security id -> the fiscal year accepted without a report.")

    @model_validator(mode="before")
    @classmethod
    def _one_field_for_all_themes(cls, data: Any) -> Any:
        """A setup stored before every theme had its own field: each taken theme gets the one field, and the views show it only
        for the theme it was made for."""
        if not isinstance(data, dict) or not data.get("revenue_share_field") or "revenue_share_fields" in data:
            return data
        return {**data, "revenue_share_fields": {t.rsplit(":", 1)[0]: data["revenue_share_field"] for t in data.get("themes_taken", [])}}


class Project(BaseModel):
    project_id: str
    name: str
    universe: list[str] = Field(default_factory=list, description="Registry company ids (companies.id).")
    document_kinds: list[DocType] = Field(default_factory=list)
    settings: ProfileOverrides = Field(default_factory=ProfileOverrides, description="Deviations from the default profile.")
    schema_ref: SchemaRef | None = Field(default=None, description="The project's own schema and the version runs use.")
    source_schema_ref: SchemaRef | None = Field(default=None, description="What the schema was copied from.")
    review: ReviewRules = Field(default_factory=ReviewRules)
    addons: list[Addon] = Field(default_factory=list, description="Up to 3 more schema copies; they never change `rev`.")
    setup: ProjectSetup = Field(default_factory=ProjectSetup, description="Company sources, run and page settings; they never change `rev`.")
    rev: int = Field(default=1, ge=1, description="Rises by 1 whenever settings, schema_ref or review change.")

    def addon(self, addon_id: str) -> Addon | None:
        return next((a for a in self.addons if a.addon_id == addon_id), None)


class ProjectSettings(ProfileOverrides):
    """`settings` replaces the stored object whole, so a mistyped key must be an error, not a silent reset."""

    model_config = ConfigDict(extra="forbid")


class NewProject(BaseModel):
    """`POST /api/argus/projects`: the name is all it takes; companies, settings and schema are set on the project's pages."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: Name


class ProjectPatch(BaseModel):
    """`PATCH /api/argus/projects/{id}`: only the given keys change; `settings` replaces the stored object whole."""

    model_config = ConfigDict(extra="forbid")

    name: Name | None = None
    universe: list[str] | None = None
    document_kinds: list[DocType] | None = None
    settings: ProjectSettings | None = None
