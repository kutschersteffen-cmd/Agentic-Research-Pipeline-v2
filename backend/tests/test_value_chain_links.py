"""Value-chain links of companies on Fixture V (spec 2026-10-27-value-chain-links-overlays-design)."""

import asyncio
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from arp.api.main import app
from arp.cli import app as cli_app
from arp.db.models import Company
from arp.db.session import transaction
from arp.platform.llm.base import LLMUsage
from arp.research.indirect_exposure.factory import load_model, sectors
from arp.research.value_chain.build import build_full
from arp.research.value_chain.links import LinkError, classify_unlinked, company_source, new_rule, validate_rule
from arp.research.value_chain.model import load_value_chain
from arp.schemas.common import CompanyRef
from arp.schemas.portfolio import Holding, Portfolio, SecurityRef
from arp.storage.postgres_portfolio_store import PostgresPortfolioStore
from tests.icio_sectors import icio_sectors as S
from tests.io_tier_fixture import write_fixture_v

COPPER, NICKEL = "Mining of copper ores and concentrates", "Mining of nickel ores and concentrates"
MACHINERY = "Manufacture of electrical machinery and apparatus n.e.c."
runner = CliRunner()


def _store(pg) -> PostgresPortfolioStore:
    """Store S of the spec's Acceptance."""
    store = PostgresPortfolioStore(pg)
    # ISIC 27 links through NACE 27 to MACHINERY, the one sector the old ICIO code C27 had in Fixture V
    for cid, country, code in [("cm", "CN", "27"), ("sx", "CN", "27"), ("nx", "DE", None), ("us", "US", "27"), ("dz", "DE", None)]:
        store.save_company(CompanyRef(company_id=cid, name=cid.upper(), country=country, isic_code=code))
    for cid in ("cm", "sx", "nx"):
        store.save_security(SecurityRef(security_id=f"s_{cid}", name=f"Sec {cid}", asset_class="equity", currency="EUR", company_id=cid))
    store.save_security(SecurityRef(security_id="s_cash", name="Cash", asset_class="cash", currency="EUR"))
    store.save_portfolio(Portfolio(portfolio_id="P", name="P"))

    def holdings(date, values):
        return [Holding(holder_id="P", security_id=s, as_of_date=date, market_value=v, market_value_eur=v) for s, v in values.items()]

    store.save_snapshot("P", "2026-09-30", holdings("2026-09-30", {"s_cm": 4e5, "s_sx": 3e5, "s_nx": 2e5, "s_cash": 1e5}))
    store.save_snapshot("P", "2026-06-30", holdings("2026-06-30", {"s_cm": 1e6}))
    return store


@pytest.fixture
def env(tmp_path, monkeypatch, pg):
    out = tmp_path / "vc"
    res = runner.invoke(cli_app, ["io", "build-full", str(write_fixture_v(tmp_path / "src")), "--out", str(out)])
    assert res.exit_code == 0, res.output
    monkeypatch.setenv("ARP_VALUE_CHAIN_DIR", str(out))
    store = _store(pg)
    monkeypatch.setattr("arp.cli._shared._portfolio_store", lambda: store)
    return store


@pytest.fixture(scope="module")
def vc(tmp_path_factory):
    root = tmp_path_factory.mktemp("vc")
    build_full(write_fixture_v(root / "src"), root / "out")
    return load_value_chain(root / "out")


def test_lookup_caches_go_with_their_build(env):
    import gc
    import json
    import os
    import weakref
    from pathlib import Path

    from arp.research.value_chain import links
    from arp.research.value_chain.model import ValueChain

    folder = Path(os.environ["ARP_VALUE_CHAIN_DIR"])
    vc = ValueChain(folder, json.loads((folder / "manifest.json").read_text()))
    assert ("CN", MACHINERY) in links._node_at(vc)
    gone = weakref.ref(vc)
    del vc
    gc.collect()
    assert gone() is None  # no cache keeps an old build (and its L) alive


