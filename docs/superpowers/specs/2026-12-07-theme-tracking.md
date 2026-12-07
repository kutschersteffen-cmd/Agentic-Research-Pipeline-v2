# Theme tracking: follow the catalog's themes in the radar's texts

Status: Draft
Slug: `theme-tracking`
Risk: `risk:normal` for every slice (no new table, no Alembic revision: tracking lives in `app_documents`).
Size: M as a feature, delivered as three slices of size S (see `## Slices`).
Basis: the owner's question of 2026-12-07 13:13–13:28 Berlin about Robeco's Dynamic Theme Machine. Robeco follows a
mostly fixed list of about 100 investment themes and measures from texts how each one develops and which companies
belong to it. The owner agreed ("Ja lass uns das bauen") to the recommendation: our radar invents its themes anew from
every scan; instead, measure every theme of our catalog in the radar's texts, with trend, companies, roles and
evidence, and show it per theme and per company.

## Decisions for the owner

1. **How a text is matched to a theme.** Default taken: a tag matches a theme when the theme's normalised name occurs
   in the tag's normalised label and claim as whole words, or when the embedding cosine between the tag and the theme
   text is at least `theme_tracking_min_similarity` (default `0.6`, the same local embedding model the radar's
   clustering uses). No model call decides a match.
2. **Which companies get a role.** Default taken: one role call (the radar's existing `classify_company_role`) per
   theme-company pair in the period, at most `theme_tracking_max_role_calls` (default `100`) per tracking run, most
   mentioned pairs first. Pairs beyond the cap are listed without a role.
3. **No stock scoring, no portfolio.** Sentiment, an alpha model, an optimizer and theme rotation into holdings are
   Robeco's portfolio part and stay out (see Non-goals).

## Why

The radar (`arp/emerging_themes`) clusters each scan's tags into new topics. That finds new themes, but it cannot say
how a theme we already know is developing, because a cluster's label changes from scan to scan. The catalog
(`arp theme-catalog`, 193 seed themes) lists the themes we care about but has no signal at all. Tracking joins the two:
the catalog fixes the list, the radar's texts measure it.

## What the user can do afterwards

1. After every radar scan, see for each catalog theme how many of the scan's texts speak about it, its share, and a
   trend flag (`new`, `accelerating`, `rising`, `steady`, `cooling`), with up to six scans of history.
2. Run the same tracking by hand on an earlier radar run (for example one imported with the demo pack).
3. See per theme which companies the texts name, with a role (beneficiary, enabler, …) and quoted evidence.
4. See per company, in its ledger, the tracked themes it appears in, with role, trend and evidence.
5. Promote a radar candidate and find it in the catalog straight away, so it is tracked from the next scan on.

## What exists today (`origin/main` `504744c`)

- `execute_emerging_themes_run` (`arp/emerging_themes/pipeline.py`) writes the run's `mentions.jsonl` and
  `extracted_tags.jsonl` into the run dir, resolves companies with `_resolve_entity_companies(all_tags, mentions_by_id,
  companies)`, then clusters. `current_period()` gives the ISO week key (`2026-W49`). The run manifest
  (`RunManifest`, `arp/schemas/common.py`) has `run_type` (`emerging_themes`) and `created_at`.
- `ExtractedTag` has `mention_id`, `label`, `claim`, `quote`, `grounded`; `RawMention` has `source_type`, `url`,
  `published_at`; `SOURCE_CATEGORY` maps a source type to one of `news`, `filings`, `regulators`, `research`, `jobs`.
- `classify_company_role(company, company_tags, theme_name, theme_description, llm)`
  (`arp/emerging_themes/company_role.py`) returns a `CompanyRoleAssessment` (`role`, `rationale`) or `None`.
- `arp/emerging_themes/radar.py` has the trend constants `BASELINE_SCANS = 4`, `SD_FLOOR = 0.01`,
  `ACCELERATING_AT = 8.0`, `RISING_AT = 3.0`, `COOLING_Z = -1.0`, `HISTORY_SCANS = 6` and the flag order
  `accelerating, rising, new, steady, cooling`.
- `embed_texts(texts)` (`arp/retrieval/embeddings.py`) embeds with the local fastembed model.
- The catalog (`arp/domains/rd_lab/theme_catalog.py`, namespace `theme_catalog` in `app_documents`) with `normalise`,
  `load_records`, `import_rows`, statuses `candidate`, `drafted`, `failed`, `merged`; page `#/taxonomy/catalog`
  (`frontend/src/components/ThemeCatalogView.tsx`); API `GET /api/theme-catalog`.
- `promote_candidate` (`arp/emerging_themes/pipeline.py`) turns a radar candidate into a draft taxonomy; called by
  `POST /api/emerging-themes/runs/{run_id}/candidates/{theme_id}/promote` and the CLI.
- The Company Ledger's "Activities & themes" tab (`tab=activities`, `_activities` in `arp/db/company_ledger.py`,
  `ActivitiesContent`, `LedgerTabs.tsx`). `resolve_ref(session, "UNIVERSE:<id>")` / `"TICKER:<t>"` map a universe
  company to its company UUID.
