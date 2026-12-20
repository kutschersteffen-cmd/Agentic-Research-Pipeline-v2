from __future__ import annotations

import re

from arp.normalise.locale import Decimal, parse_number

_BLANK_RE = re.compile(r"^(n/?a|na|null|none|nd|n\.a\.|-|--|\.)$", re.IGNORECASE)

BOOL_TRUE = {"yes", "y", "true", "ja", "wahr", "1", "x", "t"}
BOOL_FALSE = {"no", "n", "false", "nein", "falsch", "0", "f"}


def is_blank(value: object) -> bool:
    if value is None:
        return True
    s = str(value).strip()
    return s == "" or bool(_BLANK_RE.match(s))


_PLAIN_NUMBER_RE = re.compile(r"-?[\d.,]+")


def to_number(value: object, decimal_comma: bool = False, *, decimal: Decimal | None = None) -> float | None:
    if is_blank(value):
        return None
    s = str(value).strip().replace(" ", "").replace("\u00a0", "").rstrip("%")
    if not _PLAIN_NUMBER_RE.fullmatch(s):  # strict: column typing relies on "12 apples" not being a number
        return None
    v = parse_number(s, decimal or ("comma" if decimal_comma else None))[0]
    return v if v is not None and v == v and v not in (float("inf"), float("-inf")) else None


def to_bool(value: object) -> int | None:
    if is_blank(value):
        return None
    s = str(value).strip().lower()
    if s in BOOL_TRUE:
        return 1
    if s in BOOL_FALSE:
        return 0
    return None
