"""one-voting-store slice 5: drop the four `vds_*` tables and the two dashboard namespaces of the old analytics screen.

Specs: docs/superpowers/specs/2026-12-22-one-voting-store.md and 2026-12-22-voting-dashboards.md. The voting store is
`vote_*` (source `vds`); the ISS files are loaded there by `scripts/ingest_vds.py`. This revision refuses to run while a
`vds_meetings` row has no `vote_meetings` row (`source = 'vds'`, `external_id = customer_id:meeting_id`), while a
`vds_ballot_items` row has no `vote_items` row (item n of a meeting = its n-th row by `id`, `external_id =
customer_id:meeting_id:n`, checked per meeting, so an extra item elsewhere cannot make up for a missing one), or while a
`vds_meeting_funds` link has no `vote_meeting_funds` link (`fund_id = customer_id:fund_id`): nothing is changed then,
and the message says what to do.
Otherwise it drops `vds_ballot_items`, `vds_meeting_funds`, `vds_meetings`, `vds_funds` and deletes the `app_documents`
rows of the namespaces `stewardiq_voting_dashboards` and `stewardiq_voting_fund_groups`. One DO block, so it also runs
as offline SQL; idempotent (a database without the tables passes). Imports nothing from `arp`.
The downgrade recreates the four tables empty, as revision 0035 left them; the data is not restored.

Revision ID: 0044_drop_vds_tables
Revises: 0043_vote_funds
Create Date: 2026-12-22
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0044_drop_vds_tables"
down_revision: str | Sequence[str] | None = "0043_vote_funds"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_STEPS = 'Run "alembic upgrade 0043_vote_funds" in backend/, then scripts/ingest_vds.py on the source files, then upgrade again.'
_MESSAGE = f"vds_* tables hold votes that are not in vote_*. {_STEPS}"
_LINKS_MESSAGE = f"vds_* fund links are not in vote_*. {_STEPS}"


def upgrade() -> None:
    op.execute(
        f"""
DO $$
DECLARE
    missing bigint := 0;
    unloaded bigint := 0;
    links bigint := 0;
BEGIN
    IF to_regclass('vds_meetings') IS NOT NULL THEN
        SELECT count(*) INTO missing FROM vds_meetings m WHERE NOT EXISTS (
            SELECT 1 FROM vote_meetings v
            WHERE v.source = 'vds' AND v.external_id = m.customer_id::text || ':' || m.meeting_id::text);
        IF to_regclass('vds_ballot_items') IS NOT NULL THEN
            SELECT count(*) INTO unloaded FROM (
                SELECT m.customer_id, b.meeting_id, row_number() OVER (PARTITION BY b.meeting_id ORDER BY b.id) AS n
                FROM vds_ballot_items b JOIN vds_meetings m ON m.meeting_id = b.meeting_id) r
            WHERE NOT EXISTS (
                SELECT 1 FROM vote_items i
                WHERE i.source = 'vds' AND i.external_id = r.customer_id::text || ':' || r.meeting_id::text || ':' || r.n::text);
        END IF;
        IF missing > 0 OR unloaded > 0 THEN
            RAISE EXCEPTION USING MESSAGE = '{_MESSAGE}';
        END IF;
        IF to_regclass('vds_meeting_funds') IS NOT NULL AND to_regclass('vote_meeting_funds') IS NOT NULL THEN
            SELECT count(*) INTO links FROM vds_meeting_funds mf JOIN vds_meetings m ON m.meeting_id = mf.meeting_id
            WHERE NOT EXISTS (
                SELECT 1 FROM vote_meeting_funds vf JOIN vote_meetings v ON v.meeting_id = vf.meeting_id
                WHERE v.source = 'vds' AND v.external_id = m.customer_id::text || ':' || m.meeting_id::text
                  AND vf.fund_id = m.customer_id::text || ':' || mf.fund_id::text);
            IF links > 0 THEN
                RAISE EXCEPTION USING MESSAGE = '{_LINKS_MESSAGE}';
            END IF;
        END IF;
    END IF;
    DROP TABLE IF EXISTS vds_ballot_items, vds_meeting_funds, vds_meetings, vds_funds;
    IF to_regclass('app_documents') IS NOT NULL THEN
        DELETE FROM app_documents WHERE namespace IN ('stewardiq_voting_dashboards', 'stewardiq_voting_fund_groups');
    END IF;
END $$
"""
    )


def downgrade() -> None:
    op.execute(
        """
CREATE TABLE IF NOT EXISTS vds_funds (
    fund_id integer NOT NULL PRIMARY KEY, fund_name text NOT NULL, fund_family_id integer, fund_family_name text,
    customer_id integer NOT NULL);
CREATE TABLE IF NOT EXISTS vds_meetings (
    meeting_id integer NOT NULL PRIMARY KEY, year integer NOT NULL, company_name text NOT NULL, ticker text,
    security_id text, country text, sector text, meeting_date date, record_date date, meeting_type text,
    voting_policy text, fund_count integer NOT NULL DEFAULT 0, customer_id integer NOT NULL);
CREATE INDEX IF NOT EXISTS ix_vds_meetings_year ON vds_meetings (year);
CREATE INDEX IF NOT EXISTS ix_vds_meetings_country ON vds_meetings (country);
CREATE INDEX IF NOT EXISTS ix_vds_meetings_date ON vds_meetings (meeting_date);
CREATE INDEX IF NOT EXISTS ix_vds_meetings_type ON vds_meetings (meeting_type);
CREATE TABLE IF NOT EXISTS vds_meeting_funds (
    meeting_id integer NOT NULL, fund_id integer NOT NULL, year integer NOT NULL, PRIMARY KEY (meeting_id, fund_id));
CREATE INDEX IF NOT EXISTS ix_vds_meeting_funds_fund_id ON vds_meeting_funds (fund_id);
CREATE TABLE IF NOT EXISTS vds_ballot_items (
    id bigserial NOT NULL PRIMARY KEY, meeting_id integer NOT NULL, year integer NOT NULL, item_number text,
    proposal_text text NOT NULL, mgmt_rec text, house_vote text, voted_against_mgmt boolean NOT NULL DEFAULT false,
    esg_pillar text NOT NULL DEFAULT 'G', sponsor text NOT NULL DEFAULT 'Management',
    proposal_category text NOT NULL DEFAULT 'Other / Routine', policy_clause text, rationale text);
CREATE INDEX IF NOT EXISTS ix_vds_ballot_items_meeting_id ON vds_ballot_items (meeting_id);
CREATE INDEX IF NOT EXISTS ix_vds_ballot_items_year ON vds_ballot_items (year);
CREATE INDEX IF NOT EXISTS ix_vds_ballot_items_vote ON vds_ballot_items (house_vote);
CREATE INDEX IF NOT EXISTS ix_vds_ballot_items_clause ON vds_ballot_items (policy_clause);
CREATE INDEX IF NOT EXISTS ix_vds_ballot_items_against ON vds_ballot_items (voted_against_mgmt);
CREATE INDEX IF NOT EXISTS ix_vds_ballot_items_esg ON vds_ballot_items (esg_pillar);
CREATE INDEX IF NOT EXISTS ix_vds_ballot_items_sponsor ON vds_ballot_items (sponsor);
CREATE INDEX IF NOT EXISTS ix_vds_ballot_items_category ON vds_ballot_items (proposal_category);
"""
    )
