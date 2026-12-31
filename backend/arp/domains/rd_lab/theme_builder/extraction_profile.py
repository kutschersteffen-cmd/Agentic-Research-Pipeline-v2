"""The Extraction Profile of a theme: how its values are read (spec theme-lab-extraction-profile, slice 1).

A theme picks one of the profiles of Argus and may differ from it, as a flow does. Both stand in one document of the theme in `theme_lab_values`
(`profile:<taxonomy_id>`), the same for all versions. Nothing stored means the default profile without a difference. Theme Lab lets eight
values share a call where the profile reads one per call, so that a schema of 29 values per activity does not cost 58 calls."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from arp.config import Settings
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.session import require_dsn
from arp.domains.argus import public as argus
from arp.schemas.common import RunManifest

NAMESPACE = "theme_lab_values"
THEME_BATCH = 8  # the values that share a call when the profile reads one at a time


class ProfileChoice(BaseModel):
    """What a theme stores: the name of a profile (empty: the default one) and what differs from it."""

    profile: str | None = None
    overrides: argus.ProfileOverrides = Field(default_factory=argus.ProfileOverrides)


class ChoiceStore:
    def __init__(self, dsn: str) -> None:
        self._repo = JsonDocumentRepo(dsn, NAMESPACE)

    @staticmethod
    def key(taxonomy_id: str) -> str:
        return f"profile:{taxonomy_id}"

    def get(self, taxonomy_id: str) -> ProfileChoice:
        return ProfileChoice.model_validate(self._repo.get(self.key(taxonomy_id)) or {})

    def put(self, taxonomy_id: str, choice: ProfileChoice) -> None:
        self._repo.put(self.key(taxonomy_id), choice.model_dump(mode="json", exclude_none=True))


@dataclass(frozen=True)
class Chosen:
    """The settings the values of a theme are read with, and why they are those."""

    name: str  # the profile that counts
    label: str  # "Quick", or "Quick (changed)"
    used: argus.ProfileSettings
    overrides: argus.ProfileOverrides
    missing_profile: str | None = None  # the profile the theme stored, which is gone
    problem: str | None = None  # why the stored choice does not fit together any more
    base: argus.ProfileSettings | None = None  # the profile as the theme reads it, before the differences

    def run_settings(self, app: Settings) -> Settings:
        """The app's settings, then those of the quality, then what the profile sets."""
        base = app if self.used.mode == "normal" else argus.MODES[self.used.mode].apply(app)
        return argus.step_overrides(self.used).apply(base)

    def run_params(self, app: Settings) -> dict:
        """What a run of values records about itself, so that a later change of the profile changes nothing it says."""
        params = argus.run_params(self.used, self.label)
        params["settings_hash"] = hashlib.sha1(json.dumps(params["settings"], sort_keys=True).encode()).hexdigest()[:12]  # noqa: S324 - a label, not a secret
        return params


def theme_base(settings: argus.ProfileSettings) -> argus.ProfileSettings:
    """The profile as Theme Lab counts it: eight values to a call where it reads one at a time (not the reading "checked", which has its own numbers)."""
    if settings.reading != "checked" and settings.batch_size <= 1:
        return settings.model_copy(update={"batch_size": THEME_BATCH})
    return settings


def _fits(base: argus.ProfileSettings, overrides: argus.ProfileOverrides) -> argus.ProfileSettings:
    """The settings with the difference on top; raises ValueError with the sentence of Argus when they do not fit together."""
    used = argus.effective(base, overrides)
    argus.check_models(used)
    argus.check_extractor(used)
    argus.check_search(used)
    return used


def resolve(profile: argus.ProfileSettings, name: str, overrides: argus.ProfileOverrides) -> Chosen:
    """The settings of a stored choice, or ValueError (the sentence of Argus) when they do not fit together."""
    base = theme_base(profile)
    used = _fits(base, overrides)
    return Chosen(name, f"{name} (changed)" if used != base else name, used, overrides, base=base)


def choose(dsn: str, taxonomy_id: str) -> Chosen:
    """What the theme reads with now. A profile that is gone, or a difference that no longer fits the profile, gives the default profile
    without a difference, and says why."""
    profiles = argus.ProfileStore(dsn)
    stored = ChoiceStore(dsn).get(taxonomy_id)
    default = profiles.default()
    found = default if stored.profile is None else profiles.get(stored.profile)
    plain = Chosen(default.name, default.name, theme_base(default.settings), argus.ProfileOverrides(), base=theme_base(default.settings))
    if found is None:
        return replace(plain, missing_profile=stored.profile)
    try:
        return resolve(found.settings, found.name, stored.overrides)
    except ValueError as exc:
        return replace(plain, problem=str(exc))


# --- what the page reads -----------------------------------------------------------------------------------------


class ProfileChoiceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    profile: str
    overrides: argus.ProfileOverrides = Field(default_factory=argus.ProfileOverrides)


class NoProfile(LookupError):
    pass


class ExtractionProfileView(BaseModel):
    profile: str
    overrides: dict[str, Any] = Field(description="Only the settings that differ from the profile.")
    settings: argus.ProfileSettings = Field(description="What counts now, with the differences on top.")
    base: argus.ProfileSettings = Field(description="The profile as the theme reads it, without the differences.")
    label: str
    app: argus.AppSettings = Field(description="What a run uses for each key the profile leaves empty.")
    last_run: str | None = Field(description="The label of the newest reading; empty without one.")
    missing_profile: str | None = None
    problem: str | None = None


def save(dsn: str, taxonomy_id: str, body: ProfileChoiceIn) -> None:
    """Stores the choice if it fits together: ValueError with the sentence of Argus if not, NoProfile if there is no such profile."""
    found = argus.ProfileStore(dsn).get(body.profile)
    if found is None:
        raise NoProfile(f'There is no profile "{body.profile}".')
    resolve(found.settings, found.name, body.overrides)
    ChoiceStore(dsn).put(taxonomy_id, ProfileChoice(profile=found.name, overrides=body.overrides))


def view(settings: Settings, taxonomy_id: str, newest: RunManifest | None) -> ExtractionProfileView:
    chosen = choose(require_dsn(settings), taxonomy_id)
    return ExtractionProfileView(
        profile=chosen.name, overrides=chosen.overrides.model_dump(exclude_none=True), settings=chosen.used, base=chosen.base or chosen.used, label=chosen.label, app=argus.app_settings(settings, chosen.used.mode),
        last_run=newest.params.get("settings_profile") if newest else None, missing_profile=chosen.missing_profile, problem=chosen.problem)


def calls_for(settings: Settings, taxonomy_id: str) -> Callable[[int], int]:
    """The model calls for n values of one activity under the profile of the theme."""
    used = choose(require_dsn(settings), taxonomy_id).used
    return lambda n: argus.value_calls(settings, used, n)
