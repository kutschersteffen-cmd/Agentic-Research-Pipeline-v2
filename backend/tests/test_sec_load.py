"""`arp db companies load-sec`: SEC company facts on the company page (spec sec-company-data, slice 3)."""

from __future__ import annotations

import copy
import csv
import json
from datetime import date
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from typer.testing import CliRunner

from arp.api.main import app
from arp.cli.db import db_app
from arp.db import models as m
from arp.db.session import transaction
from arp.domains.data_hub.public import sec_load, sec_run
from arp.domains.transition.public import ratings
from arp.normalise.usd import average_rate, closing_rate
from arp.platform import sec_client
from arp.standins import StandInSec

URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{:010d}.json"
TAGS = {"revenue": "Revenues", "contract": "RevenueFromContractWithCustomerExcludingAssessedTax", "nii": "InterestIncomeExpenseNet",
        "capex": "PaymentsToAcquirePropertyPlantAndEquipment", "rnd": "ResearchAndDevelopmentExpense", "op": "OperatingIncomeLoss",
        "net": "NetIncomeLoss", "cash": "NetCashProvidedByUsedInOperatingActivities"}  # fmt: skip


def _constituent(number, name, fin, **kw):
    return {"isin": f"US000000000{number}", "name": name, "country": "United States", "sector": "Financials", "industry": "Insurance", "nace21": None,
            "sec_cik": f"{number:010d}", "ticker": None, "live_company_id": None, "fin": {"fin_tier": "tier2_sec_xbrl", "history": [], **fin}} | kw  # fmt: skip


DATASET = {
    "generated_at": "2026-12-05T08:24:49Z",
    "msci_world": {"constituents": [
        _constituent(1, "Alpha", {"fy": 2025, "rev_m": 2436, "rnd_m": 50, "net_debt_m": 700, "history": [{"fy": 2023, "rev_m": 1484}]},
                     live_company_id="ESEF:A"),
        _constituent(2, "Beta", {"fy": 2025, "rev_m": 9000}),
        _constituent(3, "Gamma", {"fy": 2025, "rev_m": 10}, sec_cik=None),
    ]},
    "companies": [{"company_id": "ESEF:A", "totals": {"period_end": "2025-12-31"}, "breakdowns": [
        {"metric": "revenue", "axis_kind": "segment", "items": [{"name": "Life", "value_usd": 60_000_000}, {"name": "Home", "value_usd": 40_000_000}]}]}],
}  # fmt: skip


def _sec(values, currency="USD", filed="2026-02-20"):
    """Company facts of 10-Ks: {(name, end of the year): USD million}."""
    concepts: dict = {"Assets": {"units": {currency: [{"end": "2025-12-31", "val": 5e9, "form": "10-K", "filed": filed, "accn": "0000000001-26-000001"}]}}}
    for (name, end), value in values.items():
        start = f"{int(end[:4]) - 1}{end[4:]}"
        rows = concepts.setdefault(TAGS[name], {"units": {currency: []}})["units"][currency]
        rows.append({"start": start, "end": end, "val": value * 1e6, "form": "10-K", "filed": filed, "accn": "0000000001-26-000001"})
    return {"body": {"cik": 1, "entityName": "x", "facts": {"us-gaap": concepts}}}


ALPHA = {("revenue", "2025-12-31"): 77084, ("contract", "2023-12-31"): 1600, ("nii", "2023-12-31"): 6900}


class Desk:
    def __init__(self, folder):
        self.folder, self.api = folder, TestClient(app)

    def run(self, *args, code=0):
        result = CliRunner().invoke(db_app, ["companies", *args])
        assert result.exit_code == code, result.output
        return result.output

    def import_(self, data=DATASET):
        (self.folder / "d.json").write_text(json.dumps(data))
        self.run("import-strata", "--dataset", str(self.folder / "d.json"))

    def sec(self, **answers):
        (self.folder / "sec.json").write_text(json.dumps({URL.format({"alpha": 1, "beta": 2}[k]): v for k, v in answers.items()}))

    def dry_run(self):
        out = self.run("load-sec", "--dry-run", str(self.folder / "out.csv"))
        with (self.folder / "out.csv").open() as fh:
            return out, {(r[0], r[2], r[3]): r[4:] for r in csv.reader(fh)}

    def tab(self, tab, company=1):
        r = self.api.get(f"/api/companies/ISIN:US000000000{company}/ledger", params={"tab": tab})
        assert r.status_code == 200, r.text
        return r.json()["content"]

    def shown(self, metric="revenue", company=1):
        tab = self.tab("trends" if metric in ("revenue", "capex", "rnd") else "finances", company)
        return {year: (row["value"], row["source_label"].split(" · ")[0]) for year, row in zip(tab["years"], tab["series"][metric], strict=True) if row}


