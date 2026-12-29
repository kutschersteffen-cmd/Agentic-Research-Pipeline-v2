"""Keeps research folders in Postgres and is the only way to change one: each change runs the order and the checks under a lock."""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import uuid4

from arp.core.errors import ClientInputError
from arp.db.json_document_repo import JsonDocumentRepo
from arp.domains.rd_lab.research_folder import folder as order
from arp.domains.rd_lab.research_folder import rules
from arp.domains.rd_lab.research_folder.contents import Assumptions, GivenFigures
from arp.domains.rd_lab.research_folder.folder import About, ResearchFolder, RunState, Step
from arp.domains.rd_lab.research_folder.watch import Choice, Limits, Watch, items_of

NAMESPACE = "research_folder"


class UnknownFolder(ClientInputError):
    status_code = 404


class ResearchFolderStore:
    def __init__(self, dsn: str) -> None:
        self._repo = JsonDocumentRepo(dsn, NAMESPACE)

    def create(self, title: str, by: str, about: About | None = None) -> ResearchFolder:
        name = re.sub(r"[^a-z0-9]+", "-", title.casefold()).strip("-")[:50].strip("-") or "question"
        folder = ResearchFolder(folder_id=f"{name}-{uuid4().hex[:6]}", title=title, created_by=by, created_at=datetime.now(UTC),
                                about=about)
        self._repo.put(folder.folder_id, folder.model_dump(mode="json"))
        return folder

    def get(self, folder_id: str) -> ResearchFolder:
        return _loaded(folder_id, self._repo.get(folder_id))

    def all(self) -> list[ResearchFolder]:
        """Newest first."""
        folders = [ResearchFolder.model_validate(doc) for _, doc in self._repo.list_items()]
        return sorted(folders, key=lambda f: f.created_at, reverse=True)

    def save(self, folder_id: str, step: Step, content: dict[str, Any], expected_version: int, by: str) -> ResearchFolder:
        parsed = rules.parse(step, content)

        def edit(folder: ResearchFolder) -> None:
            order.refuse_unless_current(folder, step, expected_version)
            order.write(folder, step, parsed, rules.problems_of(folder, parsed), by, datetime.now(UTC))

        return self._change(folder_id, edit)

    def calculate(self, folder_id: str, expected_version: int, by: str) -> ResearchFolder:
        def edit(folder: ResearchFolder) -> None:
            order.refuse_unless_current(folder, "calculation", expected_version)
            order.write(folder, "calculation", rules.calculate(folder), [], by, datetime.now(UTC))

        return self._change(folder_id, edit)

    def give_figures(self, folder_id: str, given: GivenFigures, by: str) -> ResearchFolder:
        return self._change(folder_id, lambda folder: order.give_figures(folder, rules.question_with(folder, given), by, datetime.now(UTC)))

    def approve(self, folder_id: str, step: Step, version: int, by: str) -> ResearchFolder:
        return self._change(folder_id, lambda folder: order.approve(folder, step, version, by, datetime.now(UTC)))

    def overrule(self, folder_id: str, version: int, problem: str, reason: str, by: str) -> ResearchFolder:
        return self._change(folder_id, lambda folder: order.overrule(folder, version, problem, reason, by, datetime.now(UTC)))

    def begin_run(self, folder_id: str, by: str) -> ResearchFolder:
        return self._change(folder_id, lambda folder: order.begin_run(folder, by, datetime.now(UTC)))

    def run_reached(self, folder_id: str, step: Step) -> None:
        self._edit_run(folder_id, step=step)

    def end_run(self, folder_id: str, state: RunState, message: str) -> None:
        self._edit_run(folder_id, state=state, message=message)

    def _edit_run(self, folder_id: str, **changes: str) -> None:
        def edit(folder: ResearchFolder) -> None:
            if folder.run and folder.run.state == "running":
                folder.run = folder.run.model_copy(update=changes)

        self._change(folder_id, edit)

    def start_watch(self, folder_id: str, by: str) -> ResearchFolder:
        def edit(folder: ResearchFolder) -> None:
            items = items_of(rules.read(folder, "assumptions", Assumptions).cases) if "assumptions" in folder.steps else []
            order.start_watch(folder, items, by, datetime.now(UTC))

        return self._change(folder_id, edit)

    def edit_watch(self, folder_id: str, edit: Callable[[Watch], None]) -> ResearchFolder:
        """For the job and the daily look: nothing happens when the watch is gone."""
        return self._change(folder_id, lambda folder: edit(folder.watch) if folder.watch else None)

    def end_watch_run(self, folder_id: str, state: Literal["stopped", "failed"], message: str) -> None:
        def edit(watch: Watch) -> None:
            if watch.run and watch.run.state == "running":
                watch.run = watch.run.model_copy(update={"state": state, "message": message})

        self.edit_watch(folder_id, edit)

    def set_limits(self, folder_id: str, limits: Limits) -> ResearchFolder:
        return self._change(folder_id, lambda folder: order.set_limits(folder, limits))

    def decide(self, folder_id: str, choice: Choice, reason: str, reports: list[str], by: str) -> ResearchFolder:
        return self._change(folder_id, lambda folder: order.decide(folder, choice, reason, reports, by, datetime.now(UTC)))

    def check_brief(self, folder_id: str) -> dict[Step, dict[str, Any]]:
        return order.check_brief(self.get(folder_id))

    def _change(self, folder_id: str, edit: Callable[[ResearchFolder], None]) -> ResearchFolder:
        def updater(stored: dict | None) -> dict:
            folder = _loaded(folder_id, stored)
            edit(folder)
            return folder.model_dump(mode="json")

        return ResearchFolder.model_validate(self._repo.update(folder_id, updater))


def _loaded(folder_id: str, stored: dict | None) -> ResearchFolder:
    if stored is None:
        raise UnknownFolder(f"unknown research folder {folder_id}")
    return ResearchFolder.model_validate(stored)