- `load_company_universe(path)` (`arp/universe.py`) reads a universe CSV or JSON into `CompanyRef`s.
- `ARP_STANDINS_DIR` (`arp/standins.py`) answers model calls from `model/<OutputModel>.json`.

## Goals

- G1: every radar scan measures every catalog theme (statuses `candidate`, `drafted`, `failed`) in the scan's tags.
- G2: per theme and tracked period: mention count, share, source mix, companies, evidence; across periods a trend flag
  computed exactly like the radar's.
- G3: tracking can be run by hand on an existing radar run, and a rerun for the same period replaces it.
- G4: companies get a role per theme from the existing role classifier, within a call cap.
- G5: an API and the catalog page show the tracked themes; the Company Ledger shows a company's tracked themes.
- G6: a promoted radar candidate becomes a `drafted` catalog candidate.

## Non-goals

- No sentiment score, stock score, optimizer, portfolio or backtest.
- No new sources (earnings-call transcripts need a licence first) and no change to how the radar fetches or tags.
- No new themes created by tracking; tracking never writes the catalog (promotion in G6 is the only new write).
- No change to the radar's clusters, flags, candidates or its page.
- No new table or Alembic revision; no edit of tracked data in the UI.

## Anti-goals (must stay true)

- A tracking error never fails or changes the radar run: the run finishes as it would without tracking.
- `GET /api/emerging-themes/radar`, `GET /api/theme-catalog` and the ledger's other tabs answer as today.

## Design

Code: `arp/domains/rd_lab/theme_tracking.py` (matching, records, trend, roles), re-exported from
`arp/domains/rd_lab/public.py`; CLI `arp/cli/theme_tracking.py` registered as `arp theme-tracking`; router
`arp/api/routers/theme_tracking.py`. The radar pipeline is a legacy package and may not import a domain, so the live
step is a hook in `arp.platform.hooks` registered in `runtime/container.py::wire()`, like `register_extraction_runner`.

### Settings (`arp/config.py`)

| Setting | Default | Meaning |
|---------|---------|---------|
| `theme_tracking_enabled` | `true` | run tracking at the end of every radar run's tagging |
| `theme_tracking_min_similarity` | `0.6` | embedding cosine for a match; a value `>= 1` turns embedding matching off and never loads the model |
| `theme_tracking_max_role_calls` | `100` | role calls per tracking run; `0` means none |

### Tracking one period

Input: the catalog's records with status `candidate`, `drafted` or `failed` ("tracked themes"); a run's mentions and
tags; companies per mention as `_resolve_entity_companies` gives them for those tags, mentions and a universe (an empty
universe gives none).

1. Theme text = `name`, plus `. ` and `description` when the description is not empty. Tag text = `label` + `. ` +
   `claim`.
2. A tag matches a theme when (a) `" " + normalise(theme name) + " "` is a substring of `" " + normalise(tag text) +
   " "` (`normalise` from `theme_catalog.py`), or (b) embedding matching is on and the cosine of the two texts'
   embeddings is `>= theme_tracking_min_similarity`. A tag can match several themes.
