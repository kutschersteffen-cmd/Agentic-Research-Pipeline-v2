"""Semantic layer Slice 1: semantic_metric_overlays, companies.is_restricted, seeded schema sch_transition_capex_v1.

Revision ID: 0003_semantic_layer_slice1
Revises: 0002_signal_store_desk_uploads
Create Date: 2026-11-28
"""

from __future__ import annotations

import json
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_semantic_layer_slice1"
down_revision: str | Sequence[str] | None = "0002_signal_store_desk_uploads"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CAPEX_SCHEMA_ID = "sch_transition_capex_v1"
CAPEX_FIELDS = (
    ("tp_aligned_capex_eur", "Aligned CapEx (EUR)",
     "Capital expenditure aligned with the company's transition plan for the fiscal year, in EUR."),
    ("tp_total_capex_eur", "Total CapEx (EUR)", "Total capital expenditure for the fiscal year, in EUR."),
)
POLICY_CHECK = (
    "aggregation_policy IS NULL OR aggregation_policy IN ('sum', 'mv_weighted_avg', 'evic_weighted', "
    "'ratio_of_sums', 'latest', 'count', 'count_distinct', 'non_additive')"
)
# Frozen at the time of this revision (never import the live DataPointSchema here: a later model change must not
# rewrite what this migration seeded).
_RELEASED_AT = "2026-11-28T00:00:00+00:00"


def _field_body(field_id: str, name: str, description: str) -> dict:
    return {
        "field_id": field_id, "name": name, "description": description, "data_type": "currency_amount",
        "unit": "EUR", "extraction_instructions": "Report the amount in EUR for the fiscal year under its period_end.",
        "allowed_values": None, "required": True, "version": 1, "effective_from": "2026-11-28",
        "status": "released", "xbrl_tags": [], "check_config": {"non_negative": True}, "high_risk": False,
    }


def _seed_capex_schema() -> None:
    bodies = [_field_body(*f) for f in CAPEX_FIELDS]
    schema = {
        "schema_id": CAPEX_SCHEMA_ID, "name": "Transition CapEx (EUR)",
        "description": "Aligned and total CapEx in EUR, the inputs of the aligned_capex_share metric.",
        "fields": bodies, "created_at": _RELEASED_AT, "version": 1, "release_flag": True,
        "released_by": "migration:0003_semantic_layer_slice1", "released_at": _RELEASED_AT,
    }
    for body in bodies:
        op.execute(sa.text(
            "INSERT INTO fields (field_id, kind) VALUES (:fid, 'extracted') ON CONFLICT (field_id) DO NOTHING"
        ).bindparams(fid=body["field_id"]))
        op.execute(sa.text(
            "INSERT INTO field_definitions (field_id, version, name, data_type, unit, definition, effective_from, "
            "released_at) VALUES (:fid, 1, :name, 'currency_amount', 'EUR', CAST(:body AS jsonb), DATE '2026-11-28', "
            "CAST(:at AS timestamptz)) ON CONFLICT (field_id, version) DO NOTHING"
        ).bindparams(fid=body["field_id"], name=body["name"], body=json.dumps(body), at=_RELEASED_AT))
    op.execute(sa.text(
        "INSERT INTO data_schemas (schema_id, version, name, released_at, released_by, release_flag, saved_at, body) "
        "VALUES (:sid, 1, :name, CAST(:at AS timestamptz), :by, true, CAST(:at AS timestamptz), CAST(:body AS jsonb)) "
        "ON CONFLICT (schema_id, version) DO NOTHING"
    ).bindparams(sid=CAPEX_SCHEMA_ID, name=schema["name"], at=_RELEASED_AT, by=schema["released_by"],
                 body=json.dumps(schema)))
    for body in bodies:
        op.execute(sa.text(
            "INSERT INTO data_schema_fields (schema_id, schema_version, field_id, field_version) "
            "VALUES (:sid, 1, :fid, 1) ON CONFLICT ON CONSTRAINT uq_data_schema_fields DO NOTHING"
        ).bindparams(sid=CAPEX_SCHEMA_ID, fid=body["field_id"]))


def upgrade() -> None:
    """Idempotent: add the MNPI flag, the overlay table and the CapEx schema, skipping what exists."""
    op.execute("ALTER TABLE companies ADD COLUMN IF NOT EXISTS is_restricted BOOLEAN NOT NULL DEFAULT false")
    op.create_table(
        "semantic_metric_overlays",
        sa.Column("field_id", sa.Text(), nullable=False),
        sa.Column("aggregation_policy", sa.Text(), nullable=True),
        sa.Column("numerator_field_id", sa.Text(), nullable=True),
        sa.Column("denominator_field_id", sa.Text(), nullable=True),
        sa.Column("synonyms", sa.ARRAY(sa.Text()), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("domain", sa.Text(), nullable=True),
        sa.Column("description_override", sa.Text(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("field_id"),
        sa.CheckConstraint(POLICY_CHECK, name="ck_semantic_metric_overlays_policy"),
        if_not_exists=True,
    )
    _seed_capex_schema()


def downgrade() -> None:
    """Drop the overlay table and the MNPI flag. The seeded CapEx schema stays: facts may already point at it."""
    op.drop_table("semantic_metric_overlays", if_exists=True)
    op.execute("ALTER TABLE companies DROP COLUMN IF EXISTS is_restricted")
