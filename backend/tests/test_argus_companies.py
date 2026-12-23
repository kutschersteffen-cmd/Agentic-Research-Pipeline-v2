"""Argus step 1: adding companies to a flow registers them by LEI/ISIN/CIK; a list's own id becomes scheme USER."""

import json
import re

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from arp.api.deps import settings_dep
from arp.api.main import app
from arp.argus.flows import safe_key
from arp.config import Settings
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.models import Company, CompanyIdentifier
from arp.db.session import engine
from arp.schemas.common import CompanyRef
from arp.schemas.portfolio import Holding, Portfolio, SecurityRef
from arp.storage.postgres_portfolio_store import PostgresPortfolioStore

CSV = ("name,lei,isin,cik,sector,country,company_id\n"
       "Apple,HWUPKR0MPOU8FGXBT394,US0378331005,0000320193,Information Technology,US,AAPL-X\n"
       "Microsoft,,US5949181045,,Information Technology,US,\n"
       "SAP,529900D6BF99LW9R2E68,,,Information Technology,DE,\n"
       "Acme,,,,,,\n")


@pytest.fixture
def settings(tmp_path, pg):
    return Settings(anthropic_api_key="unused", runs_dir=tmp_path / "runs", cache_dir=tmp_path / "cache", postgres_dsn=pg)


@pytest.fixture
def client(settings):
    app.dependency_overrides[settings_dep] = lambda: settings
    yield TestClient(app)
    app.dependency_overrides.pop(settings_dep, None)


@pytest.fixture
def fid(client):
    return client.post("/api/argus/flows").json()["flow_id"]


def upload(client, fid, text, name="u.csv"):
    r = client.post(f"/api/argus/flows/{fid}/companies/upload", files={"file": (name, text)})
    assert r.status_code == 200, r.text
    return r.json()


def count(pg):
    with Session(engine(pg)) as s:
        return s.scalar(select(func.count()).select_from(Company))


def seed(pg, name, **ids):
    with Session(engine(pg)) as s, s.begin():
        c = Company(name=name)
        s.add(c)
        s.flush()
        for scheme, value in ids.items():
            s.add(CompanyIdentifier(company_id=c.id, scheme=scheme.upper(), value=value))
        return c.id


def identifiers(pg, company_id):
    with Session(engine(pg)) as s:
        return set(s.execute(select(CompanyIdentifier.scheme, CompanyIdentifier.value).where(
            CompanyIdentifier.company_id == company_id, CompanyIdentifier.valid_to.is_(None))).all())


def test_upload_registers_matched_rows_and_keeps_acme_unmatched(client, fid, pg):
    flow = upload(client, fid, CSV)
    assert [c["name"] for c in flow["companies"]] == ["Apple", "Microsoft", "SAP", "Acme"]
    assert [c["entity_id"] is not None for c in flow["companies"]] == [True, True, True, False]
    assert count(pg) == 3
    apple = flow["companies"][0]
    assert (apple["company_id"], apple["sector"], apple["country"]) == ("AAPL-X", "Information Technology", "US")
    assert flow["companies"][1]["company_id"] == flow["companies"][1]["entity_id"]  # no own id: the central id
    assert client.get(f"/api/argus/flows/{fid}").json()["companies"] == flow["companies"]
    assert [r["problem"] for r in flow["rows"]] == [None, None, None, "No identifier: add an ISIN, LEI or CIK"]
    assert flow["rows"][0]["identifiers"]["USER"] == ["AAPL-X"]


def test_user_id_attaches_to_the_existing_company(client, fid, pg):
    apple = seed(pg, "Apple", lei="HWUPKR0MPOU8FGXBT394")
    before = count(pg)
    upload(client, fid, "name,lei,company_id\nApple,HWUPKR0MPOU8FGXBT394,AAPL-X\n")
    assert count(pg) == before
    assert {("USER", "AAPL-X"), ("LEI", "HWUPKR0MPOU8FGXBT394")} <= identifiers(pg, apple)