@pytest.mark.parametrize(("body", "detail"), [
    ({"kind": "split", "parts": []}, "1 to 20 parts"),
    ({"kind": "split", "parts": [{"sectors": [MACHINERY], "share": 0.5}] * 2}, f"duplicate sector '{MACHINERY}'"),
    ({"kind": "split", "parts": [{"sectors": [MACHINERY], "share": 0}, {"sectors": S("B07"), "share": 1}]}, "share must be > 0"),
    ({"kind": "split", "parts": [{"sectors": [MACHINERY], "share": 0.5}, {"sectors": S("B07"), "share": 0.4}]}, "shares must sum to 1"),
    ({"kind": "split", "parts": [{"sectors": ["ZZ"], "share": 1}]}, "unknown sector 'ZZ'"),
    ({"kind": "nodes", "parts": [{"region": "DE", "sector": NICKEL, "share": 1}]}, f"unknown node 'DE · {NICKEL}'"),
    ({"kind": "split", "parts": [{"sectors": [s], "share": 1 / 21} for s in sectors()[:21]]}, "1 to 20 parts"),  # AC-64
    ({"kind": "split", "parts": [{"sectors": [MACHINERY], "share": True}]}, "each part needs sectors and a numeric share"),
    ({"kind": "split", "parts": [{"code": "C27", "share": 1}]}, "each part needs sectors and a numeric share"),
    ({"kind": "split", "parts": [{"sectors": ["Not a sector"], "share": 1}]}, "unknown sector 'Not a sector'"),  # AC-23
    ({"kind": "split", "parts": [{"sectors": [], "share": 1}]}, "sectors must not be empty"),  # AC-24
    ({"kind": "split", "parts": [{"sectors": ["Copper production"], "share": 0.5}] * 2}, "duplicate sector 'Copper production'"),  # AC-25
    ({"kind": "split", "parts": [{"sectors": ["Copper production"] * 2, "share": 1}]}, "duplicate sector 'Copper production'"),  # AC-63
    ({"kind": "split", "parts": [{"icio_code": "B07", "share": 1}]}, "each part needs sectors and a numeric share"),  # AC-26
    ({"kind": "split", "parts": [{"sectors": "Copper production", "share": 1}]}, "each part needs sectors and a numeric share"),
    ({"kind": "split", "parts": [{"sectors": ["Copper production"], "share": 0}, {"sectors": [MACHINERY], "share": 1}]},
     "share must be > 0"),  # AC-65
    ({"kind": "split", "parts": [{"sectors": ["Copper production"], "share": 0.5}]}, "shares must sum to 1"),  # AC-66
    ({"kind": "nodes", "parts": [{"region": "DE", "share": 1}]}, "each part needs region, sector and a numeric share"),
])
def test_validation(vc, body, detail):  # AC-8
    with pytest.raises(LinkError) as e:
        validate_rule(vc, body["kind"], body["parts"], company=True)
    assert str(e.value) == detail


def test_a_split_is_for_companies_only(vc):
    with pytest.raises(LinkError, match="split is for companies only"):
        validate_rule(vc, "split", [{"sectors": [MACHINERY], "share": 1}], company=False)


def test_twenty_parts_is_the_limit(vc):
    parts = [{"sectors": [n], "share": 0.05} for n in sectors()[:20]]
    assert validate_rule(vc, "split", parts, company=True) == parts


def test_csv_import(env, tmp_path):  # AC-32
    path = tmp_path / "splits.csv"
    path.write_text(f"company_id,sector,share\nsx,{MACHINERY},0.5\nsx,{COPPER},0.5\ndz,{MACHINERY},0.7\nzz,{MACHINERY},1\n")
    res = runner.invoke(cli_app, ["io", "links", "import", str(path)])
    assert res.exit_code == 1
    assert res.stdout == "linked: 1, rejected: 2\n"
    assert res.stderr.splitlines() == ["dz: shares must sum to 1", "zz: unknown company 'zz'"]
    assert env.get_link_rule("company:sx").kind == "split" and env.get_link_rule("company:dz") is None


@pytest.mark.parametrize(("rows", "parts"), [
    (["c3,Copper production,1"], [{"sectors": ["Copper production"], "share": 1.0}]),  # AC-45
    (["c3,Copper production,0.5", "c3,Cultivation of wheat,0.5"],
     [{"sectors": ["Copper production"], "share": 0.5}, {"sectors": ["Cultivation of wheat"], "share": 0.5}]),  # AC-67
])
def test_csv_import_one_part_per_row(env, tmp_path, rows, parts):
    env.save_company(CompanyRef(company_id="c3", name="C3"))
    path = tmp_path / "splits.csv"
    path.write_text("\n".join(["company_id,sector,share", *rows]) + "\n")
    res = runner.invoke(cli_app, ["io", "links", "import", str(path)])
    assert res.exit_code == 0, res.output
    rule = env.get_link_rule("company:c3")
    assert (rule.kind, rule.parts) == ("split", parts)


