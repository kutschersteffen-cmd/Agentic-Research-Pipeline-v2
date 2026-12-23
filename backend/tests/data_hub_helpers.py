"""A small Data Hub through its API: portfolios `P1` and `P2` in use, files to load, and the people who load and release."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from fastapi.testclient import TestClient

from arp.api.auth import Principal, current_user
from arp.api.deps import settings_dep
from arp.api.main import app
from arp.config import Settings
from arp.db.models import Company, CompanyIdentifier
from arp.db.postgres_models import CompanyModel
from arp.db.session import transaction
from arp.holdings.intake import ingest
from arp.holdings.validate import isin_is_valid, validate
from arp.storage.identifier_map import IdentifierMapStore
from arp.storage.postgres_portfolio_store import PostgresPortfolioStore

OLD, NEW = "2026-10-31", "2026-11-30"
ANALYST = Principal(user_id="u_ann", name="Ann", role="analyst", roles=["holdings_reader"])
APPROVER = Principal(user_id="u_bea", name="Bea", role="approver", roles=["holdings_reader"])
ALONE = Principal(user_id="dev", name="Dev", role="approver", roles=["holdings_reader"], approves_own=True)
HOLDINGS_HEADER = "portfolio,ISIN,Name,Weight (%),Market value,Currency,asset_class\n"
ESG_FIELDS = ("climate_scope1_tco2e", "climate_scope2_tco2e", "climate_scope3_tco2e", "climate_carbon_intensity", "climate_evic_eur_m", "climate_green_revenue_pct")


def isin(number: int, country: str = "DE") -> str:
    body = f"{country}{number:09d}"
    return next(body + str(digit) for digit in range(10) if isin_is_valid(body + str(digit)))


SIEMENS, SAP, FUND = isin(723610), isin(716460), isin(999, "LU")


def holdings_file(**portfolios: list[tuple]) -> bytes:
    """`P1=[(isin, name, weight), ...]`; a security of the name `cash` is cash in USD."""
    lines = [f"{p},{security if name != 'cash' else ''},{name},{weight},{weight * 1000},EUR,{'cash' if name == 'cash' else ''}"
             for p, rows in portfolios.items() for security, name, weight in rows]  # fmt: skip
    return (HOLDINGS_HEADER + "\n".join(lines) + "\n").encode()


def esg_file(**scope1: float) -> bytes:
    header = ",".join(("company_id", *ESG_FIELDS))
    return "\n".join([header, *(f"{company},{value},1,1,1,1,1" for company, value in scope1.items())]).encode()


class Hub:
    def __init__(self, dsn: str, client: TestClient) -> None:
        self.dsn, self.client, self.settings = dsn, client, Settings(postgres_dsn=dsn, jobs_in_process=False)
        self.act_as(ANALYST)
        app.dependency_overrides[settings_dep] = lambda: self.settings

    def act_as(self, who: Principal) -> Hub:
        app.dependency_overrides[current_user] = lambda: who
        return self

    def get(self, path: str, **params):
        response = self.client.get(f"/api/data-hub{path}", params=params)
        assert response.status_code == 200, response.text
        return response.json()

    def post(self, path: str, **body):
        return self.client.post(f"/api/data-hub{path}", json=body)

    def upload(self, path: str, data: bytes, feed: str = "holdings", as_of: str | None = NEW, **form):
        form = {k: v for k, v in {"feed": feed, "as_of": as_of, **form}.items() if v is not None}
        return self.client.post(f"/api/data-hub{path}", data=form, files={"file": ("file.csv", data)})

    def load(self, data: bytes, feed: str = "holdings", **form) -> list[dict]:
        response = self.upload("/loads", data, feed, **form)
        assert response.status_code == 201, response.text
        return response.json()["loads"]

    def state(self) -> dict:
        return self.get("/state")

    def point(self, kind: str) -> dict | None:
        return next((p for p in self.state()["points"] if p["kind"] == kind), None)

    def add_company(self, name: str, text_id: str, **identifiers: str) -> str:
        with transaction(self.dsn) as s:
            company = Company(name=name)
            s.add_all([company, CompanyModel(company_id=text_id, name=name)])
            s.flush()
            for scheme, value in {"UNIVERSE": text_id.upper(), **identifiers}.items():
                s.add(CompanyIdentifier(company_id=company.id, scheme=scheme, value=value))
            return str(company.id)

    def hold(self, portfolio: str, rows: list[tuple], as_of: str = OLD, kind: str = "portfolio") -> None:
        """Data as the old upload stored it."""
        raw = [{"isin": i, "name": n, "weight": w, "market_value": w * 1000, "currency": "EUR", "_row": k} for k, (i, n, w) in enumerate(rows, 2)]
        ingest(PostgresPortfolioStore(self.dsn), validate(raw, kind=kind, as_of=as_of), kind=kind, holder_id=portfolio, as_of=as_of, source="file",
               source_ref=None, principal=None, override_reason=None, idmap=IdentifierMapStore(self.dsn))


@contextmanager
def data_hub(dsn: str) -> Iterator[Hub]:
    """Siemens and SAP are companies of the registry; both portfolios hold them on the last day of October."""
    hub = Hub(dsn, TestClient(app))
    try:
        hub.siemens = hub.add_company("Siemens", "c_siemens", ISIN=SIEMENS)
        hub.sap = hub.add_company("SAP", "c_sap", ISIN=SAP)
        for portfolio in ("P1", "P2"):
            hub.hold(portfolio, [(SIEMENS, "Siemens", 60), (SAP, "SAP", 40)])
        yield hub
    finally:
        for dependency in (settings_dep, current_user):
            app.dependency_overrides.pop(dependency, None)
