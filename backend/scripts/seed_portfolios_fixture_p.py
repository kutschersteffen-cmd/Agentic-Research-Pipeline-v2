"""Load Fixture P of spec portfolios-workspace into ARP_POSTGRES_DSN, for tests, evaluator runs and screenshots of the
Portfolios workspace without the demo pack. It EMPTIES these tables first (TRUNCATE ... CASCADE): holdings, securities,
security_resolutions, portfolios, portfolio_observations, portfolio_events, legacy_companies, companies; and deletes the
alert rules and the saved documents of the workspace. Never run it against a database whose data you want to keep.

Usage (from backend/):  python scripts/seed_portfolios_fixture_p.py --yes
"""

from __future__ import annotations

import json
import sys
import uuid

A, B, C = (str(uuid.UUID(int=i)) for i in (1, 2, 3))
TABLES = ("holdings", "securities", "security_resolutions", "portfolios", "portfolio_observations", "portfolio_events",
          "legacy_companies", "companies")  # fmt: skip
NAMESPACES = ("alert_rules", "portfolio_dashboards", "portfolio_rule_sets", "portfolio_holdings_views")


def observation_sql(key: str, observed_at: str = "2026-01-01", source: str = "extracted", **values: object) -> str:
    """One INSERT of `portfolio_observations` for the fields `values` of the company with universe key `key`."""
    rows = ", ".join(
        f"('{key}', '{field}', '{observed_at}', '{source}', '"
        + json.dumps({"company_id": key, "field_id": field, "field_name": field, "value": value,
                      "observed_at": observed_at, "source": source}) + "')"
        for field, value in values.items())  # fmt: skip
    return f"INSERT INTO portfolio_observations (company_id, field_id, observed_at, source, payload) VALUES {rows}"


def holding_sql(portfolio_id: str, as_of: str, eur_m: dict[str, float]) -> str:
    """One INSERT of `holdings` for `{security id: EUR m}`."""
    rows = ", ".join(f"('portfolio', '{portfolio_id}', '{sid}', '{as_of}', {value * 1_000_000})"
                     for sid, value in eur_m.items())  # fmt: skip
    return f"INSERT INTO holdings (kind, portfolio_id, security_id, as_of_date, market_value_eur) VALUES {rows}"


def _company_facts(key: str, *, intensity: float, esg: float, controversy: int, coal: float, norms: bool, grade: str,
                   scopes_and_evic: tuple[int, int, int, int] | None) -> str:  # fmt: skip
    climate = dict(zip(("climate_scope1_tco2e", "climate_scope2_tco2e", "climate_scope3_tco2e", "climate_evic_eur_m"),
                       scopes_and_evic or (), strict=False))  # fmt: skip
    return observation_sql(key, **climate, climate_carbon_intensity=intensity, esg_score=esg, controversy_level=controversy,
                           coal_revenue_pct=coal, norms_violation=norms, transition_grade=grade)  # fmt: skip


FIXTURE_P_SQL = [
    f"INSERT INTO companies (id, name, sector, country) VALUES ('{A}', 'Alpha Power', 'Utilities', 'Germany'),"
    f" ('{B}', 'Beta Steel', 'Materials', 'France'), ('{C}', 'Gamma Soft', 'Information Technology', 'United States')",
    "INSERT INTO legacy_companies (company_id, name, sector, country) VALUES ('alpha', 'Alpha Power', 'Utilities', 'Germany'),"
    " ('beta', 'Beta Steel', 'Materials', 'France'), ('gamma', 'Gamma Soft', 'Information Technology', 'United States')",
    "INSERT INTO portfolios (portfolio_id, name, tags) VALUES"
    " ('P1', 'Fund One', ARRAY['entity:AM Deutschland GmbH', 'style:passive']), ('P2', 'Fund Two', '{}'), ('P0', 'Empty Fund', '{}')",
    "INSERT INTO securities (security_id, name, asset_class, currency, company_id, company_uuid) VALUES"
    f" ('A-EQ', 'A-EQ', 'equity', 'EUR', 'alpha', '{A}'), ('A-BD', 'A-BD', 'corporate_bond', 'EUR', 'alpha', '{A}'),"
    f" ('B-EQ', 'B-EQ', 'equity', 'EUR', 'beta', '{B}'), ('C-EQ', 'C-EQ', 'equity', 'EUR', 'gamma', '{C}'),"
    " ('CASH-EUR', 'CASH-EUR', 'cash', 'EUR', NULL, NULL)",
    holding_sql("P1", "2026-08-31", {"A-EQ": 40, "B-EQ": 40}),
    holding_sql("P1", "2026-09-30", {"A-EQ": 100, "B-EQ": 50, "CASH-EUR": 10}),
    holding_sql("P2", "2026-09-30", {"A-BD": 20, "C-EQ": 30}),
    _company_facts("alpha", scopes_and_evic=(800_000, 200_000, 3_000_000, 10_000), intensity=400, esg=3, controversy=4,
                   coal=0.10, norms=False, grade="D"),
    _company_facts("beta", scopes_and_evic=(400_000, 100_000, 500_000, 10_000), intensity=200, esg=6, controversy=1,
                   coal=0, norms=True, grade="B"),
    _company_facts("gamma", scopes_and_evic=None, intensity=10, esg=8, controversy=0, coal=0, norms=False, grade="A"),
]  # fmt: skip


def main() -> int:
    if sys.argv[1:] != ["--yes"]:
        print(__doc__, file=sys.stderr)
        return 2
    from sqlalchemy import text

    from arp.config import get_settings
    from arp.db.session import require_dsn, transaction

    with transaction(require_dsn(get_settings())) as session:
        session.execute(text(f"TRUNCATE {', '.join(TABLES)} CASCADE"))
        session.execute(text("DELETE FROM app_documents WHERE namespace = ANY(:n)"), {"n": list(NAMESPACES)})
        for sql in FIXTURE_P_SQL:
            session.execute(text(sql))
    print("Fixture P loaded")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