def test_csv_import_old_header(env, tmp_path):  # AC-46
    path = tmp_path / "splits.csv"
    path.write_text("company_id,icio_code,share\nsx,C27,1\n")
    res = runner.invoke(cli_app, ["io", "links", "import", str(path)])
    assert (res.exit_code, res.stderr) == (1, "header must be company_id,sector,share\n")


class _StubLLM:
    def __init__(self, code):
        self.code, self.calls = code, []

    async def complete_structured(self, *, system, prompt, output_model, **kwargs):
        self.calls.append(prompt)
        return output_model(sector=self.code, rationale="stub"), LLMUsage()


@pytest.mark.parametrize(("args", "detail"), [
    (["--portfolio", "ZZ"], "unknown portfolio 'ZZ'"),
    (["--portfolio", "P", "--as-of", "2026-01-01"], "no holdings for 'P' on or before 2026-01-01"),
])
def test_classify_command_refuses_what_it_cannot_read(env, args, detail):
    res = runner.invoke(cli_app, ["io", "links", "classify", *args])
    assert (res.exit_code, res.stderr.strip()) == (1, detail)


def test_classify_unlinked(env, pg, monkeypatch):  # AC-33, AC-34, AC-34b, AC-35
    import os

    store = env
    model = load_model(os.environ["ARP_VALUE_CHAIN_DIR"])
    none = _StubLLM(None)
    assert asyncio.run(classify_unlinked(store, "P", "2026-09-30", model, none)) == (0, 1)
    assert store.get_link_rule("company:nx") is None
    llm = _StubLLM(MACHINERY)
    assert asyncio.run(classify_unlinked(store, "P", "2026-09-30", model, llm)) == (1, 0)
    assert len(llm.calls) == 1 and "Company: NX" in llm.calls[0]
    nx = store.get_link_rule("company:nx")
    assert (nx.kind, nx.parts, nx.set_by) == ("llm", [{"sectors": [MACHINERY], "share": 1.0}], "llm")
    store.save_link_rule("company:nx", new_rule("nodes", [{"region": "WA", "sector": COPPER, "share": 1.0}], "t"))
    again = _StubLLM(MACHINERY)
    assert asyncio.run(classify_unlinked(store, "P", "2026-09-30", model, again)) == (0, 0) and again.calls == []

    # a second portfolio Q holds two unlinked companies; classifying P never reaches them
    store.save_company(CompanyRef(company_id="zx", name="ZX", country="DE"))
    for cid in ("dz", "zx"):
        store.save_security(SecurityRef(security_id=f"s_{cid}", name=cid, asset_class="equity", currency="EUR", company_id=cid))
    store.save_portfolio(Portfolio(portfolio_id="Q", name="Q"))
    store.save_snapshot("Q", "2026-09-30", [Holding(holder_id="Q", security_id=s, as_of_date="2026-09-30", market_value=1, market_value_eur=1)
                                            for s in ("s_dz", "s_zx")])
    assert asyncio.run(classify_unlinked(store, "P", "2026-09-30", model, _StubLLM(None))) == (0, 0)
    assert asyncio.run(classify_unlinked(store, "Q", "2026-09-30", model, _StubLLM(None))) == (0, 2)
    assert asyncio.run(classify_unlinked(store, "Q", "2026-09-30", model, _StubLLM(MACHINERY))) == (2, 0)

    with transaction(pg) as session:
        session.get(Company, UUID(store.get_company("cm").company_id)).isic_code = None
    assert asyncio.run(classify_unlinked(store, "P", "2026-09-30", model, _StubLLM(COPPER))) == (1, 0)
    cm = CompanyRef(company_id="cm", name="CM", country="CN", isic_code="27")
    assert company_source(cm, store.get_link_rule("company:cm")) == "nace"  # the company's own code goes before the llm rule


def test_esg_template_has_revenue_after_evic():  # AC-36
    header = TestClient(app).get("/api/portfolio/esg/template").text.splitlines()[0].split(",")
    assert header[header.index("climate_evic_eur_m") + 1] == "climate_revenue_eur_m"


@pytest.mark.parametrize(("isic_code", "source"), [("07", "nace"), ("C26", "none")])  # AC-32, AC-33
def test_company_source_of_isic_codes(isic_code, source):
    assert company_source(CompanyRef(company_id="x", name="X", isic_code=isic_code), None) == source


def test_company_source_of_isic_division_without_sectors():  # "00" maps no sector: the LLM is asked instead
    assert company_source(CompanyRef(company_id="x", name="X", isic_code="00"), None) == "none"
