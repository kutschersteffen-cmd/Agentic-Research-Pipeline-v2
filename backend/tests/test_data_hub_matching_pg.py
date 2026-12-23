"""The store of matches and of companies kept apart (spec `data-hub`, decisions 16 and 28)."""

from __future__ import annotations

from uuid import uuid4

import pytest
from sqlalchemy import select

from arp.db.companies import merge
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.models import Company, CompanyIdentifier
from arp.db.postgres_models import CompanyModel, HoldingModel, SecurityModel, SecurityResolutionModel
from arp.db.session import transaction
from arp.domains.data_hub.states import matching

FUND, SHARE = "LU0000000001", "KR7000000002"


@pytest.fixture
def registry(pg):
    """`old` has a row in `legacy_companies`, `new` has none; both securities are held without a company."""
    with transaction(pg) as s:
        old, new = Company(name="Alpha"), Company(name="Beta", country="Sweden")
        s.add_all([old, new, CompanyModel(company_id="isin_old", name="Alpha")])
        s.flush()
        s.add(CompanyIdentifier(company_id=old.id, scheme="UNIVERSE", value="ISIN_OLD"))
        for security_id in (FUND, SHARE):
            s.add(SecurityModel(security_id=security_id, isin=security_id, name=security_id, asset_class="other", currency="EUR"))
            s.flush()
            s.add_all(HoldingModel(portfolio_id=p, security_id=security_id, as_of_date="2026-10-31") for p in ("p1", "p2"))
        return pg, old.id, new.id


def _links(dsn, security_id):
    with transaction(dsn) as s:
        security = s.get(SecurityModel, security_id)
        resolution = s.get(SecurityResolutionModel, security_id)
        held = set(s.scalars(select(HoldingModel.company_id).where(HoldingModel.security_id == security_id)))
        return security.company_uuid, security.company_id, resolution and resolution.company_id, held


def test_a_match_counts_on_the_security_and_its_holdings_at_once(registry):
    dsn, old, _ = registry
    with transaction(dsn) as s:
        matching.match(s, SHARE, old, "Ann")
    assert _links(dsn, SHARE) == (old, "isin_old", "isin_old", {old})
    assert _links(dsn, FUND) == (None, None, None, {None})
    with transaction(dsn) as s:
        assert matching.read_matches(s).companies == {SHARE: old}


def test_a_company_without_an_older_id_gets_one_only_once(registry):
    dsn, _, new = registry
    with transaction(dsn) as s:
        matching.match(s, SHARE, new, "Ann")
        matching.match(s, FUND, new, "Ann")
    assert _links(dsn, SHARE) == (new, str(new), str(new), {new})
    with transaction(dsn) as s:
        assert [c.name for c in s.scalars(select(CompanyModel).where(CompanyModel.company_id == str(new)))] == ["Beta"]


def test_a_security_that_is_not_stored_yet_keeps_its_match_for_the_release(registry):
    dsn, old, _ = registry
    with transaction(dsn) as s:
        matching.match(s, "DE0007236101", old, "Ann")
    with transaction(dsn) as s:
        assert matching.read_matches(s).companies == {"DE0007236101": old}
        assert s.get(SecurityResolutionModel, "DE0007236101") is None


def test_an_unknown_company_is_refused(registry):
    with pytest.raises(matching.UnknownCompany), transaction(registry[0]) as s:
        matching.match(s, SHARE, uuid4(), "Ann")


def test_matches_and_pairs_follow_a_merge(registry):
    dsn, old, new = registry
    with transaction(dsn) as s:
        third = Company(name="Alpha SE")
        s.add(third)
        s.flush()
        other = third.id
        matching.match(s, SHARE, old, "Ann")
        matching.keep_apart(s, [old, other], "Ann")
    with transaction(dsn) as s:
        merge(s, new, old)
    with transaction(dsn) as s:
        assert matching.read_matches(s).companies == {SHARE: new}
        assert matching.kept_apart(s) == {frozenset((new, other))}
        matching.match(s, FUND, old, "Ann")  # a page that still shows the merged company
        assert matching.read_matches(s).companies[FUND] == new


def test_setting_aside_replaces_a_match(registry):
    dsn, old, _ = registry
    with transaction(dsn) as s:
        matching.match(s, FUND, old, "Ann")
        matching.set_aside(s, [FUND], "Ann")
        assert matching.read_matches(s) == matching.Matches(set_aside={FUND})


def test_a_store_on_an_open_connection_is_rolled_back_with_it(pg):
    with pytest.raises(RuntimeError), transaction(pg) as s:
        repo = JsonDocumentRepo(s.connection(), "test")
        repo.put("a", {"x": 1})
        assert repo.get("a") == {"x": 1}
        raise RuntimeError
    assert JsonDocumentRepo(pg, "test").get("a") is None
