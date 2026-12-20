# Company merge fixes (audit bundle H10)

Status: Approved (self-approved 2026-12-20 after one spec-critic pass and its 19 findings, under the owner's standing rule of 2026-11-28 that threads approve their own specs; the owner also chose "Merge fixes and repair, ADR next" on the H10 card of the audit report the same day)
Slug: `company-merge-fixes`
Risk: `risk:high` (data: `arp db companies merge` rewrites rows; a one-off repair command rewrites rows of databases already merged; no DDL, no Alembic revision)
Size: `M`, one PR. The ADR "one company id" (audit B4-10) is a separate docs PR after this one.
Audit rows: B2-F01, F02, F03, F04, F06, F07, F09 (= B4-01), F10, E11. Source: `audit-2026-12-20/REPORT.md` section H10, repros in `B2/repro-F/` and `B4/merge_test.txt`.

## Summary

`arp db companies merge KEEP DROP` is how duplicate companies are joined. The audit found it fails on the common
case (the pair share a run), leaves document chunks and text ids on the dropped id (search then finds nothing for the
survivor), does not refuse `merge X X`, and the screens around it list merged-away companies or understate holdings.
This spec fixes the merge, the three places that keep using a merged-away id, two ledger/import gaps and the ISIC 5
mapping, and adds a dry-run-first command that repairs databases already merged.

## What changes

1. **Merge removes collisions before it re-points** (F01). For every column that references a company (UUID foreign keys
   and `company_uuid` columns), `drop`'s rows that would break a unique constraint, unique index (not partial) or primary
   key once moved are deleted first; `keep`'s row stays. Covers `run_companies`, `run_held_documents`,
   `company_theme_exposures`, `company_relations` (any kind, not only between the pair) and any other table with such a
   key, found from the database's own constraints, so a table added later is covered. The `run_companies.ref` JSON of
   the surviving row is not touched. The existing handling of classifications and current facts stays.
2. **Merge moves text and JSON ids** (F09 = B4-01). Exactly these text columns, when they hold the UUID as a string, are rewritten
   from `drop` to `keep`: `document_chunks.company_id`, `portfolio_events.company_id`, `portfolio_observations.company_id`,
   `desk_uploads.saved_company_id` and `detected_company_id`, `ontology_action_logs.company_id`. In `app_documents` of
   namespace `theme_tracking`, every occurrence of `drop`'s UUID in the payload becomes `keep`'s.
3. **Merge refuses nonsense** (F02). `merge` raises `ValueError` and changes nothing for: `keep == drop` (`cannot merge a company into itself`),
   an unknown id (`unknown company <id>`), a `keep` or `drop` that was merged into another company (`<id> was merged into <survivor>`). A
   legacy alias that names its own company is not a merge. The CLI prints the message to stderr and exits 1.
4. **Approved facts survive** (F10). When both companies have a current fact for one (field, period, basis), the one with
   the higher review rank stays current: `approved`/`edited` over `auto_accepted` over `pending_review`/`held`; on a tie
   `keep`'s fact stays.
5. **Runs follow merges** (F03). `RunStore.save_companies` replaces an `entity_id` that was merged away with the final survivor (a chain B into A, A into Z gives Z), in the stored row and in the returned ref.
6. **Merged-away companies leave the list and search** (F04). `GET /api/company-list` (rows and `total`) and
   `GET /api/companies` skip a company some other company absorbed, and `MERGED_INTO` aliases are not shown as
   identifiers in search hits. `GET /api/companies/{B}` for a merged-away B keeps returning the survivor's record (unchanged).
7. **Holdings tab sums share classes** (F06). Per holder, the positions of the holder's latest snapshot on or before today that match the company are summed; a null weight counts as 0, and the sum is null when every matching weight is null.
8. **ETF constituent imports carry the ISIN** (F07). `Holding.isin` is set, so `holdings.company_id` is filled when the ISIN
   is in the registry (`arp portfolio import-constituents`, `portfolio/constituent_import.py`); the ledger's holder list also reads portfolios that have no holder record (`store.list_portfolios()`).
9. **ISIC 5 from a mapping table** (E11). `arp db companies enrich --isic5` maps a NACE 2.1 class through
   `backend/arp/db/reference/nace21_isic5.csv` (with `scripts/build_nace21_isic5.py`, both added by this PR) instead of reusing its digits. No official NACE 2.1 to ISIC 5 table is
   published yet, so the table is chained from the three official tables in the repo and in `arp-demo-data`
   (Eurostat NACE 2.1 to 2, UN NACE 2 to ISIC 4, UN ISIC 4 to ISIC 5) by `scripts/build_nace21_isic5.py`. A class is
   listed when the chain ends in one ISIC 5 class (`unique`) or in several of which one has the class's own digits
   (`same_code`); other classes get no ISIC 5 code. The structure CSV given to `--isic5` still has to contain the code.
10. **Repair command** `arp db companies repair-merged [--apply]`. For every `MERGED_INTO` alias (survivor, merged-away id)
    it runs the row-moving part of the merge again (items 1 and 2, same rules). Without `--apply` it runs in a
    transaction that is rolled back and prints the counts; with `--apply` it commits. Output, one line per table and
    column that has rows to change, then a total line.

## Non-goals

- One company id for all three company tables (ADR in the follow-up docs PR).
- Restoring facts and classifications that `merge X X` closed before this fix (listed by the repair command, not changed).
- Closing ISIC 5 rows an earlier `enrich --isic5` wrote by digit reuse; they stay and the PR says how many there may be.
- Un-merging.
- A new Alembic revision, new API fields, or UI changes.

## Acceptance

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | Postgres at head; companies A and B both in `run_companies` of run `r1`, each with one `run_results` row | `arp db companies merge A B` | exit 0 | holdout |
| AC-1b | the same | the same merge | `run_companies` of `r1` has one row, company A, `ref` unchanged | holdout |
| AC-1c | the same | the same merge | both `run_results` rows have company A | holdout |
| AC-2 | A and B both `supplier_of` company X with the same `effective_date` and `published_at` | the same merge | exit 0; one `company_relations` row `A -> X` remains; none names B | holdout |
| AC-3 | A and B both in `company_theme_exposures` for run `r1`, node `n1` | the same merge | exit 0; one row for A, none for B | holdout |
| AC-3b | A and B both in `run_held_documents` for run `r1`, doc `d1` | the same merge | exit 0; one row for A, none for B | holdout |
| AC-4 | A has a document with 3 rows in `document_chunks` whose `company_id` is `str(B)`, and B's own 2 documents' chunks the same | the same merge | all chunks of those documents have `company_id = str(A)`; `count(*) where company_id = str(B)` is 0 | holdout |
| AC-5 | a row each in `portfolio_events`, `portfolio_observations`, `ontology_action_logs` whose company id text is `str(B)`, and a row naming another company | the same merge | the rows of B hold `str(A)`; the other company's row is unchanged | unit |
| AC-5b | a `desk_uploads` row with `saved_company_id` and `detected_company_id` both `str(B)` | the same merge | both columns hold `str(A)` | unit |
| AC-6 | an `app_documents` row (namespace `theme_tracking`) whose payload names `str(B)` twice, and a row of another namespace naming it | the same merge | the `theme_tracking` payload has `str(A)` in both places and no `str(B)`; the other namespace's payload is unchanged | unit |
| AC-7 | company A | `arp db companies merge A A` | exit 1; stderr `cannot merge a company into itself` | holdout |
| AC-7b | the same, A with one current fact and one current classification | the same | both are still current (`valid_to` null); no `MERGED_INTO` alias on A | holdout |
| AC-8 | B already merged into Z | `arp db companies merge B Y` | exit 1; stderr `<B> was merged into <Z>` with the UUIDs; Y keeps its identifiers | holdout |
| AC-9 | Y already merged into Z | `arp db companies merge A Y` | exit 1; stderr `<Y> was merged into <Z>`; nothing changes | unit |
| AC-9b | a random UUID that is no company | `arp db companies merge A <uuid>` | exit 1; stderr `unknown company <uuid>` | unit |
| AC-10 | A has a current `auto_accepted` fact, B an `approved` fact for the same field, period and basis | merge A B | A has one current fact for the key: B's value, status `approved`; A's old fact has `valid_to` set | unit |
| AC-11 | the same, with B `pending_review` and A `approved` | merge A B | A's fact stays current; B's is closed | unit |
| AC-12 | the same, both `approved` | merge A B | A's fact stays current | unit |
| AC-13 | A merged B earlier; a run's `CompanyRef` has `entity_id = B` | `RunStore.save_companies` | the saved `run_companies` row has company A | unit |
| AC-13b | the same | the same call | the returned ref has `entity_id = A` | unit |
| AC-13c | B merged into A, then A merged into Z; `entity_id = B` | the same call | the saved row has company Z | unit |
| AC-14 | A absorbed B (clean merge), a third company C, all three names start `zz-merge-` | `GET /api/company-list?q=zz-merge-` | `total` is 2; the rows are A and C | holdout |
| AC-15 | the same | `GET /api/companies?q=zz-merge-` | B is not in the hits; no hit lists a `MERGED_INTO` identifier | holdout |
| AC-15b | the same | `GET /api/companies/{B}` | status 200, `id` is A (as on the merge base) | unit |
| AC-16 | a company with a `MERGED_INTO` alias that names itself (legacy `merge X X`) | `GET /api/company-list` | the company is still listed | unit |
| AC-17 | portfolio P holds two ISINs of company A at 2.1 % and 1.9 %, one snapshot date | `GET /api/companies/{A}/ledger?tab=holdings` | one row for P with `weight_pct` 4.0 | holdout |
| AC-17b | P holds A at 2.0 % on the latest date and 5.0 % on an earlier date | the same | `weight_pct` 2.0 | unit |
| AC-17c | P holds A in two positions, one with weight null, one 1.5 % | the same | `weight_pct` 1.5 | unit |
| AC-18 | a constituent file with one row whose ISIN is registered to company A | `arp portfolio import-constituents` for it | the portfolio's `holdings` row has `company_id` A | holdout |
| AC-18b | the portfolio of AC-18 has no holder record | `GET /api/companies/{A}/ledger?tab=holdings` | the tab lists the portfolio with its weight | holdout |
| AC-19 | `nace21_isic5.csv` | read it | header `nace21,isic5,rule`; every `rule` is `unique` or `same_code`; at least 500 rows; row `20.15` maps to `2012`; no row for `08.11` maps to `0811` (regression row: the file is added by this PR) | unit |
| AC-20 | a company with NACE 2.1 `20.15`, an ISIC structure CSV holding `2012` | `arp db companies enrich --isic5 <csv>` | stdout starts `0 sic, 1 isic5`; `companies show` lists `ISIC5 2012 -% mapped (nace_isic5)` | unit |
| AC-21 | a company with NACE 2.1 `08.11`, a structure CSV holding `0810` | the same | stdout starts `0 sic, 1 isic5`; `companies show` lists `ISIC5 0810` and no `ISIC5 0811` | unit |
| AC-21b | the same, the CSV lacking `0810` | the same | stdout starts `0 sic, 0 isic5` | unit |
| AC-22 | a database where B was merged into A before this change: chunks and a `portfolio_events` text id still on B, a run company filed on B after the merge (via `entity_id = B` on the old code path), and A and B both in `run_companies` of a second run | `arp db companies repair-merged` | exit 0 | holdout |
| AC-22b | the same | the same | stdout has the lines `document_chunks.company_id <n>`, `portfolio_events.company_id <n>`, `run_companies.company_id <n>` with the counts of the fixture and the last line `dry run: nothing written` | holdout |
| AC-22c | the same | the same, then count rows per table | row counts of every table equal those before the run | holdout |
| AC-22d | Y has an alias for X, and X (merged into Y) has an alias for Z (the old code allowed merging into a dead company); a `portfolio_events` text id names Z | `arp db companies repair-merged --apply` | the row holds Y's UUID (the final survivor), and a second run prints `nothing to repair` | unit |
| AC-23 | the same | `arp db companies repair-merged --apply` | exit 0; last line `repaired <n> rows`; no row of any table names B | holdout |
| AC-23b | the same, after AC-23 | `arp db companies repair-merged` | stdout is exactly `nothing to repair` | holdout |
| AC-24 | an alias `MERGED_INTO` that names its own company X, X's facts closed by it | `arp db companies repair-merged` | stdout has the line `self-merged: <X>`; X's closed facts stay closed | unit |
| AC-25 | A and B each with the same current classification, and `relation` rows between A and B in both directions | merge A B | A has one current row for that classification; no relation row between A and B remains | unit |
| AC-26 | a clean merge A B | read `company_identifiers` | A has a `MERGED_INTO` alias with B's UUID; `resolve_ref(B)` returns A | unit |
| AC-27 | the PR's diff | `git diff origin/main --stat -- backend/migrations/versions` | empty (no new revision) | unit |

Must not change: a merge of two companies that share nothing (the existing tests in `tests/test_company_link.py`
and `tests/test_company_enrich.py`, no edit or removal; AC-25, AC-26); `GET /api/companies/{B}` for a merged-away B (AC-15b).
