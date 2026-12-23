"""Companies whose names are the same but for case, punctuation and legal form (spec `data-hub`, decision 30)."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable
from uuid import UUID

_LEGAL_FORMS = frozenset((
    "ab", "ag", "as", "asa", "bhd", "bv", "co", "company", "corp", "corporation", "gmbh", "inc", "incorporated", "kg", "kgaa", "limited",
    "llc", "lp", "ltd", "nv", "oy", "oyj", "plc", "pt", "sa", "sab", "se", "spa", "tbk",
))  # fmt: skip

Pair = frozenset[UUID]


def name_key(name: str) -> str:
    """The name to compare: "Lindt & Sprüngli A.G." and "LINDT SPRÜNGLI AG" are both `lindt sprüngli`."""
    words = re.sub(r"[^\w\s]|_", " ", re.sub(r"['’.]", "", name.casefold())).split()
    while len(words) > 1 and words[-1] in _LEGAL_FORMS:
        words.pop()
    return " ".join(words)


def twins(companies: Iterable[tuple[UUID, str]], apart: set[Pair]) -> list[list[UUID]]:
    """Groups of companies with one name, in the order given. A company leaves its group once a person kept it apart from
    every other one."""
    groups: dict[str, list[UUID]] = defaultdict(list)
    for company_id, name in companies:
        if key := name_key(name):
            groups[key].append(company_id)
    open_groups = ([a for a in ids if any(a != b and frozenset((a, b)) not in apart for b in ids)] for ids in groups.values() if len(ids) > 1)
    return [ids for ids in open_groups if ids]
