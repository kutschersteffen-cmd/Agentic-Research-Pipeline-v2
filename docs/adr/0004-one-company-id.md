# One company id: the registry UUID, everything else is an alias

Status: Proposed (audit bundle H10, finding B4-10; the owner chose "Merge fixes and repair, ADR next" on 2026-12-20)

## Context

Three company tables and three id styles live side by side in Postgres:

- `companies` (registry, `company_id` UUID) with its aliases in `company_identifiers` (ISIN, CIK, LEI, TICKER, UNIVERSE, MERGED_INTO).
- `legacy_companies` (class `CompanyModel`), the portfolio store's table, keyed by universe id (`isin_DE0007236101`).
- `stw_companies`, StewardIQ's table, keyed by its own ids (`wrdemo_basf`); `stw_engagements`, `vote_meetings` and `vote_documents` reference those.

`securities` points at both `legacy_companies` (text) and `companies` (`company_uuid`). Text keys are spelled differently: UNIVERSE aliases are stored upper-case (`ISIN_AEA000201011`), `portfolio_observations` and `securities` lower-case, so a plain join matches nothing (0 of 2,538 `portfolio_observations` keys match exactly, all 2,538 match case-insensitively on the demo pack). `arp db check-postgres` reports 438 holdings and 47 securities without a company.

A merge has to know every one of these places. Spec `company-merge-fixes` moves the UUID foreign keys and a fixed list of text columns; any new text key is a new place to forget.

## Decision

1. **The registry UUID (`companies.id`) is the only company id.** Every table that names a company holds it as a UUID column with a foreign key. Names, universe keys, ISINs and StewardIQ ids are identifiers in `company_identifiers` (new scheme `STEWARDIQ` for the `wrdemo_*` style), looked up through `company_for` / `resolve_ref`, never joined as text.
2. **New tables never take a text company key.** Review rule: a new `company_id` column is `uuid` with `ForeignKey("companies.id")`. `arch_guard` gets a check for it (columns named `company_id` or `company_uuid` that are not UUID-typed fail, against an allowlist that shrinks to empty).
3. **Existing text keys move in three steps, one PR each:** (a) add `company_uuid` beside the text key and backfill it from identifiers (`portfolio_observations`, `portfolio_events`, `document_chunks`, `securities`, `vote_*`, `stw_*`), writers set both; (b) readers use the UUID, merge stops listing the text column; (c) drop the text column and `legacy_companies`. Each step is `risk:high` (data) and idempotent.
4. **One spelling until step (c):** identifiers and text keys compare through `normalise_identifier` (upper-case); no new lower-case key is written.
5. **Naming:** `CompanyModel` is renamed `LegacyCompanyModel`; GLOSSARY gets entries for Company, Universe id and Alias.

## Consequences

- Merge becomes the foreign-key loop only; the text-column list in `company_merge.py` shrinks with each step and disappears at (c).
- The ledger, search and holdings read one id; no case-insensitive join workarounds.
- Cost: three migrations over tables of up to 170k rows (`portfolio_observations`), a backfill that can leave rows without a match (47 `legacy_companies` have no registry company): those get a registry company created from their universe key, or stay NULL and listed by `arp db check-postgres`.
- StewardIQ keeps its ids as aliases, so its screens and the vote data keep working while the table is reshaped.

## Not decided here

Whether `stw_companies` is merged into `companies` (a StewardIQ client is a company with extra fields) or stays as a profile table keyed by the UUID. It is the largest step and gets its own spec.
