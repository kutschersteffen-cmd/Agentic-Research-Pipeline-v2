"""The capability catalog: every function an agent may call, with its effect and lane (spec agent-catalog-python-code-mode D1).

Each layer registers its capabilities at startup (`arp.runtime.container.wire`); readers call `catalog()` when they
run, never at import, so `catalog()` is empty until `wire()` has run.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel


@dataclass(frozen=True)
class Capability:
    id: str
    summary: str
    domain: str
    effect: Literal["read", "propose", "run"]  # "propose": a draft a person approves
    lane: Literal["sandbox", "plan"]
    input_model: type[BaseModel]
    output_note: str


_CATALOG: dict[str, Capability] = {}


def register(*capabilities: Capability) -> None:
    """Add capabilities; an id that is already registered raises `ValueError` naming it (nothing is added then)."""
    seen: set[str] = set()
    for cap in capabilities:
        if cap.id in _CATALOG or cap.id in seen:
            raise ValueError(f"capability already registered: {cap.id}")
        seen.add(cap.id)
    _CATALOG.update((cap.id, cap) for cap in capabilities)


def catalog() -> list[Capability]:
    return list(_CATALOG.values())