@pytest.fixture
def desk(pg, tmp_path):
    sec_client.use_stand_in(StandInSec(tmp_path))
    desk = Desk(tmp_path)
    desk.import_()
    desk.sec(alpha=_sec(ALPHA))
    yield desk
    sec_client.use_stand_in(None)


def test_a_dry_run_lists_the_changes_and_stores_nothing(desk):  # AC-29, AC-30
    out, rows = desk.dry_run()
    assert rows["Alpha", "revenue", "2025"] == ["2436", "77084", "3064.4", "found"]
    assert rows["Alpha", "revenue", "2023"] == ["1484", "", "", "contradictory"]
    assert not [k for k in rows if k[0] in ("Beta", "Gamma")]
    assert "2 companies, 3 figures would change, 0 failed" in out
    assert desk.shown() == {2023: (1484, "SEC XBRL filings"), 2025: (2436, "SEC XBRL filings")}


def test_a_load_replaces_the_imported_totals_everywhere(desk):  # AC-31, AC-32, AC-33, AC-36, AC-37, AC-38
    before = desk.tab("segments"), desk.shown("net_debt")
    desk.run("load-sec")
    assert desk.shown() == {2025: (77084, "SEC company facts")}
    assert desk.shown("rnd") == {2025: (50, "SEC XBRL filings")}
    assert desk.shown(company=3) == {2025: (10, "SEC XBRL filings")}
    after = desk.tab("segments"), desk.shown("net_debt")
    names = lambda tab: [(i["name"], i["value"]) for a in tab["axes"] for i in a["items"]]  # noqa: E731
    assert (names(after[0]), after[1]) == (names(before[0]), before[1]) and names(after[0])
    rows = desk.api.get("/api/company-list").json()["rows"]
    assert [(r["name"], r["revenue"]["value"]) for r in rows] == [("Alpha", 77084), ("Beta", 9000), ("Gamma", 10)]


def test_a_second_load_without_news_stores_nothing(desk, pg):  # AC-35
    desk.sec(alpha=_sec(ALPHA), beta=_sec({("revenue", "2025-12-31"): 9100}))

    def counts():
        with transaction(pg) as s:
            return (s.scalar(select(func.count()).select_from(m.FieldObservation)),
                    s.scalar(select(func.count()).select_from(m.CompanyFact).where(m.CompanyFact.valid_to.is_(None))))

    desk.run("load-sec")
    first = counts()
    assert "0 figures changed" in desk.run("load-sec")
    assert counts() == first


def test_a_figure_that_turns_unclear_or_unreported_disappears(desk):  # AC-34
    desk.sec(alpha=_sec({("revenue", "2025-12-31"): 77084, ("revenue", "2023-12-31"): 1500, ("rnd", "2025-12-31"): 60}))
    desk.run("load-sec")
    assert desk.shown()[2023] == (1500, "SEC company facts") and desk.shown("rnd")[2025][0] == 60
    desk.sec(alpha=_sec(ALPHA))
    desk.run("load-sec")
    assert set(desk.shown()) == {2025} and desk.shown("rnd") == {}


def test_a_closed_figure_comes_back(desk):  # AC-60
    both = {("contract", "2025-12-31"): 1600, ("nii", "2025-12-31"): 6900}
    for values, shown in ((ALPHA, {2025: 77084}), (both, {}), (ALPHA, {2025: 77084})):
        desk.sec(alpha=_sec(values))
        desk.run("load-sec")
        assert {y: v for y, (v, _) in desk.shown().items()} == shown


def test_a_restated_figure_replaces_the_loaded_one(desk):
    desk.run("load-sec")
    desk.sec(alpha=_sec(ALPHA | {("revenue", "2025-12-31"): 77000}, filed="2026-05-01"))
    desk.run("load-sec")
    assert desk.shown() == {2025: (77000, "SEC company facts")}


