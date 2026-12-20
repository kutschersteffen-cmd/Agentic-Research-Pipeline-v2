# Audit H2: correct numbers (units, periods, ratings)

Status: Approved by the owner's card tap "Fix and re-check stored data" (2026-12-20, bundle H2 of the audit); this spec's Acceptance table is self-approved after spec-critic, as the owner allowed for overnight work.
Spec slug: `audit-h2-numbers`
Source: audit B2 findings (`/mnt/project-files/audit-2026-12-20/B2/group-A.md`, `group-E.md`, `group-F.md`), commit d97244b.

## Problem

Numbers shown or scored by the app can be wrong by 10³ to 10⁶ or compare unlike things: ratings and plan analysis score the figure as printed instead of the converted `canonical_value` (E01), the adjudicator's value is scaled twice (A01), `MTCO2e` is read as megatonnes (E02), exports print a corrected value with the old unit and year (A02), the Argus ledger shows the wrong period or a list item for a year (A03, F05), the company list divides capex of one year by revenue of another (F08), a retried company in a cost-stopped run loses its failure (A06), and ratings drop approved overrides when a company gains an ISIN (E03), mix periods or pick one of several facts arbitrarily (E04), let an approver approve a letter they did not see (E06), race on ratify (E07), revert ratified barrier evidence on a rating-only proposal (E09), and read unanswered walk/talk indicators as No (E10).

## Slices (one PR each)

1. **Argus values** (`risk:normal`): A01, E02, A02, A03 + F05, F08, A06. Golden set runs (touches `arp/extraction`).
2. **Ratings** (`risk:high`, ratings maths): E01, E03, E04, E06, E07, E09, E10.
3. **Check script** (`risk:normal`): `arp db audit-h2-report`, read-only; lists stored values hit by A01/E02 and writes a before/after diff of every ratified rating's results. Nothing stored is changed. Any correction of stored values is a separate step the owner approves from that report.

Out of scope, owned by the H3 bundle: A04 (scheduled-run overlap), A05, A07-A09, A10 (`argus/scheduled_runs.py`, `scheduled_start.py`); E08 (barrier derivation as a job).

## Decisions (defaults, owner may overrule)

- **Reading the plan**: the rows below name the route and the JSON key. "Seeded" means the test inserts facts with the repo's `publish` helper (`tests/transition_alignment_helpers.py`); rows needing an ISIN added later use the same DB session. These rows are `unit` (TestClient over the real app and Postgres) because the e2e stack has no API to seed facts.
- **Holdout rows** (AC-1, AC-18, AC-26, AC-27) run as pytest in the holdout repo against the backend with Postgres and `TestClient`, seeding facts and users with the backend's own test helpers (as the earlier ratings holdouts do); they do not use the e2e stack.
- **E01**: ratings, what-ifs, plan analysis, assessments and `framework_companies` read `canonical_value` when the fact has one, else `value` (a human-edited fact carries no canonical value and keeps its edited `value`). The shown indicator value is the same figure that is scored. Rule thresholds are therefore in the field's unit (`field.unit`, listed by `GET /api/ratings/fields`).
- **E02**: a megatonne spelling in the wrong case (`MT`, `mt`, `MTCO2e`, `mtCO2e`) is an *ambiguous unit*: `typed_value` returns reason `check_failed` with a note containing `ambiguous unit` and the unit text, and no canonical value; the value goes to review. Exactly `Mt` and `MtCO2e` stay megatonnes.
- **E03**: an override or analyst input stored under a company's id (`<uuid>`) still applies after the company gains an ISIN, and the reverse. A company with several current ISINs uses the alphabetically first one as its `issuer_ref`, so the key no longer flips between reads. New overrides are stored under the key they were proposed with; lookups try the company's current `issuer_ref`, then its company id, then every current ISIN ref.
- **E04**: per company and field the fact is chosen by: latest `period_end`, then plain basis before list-item basis, then lowest `basis` text, then lowest `observation_id`. A fact whose `period_end` lies in the past and whose calendar year is more than 1 below the calendar year of the company's newest past `period_end` among the requested fields (year difference ≥ 2) is *stale* and not used (the metric reads as missing and follows its `missing_policy`). Undated and future-dated facts (targets) are never stale.
- **E05 (not done)**: Format 1 rounds the composite to one decimal before flooring, so 69.96 shows as 70 / AA. This is the approved behaviour of `rating-builder` AC-54 (a holdout row asserts it), so it is left as it is; format 2 floors the exact value. The owner may decide to retire AC-54 in a later spec.
- **E06**: `POST .../overrides/{issuer_ref}/approve` accepts an optional JSON body `{"letter": "<letter>"}`; when given and different from the stored letter the call is 409 and nothing is approved. The Approve button sends the letter it shows.
- **E07**: edits, ratify and new-version calls of one scorecard take one Postgres advisory transaction lock, so a ratified version always carries the definition that was ratified, and two new-version calls get consecutive numbers.
- **E09**: a barrier-cell proposal fills missing fields from the ratified (live) value, else the bundled one.
- **E10**: walk and talk % divide the Yes answers by the answered walk (talk) indicators; none answered is `null`.
- **A02**: `canonical_value` of a corrected row stays empty (it belonged to the replaced value); 
   the CSV and Excel exports use the corrected `unit` and `period_end` of a reviewer's correction together with the corrected value.
