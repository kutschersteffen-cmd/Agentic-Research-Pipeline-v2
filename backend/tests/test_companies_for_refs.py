"""`companies_for_refs` finds the registry company of many run companies in a few queries, and gives the answer `company_for_ref` gives each."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import event

from arp.db.companies import companies_for_refs, company_for_ref, merge, resolve
from arp.db.models import IdScheme
from arp.db.session import get_engine, transaction
from arp.schemas.common import CompanyRef

pytestmark = pytest.mark.usefixtures("pg")


def _register(session, name: str, **ids: str) -> uuid.UUID:
    return resolve(session, [(IdScheme[k.upper()], v) for k, v in ids.items()], name=name, allow_create=True).company_id


def test_it_answers_as_company_for_ref_does_for_each_kind_of_identifier(pg):
    with transaction(pg) as s:
        alpha = _register(s, "Alpha", universe="ALPHA", isin="DE0000000001", lei="LEI0000000000000001")
        beta = _register(s, "Beta", universe="BETA", isin="DE0000000002")
        gamma = _register(s, "Gamma", isin="DE0000000003")
        old = _register(s, "Gamma, old entry", universe="OLD")
        merge(s, gamma, old)
        refs = [
            CompanyRef(company_id="alpha", name="Alpha"),  # by the id a list uses
            CompanyRef(company_id="x", name="Alpha", lei=" lei0000000000000001"),  # by LEI, spelled otherwise
            CompanyRef(company_id="beta", name="Beta", isin="DE0000000001"),  # the id wins over the ISIN
            CompanyRef(company_id="x", name="Alpha", lei="LEI0000000000000001", isin="DE0000000002"),  # the LEI wins over the ISIN
            CompanyRef(company_id="y", name="Gamma", isin="de0000000003"),  # by ISIN alone
            CompanyRef(company_id=str(beta), name="Beta"),  # by the registry id itself
            CompanyRef(company_id="unknown", name="Unknown", isin="DE9999999999", lei="LEI9999999999999999"),
            CompanyRef(company_id="z", name="Alpha", entity_id=alpha),  # by entity id
            CompanyRef(company_id="beta", name="Alpha", entity_id=old, lei="LEI0000000000000001"),  # by the entity id of a company that was merged away
            CompanyRef(company_id="alpha", name="Alpha", entity_id=uuid.uuid4()),  # an entity id that names nothing falls through
        ]
        expected = [company_for_ref(s, r) for r in refs]
        assert expected[:3] == [alpha, alpha, beta] and expected[4] == gamma and expected[6] is None and expected[8] == gamma
        assert companies_for_refs(s, refs) == expected
        assert companies_for_refs(s, []) == []


@pytest.mark.parametrize("registered", [False, True])  # the companies of an index or portfolio carry their registry id
def test_it_does_not_ask_the_database_once_for_each_company(pg, registered):
    refs = []
    with transaction(pg) as s:
        for i in range(30):
            company = _register(s, f"C{i}", universe=f"C{i}", isin=f"US{i:010d}")
            refs.append(CompanyRef(company_id=f"c{i}", name=f"C{i}", isin=f"US{i:010d}", entity_id=company if registered else None))
        statements: list[str] = []
        count = lambda *args: statements.append(args[2])  # noqa: E731
        event.listen(get_engine(pg), "before_cursor_execute", count)
        try:
            found = companies_for_refs(s, refs)
        finally:
            event.remove(get_engine(pg), "before_cursor_execute", count)
    assert all(found) and len(statements) <= 4
