from __future__ import annotations


def isin_is_valid(isin: str) -> bool:
    """ISO 6166: letters map to 10-35, Luhn over the resulting digit string."""
    if len(isin) != 12 or not isin.isascii() or not isin.isalnum() or not isin[:2].isalpha() or not isin[-1].isdigit():
        return False
    digits = "".join(str(int(c, 36)) for c in isin)
    total = 0
    for i, d in enumerate(reversed(digits)):
        n = int(d)
        if i % 2 == 1:
            n *= 2
            n -= 9 if n > 9 else 0
        total += n
    return total % 10 == 0