3. A mention counts for a theme when at least one of its tags matches. `mention_count` = such mentions;
   `total_mentions` = distinct `mention_id`s in the run's `mentions.jsonl`; `share = mention_count / total_mentions`.
   `source_counts` = those mentions per `SOURCE_CATEGORY`.
4. Companies of a theme = the union of the companies of its counted mentions; per company `mention_count` = its counted
   mentions. `company_uuid` = `resolve_ref` of `UNIVERSE:<company_id>`, else of `TICKER:<ticker>` when the
   `CompanyRef` has one, else null.
5. Evidence = the matching tags with `grounded` true, as `{mention_id, url, quote, published_at}`, ordered by
   `published_at` descending (missing last), then `mention_id`; at most 5 per theme and 3 per theme-company pair
   (a company's evidence = matching grounded tags of mentions naming it).
6. Roles: pairs (theme, company) ordered by company `mention_count` descending, then theme name, then `company_id`;
   the first `theme_tracking_max_role_calls` pairs get one `classify_company_role` call each with the pair's matching
   tags (theme name and description as given). The result sets `role` and `role_rationale`; `None` or an exception
   leaves both null and the run goes on.
7. Stored with `JsonDocumentRepo(dsn, "theme_tracking")`, key = period, one document:
   `{period, run_id, tracked_at, total_mentions, themes: [{candidate_id, name, mention_count, share, source_counts,
   evidence, companies: [{company_id, company_uuid, name, mention_count, role, role_rationale, evidence}]}]}`, only themes
   with `mention_count > 0`, sorted by `candidate_id`; companies sorted by `mention_count` descending, then `name`.
   A second tracking of the same period replaces the document.

Live: after `_resolve_entity_companies` in `execute_emerging_themes_run`, when `theme_tracking_enabled` is true and the
hook is registered, the hook tracks period `current_period()` with the run's companies. Any exception in the hook is
logged and swallowed. An empty catalog tracks nothing and writes nothing.

### Trend across periods

Periods = the stored tracking documents' keys, sorted; `shown` = the last `HISTORY_SCANS`. For theme `t` at period index
`i`: `share(t, p)` is its stored share, `0` when absent; `baseline` = `share(t, q)` for the up to `BASELINE_SCANS`
periods before `i`; with no baseline, `burst = z = mean = 0`; else `mean` = their mean,
`z = (share(t, p_i) − mean) / max(pstdev(baseline), SD_FLOOR)`, `h` = the entropy of the theme's `source_counts` at
`p_i` divided by `ln 5` (`0` when it has no mentions), `burst = max(0, z) · (1 + h) · ln(1 + mention_count)`.
Flag at the latest period: `new` when the first period in which `t` has `mention_count > 0` is the latest; else
`accelerating` when `burst >= ACCELERATING_AT`; `rising` when `>= RISING_AT`; `cooling` when `z <= COOLING_Z`; else
`steady`. A theme with no mentions in `shown` is not listed. Values in output are rounded to 4 decimals.

### Commands (`arp theme-tracking`)

- `run <run_id> [--universe <file>]`: tracks the run's period, the ISO week (UTC) of the run manifest's `created_at`
  in `current_period()`'s format, with the companies of `--universe` (none without it). Errors, exit 1, nothing
  written, checked in this order: `unknown run <run_id>`, `not a radar run` (run type is not `emerging_themes`),
  `empty catalog` (no tracked theme), `no tags in run <run_id>`. Success, exit 0:
  `tracked <period>: <k> of <c> themes mentioned in <n> texts` (`k` themes with `mention_count > 0`, `c` tracked themes,
  `n` = `total_mentions`).
- `list`: no tracking document → exit 1, `no tracking`. Else one line per listed theme in API order:
  `<flag>  <share as percent, 1 decimal>%  <name>  (<mention_count> mentions, <company count> companies)` for the latest
  period; last line `<t> themes over <p> periods` (`p` = number of stored periods).

### API (all need an authenticated user, else 401)

- `GET /api/theme-tracking` → `{"periods": shown, "themes": [{candidate_id, name, flag, share, baseline_share, burst,
  mention_count, company_count, history: [{period, mention_count, share}] one per shown period}]}`; `share`,
  `mention_count`, `company_count` are the latest period's (0 when absent there); `baseline_share` = `mean`. Sorted by
  flag order, then `burst` descending, then `candidate_id`. No tracking → `{"periods": [], "themes": []}`.
- `GET /api/theme-tracking/themes/{candidate_id}` → `{candidate_id, name, flag, period, companies, evidence}` from the
  latest period in which the theme has mentions; `companies` and `evidence` as stored. A theme not listed by
  `GET /api/theme-tracking` → 404 `{"detail": "Theme not tracked"}`.
- Ledger: `ActivitiesContent` gets `tracked_themes: [{candidate_id, name, flag, period, mention_count, role,
  role_rationale, evidence}]`: for each theme listed by `GET /api/theme-tracking`, the latest period whose document has
  a company entry with this company's `company_uuid`; its values from that entry; `flag` the theme's flag. Sorted by flag
  order, then `name`. Empty list when none.

### Promotion into the catalog (G6)

After `promote_candidate` succeeds (API and CLI), the catalog gets the row name = `theme_name`, description =
`description`, source `arp-radar`, url empty, matched as `import` matches. A new or matched candidate with status
`candidate` or `failed` becomes `drafted` with the promoted `taxonomy_id`; a matched `drafted` candidate keeps its own.
A catalog error is logged; the promotion still answers as today.

### Pages

- `#/taxonomy/catalog`: three columns after Status: `Trend` (the flag, `—` when not listed), `Share` (latest share as
  percent with 1 decimal, `—` when not listed), `Companies` (latest company count, `—` when not listed). A listed row has
  a `Details` button that expands below it the theme's companies (name; a link to `#/companies/<company_uuid>` when the
  UUID is set; role or `no role`) and its evidence (quote, linked to `url`).
