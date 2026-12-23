"""The bonds of an Argus project and the schema of green bond reports (spec argus-project-screens, slice 6)."""

# ruff: noqa: F811 - the fixtures are imported
from __future__ import annotations

import uuid
from datetime import UTC, date, datetime

import pytest

from arp.api.auth import Principal, current_user
from arp.api.main import app
from arp.checks.plausibility import check_less_or_equal, check_sum_identity
from arp.checks.runner import CheckContext
from arp.db.models import Company, Document
from arp.db.postgres_models import HoldingModel, PortfolioModel, SecurityModel
from arp.db.session import transaction
from arp.domains.argus.projects import store
from arp.domains.argus.projects.bonds import last_year_end, project_bonds
from arp.presets.green_bond_report import build_green_bond_report_schema
from arp.schemas.common import CompanyRef
from arp.schemas.datapoints import FieldStatus
from tests.test_argus_projects_api import PROJECTS, _company, client, run_store, settings  # noqa: F401 - fixtures
from tests.test_checks_plausibility import _field

BONDS = f"{PROJECTS}/green-bonds"
TODAY = date(2026, 12, 23)


def _security(security_id: str, asset_class: str = "corporate_bond", company: str | None = None) -> str:
    with transaction() as s:
        s.add(SecurityModel(security_id=security_id, name=f"Bond {security_id}", isin=None, asset_class=asset_class, currency="EUR",
                            company_uuid=uuid.UUID(company) if company else None))
    return security_id


def _hold(portfolio: str, day: str, **values: float | None) -> None:
    with transaction() as s:
        if s.get(PortfolioModel, portfolio) is None:
            s.add(PortfolioModel(portfolio_id=portfolio, name=f"Fund {portfolio}", tags=[]))
            s.flush()
        for security_id, value in values.items():
            s.add(HoldingModel(kind="portfolio", portfolio_id=portfolio, security_id=security_id, as_of_date=day, currency="EUR", market_value_eur=value))


def _year_end(company: str, value: str) -> None:
    with transaction() as s:
        s.get(Company, uuid.UUID(company)).fiscal_year_end = value


def _report(company: str, title: str, *, published: date | None = None, seen: date = TODAY, kind: str = "annual_report") -> None:
    at, doc_id = datetime(seen.year, seen.month, seen.day, tzinfo=UTC), uuid.uuid4().hex
    with transaction() as s:
        s.add(Document(doc_id=doc_id, company_id=uuid.UUID(company), doc_type=kind, title=title, content_key=doc_id, published_at=published,
                       first_seen_at=at, last_seen_at=at))


def _pick(client, *bonds: str) -> dict:
    answer = client.put(f"{BONDS}/setup", json={"bonds": list(bonds)})
    assert answer.status_code == 200, answer.text
    return answer.json()


def _bond(security_id: str):
    return next(b for b in project_bonds(store.get_project("green-bonds"), TODAY).bonds if b.security_id == security_id)


def _state(security_id: str) -> tuple[date | None, bool]:
    found = _bond(security_id)
    return found.report_due, found.report_overdue


# --- the bonds held --------------------------------------------------------------------------------------------------


def test_only_bonds_of_the_newest_holdings_are_on_offer(client):  # AC-73
    a = _company("Alpha")
    for security_id, kind in (("corp", "corporate_bond"), ("gov", "government_bond"), ("share", "equity"), ("fund", "etf"), ("sold", "corporate_bond")):
        _security(security_id, kind, a if security_id == "corp" else None)
    _hold("P", "2026-12-01", sold=1, corp=1)
    _hold("P", "2026-12-02", corp=5, gov=7, share=1, fund=1)
    offered = client.get(f"{BONDS}/bonds/on-offer").json()["bonds"]
    assert [(b["security_id"], b["issuer"], b["held_eur"]) for b in offered] == [("corp", "Alpha", 5), ("gov", None, 7)]
    assert client.get(f"{PROJECTS}/nope/bonds/on-offer").status_code == 404


def test_a_picked_bond_brings_its_issuer_and_takes_it_away_again(client):  # AC-74
    a = _company("Alpha")
    _hold("P", "2026-12-01", **{_security("corp", company=a): 1})
    project = _pick(client, "corp")
    assert (project["universe"], project["setup"]["sources"]) == ([a], [])
    assert _pick(client)["universe"] == []


def test_the_holdings_of_a_bond_add_up_over_portfolios(client):  # AC-75
    _hold("P", "2026-12-01", **{_security("corp"): 10e6, _security("bare"): None})
    _hold("Q", "2026-12-02", corp=15e6, bare=3e6)
    _security("never")
    _pick(client, "never", "corp", "bare")
    never, corp, bare = client.get(f"{BONDS}/bonds").json()["bonds"]
    assert (corp["held_eur"], [(p["id"], p["name"], p["held_eur"]) for p in corp["portfolios"]]) == (25e6, [("P", "Fund P", 10e6), ("Q", "Fund Q", 15e6)])
    assert (bare["held_eur"], len(bare["portfolios"])) == (None, 2)  # one portfolio states no value: no sum that reads as the whole
    assert (never["held_eur"], never["portfolios"], never["company_id"], never["report_due"], never["report_overdue"]) == (None, [], None, None, False)


