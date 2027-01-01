"""Task files (spec task-files, decisions 1 and 2): what a file must look like, and its stored versions. A person writes a file;
ARP never changes one. The plan drafted from it is `task_plan`'s."""

from __future__ import annotations

import re
import uuid
from typing import Any

from pydantic import BaseModel

from arp.core.errors import ClientInputError
from arp.db.json_document_repo import JsonDocumentRepo
from arp.schemas.common import now_iso

NAMESPACE = "task_files"
MAX_CHARS = 20_000
MAX_NAME = 120
MAX_STEPS = 30
_HEADING = re.compile(r"#{1,6}\s")
_STEPS_HEADING = re.compile(r"#{2,6}\s+(steps|schritte)\s*", re.IGNORECASE)
_ENTRY = re.compile(r"([0-9]{1,9})\.(?:\s+(.*))?")
_FENCE = re.compile(r"\s*(`{3,}|~{3,})(.*)")


class BadTaskFile(ClientInputError):
    status_code = 422


class UnknownTask(ClientInputError):
    status_code = 404


class SameVersion(ClientInputError):
    status_code = 409


class TaskFile(BaseModel):
    task_id: str
    name: str
    version: int
    text: str
    steps: list[str]
    uploaded_by: str
    uploaded_at: str


def _lines(text: str) -> list[tuple[str, bool]]:
    """Each line, and whether it can be a heading or an entry: not in a code block. Indented ones never match the patterns."""
    out, fence = [], ""
    for line in re.split(r"\r\n|\r|\n", text):
        found = _FENCE.fullmatch(line)
        if fence:
            out.append((line, False))
            if found and found[1].startswith(fence) and not found[2].strip():
                fence = ""
        elif found and not (found[1][0] == "`" and "`" in found[2]):  # ```code``` on one line opens nothing
            fence = found[1]
            out.append((line, False))
        else:
            out.append((line, True))
    return out


def _name(lines: list[tuple[str, bool]]) -> str:
    name = next((line[2:].strip() for line, counts in lines if counts and line.startswith("# ")), "")
    if not 1 <= len(name) <= MAX_NAME:
        raise BadTaskFile('The file needs a name: a first heading that starts with "# ", at most 120 characters.')
    return name


def _steps(lines: list[tuple[str, bool]]) -> list[str]:
    start = next((i for i, (line, counts) in enumerate(lines) if counts and _STEPS_HEADING.fullmatch(line)), len(lines))
    numbers: list[int] = []
    steps: list[list[str]] = []
    for line, counts in lines[start + 1:]:
        if counts and _HEADING.match(line):
            break
        if counts and (entry := _ENTRY.fullmatch(line)):
            numbers.append(int(entry[1]))
            steps.append([entry[2] or ""])
        elif steps:
            steps[-1].append(line)
    texts = ["\n".join(s).strip() for s in steps]
    if not 1 <= len(texts) <= MAX_STEPS or numbers != list(range(1, len(texts) + 1)) or not all(texts):
        raise BadTaskFile('The file needs a heading "Steps" or "Schritte" with a list numbered 1, 2, 3 of 1 to 30 steps.')
    return texts


def parse(text: str) -> tuple[str, list[str]]:
    """The name of the task and the text of each step. Raises BadTaskFile."""
    if not text.strip():
        raise BadTaskFile("The file is empty.")
    if len(text) > MAX_CHARS:
        raise BadTaskFile("The file is longer than 20,000 characters.")
    lines = _lines(text)
    return _name(lines), _steps(lines)


class TaskFiles:
    def __init__(self, dsn: str) -> None:
        self._repo = JsonDocumentRepo(dsn, NAMESPACE)

    def add(self, text: str, by: str) -> TaskFile:
        parse(text)
        task_id = f"task_{uuid.uuid4().hex[:12]}"
        self._repo.put(task_id, {"task_id": task_id, "versions": [_version(1, text, by)]})
        return self.get(task_id)

    def add_version(self, task_id: str, text: str, by: str) -> TaskFile:
        parse(text)

        def append(doc: dict[str, Any] | None) -> dict[str, Any]:
            if doc is None:
                raise UnknownTask("Unknown task.")
            newest = doc["versions"][-1]
            if newest["text"] == text:
                raise SameVersion("This is already the newest version.")
            return {**doc, "versions": [*doc["versions"], _version(newest["version"] + 1, text, by)]}

        return _task(self._repo.update(task_id, append))

    def get(self, task_id: str, version: int | None = None) -> TaskFile:
        """One version, by default the newest. Raises UnknownTask."""
        doc = self._repo.get(task_id)
        if doc is None:
            raise UnknownTask("Unknown task.")
        return _task(doc, version)

    def newest(self) -> list[TaskFile]:
        """The newest version of every task, the newest upload first."""
        return sorted((_task(doc) for _, doc in self._repo.list_items()), key=lambda t: t.uploaded_at, reverse=True)


def _version(number: int, text: str, by: str) -> dict[str, Any]:
    return {"version": number, "text": text, "uploaded_by": by, "uploaded_at": now_iso()}


def _task(doc: dict[str, Any], version: int | None = None) -> TaskFile:
    found = next((v for v in reversed(doc["versions"]) if version in (None, v["version"])), None)
    if found is None:
        raise UnknownTask("Unknown task.")
    name, steps = parse(found["text"])
    return TaskFile(task_id=doc["task_id"], name=name, steps=steps, **found)
