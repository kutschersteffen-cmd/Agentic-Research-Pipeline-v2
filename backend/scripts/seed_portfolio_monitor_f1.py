"""Load fixture F1 of spec stewardiq-portfolio-monitor-design into ARP_POSTGRES_DSN, for evaluator runs and demos
of the Portfolio Monitor without the demo pack. It EMPTIES these tables first (TRUNCATE ... CASCADE): holdings,
securities, portfolios, legacy_companies, portfolio_observations, field_observations, stw_programme_assessments,
stw_programme_expectations, stw_engagements, stw_companies, companies. Never run it against a database whose data you want to keep.

Usage (from backend/):  python scripts/seed_portfolio_monitor_f1.py --yes
"""

from __future__ import annotations

import json
import sys
import uuid

A, B, C = (str(uuid.UUID(int=i)) for i in (1, 2, 3))
TABLES = ("holdings", "securities", "portfolios", "legacy_companies", "portfolio_observations", "field_observations", "stw_programme_assessments",
          "stw_programme_expectations", "stw_engagements", "stw_companies", "companies")

def observations_sql(*rows: tuple[str, str, float], source: str = "internal_api") -> str:
    """One INSERT of `portfolio_observations` for `(universe key, field id, value)` rows (the climate data points)."""
    values = ", ".join(
        f"('{key}', '{field}', '2026-09-30', '{source}', '"
        + json.dumps({"company_id": key, "field_id": field, "field_name": field, "value": value,
                      "observed_at": "2026-09-30", "source": source}) + "')"
        for key, field, value in rows)
    return f"INSERT INTO portfolio_observations (company_id, field_id, observed_at, source, payload) VALUES {values}"


F1_SQL = [
    f"INSERT INTO companies (id, name, sector, country) VALUES ('{A}', 'Alpha Power', 'Utilities', 'DE'),"
    f" ('{B}', 'Beta Steel', 'Materials', 'FR'), ('{C}', 'Gamma Soft', 'Information Technology', 'US')",
    "INSERT INTO portfolios (portfolio_id, name, tags) VALUES ('P1', 'Fund One', '{}'), ('P2', 'Fund Two', '{}')",
    "INSERT INTO legacy_companies (company_id, name) VALUES ('alpha', 'Alpha Power'), ('beta', 'Beta Steel')",
    "INSERT INTO securities (security_id, name, asset_class, currency, company_id, company_uuid) VALUES"
    f" ('A-EQ', 'A eq', 'equity', 'EUR', 'alpha', '{A}'), ('A-BD', 'A bd', 'corporate_bond', 'EUR', 'alpha', '{A}'),"
    f" ('B-EQ', 'B eq', 'equity', 'EUR', 'beta', '{B}'), ('C-EQ', 'C eq', 'equity', 'EUR', NULL, '{C}')",
    "INSERT INTO holdings (kind, portfolio_id, security_id, as_of_date, market_value_eur) VALUES"
    " ('portfolio', 'P1', 'A-EQ', '2026-06-30', 999000000), ('portfolio', 'P1', 'A-EQ', '2026-09-30', 100000000),"
    " ('portfolio', 'P1', 'B-EQ', '2026-09-30', 50000000), ('portfolio', 'P2', 'A-BD', '2026-09-30', 20000000),"
    " ('portfolio', 'P2', 'C-EQ', '2026-09-30', 30000000)",
    "INSERT INTO fields (field_id, kind) SELECT f, 'provider' FROM unnest(ARRAY['composite_risk_score',"
    "'climate_carbon_intensity','financed_emissions_factor','walk_score','talk_score']) f ON CONFLICT DO NOTHING",
    "INSERT INTO field_definitions (field_id, version, name, data_type, definition) SELECT f, 1, f, 'number', '{}'"
    " FROM unnest(ARRAY['composite_risk_score','climate_carbon_intensity','financed_emissions_factor','walk_score',"
    "'talk_score']) f ON CONFLICT DO NOTHING",
    "INSERT INTO field_observations (company_id, field_id, field_version, source_kind, value_state, canonical_value)"
    f" VALUES ('{A}', 'composite_risk_score', 1, 'provider', 'found', 80),"
    f" ('{A}', 'climate_carbon_intensity', 1, 'provider', 'found', 400),"
    f" ('{A}', 'financed_emissions_factor', 1, 'provider', 'found', 0.5),"
    f" ('{A}', 'walk_score', 1, 'provider', 'found', 30), ('{A}', 'talk_score', 1, 'provider', 'found', 50),"
    f" ('{B}', 'composite_risk_score', 1, 'provider', 'found', 50),"
    f" ('{B}', 'climate_carbon_intensity', 1, 'provider', 'found', 200),"
    f" ('{B}', 'financed_emissions_factor', 1, 'provider', 'found', 1.0)",
    # What the climate commands read: Alpha 500 and Beta 1,000 tCO2e per EUR m held, WACI 400 and 200; Gamma has none.
    observations_sql(
        ("alpha", "climate_evic_eur_m", 1000), ("alpha", "climate_scope1_tco2e", 400000),
        ("alpha", "climate_scope2_tco2e", 100000), ("alpha", "climate_carbon_intensity", 400),
        ("beta", "climate_evic_eur_m", 500), ("beta", "climate_scope1_tco2e", 300000),
        ("beta", "climate_scope2_tco2e", 200000), ("beta", "climate_carbon_intensity", 200),
    ),
    f"INSERT INTO stw_companies (company_id, source, company_uuid) VALUES ('beta', 'test', '{B}')",
    "INSERT INTO stw_engagements (engagement_id, source, company_id, company_uuid, case_status)"
    f" VALUES ('ENG-B', 'test', 'beta', '{B}', 'Active')",
    "INSERT INTO stw_programme_expectations (expectation_id, programme_id, title, expectation_rule) VALUES"
    " ('E1', 'climate', 'E1', 'E1'), ('E2', 'climate', 'E2', 'E2')",
    "INSERT INTO stw_programme_assessments (assessment_id, company_uuid, expectation_id, status, assessed_at,"
    f" assessed_by) VALUES ('A1', '{A}', 'E1', 'Met', '2026-01-01', 'analyst'),"
    f" ('A2', '{A}', 'E1', 'Broken', '2026-02-01', 'analyst'), ('A3', '{A}', 'E2', 'Gap', '2026-02-01', 'analyst'),"
    f" ('A4', '{B}', 'E1', 'Partial', '2026-02-01', 'analyst')",
]



def main() -> int:
    if sys.argv[1:] != ["--yes"]:
        print(__doc__, file=sys.stderr)
        return 2
    from sqlalchemy import text

    from arp.config import get_settings
    from arp.db.session import require_dsn, transaction

    with transaction(require_dsn(get_settings())) as session:
        session.execute(text(f"TRUNCATE {', '.join(TABLES)} CASCADE"))
        for sql in F1_SQL:
            session.execute(text(sql))
    print("fixture F1 loaded: 3 issuers, 2 portfolios")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