# --- the reports -----------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("year_end", "today", "expected"), [
    ("12-31", date(2026, 12, 31), date(2025, 12, 31)), ("12-31", TODAY, date(2025, 12, 31)), ("06-30", TODAY, date(2026, 6, 30)),
    ("02-29", TODAY, date(2026, 2, 28))])
def test_the_latest_year_end_lies_before_today(year_end, today, expected):
    assert last_year_end(year_end, today) == expected


def test_a_report_is_overdue_until_it_comes_or_is_accepted(client):  # AC-76
    a, b, c = _company("Alpha"), _company("Beta"), _company("Gamma")
    for company, security_id in ((a, "one"), (b, "two"), (c, "three")):
        _year_end(company, "12-31")
        _security(security_id, company=company)
    _pick(client, "one", "two", "three")
    _report(a, "Report 2024", published=date(2025, 3, 1))  # seen today, but published before the year end
    _report(b, "Ad hoc", kind="earnings_transcript")  # not a kind of the project
    _report(c, "Report 2025", published=None)
    assert _state("one") == _state("two") == (date(2026, 9, 30), True) and _state("three") == (date(2026, 9, 30), False)
    listed = {x["security_id"]: x["last_report"] for x in client.get(f"{BONDS}/bonds").json()["bonds"]}
    assert listed == {"one": {"title": "Report 2024", "published_at": "2025-03-01"}, "two": None, "three": {"title": "Report 2025", "published_at": None}}
    assert [_bond(i).report_in for i in ("one", "two", "three")] == [False, False, True]

    accepted = client.put(f"{BONDS}/bonds/one/accepted", json={"fiscal_year": 2025})
    assert accepted.json()["setup"]["reports_accepted"] == {"one": 2025}
    assert (_state("one")[1], _state("two")[1]) == (False, True)
    client.put(f"{BONDS}/bonds/two/accepted", json={"fiscal_year": 2024})  # another year does not count
    assert _state("two")[1] is True
    client.put(f"{BONDS}/setup", json={"report_due_months": 12})
    assert _state("two") == (date(2026, 12, 31), False)


def test_accepting_needs_a_followed_bond_and_an_analyst(client):
    _security("one")
    assert client.put(f"{BONDS}/bonds/one/accepted", json={"fiscal_year": 2025}).status_code == 404
    _pick(client, "one")
    assert client.put(f"{BONDS}/bonds/one/accepted", json={"fiscal_year": 20}).status_code == 422
    app.dependency_overrides[current_user] = lambda: Principal(user_id="v", role="viewer", name="V")
    assert client.put(f"{BONDS}/bonds/one/accepted", json={"fiscal_year": 2025}).status_code == 403
    assert client.get(f"{BONDS}/bonds").status_code == 200


# --- the schema ------------------------------------------------------------------------------------------------------

USES = ["gb_use_renewable_energy", "gb_use_power_grids", "gb_use_green_buildings", "gb_use_clean_transport", "gb_use_other"]


def test_the_preset_has_twelve_draft_fields_and_checks_its_sums():  # AC-80
    schema = build_green_bond_report_schema()
    fields = {f.field_id: f for f in schema.fields}
    assert list(fields) == ["gb_issue_size", "gb_allocated_amount", *USES, "gb_unallocated_amount", "gb_refinancing_share", "gb_avoided_co2",
                            "gb_installed_capacity", "gb_impact_method"]
    assert {f.status for f in schema.fields} == {FieldStatus.DRAFT}
    assert all(fields[i].check_config.non_negative for i in fields if i not in ("gb_refinancing_share", "gb_impact_method"))

    def outcomes(size: float, **uses: float) -> tuple[str, str]:
        rows = [_field(i, v) for i, v in {"gb_issue_size": size, "gb_allocated_amount": 100, **uses}.items()]
        ctx = CheckContext(company=CompanyRef(company_id="c1", name="A"), issuer_key="k", schema=schema, documents_by_id={}, record_fields=rows)
        spec = fields["gb_allocated_amount"]
        return str(check_sum_identity(spec, rows[1], ctx)[0].outcome), str(check_less_or_equal(spec, rows[1], ctx)[0].outcome)

    none = dict.fromkeys(USES, 0)
    assert outcomes(100, **none | {USES[0]: 60, USES[2]: 30}) == ("fail", "pass")
    assert outcomes(90, **none | {USES[0]: 60, USES[2]: 39.5}) == ("pass", "fail")
    assert outcomes(100, **{USES[0]: 60, USES[2]: 45})[0] == "fail"  # the uses found already exceed the total
