from __future__ import annotations

from dataclasses import dataclass, field

from arp.schemas.discovery import DiscoveredDocument, RegisterNote


@dataclass
class RegisterResult:
    """What the registers gave for one company: the documents stored, a note per register asked, and whether the
    annual report is among the documents (the web search for it is then left out)."""

    documents: list[DiscoveredDocument] = field(default_factory=list)
    notes: list[RegisterNote] = field(default_factory=list)
    annual_loaded: bool = False
