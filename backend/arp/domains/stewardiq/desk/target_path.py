"""What the desk wants to reach in a year. The target path: how much of the financed emissions a Transition engagement should
cover at the end of each quarter (spec `engagement-desk`, decision 6); without a stored one the years from 2026 on have the
default. And how many engagements to hold (spec `engagement-votes-targets`, decision 8). Each has its own version."""

from __future__ import annotations

from datetime import date
from typing import Annotated

from pydantic import BaseModel, Field

from arp.db.json_document_repo import JsonDocumentRepo
from arp.domains.stewardiq.desk.lists import STALE, DeskError
from arp.domains.stewardiq.desk.themes import ThemeId

NAMESPACE, KEY = "engagement_settings", "settings"  # the document holds other settings of the desk too
PATHS, TARGETS = "target_paths", "engagement_targets"
DEFAULT, DEFAULT_FROM = [5.0, 20.0, 45.0, 50.0], 2026


Wanted = Annotated[int, Field(ge=0, le=999)]  # engagements in a year


class TargetPath(BaseModel):
    version: int = 0
    target: list[float] | None = None  # in percent, at the end of March, June, September and December


class EngagementTargets(BaseModel):
    version: int
    total: Wanted | None
    themes: dict[ThemeId, Wanted]  # only the themes with a target


def target_path(dsn: str, year: int) -> TargetPath:
    stored = _stored(dsn, PATHS, year)
    return TargetPath.model_validate(stored) if stored else TargetPath(target=DEFAULT if year >= DEFAULT_FROM else None)


def engagement_targets(dsn: str, year: int) -> EngagementTargets:
    return EngagementTargets.model_validate(_stored(dsn, TARGETS, year) or {"version": 0, "total": None, "themes": {}})


def set_target_path(dsn: str, year: int, version: int, target: list[float]) -> TargetPath:
    new = TargetPath(version=version + 1, target=target)
    _store(dsn, PATHS, year, new)
    return new


def set_engagement_targets(dsn: str, year: int, version: int, total: int | None, themes: dict[ThemeId, int]) -> EngagementTargets:
    new = EngagementTargets(version=version + 1, total=total, themes=themes)
    _store(dsn, TARGETS, year, new)
    return new


def _stored(dsn: str, field: str, year: int) -> dict | None:
    return ((JsonDocumentRepo(dsn, NAMESPACE).get(KEY) or {}).get(field) or {}).get(str(year))


def _store(dsn: str, field: str, year: int, new: TargetPath | EngagementTargets) -> None:
    """Refused when the stored one is not the version before `new`."""
    def updated(settings: dict | None) -> dict:
        settings = settings or {}
        years = settings.get(field) or {}
        if years.get(str(year), {}).get("version", 0) != new.version - 1:
            raise DeskError(409, STALE)
        return {**settings, field: {**years, str(year): new.model_dump()}}

    JsonDocumentRepo(dsn, NAMESPACE).update(KEY, updated)


def target_on(target: list[float], day: date) -> float:
    """The first number until the end of March, then a straight line from quarter end to quarter end."""
    ends = [date(day.year, 3, 31), date(day.year, 6, 30), date(day.year, 9, 30), date(day.year, 12, 31)]
    if day <= ends[0]:
        return target[0]
    i = next(i for i, end in enumerate(ends) if day <= end)
    done = (day - ends[i - 1]) / (ends[i] - ends[i - 1])
    return round(target[i - 1] + done * (target[i] - target[i - 1]), 1)
