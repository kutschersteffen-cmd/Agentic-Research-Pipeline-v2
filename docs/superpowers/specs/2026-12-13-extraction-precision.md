# Extraction precision: Max mode reranks, word forms match, tagged totals, GHG table cross-check

Status: Approved (self-approved 2026-12-13 after three spec-critic passes, under the owner's standing rule)
Slug: `extraction-precision`
Risk: `risk:normal` (evidence ranking for Max mode and for word forms, one preset field gains US GAAP XBRL tags, one more
cross-source reference; no migration, no API model change)
Size: `M`, two slices, one PR each. Each PR says `Spec: extraction-precision`; a slice's PR runs only the rows of its
slice and the earlier slice. Starts after spec `transition-pipeline-v2` (PR #464) and spec `argus-profile-keys` are
merged (slice 1 builds on #464's `_tsquery` and `_bm25` and on the profile keys, slice 2 on #464's
`arp/checks/climate_math.py`).

## Summary

The owner wants Argus extraction as precise as possible (thread "Verbessere Argus-Extraktion auf CPU und GPU",
assessment page "Argus-Extraktion: Befunde und Plan"). Four gaps found on `main` plus PR #464, each small:

1. **Max mode does not rerank.** `MODES["max"]` (`arp/extraction/steps.py`) sets `rerank_enabled=True`, but the Argus
   evidence path (`field_graph.field_evidence` → `find_evidence`) reads only `settings.evidence_profile` (default
   `lean`), so the reranker never runs. Max costs more and ranks like Normal.
2. **Word forms do not match.** Full-text search uses `to_tsquery('simple', …)`: `emissions` does not find
   `emission` or `Emissionen`, `investments` does not find `Investitionen`. BM25 rescoring compares exact tokens and
   drops a fetched chunk whose score is 0.
3. **Tagged totals are never used.** `field_graph._try_tagged` takes a filer's own XBRL fact (SEC or ESEF) before any
   model call, and `build_references` adds the tagged fact as a cross-source reference, but no preset field has
   `xbrl_tags`, so neither ever fires.
4. **GHG tables are not cross-checked.** PR #464 reads scope 1, 2 and 3 from an ESRS E1-6 table
   (`arp/checks/climate_math.py`), but nothing on the Argus path uses it.

## What changes

### Slice 1: ranking

1. **Max mode reranks, on the Argus field path only.** `field_graph.field_evidence` passes `profile="rerank"` in its
   `EvidenceRequest` when `settings.rerank_enabled` is `True` and `settings.evidence_profile` is `"lean"`; otherwise
   it passes no profile, as today. `find_evidence` itself does not change, so `document_evidence` (R&D Lab), Research
   Desk turns, StewardIQ and `arp evidence search` keep their behaviour. Only `MODES["max"]` and an `.env` with
   `ARP_RERANK_ENABLED=true` set `rerank_enabled` today; at its default `False` nothing changes. Intended side
   effect: `arp golden-set retrieval --rerank` (and `--rerank-model`), which set `rerank_enabled`, now really rerank.
   Amendment to spec `argus-profile-keys`: its `reranker: "off"` also sets `rerank_enabled=False` in the run's
   effective settings, so a profile that turns the reranker off is not turned back on by Max (row AC-4c; the amendment
   line is added to that spec's mapping table in this spec's PR).
2. **Word forms.** In `arp/retrieval/evidence.py`:
   - For each word `_tsquery` adds on its own (a query or sub-query content word, or a one-word keyword or synonym),
     when the lower-cased word is at least 5 characters and all `str.isalpha()`: take its English and its German
     Snowball stem (`Stemmer.Stemmer("english")`, `Stemmer.Stemmer("german")`, from `pystemmer`, already a core
     dependency). A stem is used when it has at least 5 characters, differs from the lower-cased word, and is a prefix
     of the lower-cased word (so for `umsatzerlöse` the German stem `umsatzerlos` is not used, the English stem
     `umsatzerlös` is). Amendment 2026-12-13 (review of the slice 1 PR: recall@5 fell from 51.5 % to 48.5 %, the German
     stemmer cuts English words deeper, `interest` -> `inter`, `offsets` -> `offs`, `units` -> `unit`): the minimum
     was 4, and the German stem is used only when it is not shorter than the English stem, or the word has a
     non-ASCII letter or ends in `en`, `ung`, `ern`, `keit` or `heit`. Stemmer calls are serialised by a lock (a
     `Stemmer` has internal state and fields are searched on several threads). `_tsquery` adds `<stem>:*` for each
     stem used. Words of multi-word phrases stay exact. Examples: `emissions` adds `emiss:*` and `emission:*`;
     `emission` adds only `emiss:*`; `investments` adds `invest:*` and `investment:*`.
   - A word's document frequency (its idf in `_bm25`) counts the chunks that hold the exact word (and its UK/US
     spelling), not its stems (amended 2026-12-13). Only a word no chunk holds exactly takes the count with its stems,
     so its prefix hits do not score as rare. `expand_tsquery_word` (UK/US spellings) does not change.
   - `_bm25` keeps its signature. A chunk's hits per weight key are its exact token counts. Only a chunk with none of
     the keys as an exact token counts, for each key, the lower-cased tokens that start with one of the stems the same
     rule gives for that key (amended 2026-12-13). Term weights stay per key. So a chunk fetched only through a stem term
     is no longer dropped with score 0, and a chunk holding an exact word scores as it did before the stems.
     `_subquery_fulltext_order` counts a chunk's hits with the stems. Measured on the retrieval gold set (CI parse, 68
     spans, reproduced locally with docling): merge base recall@5 51.5 % and recall@12 75.0 %; stem hits counted next to
     exact ones 47.1 % and 73.5 % (the first version 48.5 % and 75.0 %); stem hits only for chunks without an exact hit
     51.5 % and 75.0 %. Stems in the candidate query alone (exact scoring) also gave 51.5 % and 75.0 %.
   - `keyword_tsquery` and `keywords_match` build on `_tsquery`, so the keyword filter of
     `extraction/preview_hits.py` matches word forms too.

