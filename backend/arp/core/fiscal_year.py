"""Which fiscal year a reporting period belongs to."""

from __future__ import annotations

from datetime import date, timedelta


def fiscal_year_of(period_end: str | date) -> int:
    """The fiscal year a period belongs to: the year it ends in. A 52/53-week year that ends in the first week of January
    is the year before (Johnson & Johnson's 2022 ended on 2023-01-01)."""
    end = period_end if isinstance(period_end, date) else date.fromisoformat(period_end[:10])
    return (end - timedelta(days=7)).year