- Company Ledger, "Activities & themes": a section `Tracked themes` after the existing content: one row per
  `tracked_themes` entry (name, flag, role or `no role`, mention count, period) with its evidence quotes linked to their
  urls; `No tracked themes yet.` when the list is empty.

## Slices

| Slice | Content | Rows | Risk |
|-------|---------|------|------|
| 1 | Settings, matching, records, trend, `run`, `list`, live hook | AC-1..AC-19, AC-36, AC-37 | normal |
| 2 | Roles, company UUIDs, API, ledger content, promotion into the catalog | AC-20..AC-31, AC-38 | normal |
| 3 | Catalog page columns and details, ledger section | AC-32..AC-35, AC-39 | normal |

## Acceptance

Fixtures. "Catalog C1" = catalog candidates `Hydrogen` (description empty), `Solar Power`, `Water` (all `candidate`)
and `Old` (`merged`). "Run R" = a run created with `create_emerging_themes_run` and created_at `2026-12-02T10:00:00Z`
(period `2026-W49`), whose `mentions.jsonl` has mentions m1..m4 (m1, m2 `news`, m3 `edgar_fts`, m4 `news`) and whose
`extracted_tags.jsonl` has tags, all `grounded` true: m1 `green hydrogen plant` / claim naming `Acme`, m2 `hydrogen
electrolysers` / naming `Beta`, m3 `solar power auction` / naming `Acme`, m4 `bank results` / naming nobody. "Universe U"
= companies `ACME` (name `Acme`, ticker `ACM`) and `BETA` (name `Beta`). Unless a row says otherwise,
`ARP_THEME_TRACKING_MIN_SIMILARITY=1` (term matching only) and `ARP_THEME_TRACKING_MAX_ROLE_CALLS=0`. "Tracked"
means `arp theme-tracking run` on that run. "Run R2" = like R with created_at `2026-12-09T10:00:00Z` (period `2026-W50`).

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | catalog C1, run R | `arp theme-tracking run R --universe U` | exit 0; prints `tracked 2026-W49: 2 of 3 themes mentioned in 4 texts` | holdout |
| AC-2 | AC-1 done | read `app_documents` namespace `theme_tracking` key `2026-W49` | `total_mentions` 4; themes `Hydrogen` with `mention_count` 2, `share` 0.5 and `Solar Power` with `mention_count` 1, `share` 0.25; no entry for `Water` or `Old` | holdout |
| AC-3 | AC-1 done | same document | `Hydrogen`'s companies are `Acme` and `Beta`, each `mention_count` 1, `role` null | holdout |
| AC-4 | AC-1 done | same document | `Hydrogen`'s `source_counts` is `{"news": 2}`; `Solar Power`'s is `{"filings": 1}` | holdout |
| AC-5 | catalog C1, run R | `run R` without `--universe` | exit 0; every theme's `companies` list is empty | holdout |
| AC-6 | AC-1 done | `run R --universe U` again | same printed line; the namespace still has one document for `2026-W49` | holdout |
| AC-7 | catalog C1 | `run run_unknown` | exit 1; prints `unknown run run_unknown` | holdout |
| AC-8 | catalog C1; an `extraction` run X | `run X` | exit 1; prints `not a radar run` | holdout |
| AC-9 | empty catalog, run R | `run R` | exit 1; prints `empty catalog`; namespace `theme_tracking` empty | holdout |
| AC-10 | catalog C1; run R with an empty `extracted_tags.jsonl` | `run R` | exit 1; prints `no tags in run R` (R's id) | holdout |
| AC-11 | catalog with candidate `Solar` only; run R | `run R` | the `Solar` entry has `mention_count` 1 (`solar power auction` matches) | holdout |
| AC-12 | catalog with candidate `Sol` only; run R | `run R` | prints `tracked 2026-W49: 0 of 1 themes mentioned in 4 texts` (`sol` is not a whole word of any tag) | holdout |
| AC-13 | AC-1 done | `arp theme-tracking list` | 3 lines: `new  50.0%  Hydrogen  (2 mentions, 2 companies)`, `new  25.0%  Solar Power  (1 mentions, 1 companies)`, `2 themes over 1 periods` | holdout |
| AC-14 | no tracking document | `list` | exit 1; prints `no tracking` | holdout |
| AC-15 | catalog C1; tracked R, then R2 whose tags give `Hydrogen` 0 mentions and `Solar Power` 1 of 4 | `list` | first line starts `cooling` and names `Hydrogen`; a line `steady  25.0%  Solar Power  (1 mentions, 1 companies)`; last line `2 themes over 2 periods` | holdout |
| AC-16 | stored documents for 5 periods in which `Hydrogen` has shares 0.1, 0.1, 0.1, 0.1, then 0.5 with 8 mentions, all `news` | `GET /api/theme-tracking` | `Hydrogen` has `flag` `accelerating`, `baseline_share` 0.1, `burst` 87.8890 (z = 40, h = 0, ln 9) | holdout |
| AC-17 | stored documents for 7 periods, `Water` mentioned only in the first | `GET /api/theme-tracking` | `periods` has the last 6 keys; no entry for `Water` | holdout |
| AC-18 | catalog C1 with `ARP_THEME_TRACKING_MIN_SIMILARITY=0.6`; embeddings patched so the tag `bank results` has cosine 0.7 with `Water` and 0.1 with the rest | track run R | `Water` has `mention_count` 1 | unit |
| AC-19 | catalog C1; a radar run through `execute_emerging_themes_run` with stand-in tags as run R and universe U, `theme_tracking_enabled` true | the run finishes | its status is `completed`; a `theme_tracking` document for the run's period exists with `Hydrogen` `mention_count` 2 | unit |
| AC-20 | catalog C1, run R, `ARP_THEME_TRACKING_MAX_ROLE_CALLS=100`, `model/CompanyRoleAssessment.json` = `{"output": {"role": "enabler", "rationale": "Builds plants."}}` | `run R --universe U` | every company entry has `role` `enabler` and `role_rationale` `Builds plants.` | holdout |
| AC-21 | as AC-20 with `ARP_THEME_TRACKING_MAX_ROLE_CALLS=1` | `run R --universe U` | exactly one company entry has a role: `Acme` under `Hydrogen` (pairs tie on mentions; `Hydrogen` sorts before `Solar Power`, `ACME` before `BETA`) | holdout |
| AC-22 | as AC-20 with the stand-in `{"error": "boom"}` | `run R --universe U` | exit 0; every `role` null | holdout |
| AC-23 | AC-1 done; company `ACME` in the database with identifier `UNIVERSE:ACME` | `run R --universe U` | `Acme`'s `company_uuid` is that company's UUID; `Beta`'s is null | holdout |
| AC-24 | AC-1 done | `GET /api/theme-tracking` as any logged-in user | 200; `periods` `["2026-W49"]`; `themes` names `Hydrogen`, `Solar Power` in that order (both `new`, burst 0, ids decide), each `history` one entry | holdout |
| AC-25 | not logged in | `GET /api/theme-tracking` | 401 | holdout |
| AC-26 | no tracking document | `GET /api/theme-tracking` | 200; `{"periods": [], "themes": []}` | holdout |
| AC-27 | AC-1 done | `GET /api/theme-tracking/themes/<Hydrogen id>` | 200; `period` `2026-W49`; `companies` names `Acme`, `Beta`; `evidence` has 2 entries with the quotes of m1's and m2's tags | holdout |
| AC-28 | AC-1 done | `GET /api/theme-tracking/themes/<Water id>` | 404; `{"detail": "Theme not tracked"}` | holdout |
| AC-29 | AC-23 done | `GET /api/companies/<ACME UUID>/ledger?tab=activities` | `content.tracked_themes` has 2 entries: `Hydrogen` then `Solar Power`, each `flag` `new`, `period` `2026-W49`, `mention_count` 1 | holdout |
| AC-30 | a company with no tracked theme | same request for it | `content.tracked_themes` is `[]`; `classifications` and `themes` as on `main` | holdout |
| AC-31 | empty catalog; a radar candidate `Tidal Power`; stand-in activities for promotion | promote it through `POST /api/emerging-themes/runs/{run_id}/candidates/{theme_id}/promote` | 200 as on `main`; `arp theme-catalog list` shows `Tidal Power` with status `drafted` and `-> <the promoted taxonomy id>` | holdout |
| AC-32 | demo data, AC-1's tracking | open `#/taxonomy/catalog` | `Hydrogen`'s row shows Trend `new`, Share `50.0%`, Companies `2`; `Water`'s row shows `—` in all three | evaluator |
| AC-33 | same | click `Details` on `Hydrogen` | below the row: `Acme` and `Beta` each with `no role`, and two quotes, each a link to its mention's url | evaluator |
| AC-34 | AC-23's company | open `#/companies/<ACME UUID>` tab "Activities & themes" | a `Tracked themes` section with rows `Hydrogen` and `Solar Power`, each showing `new`, `no role`, `1` mention, `2026-W49` and a linked quote | evaluator |
| AC-35 | a company with no tracked theme | same tab | the section reads `No tracked themes yet.` | evaluator |
| AC-36 | catalog C1; `theme_tracking_enabled` true; the hook patched to raise | a radar run through `execute_emerging_themes_run` | the run's status is `completed` and its clusters are saved as without tracking | unit |
| AC-37 | `ARP_THEME_TRACKING_MIN_SIMILARITY=1` | `run R` | `embed_texts` is never called (patched to raise) and exit is 0 | unit |
| AC-38 | AC-1 done | `GET /api/theme-catalog` and `GET /api/emerging-themes/radar` | same responses as on `main` for the same data | holdout |
| AC-39 | demo data | open `#/taxonomy/catalog` with no tracking stored | the table renders as before plus the three columns, all `—`; no error | evaluator |

Must not change: the radar run (AC-36), the radar and catalog APIs (AC-38), the ledger's existing activities content
(AC-30).
