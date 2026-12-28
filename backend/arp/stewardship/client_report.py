"""Stewardship summary report as data (no LLM)."""

from __future__ import annotations

from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from arp.schemas.engagement import EngagementRecord
from arp.stewardship.house import house_universe
from arp.stewardship.monitoring import OPEN


def _w(s: str | None) -> str:
    return (s or "").replace("_", " ")


def client_report(
    root: Path,
    client_name: str,
    records: list[EngagementRecord],
) -> dict:
    """Compile a deterministic stewardship summary from the house universe and live engagement records."""
    sample = house_universe()
    open_issues = [(r, i) for r in records for i in r.issues if i.status in OPEN]
    closed_issues = [(r, i) for r in records for i in r.issues if i.status not in OPEN]
    by_theme = Counter(_w(i.theme) for _, i in open_issues)
    by_sector = Counter(i.get("sector") or "Unclassified" for i in sample["issuers"])

    summary = [
        f"Covered issuers: {len(sample['issuers'])} companies across {len(by_sector)} sectors.",
        f"Engagements: {len(open_issues)} open, {len(closed_issues)} closed across {len(records)} companies.",
    ]
    if by_theme:
        top = ", ".join(f"{t} ({n})" for t, n in by_theme.most_common(3))
        summary.append(f"Active themes: {top}.")

    return {
        "client": client_name,
        "as_of": datetime.now(UTC).date().isoformat(),
        "summary": summary,
        "sectors": [{"sector": sec, "companies": count} for sec, count in sorted(by_sector.items())],
        "engagements": [
            {
                "company": r.name,
                "theme": _w(i.theme),
                "status": _w(i.status.value),
                "step": _w(i.escalation_stage.value),
                "milestone": _w(i.milestone_stage.value),
            }
            for r, i in open_issues
        ],
        "notes": [
            "Covered company universe: configured house universe (portfolio holdings or synthetic sample).",
            "Engagements, correspondence and commitments: live records from the stewardship store.",
        ],
    }
