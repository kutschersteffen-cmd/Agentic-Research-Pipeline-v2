"""Saved Extraction Profiles: the schema, the settings and the rules of an extraction under a name, to use in another one."""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, StringConstraints

from arp.argus.flows import ArgusFlow, FlowSettings, SchemaChoice
from arp.db.json_document_repo import JsonDocumentRepo
from arp.schemas.common import now_iso

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60, pattern=r"^[^/\\]+$")]


class SavedProfile(BaseModel):
    name: str
    schema_choice: SchemaChoice
    settings: FlowSettings = FlowSettings()
    field_rules: dict[str, dict] = {}
    review_rules: dict | None = None
    saved_at: str
    saved_by: str


class NameTaken(Exception):
    """A profile has this name and `replace` was not asked for."""


class SavedProfiles:
    def __init__(self, dsn: str) -> None:
        self._repo = JsonDocumentRepo(dsn, "argus_extraction_profiles")

    def list(self) -> list[SavedProfile]:
        saved = [SavedProfile(name=name, **doc) for name, doc in self._repo.list_items()]
        return sorted(saved, key=lambda p: p.name.lower())

    def get(self, name: str) -> SavedProfile | None:
        doc = self._repo.get(name)
        return SavedProfile(name=name, **doc) if doc is not None else None

    def save(self, name: str, flow: ArgusFlow, by: str, *, replace: bool = False) -> SavedProfile:
        """The flow's profile under `name`. A project's extraction keeps its project's review rules."""
        if flow.schema_choice is None:
            raise ValueError("Choose a schema first.")
        profile = SavedProfile(name=name, schema_choice=flow.schema_choice, settings=flow.settings, field_rules=flow.field_rules,
                               review_rules=flow.project_review if flow.project_id else flow.review_rules, saved_at=now_iso(), saved_by=by)
        doc = profile.model_dump(mode="json", exclude={"name"})
        if replace:
            self._repo.put(name, doc)
        elif not self._repo.put_if_absent(name, doc):
            raise NameTaken(name)
        return profile


def use_profile(flow: ArgusFlow, profile: SavedProfile | ArgusFlow) -> None:
    """Puts the schema, settings and rules of a saved profile, or of another extraction, on `flow`."""
    flow.schema_choice, flow.settings = profile.schema_choice, profile.settings
    flow.field_rules, flow.review_rules = profile.field_rules, profile.review_rules
    flow.repeat = {}


def use_study(flow: ArgusFlow, study: ArgusFlow) -> None:
    """Puts a study's year, documents and profile on `flow`; its companies are added by the caller."""
    flow.reporting_year, flow.source = study.reporting_year, study.source
    flow.decisions = {**study.decisions, **flow.decisions}
    if study.schema_choice:
        use_profile(flow, study)