def test_same_list_twice_gives_one_row_each(client, fid, pg):
    upload(client, fid, CSV)
    flow = upload(client, fid, CSV)
    assert [c["name"] for c in flow["companies"]] == ["Apple", "Microsoft", "SAP", "Acme"]
    assert count(pg) == 3


def test_user_id_owned_by_another_company_is_left_alone(client, fid, pg):
    other = seed(pg, "Other", user="1")
    flow = upload(client, fid, "name,isin,company_id\nMicrosoft,US5949181045,1\n")
    ms = flow["companies"][0]["entity_id"]
    assert ms is not None and ms != str(other)
    assert ("USER", "1") in identifiers(pg, other)
    assert ("USER", "1") not in identifiers(pg, ms)


def test_a_user_id_owned_elsewhere_is_not_the_row_key(client, fid, pg):
    upload(client, fid, "name,lei,company_id\nApple,HWUPKR0MPOU8FGXBT394,1\n")
    flow = upload(client, fid, "name,isin,company_id\nMicrosoft,US5949181045,1\n")
    apple, ms = flow["companies"]
    assert apple["company_id"] == "1" and ms["company_id"] == ms["entity_id"]


def test_matched_without_own_id_keeps_its_universe_id(client, fid, pg):
    seed(pg, "Apple", lei="HWUPKR0MPOU8FGXBT394", universe="AAPL")
    flow = client.post(f"/api/argus/flows/{fid}/companies", json={"company": {"name": "Apple", "lei": "HWUPKR0MPOU8FGXBT394"}}).json()
    assert flow["companies"][0]["company_id"] == "AAPL"


def test_universe_id_wins_over_the_lists_own_id(client, fid, pg):
    apple = seed(pg, "Apple", lei="HWUPKR0MPOU8FGXBT394", universe="AAPL")
    flow = upload(client, fid, "name,lei,company_id\nApple,HWUPKR0MPOU8FGXBT394,AAPL-X\n")
    assert flow["companies"][0]["company_id"] == "AAPL"  # where earlier runs and documents are filed
    assert ("USER", "AAPL-X") in identifiers(pg, apple)


def test_an_own_id_alone_never_matches(client, fid, pg):
    seed(pg, "Apple", lei="HWUPKR0MPOU8FGXBT394", user="4", universe="4")
    flow = upload(client, fid, "name,company_id\nAcme,4\n")
    assert flow["companies"][0]["entity_id"] is None
    assert flow["rows"][0]["problem"] == "No identifier: add an ISIN, LEI or CIK"


def test_a_user_id_taken_meanwhile_does_not_fail_the_upload(client, fid, pg, monkeypatch):
    # two uploads at once: both see the id as free, the second insert hits the unique index
    from arp.argus import companies
    seed(pg, "Other", user="X")
    monkeypatch.setattr(companies, "lookup", lambda *_a: None)
    assert upload(client, fid, "name,isin,company_id\nMicrosoft,US5949181045,X\n")["companies"][0]["entity_id"]


def test_conflicting_identifiers_create_nothing(client, fid, pg):
    seed(pg, "A", lei="529900D6BF99LW9R2E68")
    seed(pg, "B", isin="US5949181045")
    before = count(pg)
    flow = upload(client, fid, "name,lei,isin\nMixed,529900D6BF99LW9R2E68,US5949181045\n")
    assert flow["companies"][0]["entity_id"] is None
    assert count(pg) == before


def test_add_one_company_and_saved_universe(client, fid, settings):
    flow = client.post(f"/api/argus/flows/{fid}/companies", json={"company": {"name": "SAP", "lei": "529900D6BF99LW9R2E68"}}).json()
    assert [c["name"] for c in flow["companies"]] == ["SAP"]
    saved = settings.runs_dir / "_universes" / "u.json"
    saved.parent.mkdir(parents=True)
    saved.write_text(json.dumps([{"company_id": "MSFT", "name": "Microsoft", "isin": "US5949181045"}]))
    flow = client.post(f"/api/argus/flows/{fid}/companies", json={"universe_path": str(saved)}).json()
    assert [c["name"] for c in flow["companies"]] == ["SAP", "Microsoft"]
    outside = settings.runs_dir / "x.json"
    outside.write_text("[]")
    assert client.post(f"/api/argus/flows/{fid}/companies", json={"universe_path": str(outside)}).status_code == 400


