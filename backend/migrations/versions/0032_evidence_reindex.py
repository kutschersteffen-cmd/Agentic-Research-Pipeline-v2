"""evidence-reindex: a section belongs to one chunker, a document has one current parser version.

Spec: docs/superpowers/specs/2026-12-20-evidence-reindex.md (D1, D2, D3, D5). The migration deletes derived rows
(chunks attached to a section of another chunker); `chunk_embeddings` are kept, so re-indexing reuses the vectors.
Idempotent, also as offline SQL (offline, the steps run but the count line is not printed). Imports nothing from `arp`.

Revision ID: 0032_evidence_reindex
Revises: 0030_plan_run_unique
Create Date: 2026-12-20
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import context, op
from sqlalchemy import text

revision: str = "0032_evidence_reindex"
down_revision: str | Sequence[str] | None = "0030_plan_run_unique"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# the section id format before and after the chunker became part of it
_NEW_ID = "'sec_' || content_key || '_' || parser_version || '_' || chunker_version || '_' || ordinal"


def _run(sql: str) -> int:
    """Runs one statement; the number of rows it touched (0 when generating offline SQL)."""
    if context.is_offline_mode():
        op.execute(sql)
        return 0
    return op.get_bind().execute(text(sql)).rowcount


def upgrade() -> None:
    _run("ALTER TABLE document_sections ADD COLUMN IF NOT EXISTS chunker_version text")
    # 1. a section takes the lowest chunker among the chunks that sit in it (the chunk that created it was the first;
    #    versions are plain numbers, so a shorter string is an earlier one)
    _run("UPDATE document_sections s SET chunker_version = c.v FROM "
         "(SELECT section_id, (array_agg(chunker_version ORDER BY length(chunker_version), chunker_version))[1] AS v "
         "FROM document_chunks GROUP BY section_id) c WHERE c.section_id = s.section_id AND s.chunker_version IS NULL")
    # 2. the chunks of another chunker that were attached to it (B2-B03). A cut with one such chunk is deleted whole:
    #    a re-cut that found more sections than the old one has some chunks attached right and some wrong, and the
    #    half that is left would count as indexed (`--stale` then re-cuts the document, reusing the stored vectors)
    deleted = _run("DELETE FROM document_chunks c WHERE EXISTS (SELECT 1 FROM document_chunks x "
                   "JOIN document_sections s ON s.section_id = x.section_id WHERE x.doc_id = c.doc_id "
                   "AND x.parser_version = c.parser_version AND x.chunker_version = c.chunker_version "
                   "AND s.chunker_version <> x.chunker_version)")
    # 3. sections nobody uses; the rest without a chunk take chunker "1"
    _run("DELETE FROM document_sections s WHERE NOT EXISTS (SELECT 1 FROM document_chunks c WHERE c.section_id = s.section_id) "
         "AND NOT EXISTS (SELECT 1 FROM section_hits h WHERE h.section_id = s.section_id)")
    _run("UPDATE document_sections SET chunker_version = '1' WHERE chunker_version IS NULL")
    # 4. the chunker is part of the key
    _run("ALTER TABLE document_sections ALTER COLUMN chunker_version SET NOT NULL")
    _run("ALTER TABLE document_sections DROP CONSTRAINT IF EXISTS uq_document_sections_ordinal")
    _run("ALTER TABLE document_sections ADD CONSTRAINT uq_document_sections_ordinal "
         "UNIQUE (content_key, parser_version, chunker_version, ordinal)")
    # 5. the current parser version of each document that has only one
    _run("CREATE TABLE IF NOT EXISTS document_index_state (doc_id varchar NOT NULL PRIMARY KEY, "
         "parser_version varchar NOT NULL, indexed_at timestamptz NOT NULL DEFAULT now())")
    _run("INSERT INTO document_index_state (doc_id, parser_version, indexed_at) "
         "SELECT doc_id, min(parser_version), now() FROM document_chunks GROUP BY doc_id "
         "HAVING count(DISTINCT parser_version) = 1 ON CONFLICT (doc_id) DO NOTHING")
    # 6. the label a Desk upload was read with
    _run("ALTER TABLE desk_uploads ADD COLUMN IF NOT EXISTS parser_version text")
    # 7. what the owner sees
    if not context.is_offline_mode() and op.get_bind().execute(text("SELECT EXISTS (SELECT 1 FROM document_chunks)")).scalar_one():  # a new database has nothing to report
        undecided = op.get_bind().execute(text(
            "SELECT count(DISTINCT c.doc_id) FROM document_chunks c "
            "WHERE NOT EXISTS (SELECT 1 FROM document_index_state i WHERE i.doc_id = c.doc_id)")).scalar_one()
        print(f"evidence_reindex: deleted {deleted} chunks, {undecided} documents without index state")  # noqa: T201
        if deleted or undecided:
            print("evidence_reindex: run `arp documents index --stale` now; until then those documents are not found by search")  # noqa: T201


def downgrade() -> None:
    _run("ALTER TABLE desk_uploads DROP COLUMN IF EXISTS parser_version")
    _run("DROP TABLE IF EXISTS document_index_state")
    _run(f"DELETE FROM document_chunks WHERE section_id IN (SELECT section_id FROM document_sections WHERE section_id = {_NEW_ID})")
    _run(f"DELETE FROM document_sections WHERE section_id = {_NEW_ID}")
    _run("ALTER TABLE document_sections DROP CONSTRAINT IF EXISTS uq_document_sections_ordinal")
    _run("ALTER TABLE document_sections ADD CONSTRAINT uq_document_sections_ordinal UNIQUE (content_key, parser_version, ordinal)")
    _run("ALTER TABLE document_sections DROP COLUMN IF EXISTS chunker_version")
