"""The two lookups behind the CLI (`arp evidence`, `arp documents`) and the run-result endpoints take the same refs."""
from __future__ import annotations

from arp.config import Settings
from arp.db.companies import merge, resolve_company
from arp.db.session import transaction
from arp.retrieval.index import resolve_company as cli_company
from arp.schemas.common import CompanyRef


def _company(s, key: str, ticker: str):
    return resolve_company(s, CompanyRef(company_id=key, name=key, ticker=ticker)).company_id


def test_cli_company_takes_uuid_universe_id_and_scheme_value_and_follows_a_merge(pg):
    settings = Settings(anthropic_api_key="unused", postgres_dsn=pg)
    with transaction(pg) as s:
        keep, drop = _company(s, "K", "KTK"), _company(s, "D", "DTK")
        merge(s, keep, drop)
    assert [cli_company(settings, r) for r in (str(keep), "K", "UNIVERSE:K")] == [keep] * 3
    assert cli_company(settings, str(drop)) == keep  # a merged-away id opens the company it went into
    assert cli_company(settings, "nobody") is None
    unknown = "11111111-1111-1111-1111-111111111111"
    assert str(cli_company(settings, unknown)) == unknown  # a UUID the registry does not know is handed on, as before


def test_a_universe_id_with_a_colon_is_found_whole(pg):  # the provisional issuer key ARP:<uuid>
    settings = Settings(anthropic_api_key="unused", postgres_dsn=pg)
    with transaction(pg) as s:
        cid = _company(s, "ARP:0f0f0f0f-0000-4000-8000-000000000001", "")
    assert cli_company(settings, "ARP:0f0f0f0f-0000-4000-8000-000000000001") == cid