def test_another_currency_is_converted(desk, pg):  # an amount at the year's average rate, a balance at its closing rate
    desk.sec(alpha=_sec(ALPHA, currency="EUR"))
    desk.run("load-sec")
    average, closing = average_rate("EUR", date(2024, 12, 31), date(2025, 12, 31)), closing_rate("EUR", date(2025, 12, 31))
    assert desk.shown() == {2025: (round(77084 * average.rate, 4), "SEC company facts")}
    with transaction(pg) as s:
        stored = {o.field_id.rsplit(":")[-1]: o for o in s.scalars(select(m.FieldObservation).where(m.FieldObservation.fx_rate.is_not(None)))}
        assert {k: (o.value, o.unit, o.fx_rate_ref) for k, o in stored.items()} == {
            "revenue": (round(77084 * average.rate, 4), "USD million", "ecb:EUR->USD:average:2025-01..2025-12"),
            "total_assets": (round(5000 * closing.rate, 4), "USD million", "ecb:EUR->USD:close:2025-12-31")}
    assert "0 figures changed" in desk.run("load-sec")


def test_wrong_years_are_told_in_the_currency_of_the_report(desk):  # Toyota: the import converts every year at one rate, 0.8 here
    def imported(**old):
        data = copy.deepcopy(DATASET) | {"generated_at": "2026-12-20T08:00:00Z", "companies": []}
        data["msci_world"]["constituents"] = [_constituent(2, "Beta", {
            "fy": 2025, "rev_m": 160, "capex_m": 24, "net_debt_m": 40, "history": [{"fy": 2024, "rev_m": 128, "capex_m": 16}, old]})]
        desk.import_(data)

    imported(fy=2022, rev_m=79)
    desk.sec(beta=_sec({("revenue", "2026-03-31"): 200, ("revenue", "2025-03-31"): 160, ("capex", "2026-03-31"): 30, ("capex", "2025-03-31"): 20}, currency="JPY"))
    _, rows = desk.dry_run()
    assert rows["Beta", "net_debt", "2025"] == ["40", "", "", "wrong_year"]
    assert rows["Beta", "capex", "2024"] == ["16", "", "", "wrong_year"] and ("Beta", "revenue", "2022") not in rows


def test_a_period_without_a_rate_keeps_what_is_shown(desk):
    desk.sec(alpha=_sec({("revenue", "2025-12-31"): 500}, currency="CLP"))
    out = desk.run("load-sec")
    assert "Alpha: loaded: no CLP exchange rate for 2025-12-31 (see arp/normalise/usd.py)" in out
    assert desk.shown()[2025][0] == 2436


def test_the_report_names_each_company_and_its_gaps(desk):
    desk.run("load-sec", "--report", str(desk.folder / "report.csv"))
    with (desk.folder / "report.csv").open() as fh:
        alpha, beta = csv.DictReader(fh)
    assert (alpha["status"], alpha["newest_year"], alpha["currency"], alpha["changed"], alpha["gaps"]) == ("loaded", "2025", "USD", "3", "revenue 2023 contradictory")
    assert (beta["company"], beta["status"]) == ("Beta", "no_figures")


def test_a_refused_run_stops_at_once_and_says_why(desk):
    desk.sec(alpha={"status": 403}, beta=_sec({("revenue", "2025-12-31"): 9100}))
    out = desk.run("load-sec", "--report", str(desk.folder / "report.csv"), code=1)
    assert "stopped after 0 of 2 companies: SEC refused the request. Set ARP_EDGAR_USER_AGENT" in out
    assert desk.shown(company=2)[2025][0] == 9000


def test_a_company_that_waits_for_its_second_try_is_in_the_report_of_a_refused_run():
    def fetch(cik):
        raise {"a": sec_client.SecUnavailable, "b": sec_client.SecRefused}[cik]

    run = sec_run.run([sec_load.Company(uuid4(), name, name) for name in ("a", "b")], fetch, None, store=True)
    assert (next(run).company.name, "failed") == ("a", "failed")
    with pytest.raises(sec_client.SecRefused):
        next(run)


def test_a_refusal_during_the_second_tries_reports_every_company_that_still_waits():
    asked = []

    def fetch(cik):
        asked.append(cik)
        raise sec_client.SecUnavailable if len(asked) <= 2 else sec_client.SecRefused

    run = sec_run.run([sec_load.Company(uuid4(), name, name) for name in ("a", "b")], fetch, None, store=True)
    assert [next(run).company.name for _ in range(2)] == ["a", "b"]
    with pytest.raises(sec_client.SecRefused):
        next(run)


def test_an_odd_answer_costs_only_that_company(desk):
    desk.sec(alpha={"body": {"cik": 1, "facts": {"us-gaap": {"Assets": {"units": {"USD": [{"form": "10-K"}]}}}}}}, beta=_sec({("revenue", "2025-12-31"): 9100}))
    assert "Alpha: failed: KeyError" in desk.run("load-sec", code=1)
    assert desk.shown(company=2)[2025][0] == 9100


