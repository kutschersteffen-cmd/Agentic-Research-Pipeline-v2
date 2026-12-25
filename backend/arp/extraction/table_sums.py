"""A table's rows against the total printed on its page: finds a number whose separator or footnote mark was misread."""

from __future__ import annotations

from arp.checks.numeric import candidates

MIN_ROWS = 3
MAX_SLACK = 0.01  # of the total: rounding that covers more would fit any number


def printed_numbers(text: str) -> set[float]:
    """Every number on a page, with a plain space read both as a thousands separator and as a gap between columns."""
    return {abs(n) for spaced in (True, False) for n in candidates(text, spaced)}


def misread_rows(rows: list[float], printed: set[float]) -> dict[int, float]:
    """Index of a row -> the other way to read its number with which the rows add up to a printed number. Empty when they
    add up as they are, and when nothing makes them: many tables print no total, or one over rows that were not read."""
    if len(rows) < MIN_ROWS or _adds_up(rows, printed):
        return {}
    return {i: other for i, value in enumerate(rows) for other in _other_readings(value)
            if abs(value - other) > _slack(rows, value) and _adds_up([*rows[:i], other, *rows[i + 1:]], printed)}


def _other_readings(value: float) -> list[float]:
    """2,032 can be 2032 or 2.032, and the last digit of 1660001 can be the mark of a footnote."""
    whole = value == int(value)
    others = []
    if whole and 1000 <= value < 1_000_000:
        others.append(value / 1000)
    if not whole and _decimals(value) <= 3 and value < 1000:
        others.append(value * 1000)
    if whole and value >= 1000 and value % 10:
        others.append(value // 10)
    return others


def _adds_up(rows: list[float], printed: set[float]) -> bool:
    total = sum(rows)
    return any(abs(total - n) <= _slack(rows, n) <= MAX_SLACK * n for n in printed.difference(rows))


def _slack(rows: list[float], total: float) -> float:
    """What rounding explains: half of the last printed place for each number."""
    return (len(rows) + 1) * 0.5 * 10.0 ** -min(_decimals(n) for n in (*rows, total))


def _decimals(value: float) -> int:
    return len(f"{value:f}".rstrip("0").split(".")[1])