def test_bad_file_is_400_and_unknown_flow_is_404(client, fid):
    assert client.post(f"/api/argus/flows/{fid}/companies/upload", files={"file": ("u.txt", "x")}).status_code == 400
    assert client.post(f"/api/argus/flows/{fid}/companies/upload", files={"file": ("u.json", "{")}).status_code == 400
    assert client.post("/api/argus/flows/nope/companies/upload", files={"file": ("u.csv", CSV)}).status_code == 404


def test_a_name_only_company_gets_a_safe_key(client, fid):
    from arp.core.safe_path import safe_id
    flow = client.post(f"/api/argus/flows/{fid}/companies", json={"company": {"name": "Siemens AG"}}).json()
    c = flow["companies"][0]
    assert c["name"] == "Siemens AG" and re.fullmatch(r"siemens-ag-[0-9a-f]{8}", c["company_id"])
    assert safe_id(c["company_id"])


def test_an_unsafe_own_id_becomes_a_safe_key(client, fid, pg):
    flow = upload(client, fid, "name,company_id\nAcme,Acme Corp/1\n")
    assert re.fullmatch(r"acme-corp-1-[0-9a-f]{8}", flow["companies"][0]["company_id"])


def test_a_stored_flow_with_an_unsafe_key_reads_back_safe(client, fid, settings):
    JsonDocumentRepo(settings.postgres_dsn, "argus_flows").update(
        fid, lambda d: {**d, "companies": [{"company_id": "Siemens AG", "name": "Siemens AG"}]})
    c = client.get(f"/api/argus/flows/{fid}").json()["companies"][0]
    assert c["name"] == "Siemens AG" and c["company_id"] == safe_key("Siemens AG")


def test_names_that_slug_alike_get_different_keys(client, fid):
    for name in ("ACME, Inc.", "Acme Inc", "株式会社トヨタ", "株式会社ソニー"):
        client.post(f"/api/argus/flows/{fid}/companies", json={"company": {"name": name}})
    keys = [c["company_id"] for c in client.get(f"/api/argus/flows/{fid}").json()["companies"]]
    assert len(keys) == 4 and len(set(keys)) == 4
    assert all(safe_key(k) == k for k in keys) and keys[2].startswith("company-")
    assert safe_key("Acme Inc") == safe_key("Acme Inc")  # stable, so a re-read keeps the key


def test_a_placeholder_identifier_is_not_an_identifier(client, fid, pg):
    """"N/A" in an ISIN column matched every other "N/A" row to one company; rows vanished and a later flow's
    company was filed under the first one's central id."""
    flow = upload(client, fid, "name,isin,lei,cik\nAlpha AG,N/A,,\nBeta SE,N/A,-,\nGamma plc,-,,n/a\n")
    assert [c["name"] for c in flow["companies"]] == ["Alpha AG", "Beta SE", "Gamma plc"]
    assert [c["entity_id"] for c in flow["companies"]] == [None, None, None]
    assert [r["problem"] for r in flow["rows"]] == ["No identifier: add an ISIN, LEI or CIK"] * 3
    assert count(pg) == 0
    other = client.post("/api/argus/flows").json()["flow_id"]
    delta = client.post(f"/api/argus/flows/{other}/companies", json={"company": {"name": "Delta Oy", "isin": "n/a"}}).json()
    assert delta["companies"][0]["entity_id"] is None


def test_a_real_identifier_beside_a_placeholder_still_matches(client, fid, pg):
    flow = upload(client, fid, "name,isin,lei\nApple,US0378331005,N/A\n")
    assert flow["companies"][0]["entity_id"] is not None
    assert flow["rows"][0]["problem"] is None


