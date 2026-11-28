"""Unified ChartSpec schema for StewardIQ Portfolio Monitor, ARP Chat, and CLI (Feature F17, Rules R2 & R5)."""

from __future__ import annotations

import math
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

ChartType = Literal["bar", "stacked", "bubble", "heatmap", "pareto", "donut", "trend"]
VALID_CHART_TYPES: tuple[ChartType, ...] = ("bar", "stacked", "bubble", "heatmap", "pareto", "donut", "trend")


class PortfolioChartSpec(BaseModel):
    """Deterministic, EUR-only visualization specification shared by ARP Chat,
    ``GET /api/portfolio/monitor``, and ``arp portfolio chart`` CLI.

    Rule R2: Every number in ``data`` is produced by deterministic Python/SQL code.
    Rule R5: ``currency`` is strictly ``'EUR'`` — USD/GBP or any other currency is rejected.
    """

    chart_type: ChartType
    title: str = Field(min_length=1, max_length=240)
    subtitle: str = ""
    currency: Literal["EUR"] = "EUR"
    x_field: str = "label"
    y_field: str = "value"
    color_field: str | None = None
    size_field: str | None = None
    x_label: str = ""
    y_label: str = ""
    unit: str = "EUR"
    as_of_date: str | None = None
    coverage_pct: float | None = Field(default=None, ge=0.0, le=100.0)
    metric: str | None = None
    group_by: str | None = None
    cli_command: str | None = None
    data: list[dict[str, Any]] = Field(default_factory=list)

    @field_validator("unit")
    @classmethod
    def _reject_non_eur_currency_symbols(cls, value: str) -> str:
        if "$" in value or "£" in value or "USD" in value.upper() or "GBP" in value.upper():
            raise ValueError("Rule R5 violation: ChartSpec unit must use EUR, never USD/GBP/$/£")
        return value

    @field_validator("data")
    @classmethod
    def _sanitize_numeric_values(cls, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        cleaned: list[dict[str, Any]] = []
        for row in rows:
            out: dict[str, Any] = {}
            for k, v in row.items():
                if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
                    out[k] = None
                else:
                    out[k] = v
            cleaned.append(out)
        return cleaned


ChartSpec = PortfolioChartSpec
