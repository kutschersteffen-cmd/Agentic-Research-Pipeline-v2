"""The stored document of one case study and the steps that change it (spec engagement-case-studies).

Pure functions: each returns a new document and raises when a rule refuses the step. `store.py` runs them inside
`JsonDocumentRepo.update`, so the version check, the rules and the write are one step."""

from __future__ import annotations

import copy

from arp.domains.stewardiq.case_studies.content import LIMITS, Version
from arp.domains.stewardiq.rbac import check_approval

RELEASE_ACTION = "releasing a case study"
SLOTS = ("named", "anonymous")


class VersionConflict(Exception):
    """The edit was made on an older version than the stored one."""


class StaleContent(Exception):
    """The content to release is not the one the person saw."""


class HasProblems(Exception):
    def __init__(self, problems: list[dict]) -> None:
        super().__init__("The case study has problems")
        self.problems = problems


class IdentityUnchecked(Exception):
    """An anonymous version is released only when the person confirms nothing in it points to the company."""


class NothingReleased(Exception):
    """There is no released version in that slot."""


def new_doc() -> dict:
    return {"version": 0, "texts": {}, "figure": None, "naming": "anonymous", "released": dict.fromkeys(SLOTS)}


def slot_of(anonymous: bool) -> str:
    return "anonymous" if anonymous else "named"


def authors(doc: dict) -> list[str]:
    """Everyone who wrote a text or the figure since that part last followed the record."""
    written = [o["authors"] for o in doc["texts"].values()] + ([doc["figure"]["authors"]] if doc["figure"] else [])
    return sorted({a for people in written for a in people})


def _written_by(current: dict | None, user: str) -> list[str]:
    people = list(current["authors"]) if current else []
    return people if user in people else [*people, user]


def outdated(doc: dict, record_texts: dict[str, str], newest_day: str) -> dict[str, str]:
    """The parts a person wrote whose record changed since, each with the day the text was written before: the newest one
    in the record, or the day of writing when a contact was logged later for an earlier day."""
    return {
        part: max(newest_day, text["at"][:10])
        for part, text in doc["texts"].items()
        if "record" in text and text["record"] != record_texts[part]
    }


def set_naming(doc: dict, naming: str) -> dict:
    """The answer to `May we name the company?`: the slot that is shown, downloaded and used in reports."""
    if naming not in SLOTS:
        raise ValueError(f"Unknown naming: {naming}")
    return {**copy.deepcopy(doc), "naming": naming}


def edit(
    doc: dict, user: str, *, version: int, texts: dict[str, str | None], figure: dict | None, figure_sent: bool,
    record_texts: dict[str, str] | None = None, at: str = "",
) -> dict:  # fmt: skip
    """Saves texts (`None`: back to the record) and the figure choice (`None`: no figure) as `user`. A text keeps what the
    record said when it was written (`record_texts`), so `outdated` can tell; sending the same text again confirms it."""
    for part, text in texts.items():
        if part not in LIMITS:
            raise ValueError(f"Unknown part: {part}")
        if text is not None and len(text) > LIMITS[part]:
            raise ValueError(f"The {part.replace('_', ' ')} is longer than {LIMITS[part]} characters")
    if figure and figure["year_from"] == figure["year_to"]:
        raise ValueError("A figure compares two different years")
    if version != doc["version"]:
        raise VersionConflict
    out = copy.deepcopy(doc)
    for part, text in texts.items():
        current = out["texts"].get(part)
        if text is None:
            out["texts"].pop(part, None)
        elif not current or current["value"] != text:
            out["texts"][part] = {"value": text, "authors": _written_by(current, user)}
        if text is not None and record_texts is not None:
            out["texts"][part] |= {"record": record_texts[part], "at": at}
    if figure_sent:
        current = out["figure"]
        if figure is None:
            out["figure"] = None
        elif not current or {k: v for k, v in current.items() if k != "authors"} != figure:
            out["figure"] = {**figure, "authors": _written_by(current, user)}
    out["version"] += 1
    return out


def release(
    doc: dict, version: Version, record_sha256: str, *, anonymous: bool, sha256: str, user_id: str, role: str, at: str,
    identity_checked: bool, approves_own: bool = False,
) -> dict:  # fmt: skip
    """Freezes `version` in its slot. Order of the refusals: content not the one seen (StaleContent), no second person
    (ApprovalRefused), problems (HasProblems), anonymous without the confirmation (IdentityUnchecked)."""
    if sha256 != version.sha256:
        raise StaleContent
    check_approval(authors=authors(doc), approver_id=user_id, approver_role=role, action=RELEASE_ACTION, approves_own=approves_own)
    if version.problems:
        raise HasProblems(version.problems)
    if anonymous and not identity_checked:
        raise IdentityUnchecked
    out = copy.deepcopy(doc)
    out["released"][slot_of(anonymous)] = {
        "content": version.content, "content_sha256": version.sha256, "record_sha256": record_sha256, "by": user_id, "at": at,
    }  # fmt: skip
    return out


def withdraw(doc: dict, *, anonymous: bool) -> dict:
    if doc["released"][slot_of(anonymous)] is None:
        raise NothingReleased
    out = copy.deepcopy(doc)
    out["released"][slot_of(anonymous)] = None
    return out
