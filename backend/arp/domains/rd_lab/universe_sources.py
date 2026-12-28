"""The universe sources a theme can start from: stored indices, portfolios, their union and saved universe files."""

from __future__ import annotations

import csv
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from arp.schemas.portfolio import HolderConfig, Portfolio


class CascadeCompany(BaseModel):
    company_id: str = Field(min_length=1)
    name: str = ""
    region: str | None = None
    sector: str | None = None
    market_cap_usd_m: float | None = None
    fields: dict[str, float | str | None] = Field(default_factory=dict)
    rev_coverage_pct: float | None = None
    capex_coverage_pct: float | None = None
    activity_codes: list[str] = Field(default_factory=list)
    capex_activity_codes: list[str] = Field(default_factory=list)


class UniverseSourceEntry(BaseModel):
    source_id: str
    kind: Literal["index", "portfolio", "portfolio_union", "saved_universe"]
    name: str
    as_of: str | None = None
    company_count: int | None = None


class UniverseSourcesResponse(BaseModel):
    sources: list[UniverseSourceEntry]


def _count_saved_universe_rows(path: Path) -> int | None:
    try:
        if path.suffix.lower() == ".json":
            data = json.loads(path.read_text())
            return len(data) if isinstance(data, list) else None
        if path.suffix.lower() == ".csv":
            with path.open(newline="", encoding="utf-8") as fh:
                return max(0, sum(1 for _ in csv.reader(fh)) - 1)
    except (OSError, ValueError):
        return None
    return None


def collect_universe_sources(
    holders: Sequence[HolderConfig],
    portfolios: Sequence[Portfolio],
    universes_dir: Path | None = None,
) -> UniverseSourcesResponse:
    """Aggregate Stored Indices, Stored Portfolios (+ union), and Saved Universes for Step 1 (AC-29)."""
    entries: list[UniverseSourceEntry] = []
    seen_portfolios: set[str] = set()
    portfolio_count = 0

    for h in sorted(holders, key=lambda x: (x.kind != "index", x.name or x.holder_id)):
        if h.kind == "index":
            entries.append(
                UniverseSourceEntry(
                    source_id=f"index:{h.holder_id}",
                    kind="index",
                    name=h.name or h.holder_id,
                    as_of=h.as_of,
                )
            )
        else:
            seen_portfolios.add(h.holder_id)
            portfolio_count += 1
            entries.append(
                UniverseSourceEntry(
                    source_id=f"portfolio:{h.holder_id}",
                    kind="portfolio",
                    name=h.name or h.holder_id,
                    as_of=h.as_of,
                )
            )

    for p in sorted(portfolios, key=lambda x: x.name or x.portfolio_id):
        if p.portfolio_id in seen_portfolios:
            continue
        portfolio_count += 1
        entries.append(
            UniverseSourceEntry(
                source_id=f"portfolio:{p.portfolio_id}",
                kind="portfolio",
                name=p.name or p.portfolio_id,
            )
        )

    if portfolio_count > 1:
        entries.append(
            UniverseSourceEntry(
                source_id="portfolio_union:all",
                kind="portfolio_union",
                name=f"All Stored Portfolios ({portfolio_count} combined)",
            )
        )

    if universes_dir is not None and universes_dir.is_dir():
        for path in sorted(universes_dir.iterdir()):
            if not path.is_file() or path.name.startswith(".") or path.suffix.lower() not in {".csv", ".json"}:
                continue
            entries.append(
                UniverseSourceEntry(
                    source_id=f"universe:{path.name}",
                    kind="saved_universe",
                    name=path.stem.replace("_", " "),
                    company_count=_count_saved_universe_rows(path),
                )
            )

    return UniverseSourcesResponse(sources=entries)
