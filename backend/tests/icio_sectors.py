"""Short ICIO codes for lists of EXIOBASE sector names, so test themes can say `icio_sectors("C27")`."""

from __future__ import annotations

import csv
from functools import cache
from pathlib import Path

from arp.core.nace import code_set_sectors, sector_name


class UnknownIcioCode(ValueError):
    def __init__(self, code: str):
        super().__init__(f"unknown ICIO code {code!r}")
        self.code = code


@cache
def _crosswalk() -> list[dict[str, str]]:
    with (Path(__file__).parent / "exiobase_ixi_to_icio2025.csv").open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def icio_sectors(code: str) -> list[str]:
    """S(code): sorted distinct sector names of the rows whose icio_code or split_code is `code`; a digit-only
    code is an old hand-supplied ISIC Rev.4 division or class and goes through the NACE table."""
    if code.isdigit():
        out = sorted(code_set_sectors("isic4", code, "2"))
    else:
        out = sorted({sector_name(r["exiobase_sector"]) for r in _crosswalk() if code in (r["icio_code"], r["split_code"])})
    if not out:
        raise UnknownIcioCode(code)
    return out
