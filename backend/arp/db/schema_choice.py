"""Which values of a theme's schema are on (spec theme-lab-draft-schema): one document for each theme version in
`app_documents`, the choice for each version of its schema. The schema holds what is on; the choice also remembers what
was switched off (`parked`), so switching it on again brings the field back as it was."""

from __future__ import annotations

from collections.abc import Callable
from typing import Literal

from pydantic import BaseModel, Field

from arp.db.json_document_repo import JsonDocumentRepo

NAMESPACE = "theme_lab_schema"


class CopiedFrom(BaseModel):
    schema_id: str
    version: int
    name: str


class SchemaChoice(BaseModel):
    all: dict[str, bool] = Field(default_factory=dict, description="Value key to on or off, for all activities; a missing key is off.")
    activities: dict[str, dict[str, bool]] = Field(
        default_factory=dict, description="Activity id to the keys that were set for this activity only.")
    parked: dict[str, dict] = Field(default_factory=dict, description="Field id to the field (as JSON) as it was when it was switched off.")
    source: Literal["graph", "schema"] = "graph"
    copied_from: CopiedFrom | None = None
    held: list[str] = Field(
        default_factory=list, description="With source `schema`: the ids of the own and other values that were parked for the copy.")


class ChoiceDoc(BaseModel):
    choice_version: int = 0
    versions: dict[str, SchemaChoice] = Field(default_factory=dict, description="Version of the schema (as text) to its choice.")

    def choice_for(self, schema_version: int) -> SchemaChoice | None:
        """The choice of this version, else that of the next lower version that has one."""
        found = [int(v) for v in self.versions if int(v) <= schema_version]
        return self.versions[str(max(found))].model_copy(deep=True) if found else None


def doc_key(taxonomy_id: str, version: int) -> str:
    return f"{taxonomy_id}:v{version}"  # as the theme builder's own documents


class ChoiceStore:
    def __init__(self, dsn: str) -> None:
        self.repo = JsonDocumentRepo(dsn, NAMESPACE)

    def get(self, taxonomy_id: str, version: int) -> ChoiceDoc | None:
        payload = self.repo.get(doc_key(taxonomy_id, version))
        return ChoiceDoc.model_validate(payload) if payload is not None else None

    def change(self, taxonomy_id: str, version: int, edit: Callable[[ChoiceDoc], ChoiceDoc]) -> ChoiceDoc:
        """`edit` of the stored document (an empty one at first), under the lock of the document. What `edit` returns is stored."""
        def update(payload: dict | None) -> dict:
            return edit(ChoiceDoc.model_validate(payload) if payload is not None else ChoiceDoc()).model_dump(mode="json")

        return ChoiceDoc.model_validate(self.repo.update(doc_key(taxonomy_id, version), update))


def choice_of_schema(dsn: str, schema_id: str, schema_version: int) -> SchemaChoice | None:
    """The choice a stored schema was built with; None for a schema that has none (the funnel then searches as before)."""
    taxonomy_id, _, version = schema_id.removeprefix("sch_").rpartition("_v")
    if not taxonomy_id or not version.isdigit():
        return None
    doc = ChoiceStore(dsn).get(taxonomy_id, int(version))
    return doc.choice_for(schema_version) if doc else None