def test_a_failed_company_is_tried_again_at_the_end():
    companies = [sec_load.Company(uuid4(), name, name) for name in ("a", "b")]
    asked = []

    def fetch(cik):
        asked.append(cik)
        if asked == ["a"]:
            raise sec_client.SecUnavailable
        return {}

    outcomes = list(sec_run.run(companies, fetch, None, store=True))
    assert asked == ["a", "b", "a"] and [(o.company.name, o.status) for o in outcomes] == [("b", "no_figures"), ("a", "no_figures")]


def test_one_failure_does_not_stop_the_others(desk):  # AC-40
    desk.sec(alpha={"status": 503}, beta=_sec({("revenue", "2025-12-31"): 9100}))
    out = desk.run("load-sec", code=1)
    assert "Alpha: failed: " in out and "1 failed" in out
    assert (desk.shown()[2025][0], desk.shown(company=2)[2025][0]) == (2436, 9100)


def test_only_the_named_companies(desk):
    desk.sec(alpha=_sec(ALPHA), beta=_sec({("revenue", "2025-12-31"): 9100}))
    assert "1 companies" in desk.run("load-sec", "--company", "ISIN:US0000000002")
    assert (desk.shown()[2025][0], desk.shown(company=2)[2025][0]) == (2436, 9100)
    assert "unknown company ISIN:X" in desk.run("load-sec", "--company", "ISIN:X", code=1)


def test_the_largest_segment_is_a_share_of_its_own_year(desk):  # AC-41
    desk.sec(alpha=_sec({("revenue", "2025-12-28"): 100, ("revenue", "2026-12-27"): 110}))
    desk.run("load-sec")
    alpha = desk.api.get("/api/company-list", params={"q": "Alpha"}).json()["rows"][0]
    assert (alpha["revenue"]["value"], alpha["revenue"]["fy"], alpha["top_segment"]) == (110, 2026, {"name": "Life", "share_pct": 60.0})


def test_a_new_import_does_not_hide_the_sec_figure(desk):  # AC-54
    desk.run("load-sec")
    data = copy.deepcopy(DATASET) | {"generated_at": "2026-12-20T08:00:00Z"}
    data["msci_world"]["constituents"][0]["fin"]["rev_m"] = 2500
    desk.import_(data)
    assert desk.shown()[2025] == (77084, "SEC company facts")
    assert desk.api.get("/api/company-list").json()["rows"][0]["revenue"]["value"] == 77084


def test_a_rating_on_an_imported_figure_is_named(desk):  # AC-55
    rule = {"field_id": "prov:strata_sec_xbrl:revenue", "weight": 1, "missing_policy": "reweight", "rule": {"type": "rank", "better": "higher"}}
    theme = {"id": "T", "name": "T", "weight": 100, "combine": "weighted", "metrics": [rule]}
    ratings.create({"name": "Size", "definition": {"pillars": [{"id": "P", "name": "P", "weight": 100, "combine": "weighted", "themes": [theme]}]}}, "ann")
    out, _ = desk.dry_run()
    assert "Rating Size uses revenue from the imported dataset; switch it to SEC company facts" in out
    assert "Rating" not in desk.run("load-sec", "--company", "ISIN:US0000000002")


def test_years_the_import_dates_wrongly_are_closed(desk):  # AC-59: the year to 2026-02-01 is imported as 2025
    data = copy.deepcopy(DATASET) | {"generated_at": "2026-12-20T08:00:00Z", "companies": []}
    data["msci_world"]["constituents"] = [_constituent(2, "Beta", {
        "fy": 2025, "rev_m": 164683.4, "capex_m": 3679, "op_m": 20000, "net_debt_m": 48008, "history": [{"fy": 2024, "rev_m": 159514, "capex_m": 3485}]})]
    desk.import_(data)
    desk.sec(beta=_sec({("revenue", "2026-02-01"): 164683.43, ("revenue", "2025-02-02"): 159514, ("capex", "2026-02-01"): 3679, ("capex", "2025-02-02"): 3485}))
    _, rows = desk.dry_run()
    assert rows["Beta", "net_debt", "2025"] == ["48008", "", "", "wrong_year"] and rows["Beta", "revenue", "2025"][:2] == ["164683.4", "159514"]
    desk.run("load-sec")
    assert {y: v for y, (v, _) in desk.shown(company=2).items()} == {2025: 159514, 2026: 164683.43}
    assert desk.shown("net_debt", 2) == {} and desk.shown("operating_income", 2) == {}


