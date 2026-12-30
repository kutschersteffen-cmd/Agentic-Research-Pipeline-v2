"""Profiles and studies of the Theme Builder. A profile is the settings of a run under a name; a study is a theme with its index, its settings and
the companies the analyst chose to check anyway, to load again every quarter. Same idea as the Argus profile and study (spec theme-lab-run-settings)."""

from __future__ import annotations

from pydantic import BaseModel

from arp.core.saved_name import Name
from arp.db.json_document_repo import JsonDocumentRepo
from arp.domains.rd_lab.governance import GovernanceError
from arp.domains.rd_lab.theme_builder.store import CompanyScope, RunSettings
from arp.schemas.common import now_iso
from arp.schemas.taxonomy import Taxonomy, TaxonomyStatus
from arp.storage.taxonomy_store import TaxonomyStore

BUILT_IN = {"Standard": RunSettings(), "Model reads all": RunSettings(search_words=False)}


class ThemeProfile(BaseModel):
    name: str
    settings: RunSettings
    built_in: bool = False
    saved_at: str | None = None  # both null for a built-in profile
    saved_by: str | None = None


class ThemeStudy(BaseModel):
    name: str
    taxonomy_id: str
    theme_name: str
    version: int | None  # the newest approved version of the theme, which a study opens
    source_id: str
    settings: RunSettings
    check_anyway: list[str]
    profile: str | None
    saved_at: str
    saved_by: str


def settings_of(scope: CompanyScope) -> RunSettings:
    """The part of a scope a profile keeps."""
    return RunSettings.model_validate(scope.model_dump(include=set(RunSettings.model_fields)))


class SavedProfiles:
    def __init__(self, dsn: str) -> None:
        self._repo = JsonDocumentRepo(dsn, "theme_lab_profiles")

    def list(self) -> list[ThemeProfile]:
        built_in = [ThemeProfile(name=name, settings=settings, built_in=True) for name, settings in BUILT_IN.items()]
        saved = [ThemeProfile(name=name, **doc) for name, doc in self._repo.list_items()]
        return built_in + sorted(saved, key=lambda p: p.name.casefold())

    def get(self, name: str) -> ThemeProfile | None:
        return next((p for p in self.list() if p.name == name), None)

    def save(self, name: Name, scope: CompanyScope, by: str, *, replace: bool) -> ThemeProfile:
        if name in BUILT_IN:
            raise GovernanceError(f'"{name}" is built in. Choose another name.', 409)
        profile = ThemeProfile(name=name, settings=settings_of(scope), saved_at=now_iso(), saved_by=by)
        doc = profile.model_dump(mode="json", exclude={"name", "built_in"})
        if replace:
            self._repo.put(name, doc)
        elif not self._repo.put_if_absent(name, doc):
            raise GovernanceError(f'A profile named "{name}" exists.', 409)
        return profile


class SavedStudies:
    def __init__(self, dsn: str, taxonomies: TaxonomyStore) -> None:
        self._repo = JsonDocumentRepo(dsn, "theme_lab_studies")
        self._taxonomies = taxonomies

    def _entry(self, name: str, doc: dict, versions: list[Taxonomy]) -> ThemeStudy:
        """`versions` are the versions of the study's theme, oldest first."""
        approved = next((t for t in reversed(versions) if t.status == TaxonomyStatus.RATIFIED), None)
        newest = approved or (versions[-1] if versions else None)
        return ThemeStudy(name=name, theme_name=newest.name if newest else doc["taxonomy_id"], version=approved.version if approved else None, **doc)

    def list(self) -> list[ThemeStudy]:
        """Reads every theme version once, however many studies there are."""
        by_theme: dict[str, list[Taxonomy]] = {}
        for t in self._taxonomies.all_versions():
            by_theme.setdefault(t.taxonomy_id, []).append(t)
        return sorted((self._entry(name, doc, by_theme.get(doc["taxonomy_id"], [])) for name, doc in self._repo.list_items()), key=lambda s: s.name.casefold())

    def get(self, name: str) -> ThemeStudy | None:
        doc = self._repo.get(name)
        return self._entry(name, doc, self._taxonomies.list_versions(doc["taxonomy_id"])) if doc is not None else None

    def save(self, name: Name, taxonomy_id: str, scope: CompanyScope, by: str, *, replace: bool) -> ThemeStudy:
        if scope.source_id is None:
            raise GovernanceError("Choose an index or portfolio first.", 409)
        doc = {"taxonomy_id": taxonomy_id, "source_id": scope.source_id, "settings": settings_of(scope).model_dump(mode="json"),
               "check_anyway": scope.check_anyway, "profile": scope.profile, "saved_at": now_iso(), "saved_by": by}
        if replace:
            self._repo.put(name, doc)
        elif not self._repo.put_if_absent(name, doc):
            raise GovernanceError(f'A study named "{name}" exists.', 409)
        return self._entry(name, doc, self._taxonomies.list_versions(taxonomy_id))