def test_documents_filed_under_the_flow_key_land_on_the_matched_company(client, fid, pg):
    """The flow key was never recorded as the company's universe id, so registering a document under it
    created a second company named after the key."""
    from arp.db.companies import ensure_universe_company

    flow = upload(client, fid, CSV)
    apple, microsoft = flow["companies"][0], flow["companies"][1]
    with Session(engine(pg)) as s, s.begin():
        filed = [str(ensure_universe_company(s, c["company_id"])) for c in (apple, microsoft)]
    assert filed == [apple["entity_id"], microsoft["entity_id"]]
    assert count(pg) == 3


def test_the_same_company_has_one_key_in_every_flow(client, fid, pg):
    first = upload(client, fid, CSV)["companies"]
    other = client.post("/api/argus/flows").json()["flow_id"]
    again = upload(client, other, "name,isin,company_id\nApple,US0378331005,\nMicrosoft,US5949181045,MSFT\n")["companies"]
    assert [c["company_id"] for c in again] == [first[0]["company_id"], first[1]["company_id"]]


def test_flow_remembers_how_it_got_its_first_companies(client, fid, settings):
    assert client.get(f"/api/argus/flows/{fid}").json()["started_from"] == "Typed"
    upload(client, fid, CSV)
    assert client.get(f"/api/argus/flows/{fid}").json()["started_from"] == "Upload"
    # a later typed row does not change where the flow started
    r = client.post(f"/api/argus/flows/{fid}/companies", json={"company": {"name": "Beta Corp"}})
    assert r.status_code == 200, r.text
    assert client.get(f"/api/argus/flows/{fid}").json()["started_from"] == "Upload"

    universes = settings.runs_dir / "_universes"
    universes.mkdir(parents=True)
    (universes / "u.csv").write_text("name\nGamma plc\n")
    other = client.post("/api/argus/flows").json()["flow_id"]
    r = client.post(f"/api/argus/flows/{other}/companies", json={"universe_path": str(universes / "u.csv")})
    assert r.status_code == 200, r.text
    assert [f["started_from"] for f in client.get("/api/argus/flows").json()["flows"] if f["flow_id"] == other] == ["Saved universe"]


def hold(pg, portfolio, day, isins, *, kind="portfolio"):
    store = PostgresPortfolioStore(pg)
    store.save_portfolio(Portfolio(portfolio_id=portfolio, name=portfolio))
    for isin in isins:
        store.save_security(SecurityRef(security_id=isin, name=isin, isin=isin, asset_class="equity", currency="EUR"))
    store.save_snapshot(portfolio, day, [
        Holding(kind=kind, portfolio_id=portfolio, security_id=i, isin=i, as_of_date=day, quantity=1, price=1, market_value=1, fx_rate_to_eur=1, market_value_eur=1)
        for i in isins], kind=kind)


def test_held_companies_are_those_in_a_portfolios_newest_snapshot(client, pg):
    for name, isin in (("SAP SE", "DE0007164600"), ("allianz SE", "DE0008404005"), ("Sold AG", "DE0007236101"), ("Unheld", "US0378331005"), ("Index only", "US5949181045")):
        seed(pg, name, isin=isin)
    hold(pg, "p1", "2026-01-31", ["DE0007164600", "DE0007236101"])
    hold(pg, "p1", "2026-02-28", ["DE0007164600"])  # Sold AG left the portfolio
    hold(pg, "p2", "2026-01-31", ["DE0008404005", "DE0007164600"])  # an older date is still this portfolio's newest
    hold(pg, "idx", "2026-02-28", ["US5949181045"], kind="index")
    assert [c["name"] for c in client.get("/api/argus/held-companies").json()] == ["allianz SE", "SAP SE"]


