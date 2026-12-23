"""Small statistics shared by the reports that count right and wrong values."""

from __future__ import annotations

import math

_Z = 1.96


def wilson(hits: int, total: int) -> tuple[float, float]:
    """The two-sided 95 % Wilson interval of `hits` out of `total`."""
    p = hits / total
    centre = (p + _Z**2 / (2 * total)) / (1 + _Z**2 / total)
    half = _Z * math.sqrt(p * (1 - p) / total + _Z**2 / (4 * total**2)) / (1 + _Z**2 / total)
    return max(0.0, centre - half), min(1.0, centre + half)
