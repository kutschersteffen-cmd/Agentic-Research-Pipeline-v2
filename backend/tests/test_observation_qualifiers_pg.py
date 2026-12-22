"""What is stored with a value (spec page-reading-fact-vocabulary, slice 3): qualifiers and the source of its exchange rate."""

from __future__ import annotations

from alembic import command
from sqlalchemy import create_engine, pool, select, text

from arp.db import models as m
from arp.db.companies import resolve
from arp.db.migrations import alembic_config, upgrade_head
from arp.db.observations import record
from arp.db.session import transaction
from arp.db.to_observations import to_observations
from tests.postgres_helpers import fresh_database

BEFORE = "0044_drop_vds_tables"


def test_the_upgrade_adds_both_columns_and_changes_no_stored_value(pg):  # AC-24, AC-29
    with fresh_database(pg) as dsn:
        command.upgrade(alembic_config(dsn), BEFORE)
        engine = create_engine(dsn, poolclass=pool.NullPool)
        with engine.begin() as conn:
            conn.execute(text("SET session_replication_role = replica"))  # the row needs no parents here
            conn.execute(text(
                "INSERT INTO field_observations (company_id, field_id, field_version, source_kind, value, value_state,"
                " canonical_value, canonical_unit, fx_rate) VALUES ('00000000-0000-0000-0000-000000000001', 'revenue', 1,"
                " 'extraction', '100', 'found', 108.27, 'USD', 1.0827)"))
        for _ in range(2):  # the second upgrade changes nothing
            upgrade_head(dsn)
            with engine.connect() as conn:
                row = conn.execute(text(
                    "SELECT canonical_value::float, fx_rate, qualifiers, fx_rate_ref FROM field_observations")).one()
            assert tuple(row) == (108.27, 1.0827, [], None)


def test_the_importer_stores_the_qualifiers_and_the_rates_source(pg):  # AC-25
    with transaction(pg) as s:
        company = resolve(s, [(m.IdScheme.UNIVERSE, "acme")], name="Acme", allow_create=True).company_id
        s.add(m.Run(run_id="r1", run_type="extraction", status=m.JobStatus.COMPLETED))
    row = {"field_id": "revenue", "field_name": "Revenue", "value": 100.0, "confidence": 0.9, "period_end": "2024-12-31",
           "route": "auto_accept", "fx_rate": 1.0824, "qualifiers": ["estimated"], "fx_rate_ref": "fx_v2:EUR->USD:2024"}
    result = {"company_id": "acme", "name": "Acme", "schema_id": "s", "run_id": "r1", "fields": [row], "_key": "acme"}
    with transaction(pg) as s:
        record(s, to_observations("extraction", company, "r1", result, trial=False))
    with transaction(pg) as s:
        stored = s.scalars(select(m.FieldObservation)).one()
        assert (stored.qualifiers, stored.fx_rate_ref) == (["estimated"], "fx_v2:EUR->USD:2024")
