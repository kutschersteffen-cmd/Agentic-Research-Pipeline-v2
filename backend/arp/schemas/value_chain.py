from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class LinkRule(BaseModel):
    """An analyst's (or Scope 6's LLM) link of a company or taxonomy activity to value-chain nodes, stored as
    EXIOBASE sector names or region + sector names, never node ids. docs/superpowers/specs/2026-10-27-value-chain-links-overlays-design.md"""

    kind: Literal["split", "nodes", "llm"]
    parts: list[dict] = Field(description="split/llm: [{sectors, share}]; nodes: [{region, sector, share}].")
    set_by: str
    set_at: str