### Slice 2: tagged totals and the GHG table

3. **US GAAP XBRL tags on one preset field** (`arp/presets/`):
   - `sch_transition_capex.tc_rnd_total`: `us-gaap:` + each of `RND_TAGS` (`arp/ingestion/xbrl.py`), nothing else.
   The field goes up one `version`. Accepted: an SEC filer's tagged R&D expense replaces the model's reading for this
   field. `xbrl_facts_enabled` stays as it is (default `True`). No existing test changes for this (no preset in the
   `test_ac47_existing_presets_unchanged` snapshot is touched).
4. **GHG table reference.**
   - `arp/checks/climate_math.py` gets `ghg_values_by_year(text, tables) -> dict[str, dict[int, float]]`: for the keys
     `scope1_mt`, `scope2_mt`, `scope3_mt` (rows classified by the existing `_classify_ghg_row`; `scope2_mt` is the
     market-based row; for a year where it has no value, the location-based row), the value in MtCO2e per year.
     - A cell counts only when its column label has exactly one match of `(?<!\d)20\d\d(?!\d)` and that match is
       not followed by `/`, `-` or `–` and a digit (`2023/24` and `2023-24` are skipped; `FY2024` counts), and a
       unit is named.
     - The unit: look in the row label, then the caption, then `unit_note`; the first that names a unit decides.
       Within one text (lower-cased) the terms are tried in this order: `million`, `megatonne`, `mtco`, `mt co` → × 1;
       `thousand`, `kilotonne`, `kilo ton`, `'000 t`, `000 t`, `ktco`, `kt co` → × 0.001; `tco2`, `t co2`, `tonnes`,
       `tons` → × 0.000001. None of these in any of the three → the cell is skipped. No guessing from the size of
       the number.
     - A market-based Scope 2 value from any table wins over a location-based one. Within each kind, and for the
       other keys, where two tables or two rows give the same key and year, the first table in `table_spans` order
       wins, then the first row in it.
     - A cell whose text (stripped) is a number with exactly one separator, `,` or `.`, followed by exactly three
       digits and nothing else (`1,234`, `812.345`) is skipped: it could be a thousands separator or a decimal mark.
     - A table whose caption or `unit_note` contains `intensity` or the word `per` (case-insensitive, whole word) is
       skipped entirely: it holds intensities, not absolute emissions.
     - `extract_climate_facts_from_tables` and `_ghg_unit_multiplier_to_mt` do not change.
   - `build_references` (`arp/extraction/pipeline.py`) gets the keyword argument `table_values: dict[str, dict[int,
     float]] | None = None`. The pipeline fills it per company from the kept documents in `_load_company_documents`
     order: for each key and year, the first document that has a value wins.
   - For the fields `tp_h_scope1_emissions`, `tp_h_scope2_emissions`, `tp_h_scope3_emissions` (unit `tCO2e`), each
     row whose `period_end` year has a value gets `Reference(source="table", value=<value> * 1_000_000,
     unit="tCO2e")`. `Reference.source` accepts `"table"`. The existing cross-source check
     (`arp/checks/cross_source.py`) then compares as it does for other sources; its detail format stays (`:g`, e.g.
     `table 2.5e+06 vs extracted 2.4e+06`). Nothing else in the check changes.

