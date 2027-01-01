"""What the Theme Builder keeps per taxonomy version, next to the taxonomy, its graph and its runs."""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, field_validator, model_validator

from arp.db.json_document_repo import JsonDocumentRepo
from arp.research.company_links import LINK_TYPES, LinkType
from arp.research.wide_search import PLACES, WAYS, Place, Way

NAMESPACE = "theme_builder"


class BuilderSource(BaseModel):
    """A document the user added to the theme: a web address, or an uploaded file's path on the server."""

    title: str = Field(min_length=1, max_length=300)
    publisher: str = ""
    url: str | None = None
    file: str | None = None


class BuildState(BaseModel):
    """The background step that proposes boxes for the graph."""

    state: Literal["idle", "running", "failed"] = "idle"
    instruction: str = ""
    started_at: str | None = None
    error: str | None = None


class SignOff(BaseModel):
    """The four-eyes state of the theme (its graph): one person submits, another one approves or sends it back."""

    state: Literal["draft", "in_review", "sent_back"] = "draft"
    submitted_by: str | None = None
    submission: str | None = None  # names one submit, so an approval covers what the approver was shown
    reason: str | None = None  # why it was sent back


Division = Annotated[str, StringConstraints(pattern=r"^\d{2}$")]  # a NACE Rev. 2.1 division, the first two digits of a code


class RunSettings(BaseModel):
    """What a profile keeps: which companies a run reads and how it reads them. An empty list of regions, sectors or codes means all of them."""

    regions: list[str] = Field(default_factory=list)
    sectors: list[str] = Field(default_factory=list)
    industry_codes: list[Division] = Field(default_factory=list)
    without_code: bool = True  # with a filter on codes, companies without a code pass
    search_words: bool = True  # false: the model also reads companies whose report holds none of the search words
    passages: Literal[6, 10, 12, 20, 24] = 12  # passages the model gets per activity
    reported_revenue: bool | None = None  # null: the setting `theme_revenue_share_enabled`
    company_reading: bool = True  # also read revenue share, risks and opportunities
    link_types: bool = True  # also name how each company is linked to the theme: one more model call per company
    links: list[LinkType] | None = None  # the types of link that count; none: as the theme says
    can_find: list[Way] = Field(default_factory=list)  # the ways set to "Can find": one hit is enough (spec theme-lab-wide-search)
    must_match: list[Literal["meaning", "segments", "chain"]] = Field(default_factory=list)  # the ways set to "Must match"; the words and the code have their own settings
    meaning_top: Literal[25, 50, 100] = 50  # how many companies per activity Similar meaning finds
    small_models: bool | None = None  # the two small models leave companies out; none: as the server's setting says, without leaving anybody out
    find_in: list[Place] = Field(default_factory=lambda: list(PLACES))  # what ARP already stores that the search words are also looked up in (spec theme-lab-known-data)
    near_words: bool = True  # a search word of several words is also found where its words stand a little apart
    models: Literal["cheap", "normal", "max"] = "normal"  # `normal`: the models of the app; the others the two models of the mode of that name (spec theme-lab-three-pages)
    schema_values: bool = False  # after the run, also read the values of the schema for the companies in the theme (spec theme-lab-values)
    whole_report: bool = False  # the model gets the whole text of the company's newest usable report instead of passages
    without_report: Literal["keep", "leave_out"] = "keep"  # `leave_out`: a company with no report and no stored hit is left out, as the last filter

    @field_validator("links")
    @classmethod
    def _some_links(cls, chosen: list[LinkType] | None) -> list[LinkType] | None:
        """One of each, in the order of the table of types; a choice cannot be empty."""
        if chosen is None:
            return None
        if not chosen:
            raise ValueError("Choose at least one type of link, or none to go by the theme.")
        return [t for t in LINK_TYPES if t in chosen]

    @field_validator("find_in")
    @classmethod
    def _places_once(cls, places: list[Place]) -> list[Place]:
        """Each place once, in the order of the table of places."""
        return [p for p in PLACES if p in places]

    @field_validator("can_find", "must_match")
    @classmethod
    def _ways_once(cls, ways: list[Way]) -> list[Way]:
        """Each way once, in the order of the table of ways."""
        return [w for w in WAYS if w in ways]

    @model_validator(mode="after")
    def _ways_agree(self) -> RunSettings:
        if both := set(self.can_find) & set(self.must_match):
            raise ValueError(f"A way is either \"Can find\" or \"Must match\", not both: {', '.join(sorted(both))}.")
        if "words" in self.can_find and self.search_words:
            raise ValueError("Search words are \"Must match\" here. Turn that off to make them \"Can find\".")
        if "code" in self.can_find and not self.industry_codes:
            raise ValueError("Choose industry codes first: without one, \"Can find\" has nothing to find.")
        return self


class CompanyScope(RunSettings):
    """Which companies a run checks, and how. Spec theme-lab-run-settings."""

    source_id: str | None = None
    check_anyway: list[str] = Field(default_factory=list)  # these pass the filters for region, sector and code
    read_again: bool = False  # companies with a rating are read again even without a new filing
    profile: str | None = None  # the name of the profile that was used or saved last
    study: str | None = None
    search_chosen: bool = False  # one of the three searches was chosen, by hand or by a profile, a study or a run


class BuilderRecord(BaseModel):
    sources: list[BuilderSource] = Field(default_factory=list)
    not_in_theme: list[str] = Field(default_factory=list)
    signal_id: str | None = None  # the radar signal the theme was started from
    build: BuildState = Field(default_factory=BuildState)
    sign_off: SignOff = Field(default_factory=SignOff)
    scope: CompanyScope = Field(default_factory=CompanyScope)
    ratings_reason: str | None = None  # why the approver sent the ratings back
    sent_at: str | None = None  # when the approved list went to the Argus project
    sent_count: int = 0


def builder_key(taxonomy_id: str, version: int) -> str:
    return f"{taxonomy_id}:v{version}"


class BuilderStore:
    def __init__(self, dsn: str) -> None:
        self._repo = JsonDocumentRepo(dsn, NAMESPACE)

    def get(self, taxonomy_id: str, version: int) -> BuilderRecord:
        return BuilderRecord.model_validate(self._repo.get(builder_key(taxonomy_id, version)) or {})

    def has(self, taxonomy_id: str, version: int) -> bool:
        """The version was started or changed in the Theme Builder."""
        return self._repo.get(builder_key(taxonomy_id, version)) is not None

    def all(self) -> dict[str, BuilderRecord]:
        return {key: BuilderRecord.model_validate(doc) for key, doc in self._repo.list_items()}

    def change(self, taxonomy_id: str, version: int, edit: Callable[[BuilderRecord], None]) -> BuilderRecord:
        """Applies `edit` to the stored record under its lock; an exception from `edit` changes nothing."""

        def updater(stored: dict | None) -> dict:
            record = BuilderRecord.model_validate(stored or {})
            edit(record)
            return record.model_dump(mode="json")

        return BuilderRecord.model_validate(self._repo.update(builder_key(taxonomy_id, version), updater))
