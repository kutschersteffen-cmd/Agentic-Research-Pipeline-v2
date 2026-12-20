"""The transition plan read finds a company's assessment by its UUID too (the Ask panel of a company page sends it)."""
from __future__ import annotations

import uuid
from types import SimpleNamespace

from arp.core.auth import Principal
from arp.db.models import Company
from arp.db.session import transaction
from arp.platform.agent.catalog import catalog
from arp.runtime.container import wire
from arp.runtime.platform_capabilities import TransitionPlanQuery

WHO = Principal(user_id="a", name="a", role="analyst")


def _handler(monkeypatch, seen: list[str], found: str = ""):
    """The capability's handler with `newest_transition_plan` stubbed: it records each company it is asked for and
    has a card only for `found`."""
    wire()

    def fake(store, who, company):
        seen.append(company)
        return (SimpleNamespace(model_dump=lambda mode: {}) if company == found else None), "x"

    monkeypatch.setattr("arp.ask.newest_transition_plan", fake)
    return next(c for c in catalog() if c.id == "query_transition_plan").handler


def test_a_company_uuid_is_looked_up_by_its_name(pg, monkeypatch):
    company_id = uuid.uuid4()
    with transaction() as session:
        session.add(Company(id=company_id, name="Acme Steel AG"))
    seen: list[str] = []
    _handler(monkeypatch, seen, found="Acme Steel AG")(TransitionPlanQuery(company=str(company_id)), WHO)
    assert seen == ["Acme Steel AG"]


def test_a_company_uuid_falls_back_to_the_uuid_when_its_name_finds_nothing(pg, monkeypatch):
    company_id = uuid.uuid4()
    with transaction() as session:
        session.add(Company(id=company_id, name="Acme Steel AG"))
    seen: list[str] = []
    _handler(monkeypatch, seen)(TransitionPlanQuery(company=str(company_id)), WHO)
    assert seen == ["Acme Steel AG", str(company_id)]


def test_a_name_or_an_unknown_uuid_is_passed_on_as_given(pg, monkeypatch):
    seen: list[str] = []
    handler = _handler(monkeypatch, seen)
    unknown = str(uuid.uuid4())
    handler(TransitionPlanQuery(company="RWE"), WHO)
    handler(TransitionPlanQuery(company=unknown), WHO)
    assert seen == ["RWE", unknown]
