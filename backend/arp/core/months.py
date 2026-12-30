"""Month ends as ISO dates; a month is `YYYY-MM`."""

from __future__ import annotations

import calendar
from datetime import date, timedelta


def month_end(month: str) -> str:
    year, number = map(int, month[:7].split("-"))
    return f"{month[:7]}-{calendar.monthrange(year, number)[1]:02d}"


def previous_month_end(today: date) -> str:
    return (today.replace(day=1) - timedelta(days=1)).isoformat()