def test_a_wrong_year_is_told_by_years_that_are_no_longer_loaded(desk):  # SEC's newest five are 2022 to 2026
    data = copy.deepcopy(DATASET) | {"generated_at": "2026-12-20T08:00:00Z", "companies": []}
    data["msci_world"]["constituents"] = [_constituent(2, "Beta", {
        "fy": 2025, "rev_m": 150, "history": [{"fy": 2021, "rev_m": 110, "capex_m": 7}]})]
    desk.import_(data)
    desk.sec(beta=_sec({("revenue", f"{year}-12-31"): 100 + 10 * (year - 2020) for year in range(2021, 2027)}
                       | {("capex", "2021-12-31"): 9, ("capex", "2022-12-31"): 7}))
    _, rows = desk.dry_run()
    assert ("Beta", "revenue", "2022") in rows and not [key for key in rows if key[2] == "2021"]


def test_two_zeros_do_not_make_a_wrong_year(desk):  # American Electric Power 2021
    data = copy.deepcopy(DATASET) | {"generated_at": "2026-12-20T08:00:00Z", "companies": []}
    data["msci_world"]["constituents"] = [_constituent(2, "Beta", {"fy": 2024, "rev_m": 150, "capex_m": 0, "history": []})]
    desk.import_(data)
    desk.sec(beta=_sec({("revenue", "2025-12-31"): 160, ("capex", "2025-12-31"): 0}))
    _, rows = desk.dry_run()
    assert ("Beta", "revenue", "2025") in rows and not [key for key in rows if key[2] == "2024"]


def _statements(balances, flows):
    """Company facts of 10-Ks by tag: {year: USD million} at its end, and for the year."""
    def rows(by_year, starts):
        return [{"end": f"{y}-12-31", "val": v * 1e6, "form": "10-K", "filed": f"{y + 1}-02-20", "accn": f"0000000001-{y - 1999}-000001"}
                | ({"start": f"{y}-01-01"} if starts else {}) for y, v in by_year.items()]  # fmt: skip

    tags = {t: {"units": {"USD": rows(v, starts)}} for some, starts in ((balances, False), (flows, True)) for t, v in some.items()}
    return {"body": {"cik": 1, "entityName": "x", "facts": {"us-gaap": tags}}}


BASE = (
    {"StockholdersEquity": {2025: 500, 2024: 400}, "Assets": {2025: 1100, 2024: 900}, "Liabilities": {2025: 600}, "AssetsCurrent": {2025: 300},
     "LiabilitiesCurrent": {2025: 200}, "CashAndCashEquivalentsAtCarryingValue": {2025: 150, 2024: 100}, "LongTermDebtNoncurrent": {2025: 230, 2024: 350},
     "LongTermDebtCurrent": {2025: 20}},
    {"Revenues": {2025: 1000, 2024: 900}, "GrossProfit": {2025: 400}, "OperatingIncomeLoss": {2025: 150}, "DepreciationDepletionAndAmortization": {2025: 50},
     "NetIncomeLoss": {2025: 90}, "IncomeTaxExpenseBenefit": {2025: 30}, "InterestExpense": {2025: 30}, "ResearchAndDevelopmentExpense": {2025: 60},
     "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest": {2025: 120}, "PaymentsOfDividends": {2025: 27},
     "NetCashProvidedByUsedInOperatingActivities": {2025: 115}, "PaymentsToAcquirePropertyPlantAndEquipment": {2025: 70}},
)  # fmt: skip


def _figure(desk, metric):
    ref = next(r["id"] for r in desk.api.get("/api/company-list").json()["rows"] if r["name"] == "Alpha")
    res = desk.api.post("/api/semantic/query/companies", json={"columns": [{"metric": metric}], "company_ids": [ref]})
    assert res.status_code == 200, res.text
    out = res.json()
    return (out["rows"][0][out["columns"][0]["key"]] if out["rows"] else None), out


