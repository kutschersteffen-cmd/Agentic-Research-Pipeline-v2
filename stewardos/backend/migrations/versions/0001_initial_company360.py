"""Initial unified bitemporal Company 360 schema + Postgres RLS & pgvector.

Revision ID: 0001_initial_company360
Revises: None
"""

from __future__ import annotations

from alembic import op
from sqlalchemy import text

from stewardos.platform.db import models as _models  # noqa: F401
from stewardos.platform.db.session import Base

revision = "0001_initial_company360"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name

    if dialect == "postgresql":
        op.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))

    Base.metadata.create_all(bind=bind, checkfirst=True)

    if dialect == "postgresql":
        # Full-text search + Row-Level Security Chinese Wall on research_chunks
        op.execute(
            text(
                """
                ALTER TABLE research_chunks
                ADD COLUMN IF NOT EXISTS content_tsv TSVECTOR
                GENERATED ALWAYS AS (to_tsvector('english', content)) STORED;
                """
            )
        )
        op.execute(
            text(
                """
                CREATE INDEX IF NOT EXISTS idx_research_chunks_tsv
                ON research_chunks USING GIN (content_tsv);
                """
            )
        )
        op.execute(text("ALTER TABLE research_chunks ENABLE ROW LEVEL SECURITY;"))
        op.execute(text("ALTER TABLE research_chunks FORCE ROW LEVEL SECURITY;"))
        op.execute(text("ALTER TABLE staged_actions ENABLE ROW LEVEL SECURITY;"))
        op.execute(text("ALTER TABLE staged_actions FORCE ROW LEVEL SECURITY;"))
        op.execute(
            text(
                """
                DO $$
                BEGIN
                    IF NOT EXISTS (
                        SELECT 1 FROM pg_policies
                        WHERE tablename = 'research_chunks'
                          AND policyname = 'rls_research_chunks_scope'
                    ) THEN
                        CREATE POLICY rls_research_chunks_scope ON research_chunks
                        USING (
                            access_scope = ANY(
                                string_to_array(
                                    COALESCE(
                                        current_setting('app.access_scopes', true),
                                        'PUBLIC_STEWARDSHIP'
                                    ),
                                    ','
                                )
                            )
                        )
                        WITH CHECK (
                            access_scope = ANY(
                                string_to_array(
                                    COALESCE(
                                        current_setting('app.access_scopes', true),
                                        'PUBLIC_STEWARDSHIP'
                                    ),
                                    ','
                                )
                            )
                        );
                    END IF;
                    IF NOT EXISTS (
                        SELECT 1 FROM pg_policies
                        WHERE tablename = 'staged_actions'
                          AND policyname = 'rls_staged_actions_scope'
                    ) THEN
                        CREATE POLICY rls_staged_actions_scope ON staged_actions
                        USING (
                            audience_scope = ANY(
                                string_to_array(
                                    COALESCE(
                                        current_setting('app.access_scopes', true),
                                        'PUBLIC_STEWARDSHIP'
                                    ),
                                    ','
                                )
                            )
                        )
                        WITH CHECK (
                            audience_scope = ANY(
                                string_to_array(
                                    COALESCE(
                                        current_setting('app.access_scopes', true),
                                        'PUBLIC_STEWARDSHIP'
                                    ),
                                    ','
                                )
                            )
                        );
                    END IF;
                END
                $$;
                """
            )
        )
        # Append-only trigger on stewardship_audit_log (blocks UPDATE/DELETE at DB level)
        op.execute(
            text(
                """
                CREATE OR REPLACE FUNCTION prevent_audit_log_mutation()
                RETURNS trigger AS $$
                BEGIN
                    RAISE EXCEPTION 'stewardship_audit_log is append-only; % is forbidden', TG_OP;
                END;
                $$ LANGUAGE plpgsql;

                DROP TRIGGER IF EXISTS trg_audit_log_append_only ON stewardship_audit_log;
                CREATE TRIGGER trg_audit_log_append_only
                BEFORE UPDATE OR DELETE ON stewardship_audit_log
                FOR EACH ROW EXECUTE FUNCTION prevent_audit_log_mutation();
                """
            )
        )


def downgrade() -> None:
    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind, checkfirst=True)
