"""Try one source by hand: python -m arp.domains.argus.sources.probe hkex 00005 2025 "HSBC Holdings" [website]."""

from __future__ import annotations

import asyncio
import sys

from .base import Issuer, new_client
from .crawler import IssuerWebsite
from .registry import BY_COUNTRY, REGISTERS


async def main(source: str, code: str, year: int, name: str, website: str | None) -> None:
    country = next((c for c, s in BY_COUNTRY.items() if s == source), "*")
    issuer = Issuer(name, code, country, website)
    src = IssuerWebsite(max_pages=15) if source == "crawler" else REGISTERS[source]
    async with new_client() as client:
        for f in await src.find(client, issuer, year):
            print(f"{f.kind:22} {str(f.published or ''):10} {f.title[:70]:70} {f.url}")


if __name__ == "__main__":
    a = sys.argv[1:]
    asyncio.run(main(a[0], a[1], int(a[2]), a[3] if len(a) > 3 else a[1], a[4] if len(a) > 4 else None))