def test_a_holding_names_its_company_through_its_security(client, pg):
    seed(pg, "By universe id", universe="LIST_7")
    store = PostgresPortfolioStore(pg)
    store.save_company(CompanyRef(company_id="list_7", name="By universe id"))
    store.save_portfolio(Portfolio(portfolio_id="p1", name="P1"))
    store.save_security(SecurityRef(security_id="s7", name="s7", asset_class="equity", currency="EUR", company_id="list_7"))
    store.save_snapshot("p1", "2026-01-31", [Holding(
        portfolio_id="p1", security_id="s7", as_of_date="2026-01-31", quantity=1, price=1, market_value=1, fx_rate_to_eur=1, market_value_eur=1)])
    assert [c["name"] for c in client.get("/api/argus/held-companies").json()] == ["By universe id"]


def test_picked_companies_are_added_matched_and_each_once(client, fid, pg):
    seed(pg, "SAP SE", isin="DE0007164600")
    seed(pg, "Unheld", isin="US0378331005")
    hold(pg, "p1", "2026-01-31", ["DE0007164600"])
    [sap] = client.get("/api/argus/held-companies").json()
    client.patch(f"/api/argus/flows/{fid}", json={"companies_confirmed": True})
    for _ in range(2):
        r = client.post(f"/api/argus/flows/{fid}/companies", json={"company_ids": [sap["id"]]})
        assert r.status_code == 200, r.text
    flow = r.json()
    assert [(c["name"], c["entity_id"]) for c in flow["companies"]] == [("SAP SE", sap["id"])]
    assert (flow["started_from"], flow["companies_confirmed"], flow["rows"][0]["problem"]) == ("Portfolios", False, None)

    with Session(engine(pg)) as s:
        unheld = str(s.scalar(select(Company.id).where(Company.name == "Unheld")))
    r = client.post(f"/api/argus/flows/{fid}/companies", json={"company_ids": [unheld]})
    assert (r.status_code, r.json()["detail"]) == (400, "Pick companies that are in a portfolio.")


def test_a_whole_index_or_portfolio_is_added_at_once(client, fid, pg):
    for name, isin in (("SAP SE", "DE0007164600"), ("Allianz SE", "DE0008404005"), ("Index only", "US5949181045")):
        seed(pg, name, isin=isin)
    hold(pg, "p1", "2026-01-31", ["DE0007164600", "DE0008404005"])
    hold(pg, "p1", "2026-02-28", ["DE0007164600"])
    hold(pg, "idx", "2026-02-28", ["DE0008404005", "US5949181045"], kind="index")
    hold(pg, "dax", "2026-02-28", ["DE0007164600"])
    PostgresPortfolioStore(pg).save_portfolio(Portfolio(portfolio_id="dax", name="DAX", tags=["source:DAX.xlsx"]))
    lists = client.get("/api/argus/company-lists").json()
    assert {(x["kind"], x["id"], x["companies"]) for x in lists} == {
        ("portfolio", "portfolio:p1", 1), ("index", "index:idx", 2), ("index", "portfolio:dax", 1)}
    flow = client.post(f"/api/argus/flows/{fid}/companies", json={"list_id": "index:idx"}).json()
    assert [c["name"] for c in flow["companies"]] == ["Allianz SE", "Index only"]
    flow = client.post(f"/api/argus/flows/{fid}/companies", json={"list_id": "portfolio:p1"}).json()
    assert [c["name"] for c in flow["companies"]] == ["Allianz SE", "Index only", "SAP SE"]
    assert client.post(f"/api/argus/flows/{fid}/companies", json={"list_id": "portfolio:none"}).status_code == 400


def test_the_confirmed_list_is_confirmed_again_after_a_change(client, fid):
    flow = upload(client, fid, CSV)
    patch = lambda v: client.patch(f"/api/argus/flows/{fid}", json={"companies_confirmed": v}).json()["companies_confirmed"]  # noqa: E731
    assert flow["companies_confirmed"] is False
    assert patch(True) is True
    gone = flow["companies"][3]["company_id"]
    assert client.delete(f"/api/argus/flows/{fid}/companies/{gone}").json()["companies_confirmed"] is False
    assert patch(True) is True
    assert upload(client, fid, "name\nBeta\n")["companies_confirmed"] is False