## Out of scope

- German compounds (`Treibhausgasemissionen` is not matched by `emission:*`) and irregular forms (`emitted`).
- Scope additivity and the other climate-math rules on the Argus path: they need a total-emissions field the presets
  lack (left for the Design Studio spec).
- Changing the Postgres `tsv` column or its configuration (no migration).
- XBRL tags on `sch_green_lowcarbon.revenue_total` (amended 2026-12-13 after the review of PR #495): the US GAAP
  ASC 606 tag `RevenueFromContractWithCustomerExcludingAssessedTax` covers contract revenue only and undercounts total
  revenue (FY2024: Kinder Morgan −10.7 %, GM −8.4 %, Chevron −4.6 %), and tagged-first would replace the model's
  reading with it.
- `ifrs-full:ResearchAndDevelopmentExpense` on `tc_rnd_total`: under IAS 38 it is expensed R&D only and leaves out
  capitalised development, so ESEF filers keep the model path.
- XBRL tags on `sch_transition_capex.tc_capex_total`: the field is the denominator the company uses with its
  low-carbon share (for EU filers often Taxonomy CapEx), which cash-flow PP&E purchases would replace wrongly.
- Rows `_classify_ghg_row` misses or misclassifies (plain `Scope 3`, `Scope 1+2`) stay as they are; scope 3
  references come only from `Total`/`Gross` Scope 3 rows.
- Reranking for Research Desk, R&D Lab and StewardIQ callers.

## Acceptance

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|----|-------|-------|------|--------------------------|------------|
| AC-1 | 1 | settings `evidence_profile="lean"`, `rerank_enabled=True`; one indexed document with a chunk matching the field's keywords; embedding and reranker stand-ins that record calls | `field_evidence(field, documents, settings, explain=e)` | the reranker stand-in was called once; `e["method"] == "rerank"` and `e["reranked"] is True` | unit |
| AC-2 | 1 | the same with `rerank_enabled=False` (its default) | the same call | the reranker stand-in was not called; `e["method"] == "lean"` (Normal mode and the default unchanged) | unit |
| AC-3 | 1 | the same with `evidence_profile="fulltext"`, `rerank_enabled=True` | the same call | neither stand-in was called; `e["method"] == "fulltext"` | unit |
| AC-4 | 1 | `MODES["max"].apply(<default settings>)`, the document of AC-1, stand-ins | `field_evidence(...)` | the reranker stand-in was called | unit |
| AC-4b | 1 | the settings of AC-1 | `document_evidence(documents, query, keywords, settings, explain=e)` | the reranker stand-in was not called; `e["method"] == "lean"` (other callers unchanged) | unit |
| AC-4c | 1 | an Argus profile with `reranker: "off"` (spec `argus-profile-keys`), run in mode `max` | the run's effective `Settings` (`MODES["max"].apply`, then the profile's `StepSettings.apply`, as in `api/routers/extraction.py`), then `field_evidence` with them | `rerank_enabled is False`; the reranker stand-in was not called | unit |
| AC-5 | 1 | `EvidenceRequest(company_id="c", query="emissions")` | `_tsquery(req)` | the OR terms contain `emissions`, `emiss:*` and `emission:*` | unit |
| AC-5b | 1 | `EvidenceRequest(company_id="c", query="emission")`; then `query="Umsatzerlöse"`; then `query="interest offsets units"` | `_tsquery(req)` | the first contains `emiss:*` and not `emission:*`; the second contains `umsatzerlös:*` and not `umsatzerlos:*`; the third contains `offset:*` and none of `inter:*`, `offs:*`, `unit:*` | unit |
| AC-6 | 1 | `EvidenceRequest(company_id="c", query="", keywords=["net zero", "CO2"])` | `_tsquery(req)` | contains the phrase term `net <-> zero`; no `:*` term (phrases stay exact, `co2` is not letters only) | unit |
| AC-7 | 1 | Postgres with one indexed document whose only matching text is `Unsere Emissionen sanken.` | `find_evidence` with `query="emission"`, profile `fulltext` | that chunk is returned (on the merge base it is not) | holdout |
| AC-8 | 1 | Postgres with two indexed documents of one sentence each, `Die Emissionen des Konzerns sanken im Jahr 2024 deutlich.` and `Scope 1 emissions and emission targets.` | `find_evidence` with both `doc_ids`, `query="emissions"`, profile `fulltext`, `k=2` | both passages returned; the `Scope 1` one ranked first | holdout |
| AC-8b | 1 | `_bm25` with one row `Emissionen sanken`, weights `{"emissions": 1.0}`, doc_freq `{"emissions": 1}`, total 2 | call | one match with a fulltext score above 0 (on the merge base: no match) | unit |
| AC-8c | 1 | Postgres with one indexed document whose only matching text is `Unsere Investitionen stiegen.` | `find_evidence` with `query="investments"`, profile `fulltext` | that chunk is returned | holdout |
| AC-8d | 1 | Postgres with the document of AC-7 | `select` with `keywords_match(["emissions"])` as filter on its chunks | the chunk matches | unit |
| AC-9 | 1 | the retrieval golden set (`tests/golden/retrieval`) at the merge base and at the PR head, run by hand | `arp golden-set retrieval --cases tests/golden/retrieval/cases.json` on each | head `recall@12` ≥ merge base `recall@12` | golden |
| AC-9b | 1 | the PR | CI | the "Retrieval recall" job passes | golden |
| AC-9c | 1 | the PR body | read it | it has two lines, merge base and head, each the command's output line of AC-9 | evaluator |
| AC-9d | 1 | slice 1's diff | `pytest tests/test_evidence_service.py tests/test_select_evidence.py tests/test_extraction_trace_ranking.py` | pass; no test edited or removed | unit |
| AC-10 | 2 | `PRESETS["sch_green_lowcarbon"]()`, `PRESETS["sch_transition_capex"]()` | read the fields | `revenue_total` and `tc_capex_total` have `xbrl_tags` and `version` as on the merge base; `tc_rnd_total.xbrl_tags` equals `["us-gaap:" + t for t in RND_TAGS]` (first `us-gaap:ResearchAndDevelopmentExpense`, no `ifrs-full:` tag) and its `version` is one higher than on the merge base | holdout |
| AC-11 | 2 | an SEC filer with ISIC `241`, an extraction of `sch_transition_capex` with exactly one planned period ending 2024-12-31, a fact stand-in with `us-gaap:ResearchAndDevelopmentExpense` 1,234,000,000 USD for the 10-K fiscal year ending 2024-12-31, model calls by a stand-in | the run extracts `tc_rnd_total` | the row's `method` is `tagged`, `value` 1234000000, `unit` `USD`; the model stand-in got no call for that field | holdout |
| AC-11b | 2 | the same for an ESEF filer with a fact stand-in `ifrs-full:ResearchAndDevelopmentExpense` 900,000,000 EUR for the fiscal year ending 2024-12-31 | the run extracts `tc_rnd_total` | the model path runs (stand-in called); the row is not `tagged` | unit |
| AC-12 | 2 | the same with no fact for that year | the run extracts `tc_rnd_total` | the model path runs (stand-in called); the row is not `tagged` | unit |
| AC-12b | 2 | the same with two planned periods (2023, 2024) and a fact only for 2024; the model stand-in returns 1,300,000,000 USD for 2024 | checks run | the 2024 row's `cross_source` result is `FAIL` with detail containing `tagged 1.234e+09 vs extracted 1.3e+09` | unit |
| AC-13 | 2 | a record of `transition_plan_indicators` whose document has a table span with row `Scope 1`, column `2024`, cell `2.5`, caption `GHG emissions (MtCO2e)`, and a model stand-in that returns `tp_h_scope1_emissions` 2,400,000 tCO2e for `period_end` 2024-12-31 | a pipeline run (`run_extraction`) | the field's check results include `cross_source` `FAIL` with detail containing `table 2.5e+06 vs extracted 2.4e+06`; the field has `check_failed` in its review reasons | holdout |
| AC-14 | 2 | the same with the stand-in returning 2,500,000 | the same run | `cross_source` `PASS`; `verifier_notes` has no `cross_source:` entry | holdout |
| AC-15 | 2 | the same table, the field's row with `period_end` 2023-12-31 | `build_references(...)` | no `table` reference for that row | unit |
| AC-15b | 2 | the table of AC-13 with caption `GHG emissions` (no unit) and row label `Scope 1` | `ghg_values_by_year(text, tables)` | `{}` (no unit named, nothing guessed) | unit |
| AC-15c | 2 | the run of AC-14 with a second document after the first whose table has `Scope 1` 2024 = `3.0`, caption `GHG emissions (MtCO2e)` | the same run | `cross_source` `PASS` (the first kept document's 2.5 Mt wins) | unit |
| AC-15d | 2 | a table with caption `GHG emissions (million metric tons CO2e)`, row `Scope 1`, column `2024`, cell `2.5` | `ghg_values_by_year(text, tables)` | `{"scope1_mt": {2024: 2.5}}` | unit |
| AC-15e | 2 | a table with caption `GHG emissions`, row `Scope 1 (ktCO2e)`, column `2024`, cell `2500` | `ghg_values_by_year(text, tables)` | `{"scope1_mt": {2024: 2.5}}` | unit |
| AC-15f | 2 | a table with caption `GHG emissions (MtCO2e)`, row `Scope 1`, columns `FY` = `2.5`, `2023/24` = `2.4` and `FY2022` = `2.6` | `ghg_values_by_year(text, tables)` | `{"scope1_mt": {2022: 2.6}}` | unit |
| AC-15i | 2 | a table with caption `GHG emissions (ktCO2e)`, row `Scope 1`, columns `2024` = `1,234` and `2023` = `812.345` | `ghg_values_by_year(text, tables)` | `{}` (both ambiguous) | unit |
| AC-15j | 2 | a table with caption `GHG emissions (MtCO2e)` and `unit_note` `tCO2e per EUR million revenue`, row `Scope 1`, column `2024`, cell `2.5`; then the same with caption `GHG intensity (MtCO2e)` and no `unit_note` | `ghg_values_by_year(text, tables)` | `{}` both times | unit |
| AC-15k | 2 | a table with caption `GHG emissions (ktCO2e)`, row `Scope 1`, column `2024`, cell `1,234.5` | `ghg_values_by_year(text, tables)` | `{"scope1_mt": {2024: 1.2345}}` (two separators: not ambiguous) | unit |
| AC-15h | 2 | a table with caption `GHG emissions (MtCO2e)`, row `Scope 1 ('000 tCO2e)`, column `2024`, cell `2500` | `ghg_values_by_year(text, tables)` | `{"scope1_mt": {2024: 2.5}}` (row label decides before the caption) | unit |
| AC-15g | 2 | a table with caption `GHG emissions (MtCO2e)`, rows `Scope 2 location-based` (2023 = `1.0`, 2024 = `1.1`) and `Scope 2 market-based` (2024 = `0.8`) | `ghg_values_by_year(text, tables)` | `{"scope2_mt": {2023: 1.0, 2024: 0.8}}` | unit |
| AC-16 | 2 | a record with no table spans | `build_references(...)` | no `table` references; the other references are as on the merge base | unit |
| AC-17 | 2 | slice 2's diff | `pytest tests/test_presets_transition_capex.py tests/test_presets_green.py tests/test_checks_cross_source.py tests/test_extraction_pipeline*.py` | pass; no existing test edited or removed | unit |
| AC-18 | 1, 2 | the bundled golden set | CI's golden-set job (real model) on the PR | the job ran the cases (not skipped for a missing key) and passed as on `main` | golden |
| AC-18b | 1, 2 | the transition-barrier golden set | CI's golden-set job on the PR, and a `workflow_dispatch` run of it on `main` | the PR body has precision and coverage from both job logs; the PR's precision and coverage are each at least `main`'s minus 0.05 | evaluator |

Must not change: Normal and Cheap mode evidence with `rerank_enabled` at its default `False` (AC-2); callers other
than `field_evidence` (AC-4b); phrase keywords (AC-6); fields without the new tags or scope fields (AC-16, AC-17).
