# Argus bench: measure a settings profile, and test it from the app

Status: Approved. Self-approved by thread "Verbessere Argus-Extraktion auf CPU und GPU" on 2026-12-13 under the owner's standing rule (spec approval after all spec-critic findings are resolved; three critic passes, all findings fixed as suggested). The owner asked on 2026-12-12, 23:01 Berlin, for everything discussed to be built and merged when green.
Slug: `argus-bench`
Risk: `risk:normal` (a CLI command, two endpoints and one `app_documents` namespace; no migration, no change to how a run
extracts)
Size: `M`, two slices, one PR each. Each PR says `Spec: argus-bench`; a slice's PR runs only the rows of its slice and
the earlier slice.

## Summary

The owner wants Argus extraction as robust, accurate and fast as possible on CPU and GPU (thread "Verbessere
Argus-Extraktion auf CPU und GPU", 2026-12-12; assessment page "Argus-Extraktion: Befunde und Plan"). Every later
change (hybrid parser routing, profile keys for parser, embeddings and reranker, precision fixes) has to show that it
helps. Today the pieces exist but are separate: `arp golden-set retrieval --cases` reports recall and "stale" spans
(gold text the parse lost), `arp golden-set precision` reports auto-accept precision, and nobody measures parse
seconds per page. Nothing ties a number to an Argus settings profile.

This spec adds one measurement, the **bench**, per Argus profile:

1. **Slice 1, `arp argus bench`.** For each named profile: parse time per page, gold spans lost by the parse,
   retrieval recall, seconds per field, and with a labels file also extraction accuracy, auto-accept precision and
   model cost. One line per profile, a JSON report, and exit codes for thresholds.
2. **Slice 2, test a profile from the app** (plan "Argus and Research Desk: implementation plan", item B13):
   `POST /api/argus/profiles/{name}/test` runs the bench for one profile in the background and stores the result;
   `GET` returns it next to the default profile's last result. The "Test it" button comes with spec
   `argus-profile-keys`, which reworks the settings page.

Labels for accuracy come from the owner's own reviews: `arp golden-set export-labels --run-id <run>` already writes a
reviewed run's decisions as `RecordGoldenCase` JSON. That is the "promote overrides" step of the
`transition-pipeline-v2` branch; this spec does not add a second one.

## What changes

### Slice 1: `arp argus bench`

New command group `arp argus` (Typer app registered in `arp/cli/__init__.py`, code in `arp/cli/argus.py`) with one
command, `bench`. The measuring code lives in `arp/argus_bench/bench.py` (a package of its own: `arp.argus` importing `arp.golden_set` would close an import cycle that `arch_guard --strict` refuses), not under `arp/golden_set/`, and
`arp/golden_set/*.py` stay unchanged (so the real-model golden-set CI job is not triggered). It may import from
`arp.golden_set.retrieval` and `arp.golden_set.precision`.

```
arp argus bench [--profile NAME]... [--cases FILE] [--documents-dir DIR] [--labels FILE] [--reuse-parse]
                [--out FILE] [--min-recall X] [--max-lost-spans N] [--min-accuracy X]
```

**Checks before any work** (no download, no parse), in this order, each printing to stderr and exiting 2:
unknown profile → `Unknown profile: <name>`; `--min-accuracy` without `--labels` → `--min-accuracy needs --labels.`;
with `--labels`, cases naming more than one `schema_id` → `The cases file mixes schemas: <ids sorted, comma-separated>`.

**Inputs.**
- `--profile` may repeat; none means the default profile (`ProfileStore.default()`).
- `--cases` defaults to `tests/golden/retrieval/cases.json` under the backend root
  (`Path(arp.__file__).resolve().parents[1]`), so it resolves from any working directory (the retrieval golden set CI already uses: SSAB
  and Heidelberg Materials annual reports, 60 cases, 68 gold spans). Its documents are fetched and hash-checked by the
  existing `ensure_documents` from the `documents.json` beside it; `--documents-dir` defaults to
  `<cases dir>/documents`, as `golden-set retrieval` does. A download or hash error prints its message to stderr and
  exits 1.
- The settings a profile measures with are exactly the settings an Argus run started with that profile uses:
  `step_overrides(p).apply(MODES[p.mode].apply(<app settings>))`, in that order, as `start_extraction` in
  `arp/api/routers/extraction.py` applies a profile run's `mode` and `step_settings`. Later profile keys (spec `argus-profile-keys`)
  reach the bench through that same path.

**Parse.** Every document of the cases is parsed with `parse_file_to_text_with_pages` (Docling, its pypdf fallback,
or the arp-parse service when `compute_parse_url` is set), as the app does today.
- Without `--reuse-parse`, each document is parsed once per profile, timed, and the result is written to the content
  store under the key `get_or_parse` would use, so the retrieval step reads it back and does not parse again.
  `parse_seconds` is the sum of those parse times (unrounded float), `seconds_per_page` is
  `round(parse_seconds / pages, 3)`; with `pages` 0 it is `null` and the stdout line shows `n/a s/page`.
- With `--reuse-parse`, a parse already in the content store is used as it is; `parse_seconds` and
  `seconds_per_page` are then `null` when any document came from the store, and the stdout line shows `cached s/page`.
- `documents` counts case documents found on disk; `pages` sums `max(1, len(page_breaks))` over them. A case document
  missing on disk and not listed in `documents.json` adds nothing to either, and its spans count as lost.

**Retrieval** (no model calls), with the profile's settings, as `run_cases_retrieval_eval` does:
`gold_spans` = spans whose text is found in the parse (the existing report's `gold_spans`), `lost_spans` = spans whose
text is not (the existing `stale_spans`), `k` = the profile's `evidence_max_chunks`, `recall_at_5`, `recall_at_k`
(fractions 0..1), `median_seconds_per_field`. When every span is lost, both recalls are `null`.

**Extraction**, only with `--labels FILE` (a JSON array of `RecordGoldenCase`, one case per company; schema = the
cases' single `schema_id`). The bench has its own loop over `prepare_company` and `_extract_company`, as
`run_precision` does, but feeds each company the documents the bench parsed for it (the cases keep files directly
under `<company_id>/`, which `LocalFileDocumentSource` does not read). `run_precision` stays unchanged. It reports
`expected` (labelled values), `correct` (labelled values whose row matches by `precision._correct`, auto-accepted or
not), `accuracy` (`correct / expected`), `auto_accepted`, `precision` (correct share of auto-accepted values, `null`
when none), `review_rate` (`(expected - auto_accepted) / expected`, as `run_precision` computes it),
`seconds_per_field` (extraction wall time / `expected`); with `expected` 0, `accuracy` and `seconds_per_field` are
`null` and `review_rate` is `0.0` and `cost_usd` (sum of
`estimate_cost_usd` over every model call the extraction made). Without `--labels`, `extraction` is `null` and no
model is called.

**Output.** One line per profile on stdout, in `--profile` order:
`<name>: <d> documents, <p> pages, <s> s/page; <g> gold spans, <l> lost; recall@5 <r5>, recall@<k> <rk>; extraction <e>`
- `<s>` is `seconds_per_page` with 2 decimals, or the word `cached`; recalls print as percent with one decimal
  (`71.7%`) or `n/a` when `null`; `<e>` is `n/a` without labels, else
  `<correct>/<expected> correct (<accuracy as percent, 1 decimal>), precision <percent or n/a>, $<cost, 2 decimals>`.
- `--out FILE` writes a JSON array with one object per profile, in `--profile` order: `{"profile", "settings",
  "documents", "pages", "parse_seconds", "seconds_per_page", "gold_spans", "lost_spans", "k", "recall_at_5",
  "recall_at_k", "median_seconds_per_field", "extraction"}`, where `settings` is the profile's
  `run_params(...)["settings"]` and `extraction` is the object above or `null`.

**Thresholds.** `--min-recall` checks `recall_at_k`, `--max-lost-spans` checks `lost_spans`, `--min-accuracy` checks
`extraction.accuracy`. No range check on the values given. For each profile and each threshold missed, stderr gets
`<name>: <json key> <value> is below the minimum <min as given>.` (or `... is above the maximum <max as given>.`),
where `<value>` is the plain JSON number (`0.8`, `1`) or `n/a` for `null`; a `null` recall counts as a miss. Exit 1 if
any such line was printed, else 0.

### Slice 2: test a profile from the app

- New module `arp/argus_bench/profile_test.py`, two routes in `arp/api/routers/argus_profiles.py` (and the existing
  `DELETE /api/argus/profiles/{name}` also deletes `argus_profile_tests`/`<name>`), and a state model
  `backend/tests/state_models/test_profile_tests.py` for the rules PT1 to PT4 below.
- `POST /api/argus/profiles/{name}/test` (role `analyst`), no body, status 202. Unknown profile: 404
  `Profile not found` (the detail the profile routes already use). It marks the profile's test `running` with a new
  `started_at` and runs the slice-1 bench for that one profile with `--reuse-parse` in a background thread in the API
  process, the way `arp/argus/run_review.start_review` does. A test already `running` is left alone and returned as it
  is. Response: the profile's `ProfileTest`.
- Accepted cost of the API thread: a cold Docling parse holds the process-wide Docling lock, so other parses in the
  API wait while a profile's first test parses (about 18 minutes for the default set on 4 CPU cores, measured
  2026-12-12). Later tests of profiles with the same parser reuse the stored parse.
- `ProfileTest`: `{"profile": str, "status": "running" | "done" | "failed", "started_at": str, "finished_at": str | null,
  "report": <one slice-1 report object> | null, "error": str | null}`. On an exception the status is `failed`,
  `error` is `"<ExceptionType>: <message>"`, `report` is `null`.
- Each time a test starts it reads three settings from the API's `Settings` (the environment at API start): `argus_bench_cases` (default: the slice-1 default cases file, resolved the same way),
  `argus_bench_documents_dir` (default: `<cases dir>/documents`, as the CLI) and `argus_bench_labels` (default
  `None`, so `report.extraction` is `null` until the owner points it at an exported labels file). Env names:
  `ARP_ARGUS_BENCH_CASES`, `ARP_ARGUS_BENCH_DOCUMENTS_DIR`, `ARP_ARGUS_BENCH_LABELS`.
- Stored in `app_documents`, namespace `argus_profile_tests`, key = profile name. The document body is the
  `ProfileTest` object as JSON; `started_at` and `finished_at` are ISO 8601 UTC with an offset, as `now_iso()` writes
  them (`2026-12-12T09:00:00.000000+00:00`).
- The background thread writes its result only if the stored document is still `running` with the thread's own
  `started_at` and less than 2 hours have passed since that `started_at`; otherwise (the profile was deleted, a POST
  replaced a stale test, or the test went stale) it drops the result.
- `GET /api/argus/profiles/{name}/test` (any signed-in user): `{"profile": ProfileTest | null, "standard":
  ProfileTest | null}`, where `standard` is the last test of the current default profile (equal to `profile` when
  `name` is the default). Unknown profile: 404 `Profile not found`.
- State rules:
  - **PT1** A finished test (`done`, `failed`, or `running` for more than 2 hours) changes only through a new POST,
    which sets `status` `running` and a new `started_at`, or through deleting its profile.
  - **PT2** A POST while the test is `running` and less than 2 hours old changes nothing.
  - **PT3** After its profile is deleted, no test document exists for that name, even when a test that was running
    finishes later.
  - **PT4** A test still `running` 2 hours after `started_at` reads as `failed` with `error`
    `The test was interrupted.` (its thread was lost to a restart), and a POST then starts a new one.
  - **PT5** A test document becomes `done` or `failed` only through the thread its own POST started, within 2 hours of
    its `started_at`; a thread from an earlier POST never writes.
- OpenAPI (`frontend/src/api/openapi.json`) and `frontend/src/api/schema.gen.ts` regenerated. No UI in this spec, so
  no `contract.ts` line.

## Out of scope

- The "Test it" button and settings groups (spec `argus-profile-keys`).
- Docling page share and other parser-routing numbers in the report (spec `parser-routing`).
- Running the bench in CI: it parses two long reports cold (about 2 s per page with Docling on 4 CPU cores), so it
  stays a manual and in-app measurement.

## Acceptance

Fixture used below, "the small set": a cases file with schema `transition_plan_indicators` and 2 cases for one
company `acme`, each naming a different preset field and one gold span; the spans' text sits on page 1 and page 3 of
one 3-page text PDF `acme/report.pdf` (no `documents.json`). "`Few`" is `standard_settings()` with
`passages_per_field` 1.

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|----|-------|-------|------|--------------------------|------------|
| AC-1 | 1 | Postgres, no profiles stored, the small set | `arp argus bench --cases <file> --out r.json` | exit 0; stdout has exactly one line, starting `Standard: 1 documents, 3 pages,`; `r.json` is a list of 1 object with `profile` `Standard`, `documents` 1, `pages` 3, `gold_spans` 2, `lost_spans` 0, `k` = `MODES["normal"].evidence_max_chunks`, `extraction` null | holdout |
| AC-2 | 1 | the small set, profiles `Standard` and `Few` stored | `arp argus bench --profile Few --profile Standard --cases <file> --out r.json` | exit 0; two stdout lines, the first starting `Few:`; `r.json[0].k` 1, `r.json[0].settings.evidence_max_chunks` 1, `r.json[1].k` = `MODES["normal"].evidence_max_chunks` | holdout |
| AC-3 | 1 | the small set | `arp argus bench --profile Nope --cases <file>` | exit 2; stderr contains `Unknown profile: Nope`; stdout empty | holdout |
| AC-4 | 1 | no profiles stored, the small set plus a third case whose gold span text is not in the PDF | `arp argus bench --cases <file> --out r.json` | `r.json[0].gold_spans` 2, `lost_spans` 1; the stdout line contains `2 gold spans, 1 lost` | holdout |
| AC-5 | 1 | AC-4 data, no profiles stored | `arp argus bench --cases <file> --max-lost-spans 0` | exit 1; stderr contains `Standard: lost_spans 1 is above the maximum 0.` | holdout |
| AC-6 | 1 | the small set, no profiles stored | `arp argus bench --cases <file> --min-recall 1.01` | exit 1; stderr contains `Standard: recall_at_k ` and `is below the minimum 1.01.` | holdout |
| AC-7 | 1 | the small set | `arp argus bench --cases <file> --out r.json` | `r.json[0].parse_seconds` > 0; `abs(seconds_per_page - parse_seconds / 3) <= 0.0005`; the stdout line contains `extraction n/a` | holdout |
| AC-8 | 1 | the small set, a stand-in for `parse_file_to_text_with_pages` that sleeps 0.2 s and counts calls | the bench runs twice without `--reuse-parse` | each run's `parse_seconds` ≥ 0.2; the stand-in was called exactly once per run (the retrieval step did not parse again) | unit |
| AC-9 | 1 | AC-8 stand-in, the bench ran once | the bench runs with `--reuse-parse --out r.json` | the stand-in was not called again; `parse_seconds` and `seconds_per_page` are null; the stdout line contains `cached s/page` | unit |
| AC-10 | 1 | the small set | `arp argus bench --cases <file> --min-accuracy 0.5` | exit 2; stderr contains `--min-accuracy needs --labels.`; stdout empty | holdout |
| AC-11 | 1 | the small set, a labels file with one `RecordGoldenCase` for `acme` holding 2 expected values (the two case fields), a model stand-in returning the right value for one field and a wrong one for the other, each call with known token usage | `arp argus bench --cases <file> --labels l.json --out r.json` | `r.json[0].extraction.expected` 2, `correct` 1, `accuracy` 0.5; `cost_usd` equals the sum of `estimate_cost_usd` over the stand-in's calls (to 6 decimals); the stdout line contains `extraction 1/2 correct (50.0%)` | unit |
| AC-12 | 1 | a cases file naming two preset ids (`transition_plan_indicators` and another `PRESETS` key) whose documents are listed in a `documents.json` with unreachable URLs, and a labels file | `arp argus bench --cases <file> --labels l.json` | exit 2; stderr contains `The cases file mixes schemas:`; no download was attempted (stderr has no `Could not download`) | holdout |
| AC-13 | 1 | a `documents.json` entry whose file is on disk with a wrong SHA-256 | `arp argus bench --cases <file>` | exit 1; stderr contains `does not match its recorded hash.` | holdout |
| AC-14 | 1 | no profiles stored, the small set with both gold span texts changed so neither is in the PDF | `arp argus bench --cases <file> --min-recall 0.5 --out r.json` | exit 1; `r.json[0].recall_at_k` null; stdout line contains `recall@5 n/a`; stderr contains `Standard: recall_at_k n/a is below the minimum 0.5.` | holdout |
| AC-15 | 1 | the small set, profiles `Standard` and `Few` stored, `Few` made default (`PUT /api/argus/profiles/Few/default`) | `arp argus bench --cases <file> --out r.json` | one stdout line, starting `Few:`; `r.json[0].profile` `Few` | holdout |
| AC-16 | 1 | slice 1's diff | `pytest tests/test_retrieval_eval.py tests/test_golden_set.py tests/test_golden_precision.py tests/test_golden_export.py tests/test_argus_start.py` | all pass; the diff edits or removes no test in those files; `git diff --name-only origin/main...HEAD -- :/backend/arp/golden_set` prints nothing (regression: retrieval, precision, export-labels and run start unchanged) | unit |
| AC-17 | 2 | stack restarted with `ARP_ARGUS_BENCH_CASES=<small set> ARP_ARGUS_BENCH_DOCUMENTS_DIR=<its documents dir> bash backend/scripts/e2e_stack.sh restart-api`; profiles `Standard` (default) and `Few`; no `argus_profile_tests` document stored | `POST /api/argus/profiles/Few/test` as analyst, then `GET /api/argus/profiles/Few/test` until `profile.status` is not `running` (at most 180 s) | POST answers 202 with `status` `running`, `profile` `Few`; the final GET has `profile.status` `done`, `profile.report.k` 1, `profile.report.profile` `Few`, `profile.finished_at` set, `standard` null | holdout |
| AC-18 | 2 | AC-17's API, AC-17 finished, then a test of `Standard` finished | `GET /api/argus/profiles/Few/test` and `GET /api/argus/profiles/Standard/test` | first: `standard.profile` `Standard`, `standard.status` `done`, `profile.profile` `Few`; second: `standard` equals `profile` | holdout |
| AC-19 | 2 | AC-18 state, then `PUT /api/argus/profiles/Few/default` | `GET /api/argus/profiles/Standard/test` | `standard.profile` is `Few` | holdout |
| AC-20 | 2 | AC-17's API | `POST /api/argus/profiles/Nope/test` and `GET /api/argus/profiles/Nope/test` | both 404 with detail `Profile not found` | holdout |
| AC-21 | 2 | AC-17's API; an `argus_profile_tests`/`Few` document written directly: `{"profile": "Few", "status": "running", "started_at": <now, ISO UTC>, "finished_at": null, "report": null, "error": null}` | `POST /api/argus/profiles/Few/test` | 202; body `status` `running` and `started_at` equal to the seeded value | holdout |
| AC-22 | 2 | AC-17's API; an `argus_profile_tests`/`Few` document written directly: `{"profile": "Few", "status": "running", "started_at": <3 hours ago, ISO UTC>, "finished_at": null, "report": null, "error": null}` | `GET /api/argus/profiles/Few/test` | `profile.status` `failed`, `profile.error` `The test was interrupted.` | holdout |
| AC-23 | 2 | `argus_bench_cases` set to a path that does not exist (settings passed to the test function) | the test runs to its end | stored `status` `failed`, `report` null, `error` starts with `FileNotFoundError:` | unit |
| AC-24 | 2 | AC-17's API, user `t_viewer1` (viewer role) | `POST /api/argus/profiles/Few/test`; `GET /api/argus/profiles/Few/test` | POST 403; GET 200 | holdout |
| AC-25 | 2 | AC-17's API, `Standard` is the default, `Few` has a finished test | `DELETE /api/argus/profiles/Few`, then `POST /api/argus/profiles` creating `Few` again, then `GET /api/argus/profiles/Few/test` | `profile` is null | holdout |
| AC-26 | 2 | the profile-test state model | `python scripts/state_model_mutants.py --only PT1` | PT1's planted bug is caught (PT1: a finished test changes only through a new POST or deleting its profile) | unit |
| AC-29 | 2 | the profile-test state model | `python scripts/state_model_mutants.py --only PT2` | PT2's planted bug is caught (PT2: a POST while running and under 2 hours old changes nothing) | unit |
| AC-30 | 2 | the profile-test state model | `python scripts/state_model_mutants.py --only PT3` | PT3's planted bug is caught (PT3: no test document after its profile is deleted, even when a running test finishes later) | unit |
| AC-31 | 2 | the profile-test state model | `python scripts/state_model_mutants.py --only PT4` | PT4's planted bug is caught (PT4: running over 2 hours reads `failed`, `The test was interrupted.`; a POST starts a new one) | unit |
| AC-32 | 2 | the profile-test state model | `python scripts/state_model_mutants.py --only PT5` | PT5's planted bug is caught (PT5: only the thread of the current POST, within 2 hours, finishes a test) | unit |
| AC-33 | 1 | a cases file whose only document is missing on disk and not in a `documents.json` | `arp argus bench --cases <file> --out r.json` | exit 0; `documents` 0, `pages` 0, `seconds_per_page` null, every span counted in `lost_spans`; the stdout line contains `n/a s/page` | unit |
| AC-27 | 2 | slice 2's diff | `pytest tests/test_argus_profiles.py` | passes, and the diff edits or removes no test in it (regression: profile CRUD unchanged) | unit |
| AC-28 | 2 | the PR's generated files | `cd backend && python scripts/export_openapi.py && cd ../frontend && npm run gen:api && git diff --exit-code src/api` | exit 0, and `frontend/src/api/openapi.json` has path `/api/argus/profiles/{name}/test` with `get` and `post` | unit |

Must not change: `arp golden-set retrieval`, `precision` and `export-labels`, and how a run applies a profile (AC-16);
profile CRUD (AC-27); no Argus run's settings or results change.