- **A03 / F05**: inside one run the Argus company ledger keeps, per field and calendar year, the row with the greatest `period_end`, and skips list-item bases (`region:`, `target:`, `action:`, `phaseout:`), as the ledger grid does.
- **F08**: capex % and R&D % are computed only when the metric and revenue have the same `period_end` and unit, else `null`.
- **S3 rules**: `E02_ambiguous_unit` = a `field_observations` row whose `unit` (case-sensitive) is one of `MT`, `mt`, `MTCO2e`, `mtCO2e` and `scale_applied` = 1000000.0. `A01_double_scale` = every observation with `method` = `adjudicated` and `scale_applied` > 1 (the stored `value` is not kept as printed, so the report cannot tell which of them the adjudicator already gave in base units; the owner checks each against the source, and a value of 10 000 or more next to "million" is the tell). The CSV `value` column is `field_observations.value`, `canonical_value` its canonical.
- **A06**: after a retry job ends, a retried company that has no result and no error row gets its error row back (it reads Failed again, Retry stays possible).

## Acceptance

Slice: S1 = Argus values, S2 = ratings, S3 = report script. The Holdout acceptance job runs the `holdout` rows on the PR that implements them.
Rating used in the rating rows: format 2, one pillar P (100), one theme T (100), one metric of weight 1, `missing_policy` reweight, default scale (AAA ≥ 85 … CCC ≥ 0 as in `tests/test_ratings_api_pg.py`) unless a row says otherwise. Two companies "Co A", "Co B".

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|----|-------|-------|------|--------------------------|------------|
| AC-1 | S2 | field `f_num` with no unit; Co A fact `value` 2.0, `canonical_value` 2e9, `canonical_unit` EUR; Co B `value` 1500, `canonical_value` 1.5e9; rule `{"type":"rank","better":"higher"}` | `POST /api/ratings/preview` | Co A `score` 100, `letter` AAA; Co B `score` 0, `letter` CCC; `indicators.f_num.value` is 2000000000.0 for Co A and 1500000000.0 for Co B | holdout |
| AC-2 | S2 | same facts; rule `scale` with bands `>= 1000000000` → 3, `> 0` → 1 | `POST /api/ratings/preview` | both companies have `indicators.f_num.points` 3 and the same `score` | unit |
| AC-3 | S2 | a fact with `canonical_value` null and `value` 40 (status edited) | `POST /api/ratings/preview` | `indicators.f_num.value` is 40 | unit |
| AC-4 | S2 | a project Argus company with a fact for `tc_lowcarbon_capex_share_pct` (the capex ry field), `value` 5.0, `canonical_value` 50.0 | `GET /api/transition-projects/{project_id}/companies/{ref}/detail` | `capex_detail.ry_pct` is 50.0 | unit |
| AC-4b | S2 | same facts and a saved rating version | `POST /api/ratings/{id}/versions/{v}/what-if` for Co A with no value changes | `indicators.f_num.value` is 2000000000.0 | unit |
| AC-4c | S2 | field `f_num` defined with unit `USD million` and a counted fact | `GET /api/ratings/fields` | the entry with `field_id` `f_num` has `unit` `USD million` (rule thresholds are in that unit) | unit |
| AC-4d | S2 | a transition assessment run over Co A and Co B with the facts of AC-1 as the scored field | `GET /api/transition-projects/{id}/assessments/{assessment_id}` (results) | the scored indicator values are the canonical figures; `framework_companies` input is read through the same function, covered by AC-1 | unit |
| AC-5 | S1 | field unit `USD`; extractor draft value 1234.5, `unit_text` "USD million", `raw_value_text` "$1,234.5 million"; verifier disagrees; adjudicator settles `value` 1234.5, `unit_text` "USD million", with a grounded citation | the aggregator settles the field | `canonical_value` is 1234500000.0 | unit |
| AC-5b | S1 | as AC-5, but the adjudicator settles `value` 1234500000.0 (already in base units), `unit_text` "USD million" | the aggregator settles the field | the field carries reason `check_failed` and is not routed `auto_accept` (the converted figure is 100 times or more away from the extractor's) | unit |
| AC-6 | S1 | the adjudicator system prompt | read | it contains the substring `as printed` and does not contain `in the field's unit` | unit |
| AC-7 | S1 | field unit `tCO2e`, value 12500, `unit_text` `MTCO2e` (and `mtCO2e`, `MT`, `mt` in four cases) | `typed_value` | `canonical_value` is None, `reasons` contains `check_failed`, `notes` contains `ambiguous unit` and the unit text | unit |
| AC-8 | S1 | field unit `tCO2e`, value 12500, `unit_text` `MtCO2e` | `typed_value` | `canonical_value` is 12500000000.0 | unit |
| AC-8b | S1 | field unit `t`, value 12, `unit_text` `Mt` | `typed_value` | `canonical_value` is 12000000.0 | unit |
| AC-9 | S1 | field unit `tCO2e`, value 12500, `unit_text` `metric tons CO2e` | `typed_value` | `canonical_value` is 12500.0 | unit |
| AC-10 | S1 | value 12 `thousand tCO2e` for 2024-12-31 (route review), reviewer decision `correct` with value 12500, unit `tCO2e`, `period_end` 2023-12-31 | `GET /api/runs/{run_id}/export.csv` | the field's row has `value` 12500, `unit` `tCO2e`, `period_end` 2023-12-31, `canonical_value` empty | unit |
| AC-11 | S1 | same | `GET /api/runs/{run_id}/export.xlsx` | Values sheet row: period 2023-12-31, value 12500, unit `tCO2e` | unit |
| AC-12 | S1 | an approved (not corrected) decision | `GET /api/runs/{run_id}/export.csv` | value, unit, canonical value, canonical unit and period equal those of the extraction | unit |
| AC-13 | S1 | one run with FY `period_end` 2024-12-31 value 1000 and H1 2024-06-30 value 480 for one field | `GET /api/argus/ledger/{company_id}` | the row of that `field_id` has `values["2024"]` equal 1000 | unit |
| AC-14 | S1 | one run with a total 50 (basis empty) and `region:UK` 5 for one field, both `period_end` 2024-12-31, the list item last in the file | `GET /api/argus/ledger/{company_id}` | `values["2024"]` equals 50 | unit |
| AC-15 | S1 | revenue FY2024 1000, capex FY2023 100, R&D FY2023 50, same unit | `GET /api/company-list` | the company's `capex_pct` is null and `rnd_pct` is null | unit |
| AC-16 | S1 | revenue FY2024 1000, capex FY2024 100, same unit; R&D FY2024 50 | `GET /api/company-list` | `capex_pct` 10.0, `rnd_pct` 5.0 | unit |
| AC-16b | S1 | revenue FY2024 1000 USD million, capex FY2024 100 EUR million | `GET /api/company-list` | `capex_pct` is null | unit |
| AC-17 | S1 | a run stopped at its cost limit; company c2 failed; Retry queued; the retry job stops at the cost limit before c2 starts (spend already at or over `cost_limit_usd`) | the job handler returns | `read_errors(run_id)` has c2's error row again, and c2's status in `get_run_companies` is `failed` | unit |
| AC-18 | S2 | a saved rating version of format 2; Co X with no ISIN has an override approved under its company id; then ISIN `DE0001234567` is added | `GET /api/ratings/{id}/versions/{v}/results` | Co X `letter` is the override letter, `override.status` `approved`, `calc_letter` the calculated one | holdout |
| AC-19 | S2 | Co X with current ISINs `DE000B` and `DE000A` | `GET .../results` twice | `issuer_ref` is `isin_DE000A` both times | unit |
| AC-20 | S2 | override stored under `isin_DE000A`; Co X reachable by company id | approve called with the company-id ref | 200 and the override reads `approved` | unit |
| AC-20b | S2 | no override | propose with `issuer_ref` `isin_DE000A` | stored under that key, and `GET .../results` shows it as `proposed` | unit |
| AC-20c | S2 | analyst inputs saved for a project under `<uuid>`; Co X gains an ISIN | `GET /api/transition-projects/{id}/analysis` | exactly one company row for Co X, carrying the saved inputs | unit |
| AC-21 | S2 | one company, field `f_num`, one `period_end`, bases `action:P2:1:1` value 100 and `action:P2:2:1` value 5, preview done 5 times | `POST /api/ratings/preview` | `indicators.f_num.value` is 100 every time | unit |
| AC-21b | S2 | same period, same basis, two facts with observation ids 10 (value 7) and 11 (value 9) | preview | value 7 | unit |
| AC-21c | S2 | same company, field and `period_end`: basis empty value 50 and `region:UK` value 5 | preview | `indicators.f_num.value` is 50 | unit |
| AC-22 | S2 | company with `f_a` `period_end` 2024-12-31 and `f_b` 2019-12-31 | preview | `f_b` has `missing` true, `f_a` `missing` false | unit |
| AC-23 | S2 | `f_a` 2024-12-31, `f_b` 2023-12-31 (year difference 1) | preview | both `missing` false | unit |
| AC-23b | S2 | `f_a` 2024-12-31, `f_b` 2022-12-31 (year difference 2) | preview | `f_b` `missing` true | unit |
| AC-24 | S2 | `f_a` 2024-12-31, a target fact `f_t` dated 2030-12-31, `f_u` with `period_end` null; all three have `missing` false | preview | none of them `missing` | unit |
| ~~AC-25~~ | S2 | retired before build: E05 contradicts `rating-builder` AC-54 (see Decisions) | | | |
| AC-26 | S2 | override proposed `CCC`, then re-proposed `AAA` by the same analyst | approve by another user with body `{"letter": "CCC"}` | 409; the override stays `proposed` | holdout |
| AC-27 | S2 | override proposed `CCC` | approve by another user with body `{"letter": "CCC"}` | 200, `status` `approved` | holdout |
| AC-27b | S2 | override proposed `CCC` | approve by another user with no body | 200, `status` `approved` | unit |
| AC-27c | S2 | rating page with a proposed override | click Approve | the request carries `letter` of the shown override | evaluator |
| AC-28 | S2 | a draft version; `update_version` and `ratify_version` started together at a barrier | both calls end | one call ran fully before the other; if update ran first the ratified row holds the edited definition and the ratify read it, if ratify ran first the update gets 409; never a ratified row whose definition differs from the one ratify checked | unit |
| AC-29 | S2 | a rating with version 1 | two `new_version` calls started together | versions 2 and 3 exist, both calls return, no exception | unit |
| AC-30 | S2 | a ratified cell with evidence "E", confidence "high" | propose with `{"rating": "high"}` only | the proposed cell has evidence "E" and confidence "high" | unit |
| AC-30b | S2 | a bundled cell, nothing ratified | propose with `{"rating": "high"}` only | evidence and confidence are the bundled cell's | unit |
| AC-31 | S2 | a project company with 2 of 20 walk indicators answered, both Yes | `GET /api/transition-projects/{id}/analysis` | that company's `walk_talk.walk_pct` is 100.0 | unit |
| AC-31b | S2 | 3 talk indicators answered: Yes, No, No | same | `walk_talk.talk_pct` is 33.3 | unit |
| AC-32 | S2 | no walk indicator answered | same | `walk_talk.walk_pct` is null | unit |
| AC-33 | S3 | a database with one `field_observations` row with `unit` `MTCO2e`, `scale_applied` 1000000.0; one with `method` `adjudicated`, `scale_applied` 1000000.0, `unit` "USD million", `value` 1234500000.0, `canonical_value` 1.2345e15 | `arp db audit-h2-report --out DIR` | `DIR/suspect_values.csv` has header `kind,company,field_id,period_end,value,unit,canonical_value,observation_id` and one row each, `kind` `E02_ambiguous_unit` and `A01_double_scale`; the row counts of `company_facts` and `field_observations` and the sum of their `canonical_value` are unchanged | unit |
| AC-34 | S3 | a ratified format-2 rating whose letters differ for two companies between scoring `value` and scoring `canonical_value`, and one company that does not differ | same command | `DIR/rating_diff.csv` has header `rating_id,version,company,old_score,old_letter,new_score,new_letter` ("old" = scored from `value`), exactly two rows (a company is listed when its score or letter differs); the third company is not listed | unit |

Must not change: `rating-builder` AC-54 (format 1: a composite of 69.96 shows `score` 70, `letter` AA; its holdout and `tests/test_ratings_api_pg.py::test_scales_letters_agree_with_whole_scores` stay as they are). Also rows above: AC-6 (the adjudicator prompt keeps `as printed`), AC-9, AC-12 (correct values keep their unit and period in exports), AC-8 and AC-8b (megatonnes stay megatonnes), AC-16 (a matching-year ratio stays as it was), AC-27b (approve without a body still works for older clients), AC-23 (one year behind stays in).

Supersedes: no earlier spec row; `tests/test_ratings_api_pg.py` assertions on a printed value of a field with a canonical value change in the same PR and are listed in its description.
