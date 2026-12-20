"""Which source serves which country, and one call that asks the register first and the website after."""

from __future__ import annotations

from .asx import Asx
from .base import Filing, Issuer, Source, new_client
from .cninfo import Cninfo
from .crawler import IssuerWebsite
from .hkex import HkexNews
from .india import IndiaExchanges
from .mops import Mops
from .nsm import Nsm
from .sedar import SedarPlus
from .sgx import SgxNet

REGISTERS: dict[str, Source] = {
    s.name: s for s in (SedarPlus(), Nsm(), HkexNews(), Cninfo(), Asx(), IndiaExchanges(), Mops(), SgxNet())
}
BY_COUNTRY = {"CA": "sedar", "GB": "nsm", "HK": "hkex", "CN": "cninfo", "AU": "asx", "IN": "bse_nse", "TW": "mops", "SG": "sgx"}


async def find_documents(issuer: Issuer, year: int, crawl: bool = True) -> list[Filing]:
    """Register hits first; the crawler adds only documents the register did not have (same URL or same kind)."""
    async with new_client() as client:
        hits: list[Filing] = []
        source = REGISTERS.get(BY_COUNTRY.get(issuer.country, ""))
        if source:
            hits = await source.find(client, issuer, year)
        if crawl and issuer.website:
            have = {f.url for f in hits} | {f.kind for f in hits}
            hits += [f for f in await IssuerWebsite().find(client, issuer, year) if f.url not in have and f.kind not in have]
        return hits
