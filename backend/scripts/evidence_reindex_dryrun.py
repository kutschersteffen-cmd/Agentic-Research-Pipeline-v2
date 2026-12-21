"""What the evidence-reindex migration (0032) would delete, per company. Read-only.

    python scripts/evidence_reindex_dryrun.py --dsn postgresql+psycopg://...

Counts, from the stored chunks alone, so it gives the same answer at the revision before the migration and after it
(after it: nothing is left to delete):
  chunks     the chunks of every cut (document, parser version, chunker) that has a chunk in a section of another chunker
             than its own (the migration deletes the whole cut; the vectors stay), and
  documents  the documents that have chunks of several parser versions and no `document_index_state` row (the migration
             cannot tell which version they are read under; `arp documents index --stale` decides it afterwards).
Spec: docs/superpowers/specs/2026-12-20-evidence-reindex.md, D5b.
"""

from __future__ import annotations

import argparse

_CHUNKS = """
SELECT company_id, count(*) FROM (
  SELECT company_id, bool_or(chunker_version <> section_chunker) OVER (PARTITION BY doc_id, parser_version, chunker_version) AS bad
  FROM (SELECT company_id, doc_id, parser_version, chunker_version,
               first_value(chunker_version) OVER (PARTITION BY section_id ORDER BY length(chunker_version), chunker_version) AS section_chunker
        FROM document_chunks) c) b
WHERE bad GROUP BY company_id
"""
_DOCS = """
SELECT company_id, count(*) FROM (
  SELECT doc_id, min(company_id) AS company_id FROM document_chunks GROUP BY doc_id HAVING count(DISTINCT parser_version) > 1) d
{no_state} GROUP BY company_id
"""
_NO_STATE = "WHERE NOT EXISTS (SELECT 1 FROM document_index_state i WHERE i.doc_id = d.doc_id)"


def dry_run(dsn: str) -> tuple[list[str], int, int]:
    """The output lines and the totals (chunks, documents)."""
    import psycopg

    with psycopg.connect(dsn.replace("+psycopg", "", 1)) as conn, conn.cursor() as cur:
        conn.read_only = True
        cur.execute("SELECT to_regclass('document_index_state') IS NOT NULL")
        has_state = bool(cur.fetchone()[0])
        cur.execute(_CHUNKS)
        chunks = dict(cur.fetchall())
        cur.execute(_DOCS.format(no_state=_NO_STATE if has_state else ""))
        docs = dict(cur.fetchall())
        names = {}
        if chunks or docs:
            cur.execute("SELECT id::text, name FROM companies WHERE id::text = ANY(%s)", (list({*chunks, *docs}),))
            names = dict(cur.fetchall())
    lines = []
    for company in sorted({*chunks, *docs}):
        label = f"{company} ({names[company]})" if company in names else company
        lines.append(f"{label}: {chunks.get(company, 0)} chunks, {docs.get(company, 0)} documents")
    return lines, sum(chunks.values()), sum(docs.values())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--dsn", required=True)
    lines, chunks, documents = dry_run(parser.parse_args().dsn)
    print("\n".join(lines))
    print(f"total: {chunks} chunks, {documents} documents")


if __name__ == "__main__":
    main()
