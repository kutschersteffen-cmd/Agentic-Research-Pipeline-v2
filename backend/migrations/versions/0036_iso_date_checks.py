"""ISO date CHECKs on ten text date columns (spec run-inputs-in-postgres, slice 5, audit B4-11).

The columns stay text (changing the type touches about twenty modules and every API shape). A CHECK that the value starts
with an ISO date keeps string comparison and `ORDER BY` correct and refuses `15.12.2026`:

- `holdings.as_of_date`, `holdings_revisions.as_of_date`, `published_facts.period_end`, `fact_events.period_end`:
  `YYYY-MM-DD`;
- `portfolio_observations.observed_at`, `published_facts.observed_at`, `published_facts.reconfirmed_at` (nullable),
  `releases.published_at`, `releases.withdrawn_at` (nullable), `security_resolutions.resolved_at`: `YYYY-MM-DD`,
  optionally followed by `T` or a space and a time.

Each constraint is named `ck_<table>_<column>_iso`, added `NOT VALID` and validated in this revision. Before any change
the revision counts the rows that would fail each CHECK and, if there are any, stops with
`<table>.<column>: <n> row(s) are not ISO dates, e.g. <primary keys of up to 5 rows>`; the migration runs in one
transaction, so a stop leaves the schema and `alembic_version` as they were. Idempotent: a constraint that exists is left
alone. Imports nothing from `arp`. Downgrade drops the ten constraints.

Revision ID: 0036_iso_date_checks
Revises: 0035_vds_neutral_vote_column
Create Date: 2026-12-21
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0036_iso_date_checks"
down_revision: str | Sequence[str] | None = "0035_vds_neutral_vote_column"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_DATE = r"^\d{4}-\d{2}-\d{2}$"
_TIMESTAMP = r"^\d{4}-\d{2}-\d{2}([T ].*)?$"

# (table, column, regex, primary key columns)
_CHECKS: tuple[tuple[str, str, str, tuple[str, ...]], ...] = (
    ("holdings", "as_of_date", _DATE, ("id",)),
    ("holdings_revisions", "as_of_date", _DATE, ("kind", "holder_id", "as_of_date", "revision")),
    ("published_facts", "period_end", _DATE, ("fact_id",)),
    ("fact_events", "period_end", _DATE, ("event_id",)),
    ("portfolio_observations", "observed_at", _TIMESTAMP, ("id",)),
    ("published_facts", "observed_at", _TIMESTAMP, ("fact_id",)),
    ("published_facts", "reconfirmed_at", _TIMESTAMP, ("fact_id",)),
    ("releases", "published_at", _TIMESTAMP, ("release_id",)),
    ("releases", "withdrawn_at", _TIMESTAMP, ("release_id",)),
    ("security_resolutions", "resolved_at", _TIMESTAMP, ("security_id",)),
)


def _name(table: str, column: str) -> str:
    return f"ck_{table}_{column}_iso"


def _count_step(table: str, column: str, regex: str, key: tuple[str, ...]) -> str:
    keys = ", ".join(key)
    return f"""
    n := (SELECT count(*) FROM {table} WHERE {column} !~ '{regex}');
    IF n > 0 THEN
        SELECT string_agg(CAST(k AS text), ', ') INTO sample
        FROM (SELECT ROW({keys}) AS k FROM {table} WHERE {column} !~ '{regex}' ORDER BY {keys} LIMIT 5) AS s;
        problems := problems || CASE WHEN problems = '' THEN '' ELSE '; ' END
            || '{table}.{column}: ' || n || ' row(s) are not ISO dates, e.g. ' || sample;
    END IF;"""


def _add_step(table: str, column: str, regex: str) -> str:
    name = _name(table, column)
    return f"""
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = '{name}' AND conrelid = to_regclass('{table}')) THEN
        ALTER TABLE {table} ADD CONSTRAINT {name} CHECK ({column} ~ '{regex}') NOT VALID;
    END IF;
    ALTER TABLE {table} VALIDATE CONSTRAINT {name};"""


def upgrade() -> None:
    """One DO block, so the same statements run online and as offline SQL: count first, stop, or add and validate."""
    counts = "".join(_count_step(t, c, rx, key) for t, c, rx, key in _CHECKS)
    adds = "".join(_add_step(t, c, rx) for t, c, rx, _key in _CHECKS)
    op.execute(
        f"""
DO $$
DECLARE
    n bigint;
    sample text;
    problems text := '';
BEGIN{counts}
    IF problems <> '' THEN
        RAISE EXCEPTION USING MESSAGE = problems;
    END IF;{adds}
END $$
"""
    )


def downgrade() -> None:
    for table, column, _regex, _key in _CHECKS:
        op.execute(f"ALTER TABLE {table} DROP CONSTRAINT IF EXISTS {_name(table, column)}")