def test_every_key_figure_follows_from_a_loaded_filing(desk):  # spec key-figures, AC-1, AC-2
    desk.sec(alpha=_statements(*BASE))
    desk.run("load-sec")
    want = {"gross_margin": 40, "ebitda": 200, "ebitda_margin": 20, "ebit_margin": 15, "net_margin": 9, "fcf_margin": 4.5, "rnd_ratio": 6, "capex_ratio": 7,
            "tax_rate": 25, "roe": 20, "roa": 9, "roic": 15, "debt_to_equity": 50, "equity_ratio": 45.45, "leverage": 0.5, "interest_cover": 5,
            "current_ratio": 1.5, "cash_conversion": 50, "payout_ratio": 30, "asset_turnover": 1}  # fmt: skip
    assert {m: _figure(desk, m)[0] for m in want} == {m: pytest.approx(v, abs=0.01) for m, v in want.items()}
    listed = {m["field_id"]: m for m in desk.api.get("/api/semantic/metrics").json() if m["source_kind"] == "formula"}
    assert listed.keys() == want.keys() and listed["roe"]["formula"] == "Return on equity = Net income / average(Equity)"


def test_net_debt_from_the_filing_replaces_the_imported_one(desk):  # spec key-figures, AC-20, AC-21
    desk.sec(alpha=_statements(BASE[0] | {"MarketableSecuritiesCurrent": {2025: 120}}, BASE[1]))
    assert desk.dry_run()[1]["Alpha", "net_debt", "2025"][:2] == ["700", "-20"]
    assert desk.shown("net_debt") == {2025: (700, "SEC XBRL filings")}
    desk.run("load-sec")
    assert desk.shown("net_debt")[2025] == (-20, "SEC company facts")


def test_an_imported_net_debt_stays_where_the_filing_tags_no_debt(desk):  # spec key-figures, AC-22
    desk.sec(alpha=_statements({k: v for k, v in BASE[0].items() if "Debt" not in k}, BASE[1]))
    desk.run("load-sec")
    assert desk.shown("net_debt")[2025] == (700, "SEC XBRL filings")


def test_an_imported_operating_income_the_company_does_not_report_is_not_shown(desk):
    """The import puts the pre-tax profit there; without SEC company facts there is nothing to tell it by, and it stays."""
    from arp.domains.data_hub.semantic.facts import PostgresFactSource

    data = copy.deepcopy(DATASET) | {"generated_at": "2026-12-20T08:00:00Z", "companies": []}
    data["msci_world"]["constituents"] = [_constituent(1, "Alpha", {"fy": 2025, "rev_m": 2436, "op_m": 300}), _constituent(2, "Beta", {"fy": 2025, "rev_m": 9000, "op_m": 400})]
    desk.import_(data)
    desk.run("load-sec", "--company", "ISIN:US0000000001")

    def read():
        with transaction() as s:
            field = s.scalar(select(m.CompanyFact.field_id).where(m.CompanyFact.field_id.like("%operating_income")).limit(1))
        found = PostgresFactSource(store=object()).facts(None, [field], period_end="2025-12-31", as_of=None, include_citations=False, limit=10)
        return sorted(f.canonical_value or f.value for f in found)

    assert desk.shown("operating_income", 1) == {} and [v for v, _ in desk.shown("operating_income", 2).values()] == [400]
    assert read() == [400]
    with transaction() as s:  # the stored value is untouched
        assert s.scalar(select(func.count()).select_from(m.CompanyFact).where(m.CompanyFact.field_id.like("%operating_income"), m.CompanyFact.valid_to.is_(None))) == 2
    desk.sec(alpha=_sec({**ALPHA, ("op", "2025-12-31"): 350}))
    desk.run("load-sec", "--company", "ISIN:US0000000001")
    assert [v for v, _ in desk.shown("operating_income", 1).values()] == [350]


def test_an_imported_operating_income_from_before_the_loaded_sec_years_stays(desk):
    """SEC has the operating income of 2024, so the company reports one; its 2021 is only not loaded (Broadcom)."""
    past = {"fy": 2025, "rev_m": 2436, "history": [{"fy": 2021, "rev_m": 1000, "op_m": 210}, {"fy": 2024, "rev_m": 1100, "op_m": 240}]}
    data = copy.deepcopy(DATASET) | {"generated_at": "2026-12-20T08:00:00Z", "companies": []}
    data["msci_world"]["constituents"] = [_constituent(1, "Alpha", past), _constituent(2, "Beta", past)]
    desk.import_(data)
    earned = {("net", "2023-12-31"): 90, ("net", "2024-12-31"): 95}
    desk.sec(alpha=_sec({**ALPHA, **earned, ("op", "2024-12-31"): 230}), beta=_sec(earned))
    desk.run("load-sec")
    assert [v for v, _ in desk.shown("operating_income", 1).values()] == [210, 230] and desk.shown("operating_income", 2) == {}
