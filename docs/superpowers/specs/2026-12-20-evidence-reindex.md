# Evidence re-index: one section set per chunker, one current index per document

Status: Approved (self-approved after spec-critic, three rounds; owner rule 2026-12-20: threads approve H1-H17 specs after spec-critic)
Risk: `risk:high` (Alembic migration that deletes derived rows)
Spec slug: `evidence-reindex`
Audit ids: B2-B03, B2-B05, B2-B07, B2-B09 (bundle H4, part 2; part 1 is PR 711). Repros: `audit-2026-12-20/B2/repro-B/repro_sections.py`, `repro_versions.py`.

## Summary

Four faults make the document index (`document_sections`, `document_chunks`, `chunk_embeddings`; derived data, rebuildable from the parse in the content store) return wrong passages without an error. This spec fixes them for the people who read the index: Field, Research Desk, StewardIQ and R&D Lab runs.

1. **B2-B03, section ids ignore the chunker version.** `sec_<content_key>_<parser_version>_<ordinal>` is inserted `ON CONFLICT DO NOTHING`. After a chunker bump the new chunks attach to the old section rows: a chunk lies outside its section and `role`, `heading_path` and the context window of every `find_evidence` hit come from the old cut.
2. **B2-B05, a re-parse keeps the old chunks.** Reads that do not pin a parser version (`POST /api/semantic/query/search-sections`, `POST /api/extraction/preview-hits`, `find_evidence` with an empty `parser_versions`, `GET /api/documents/{doc_id}/sections`, StewardIQ's `_search_policy_passages`) return every passage once per parser version, the stale copy with offsets that do not fit the current text. The Field and Desk reads and the StewardIQ evidence call pin the version and are fine.
3. **B2-B07, Desk uploads are indexed under the parser label of the moment.** `parser_version()` flips while the compute service is in cooldown, so each flip adds a full chunk set and loses the table spans.
4. **B2-B09, funnel passage vectors are keyed without parser or chunker version** (`chk_<doc>_<start>_<end>` in `chunk_embeddings`), so a re-parse or re-cut reuses the vector of the old text.

## Decisions

- **D1 (B03).** `document_sections` gets `chunker_version`. A new section id is `sec_<content_key>_<parser_version>_<chunker_version>_<ordinal>`; the unique key `uq_document_sections_ordinal` becomes `(content_key, parser_version, chunker_version, ordinal)`. Existing rows keep their ids, so `section_hits` stays valid.
- **D2 (B05).** New table `document_index_state(doc_id PK, parser_version, indexed_at)`: the parser version a document is read under when a reader does not pin one. `index_documents` upserts it after indexing and also when it skips a document as already indexed (so returning to an older label makes that label current without re-cutting). `indexed_at` is `now()` on every upsert. **Unpinned read rule:** for a document with a state row, only chunks (and the sections they sit in) of its state's parser version; for a document without one, all its chunks (today's behaviour). The readers that follow the rule: `search_sections`, `preview_hits`, `find_evidence` when `parser_versions` is empty (company scope included), `sections_of_document` and `_search_policy_passages`. A non-empty `parser_versions` pins the whole request and the state is not consulted (today's behaviour, also for a document the map leaves out). Deleting a Desk upload (`_delete_upload`) deletes its state row too. Old parser versions are not deleted; cleaning them up is a later spec.
- **D2b.** `learn_sections` (`section_hits`) only matches sections of the current chunker, so a new hit never takes the section of an older cut.
- **D3 (B07).** `desk_uploads.parser_version` (nullable text) stores the label an upload was read with; `_source_doc` uses it and, when null (rows from before), the current label, which it then stores on the row.
- **D4 (B09).** The funnel's chunk id is `chk_<doc_id>_<parser_version>_<chunker_version>_f<start>_<end>`, plus `#s<n>` for its 3-sentence windows as today; a document without a parser version uses `none`. Vectors stored under the old ids stay unused.
- **D5 (migration `<next>_evidence_reindex`, idempotent).** `<next>` is the next free revision on `main` when the builder starts (0029 to 0031 are taken by open PRs on 2026-12-20; there must stay one head); the spec's rows say "the migration" and its output line starts `evidence_reindex:`. Steps in this order:
  1. add `document_sections.chunker_version` (nullable); set it to the lowest `chunker_version` among the chunks that reference the section;
  2. delete the chunks that reference a section whose `chunker_version` differs from their own (the wrong attachments of B03), and with them every other chunk of the same cut (same document, parser version and chunker version): a re-cut that found more sections than the old one has some chunks attached right and some wrong, and the right half alone would count as indexed, so `--stale` would skip the document and the deleted text could no longer be found (amended after the review of the build PR); `chunk_embeddings` rows are kept, so re-indexing reuses the vectors;
  3. delete sections that no chunk and no `section_hits` row references; set `chunker_version` to `"1"` on the remaining ones that have no chunk;
  4. make the column not null and swap the unique key;
  5. create `document_index_state`; insert a row (`indexed_at` = `now()`) for every document whose chunks have exactly one parser version;
  6. add `desk_uploads.parser_version`;
  7. `print` one line: `evidence_reindex: deleted <n> chunks, <m> documents without index state`, where `<m>` is the number of documents that have chunks and no `document_index_state` row after step 5.
  Downgrade deletes the sections with the new id format and the chunks that reference them, restores the old unique key, drops the column, the table and `desk_uploads.parser_version`.
- **D5b (dry run, owner sees it first).** The migration deletes stored rows, so it is a data change that Steffen sees before it is applied anywhere but a test database. `python scripts/evidence_reindex_dryrun.py` (read-only, runs at the revision before the migration and after it) prints, per company, the number of chunks the migration would delete and the number of documents that would get no state row, and a total line `total: <n> chunks, <m> documents`. The builder PR runs it on the demo pack and puts the output in its description; the PR is not merged before Steffen has answered a decision card with that output.
- **D6.** `arp documents index --stale` lists a registry document that has chunks but none of the current chunker (as today), **and** one without a state row that has chunks of more than one parser version. Indexing reads the document under the content store's latest parse (as `index` does today, `_load`); if that parse already has current-chunker chunks the document is skipped as indexed, which writes its state row (D2).

## Out of scope

Deleting non-current parser versions (a later spec), chunker changes, PDF page repair (`repage_row`), indexing outside the registry other than Desk uploads.

## Acceptance

Rows marked `unit` build their Given by indexing with a patched `CHUNKER_VERSION` or `parser_version`, or by inserting rows directly; a running app cannot reach those states. `holdout` rows insert their rows by SQL and read through the HTTP API.

| ID | Given | When | Then (observable, exact) | Checked by |
|------|-------|------|--------------------------|------------|
| AC-1 | a document indexed under chunker "1" (one untitled section, 2 chunks), then re-indexed under chunker "2" (3 sections) | the stored rows are read | every chunker-"2" chunk joins a section with `chunker_version` "2" and `section.char_start <= chunk.char_start` and `chunk.char_end <= section.char_end` | unit |
| AC-2 | the document of AC-1 | the stored rows are read | the chunker-"1" section and its 2 chunks are still there, unchanged | unit |
| AC-3 | the document of AC-1 | `find_evidence` for "steel business" returns a passage | its `role` and `heading_path` equal those of the chunker-"2" section that holds the passage | unit |
| AC-4 | the document of AC-1 | `find_evidence` returns a passage with `context_chars=30` | `context_char_start <= char_start` and `char_end <= context_char_end` of that passage | unit |
| AC-5 | a database at the revision before the migration with document D (one parser version P), section X, chunker-"1" chunk a and chunker-"2" chunk b both referencing X, and `chunk_embeddings` rows for a and b | `arp db upgrade` | X has `chunker_version` "1" | unit |
| AC-6 | the database of AC-5 | `arp db upgrade` | chunk b is deleted and chunk a is still there | unit |
| AC-7 | the database of AC-5 | `arp db upgrade` | `chunk_embeddings` still holds 2 rows | unit |
| AC-8 | the database of AC-5 | `arp db upgrade` | its output contains the line `evidence_reindex: deleted 1 chunks, 0 documents without index state` | unit |
| AC-9 | the database of AC-5 after the upgrade, its revision set back with alembic `command.stamp(cfg, <revision before the migration>)` | `arp db upgrade` | its output contains `deleted 0 chunks` and `select count(*) from document_chunks` is unchanged | unit |
| AC-10 | a section with no chunk and no `section_hits` row at the revision before the migration | `arp db upgrade` | the section row is gone | unit |
| AC-11 | a section with a `section_hits` row and no chunk at the revision before the migration | `arp db upgrade` | the section row is kept with `chunker_version` "1" | unit |
| AC-12 | a `section_hits` row at the revision before the migration | `arp db upgrade` | its `section_id` is unchanged and still joins to its section | unit |
| AC-13 | a document with one parser version and one chunker version at the revision before the migration | `arp db upgrade` | none of its chunks or sections is deleted | unit |
| AC-14 | the document of AC-13 | `arp db upgrade` | `document_index_state` has exactly one row for it, naming that parser version | unit |
| AC-15 | the database of AC-5 upgraded, plus a chunker-"2" section `sec_<content_key>_P_2_0` with one chunk, then alembic `command.downgrade(cfg, <revision before the migration>)` | the rows are read | that section and its chunk are gone; section X and chunk a remain and every remaining `section_id` is `sec_<content_key>_<parser_version>_<ordinal>` | unit |
| AC-15b | the database after the downgrade of AC-15 | the schema is read | there is no `document_index_state` table, no `desk_uploads.parser_version` column, no `document_sections.chunker_version` column, and `uq_document_sections_ordinal` is `(content_key, parser_version, ordinal)` | unit |
| AC-41 | the database at the revision before the migration with document D holding chunks of parser versions A and B | `arp db upgrade` | `document_index_state` has no row for D | unit |
| AC-42 | the database of AC-5 and a second company with 3 mis-attached chunks | `python scripts/evidence_reindex_dryrun.py` | it prints one line per company with its chunk count (`1` and `3`) and the line `total: 4 chunks, 0 documents` | unit |
| AC-43 | the database of AC-42 | the dry run runs | `select count(*) from document_chunks` is unchanged | unit |
| AC-41b | the database of AC-41 | `arp db upgrade` | its output contains `evidence_reindex: deleted 0 chunks, 1 documents without index state` | unit |
| AC-16 | a registry document with chunks of parser versions A and B (chunker "2"), no state row, content-store latest parse = B | `arp documents index --stale` | stdout is `indexed 0 documents, 0 sections, 0 chunks (1 unchanged, 0 unreadable)` | unit |
| AC-16b | the document of AC-16 after the command | the rows are read | `count(document_chunks)` is unchanged and `document_index_state.parser_version` is B | unit |
| AC-17 | the document of AC-16 after AC-16 | `POST /api/semantic/query/search-sections` for the passage text | the passage is returned once, from B | unit |
| AC-18 | a registry document D whose chunks are all chunker "1" | `arp documents index --stale` | stdout starts with `indexed 1 documents` and D has chunks with `chunker_version` "2" | unit |
| AC-19 | company C (registry, not chat-only), document D with 2 chunks of parser A (ids `chk_D_A_2_0_50`, `chk_D_A_2_50_100`) and 2 of parser B (`chk_D_B_2_0_50`, `chk_D_B_2_50_100`), all with text "scope emissions", chunker_version "2", state row naming B | `POST /api/semantic/query/search-sections` with `{"query": "scope emissions", "company_ids": ["C"]}` | the hits are exactly `chk_D_B_2_0_50` and `chk_D_B_2_50_100`, in that order | holdout |
| AC-20 | the data of AC-19 | `POST /api/extraction/preview-hits` with `{"keywords": ["scope emissions"], "company_ids": ["C"], "doc_types": []}` | `chunks` is 2 | holdout |
| AC-21 | the data of AC-19 | `find_evidence` with `company_id` C, no `doc_ids`, query "scope emissions", `profile="fulltext"`, `k`=10 | 2 passages, chunk ids `chk_D_B_2_0_50` and `chk_D_B_2_50_100` | unit |
| AC-22 | document D with sections `sec_A0` (parser A), `sec_B0` and `sec_B1` (parser B), one chunk each, state row naming B | `GET /api/documents/D/sections` | the `section_id`s are exactly `sec_B0` and `sec_B1` | holdout |
| AC-23 | the data of AC-19 with the state row naming A | `POST /api/semantic/query/search-sections` with the body of AC-19 | the hits are exactly `chk_D_A_2_0_50` and `chk_D_A_2_50_100`, in that order | holdout |
| AC-24 | the data of AC-19, then D indexed again under parser A (already indexed, skipped) | the skip returns | `document_index_state.parser_version` is A | unit |
| AC-25 | the data of AC-24 | `count(document_chunks)` is read | it equals the count before the second indexing | unit |
| AC-26 | the data of AC-19 without a state row | `POST /api/semantic/query/search-sections` with the body of AC-19 | 4 hits (as before this spec) | holdout |
| AC-26b | the data of AC-19 | `_search_policy_passages(s, "scope emissions", 10)` runs | it returns exactly 2 `document_chunk` hits, both chunks of parser B; with no state row it returns 4 | unit |
| AC-27 | company C and document D with one parser version P, state row P, 3 chunks `chk_D_P_2_0_40`, `chk_D_P_2_40_80`, `chk_D_P_2_80_120`, all with text "emissions" | `POST /api/semantic/query/search-sections` with `{"query": "emissions", "company_ids": ["C"]}` | the 3 hits in the order `chk_D_P_2_0_40`, `chk_D_P_2_40_80`, `chk_D_P_2_80_120` (equal rank, ordered by `chunk_id`) | holdout |
| AC-28 | the data of AC-19 | `find_evidence` with `doc_ids=[D]`, `parser_versions={D: A}`, query "scope emissions", `profile="fulltext"`, `k`=10 | the 2 chunks of A come back (as before this spec) | unit |
| AC-29 | the data of AC-19 | `find_evidence` with `doc_ids=[D, E]`, `parser_versions={D: A}`, query "scope emissions", `profile="fulltext"`, `k`=10, E has chunks and a state row | only D's chunks of A come back (E is left out, as before this spec) | unit |
| AC-30 | document D with only parser P, a chunker-"1" section covering chars 0 to 500 and a chunker-"2" section covering 0 to 300 (one chunk each), a `value_citations` row at char 100 with `passage_id` null and `doc_id` D | `learn_sections` runs | the new `section_hits.section_id` is the chunker-"2" section's | unit |
| AC-31 | an upload whose reading ends with `status` "ready" while the parser label is "docling=2.1" | the row is read | `desk_uploads.parser_version` is "docling=2.1" | unit |
| AC-32 | the upload of AC-31, the label now "pypdf" | a second turn asks about the upload | `count(document_chunks)` for the upload is unchanged | unit |
| AC-33 | the upload of AC-32 | the chunks of the upload are read | all have `parser_version` "docling=2.1" | unit |
| AC-34 | the upload of AC-31 containing a table | the second turn of AC-32 | the chunk holding the table is in a section of `kind` "table" | unit |
| AC-35 | a `desk_uploads` row at the revision before the migration (null label), the current label "pypdf" | a turn asks about it | the row's `parser_version` becomes "pypdf" | unit |
| AC-36 | the upload of AC-31 | it is deleted (`_delete_upload`) | no `document_index_state` row for its doc id remains | unit |
| AC-37 | a funnel document `d`, parser "pv", chunker "2", one chunk of chars 12 to 90 with at most 3 sentences | `chunks_for([d])` runs | the chunk id is `chk_d_pv_2_f12_90` | unit |
| AC-38 | the chunk of AC-37 with 4 sentences | `chunks_for([d])` runs | the chunk ids are `chk_d_pv_2_f12_90#s0` and `chk_d_pv_2_f12_90#s1` | unit |
| AC-39 | the chunk of AC-37 and a document without a parser version | `chunks_for` runs | the chunk id is `chk_d_none_2_f12_90` | unit |
| AC-40 | document d; `chunks_for([d])` run under chunker "2" and its N passages passed to `passage_vectors`, then `chunks_for([d])` under a patched chunker "3" and passed again | the second call ends | the embedder's second call received all N texts | unit |
| AC-40b | the data of AC-40 | `chunk_embeddings` is read | it holds 2N rows for the passages of both runs | unit |

Must not change: pinned reads (AC-28, AC-29); `section_hits` and their `section_id` values (AC-12); documents with one parser version and one chunker version (AC-13, AC-27); the old unpinned read of a document without a state row (AC-26); the stale listing of a chunker bump (AC-18).
