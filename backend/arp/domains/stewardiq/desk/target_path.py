"""The target path of a year: how much of the financed emissions a Transition engagement should cover at the end of each
quarter (spec `engagement-desk`, decision 6). Without a stored path the years from 2026 on have the default one."""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel

from arp.db.json_document_repo import JsonDocumentRepo
from arp.domains.stewardiq.desk.lists import STALE, DeskError

NAMESPACE, KEY, FIELD = "engagement_settings", "settings", "target_paths"  # the document holds other settings of the desk too
DEFAULT, DEFAULT_FROM = [5.0, 20.0, 45.0, 50.0], 2026


class TargetPath(BaseModel):
    version: int = 0
    target: list[float] | None = None  # in percent, at the end of March, June, September and December


def target_path(dsn: str, year: int) -> TargetPath:
    stored = ((JsonDocumentRepo(dsn, NAMESPACE).get(KEY) or {}).get(FIELD) or {}).get(str(year))
    return TargetPath.model_validate(stored) if stored else TargetPath(target=DEFAULT if year >= DEFAULT_FROM else None)


def set_target_path(dsn: str, year: int, version: int, target: list[float]) -> TargetPath:
    new = TargetPath(version=version + 1, target=target)

    def updated(settings: dict | None) -> dict:
        settings = settings or {}
        paths = settings.get(FIELD) or {}
        if paths.get(str(year), {}).get("version", 0) != version:
            raise DeskError(409, STALE)
        return {**settings, FIELD: {**paths, str(year): new.model_dump()}}

    JsonDocumentRepo(dsn, NAMESPACE).update(KEY, updated)
    return new


def target_on(target: list[float], day: date) -> float:
    """The first number until the end of March, then a straight line from quarter end to quarter end."""
    ends = [date(day.year, 3, 31), date(day.year, 6, 30), date(day.year, 9, 30), date(day.year, 12, 31)]
    if day <= ends[0]:
        return target[0]
    i = next(i for i, end in enumerate(ends) if day <= end)
    done = (day - ends[i - 1]) / (ends[i] - ends[i - 1])
    return round(target[i - 1] + done * (target[i] - target[i - 1]), 1)
