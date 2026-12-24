"""The versions of a case study (spec engagement-desk, slice 7). A version is a copy of the content of both slots, with its
number, its date and what caused it. Pure functions: nothing here changes or removes a version. The caller reads and stores."""

from __future__ import annotations

import re

from arp.domains.stewardiq.case_studies.content import Inputs, build
from arp.domains.stewardiq.case_studies.document import SLOTS

NONE = {"versions": []}
_LEVEL = re.compile(r"Influence level \w+\.")


def both_slots(inp: Inputs, doc: dict) -> dict:
    return {slot: build(inp, doc, anonymous=slot == "anonymous").content for slot in SLOTS}


def is_newest(versions: list[dict], content: dict) -> bool:
    return bool(versions) and all(versions[-1][slot] == content[slot] for slot in SLOTS)


def only_the_level_changed(versions: list[dict], content: dict) -> bool:
    """A record on the VOICE page changes the level without an event on the engagement."""
    def without(slot: dict) -> dict:
        return {**slot, "result": _LEVEL.sub("", slot["result"]).split()}

    return bool(versions) and all(without(versions[-1][slot]) == without(content[slot]) for slot in SLOTS)


def add(stored: dict, content: dict, *, at: str, cause: str) -> dict:
    """`stored` with one version more, or as it is when the content did not change."""
    versions = stored["versions"]
    if is_newest(versions, content):
        return stored
    return {"versions": [*versions, {"version": len(versions) + 1, "at": at, "cause": cause, **content}]}


def newest_day(content: dict) -> str:
    """Of the entries of the timeline; a closing without a date has none."""
    return max(entry["date"] for entry in content["timeline"])


def shown(newest: dict | None, content: dict) -> tuple[int, str]:
    """Number and day for the list, which stores nothing: a change without a version of its own yet counts as one more,
    from the day of the last entry of the timeline."""
    if newest and is_newest([newest], content):
        return newest["version"], newest["at"][:10]
    return (newest["version"] if newest else 0) + 1, newest_day(content["named"])
