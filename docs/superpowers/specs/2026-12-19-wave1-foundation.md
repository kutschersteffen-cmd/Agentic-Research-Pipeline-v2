# Wave 1 foundation: GPU model tier, fundamentals from tags, point-in-time feed, quarterly filings

Status: Draft 2026-12-20 (owner go 2026-12-19 23:54 Berlin, feature branch only; spec-critic rounds 1-4, ready for approval)
Slug: `wave1-foundation`
Risk: slice 1 `risk:normal` (new LLM client behind an opt-in setting), slice 2 `risk:normal` (new preset, no DDL),
slice 3 `risk:high` (publish read path and export used by downstream consumers), slice 4 `risk:normal`
Size: `L`, four slices, one PR each. Slices 1, 2 and 4 are independent; slice 3 is independent too. Each PR says
`Spec: wave1-foundation` and lists its rows in a line `Rows: AC-…`.
Plan: stream 0 of "Plan: ISS, MSCI und ESG-Anbieter ersetzen, Green Bonds, Themenprodukte"
(https://claude.ai/artifact/Gdapu6XGHKsd8nSsBZen4j). Streams 1 to 4 (`proxy-research-us`, `esg-data-core`,
`green-bonds`, `theme-products`) build on it.

## Summary

Four pieces every replacement product needs before it can run at portfolio scale:

1. **GPU model tier.** The corporate environment has GPU capacity (owner card 2026-12-19 23:41 Berlin). ARP gets a
   client for an OpenAI-compatible server (vLLM) so open-weight LLMs and vision models can fill any model role, and the
   verifier can come from a different model family than the extractor.
2. **Fundamentals from tags.** Tagged XBRL/ESEF facts already go before the model, but only one preset declares
   `xbrl_tags`. A new preset `fundamentals_core` covers the primary statement figures with US-GAAP and IFRS tags and
   checks the obvious identities.
3. **Point-in-time feed by identifier.** The publish layer (`arp/publish`) already holds reviewed and auto-accepted
   facts with versions, an `as_of` read and an event feed. It gains a cut-off by the source document's publication
   date, ISIN/LEI/CIK on every fact, and a CSV export.
4. **Quarterly and current filings.** EDGAR fetching gains `10-Q` and `8-K`.

## Basis

- LLM clients: `arp/platform/llm/base.py` (`LLMClient.complete_structured(..., images=...)`, `LLMUsage`),
  `arp/llm/factory.py::build_llm_client` (model id `gemini-*` builds `GeminiClient`; anything else builds the Anthropic
  client, with Gemini fallback). Model roles: `arp/schemas/common.py::ROLE_SETTING` (extractor `llm_model`, verifier
  `llm_verifier_model`, adjudicator `adjudicator_model`, vision `vision_model`, gate `evidence_gate_model`, summary
  `tree_summary_model`). Stand-ins: `settings.standins_dir`.
- Verifier independence: `arp/checks/model_diversity.py::check_model_diversity` (layer 5) fails with severity `WARN`
  when `provenance.extractor_model == provenance.verifier_model`.
- GPU PDF parsing exists: `settings.compute_parse_url` ("arp-parse service URL: PDF parsing on a GPU"). Nothing to build
  for it here; the corporate `.env` sets it.
- Tagged facts: `arp/extraction/pipeline.py::_load_fact_source` chains SEC companyfacts and ESEF facts when
  `settings.xbrl_facts_enabled` (default `True`) and a field has `xbrl_tags`; `arp/extraction/field_graph.py::_tagged_field`
  turns a fact into a grounded field. Today only `arp/presets/transition_capex.py` sets `xbrl_tags`. Presets register in
  `arp/presets/registry.py::PRESETS`. Field rules: `arp/schemas/rules.py` (`ComputedRule`, `ThresholdRule`, …),
  checked by `arp/checks/rules.py`.
- Publish layer: `arp/publish/facts.py` (`FactCandidate`: `issuer_key`, `issuer_scheme`, `field_id`, `period_end`,
  `value`, `canonical_value`, `canonical_unit`, `state` in `approved|edited|auto_accepted`, `citation`; `Fact` adds
  `fact_id`, `version`, `valid_from`, `valid_to`, `release_id`), `arp/publish/reader.py` (`as_of_bound`, `facts_as_of`,
  `read_events`), router `arp/api/routers/publish.py` (`GET /api/publish/facts?as_of=&issuer_key=&field_id=`,
  `GET /api/publish/events`, `GET /api/publish/facts/{fact_id}/lineage`). Documents carry `published_at`
  (`arp/db/models.py::Document`). Company identifiers: `company_identifiers` (`scheme` in `ISIN`, `LEI`, `CIK`,
  `TICKER`, …).
- EDGAR: `arp/ingestion/edgar.py` (`_FORM_TO_DOCTYPE` with `10-K`, `DEF 14A`; `ANNUAL_FORMS = ("10-K", "20-F",
  "40-F")`), `DocType` in `arp/schemas/common.py`.

## Decisions taken (defaults)

1. **Model id prefix `vllm:`.** A model id `vllm:<served-name>` builds the new `OpenAICompatClient` against
   `settings.vllm_base_url` (env `ARP_VLLM_BASE_URL`), optional bearer `settings.vllm_api_key` (`ARP_VLLM_API_KEY`).
   Any role setting may name such a model. No fallback to another provider: a failed call raises, as Gemini does.
2. **Structured output** uses the server's JSON-schema response format (`response_format = {"type": "json_schema",
   "json_schema": {"name": <model name>, "schema": <output_model JSON schema>, "strict": true}}`), then the same
   Pydantic validation and re-prompt loop as the other clients (`max_validation_retries`).
3. **Images** go as `image_url` parts with `data:image/png;base64,…` before the prompt text.
4. **Model family** is a pure function `arp/llm/families.py::model_family(model_id) -> str`: `claude-*` → `anthropic`,
   `gemini-*` → `google`, `vllm:` ids → the first match of the served name (case-insensitive) in
   `qwen`→`qwen`, `llama`→`meta`, `mistral`|`mixtral`|`pixtral`→`mistral`, `gemma`→`google`, `deepseek`→`deepseek`,
   `internvl`→`internvl`, `phi-`→`microsoft`, else `other:<served name>`. Patterns are tried in this listed order; the
   first one that is a case-insensitive substring of the served name wins. `stand-in` → `stand-in`. Any other id
   (no known prefix, e.g. `gpt-4o`) → `other:<id>`.
5. **Family rule is opt-in.** New setting `verifier_distinct_family: bool = False` (`ARP_VERIFIER_DISTINCT_FAMILY`).
   When `True`, `check_model_diversity` also fails when both models are of the same family; the detail says
   `extractor and verifier are both <family> models`. When `False`, behaviour is unchanged. When both models are the
   same id, today's detail `extractor and verifier ran on <model>` takes precedence under either setting.
6. **`sch_fundamentals_core` fields** (all `required=False`, period = fiscal year, `high_risk=False`; data type per
   the slice 2 table):
   `revenue`, `operating_income`, `net_income`, `total_assets`, `total_liabilities`, `total_equity`,
   `cash_from_operations`, `capex`, `rnd_expense`, `shares_outstanding`, `employees`. Each lists US-GAAP tags first,
   then `ifrs-full` tags, in the order of the table in slice 2. One `ComputedRule` identity on `total_assets`, rule id
   `balance_identity`: `formula="sum"`, `inputs=["total_liabilities", "total_equity"]`, `tolerance_pct=1`. Segment sums
   belong to a later spec. `ComputedRule` gains `tolerance_pct: float | None = None` (relative, in percent of the
   expected value); when set, the rule passes when `abs(value - expected) <= abs(expected) * tolerance_pct / 100`, and
   `tolerance` is ignored. Existing rules (no `tolerance_pct`) behave as today.
7. **Point-in-time by publication.** New query parameter `known_at` (a date) on `GET /api/publish/facts`. Under
   `known_at`, a fact is visible when `valid_from <= as_of bound`, its citation's document has `published_at` (date
   part) `<= known_at`, and it is the highest such version for its key (`issuer_key`, `field_id`, `period_end`,
   `basis`); `valid_to` is not applied, because a later restatement closes the earlier version. `as_of` still bounds
   `valid_from` when both are given. A fact whose document has no `published_at` is not visible under `known_at`, and neither is a fact whose
   citation `doc_id` has no `documents` row (inner join). A fact whose release is withdrawn (`releases.withdrawn_at`
   set) is not visible under `known_at`, even though `valid_to` is otherwise not applied. Without `known_at` nothing
   changes. **Publication date of a fact** = its citation's `filed_at` when set, else the cited document's
   `documents.published_at`. `Citation` gains `filed_at: str | None` (ISO date); `XbrlFact.as_citation`
   (`arp/ingestion/xbrl_models.py`) sets it from the fact's own `filed`, so a fact citing the SEC companyfacts
   document (one document for all years) is dated by its own filing, not by that document. Such a fact needs no
   `documents` row match. Other citations keep `filed_at` null.
8. **Identifiers on facts.** Each fact in `GET /api/publish/facts` gains `identifiers: {"ISIN": …, "LEI": …, "CIK": …}`
   (only schemes the company has, current rows), read at request time; `issuer_key` stays. When a company has several
   current rows for one scheme, `identifiers` holds the lowest `value` in string order. A fact with no linked company
   (`published_facts.company_id` null) has `identifiers == {}`.
9. **CSV export** `GET /api/publish/facts.csv` with the same filters, columns in this order: `fact_id, issuer_key, isin,
   lei, cik, field_id, period_end, basis, value, unit, canonical_value, canonical_unit, state, version, valid_from,
   doc_id, page, published_at`. Empty cells for missing values. Header row always present. RFC 4180 quoting, `\n`
   line ends, UTF-8, `Content-Type: text/csv; charset=utf-8`. `published_at` is written as `YYYY-MM-DD`. `value` and
   `canonical_value`: whole numbers (an int, or a float whose `is_integer()` is true) without a decimal part (`100`, also for a stored `100.0`), other numbers as Python `repr` (`39.5`),
   booleans `true`/`false`, strings as stored, `null` as an empty cell.
10. **10-Q and 8-K** map to new `DocType` values `QUARTERLY_10Q = "10-Q"` and `CURRENT_8K = "8-K"`; they are fetched
    only when asked for by form (`EdgarDocumentSource.fetch` gains `forms: list[str] | None = None`); default fetching
    stays annual + DEF 14A. Accepted `--forms` values, exactly: `10-K`, `20-F`, `40-F` (all stored as `10-K`, as today),
    `10-Q`, `8-K`, `DEF14A` (written without the space so it fits a comma list; maps to the EDGAR form `DEF 14A`).
    For these documents `published_at` = the submissions `filingDate` (a date), not `acceptanceDateTime`; the
    existing annual path keeps `acceptanceDateTime`. When `forms` is given it replaces `doc_types` (both given: `forms`
    wins), and each of `10-K`, `20-F`, `40-F` matches only its own EDGAR form; without `forms`, `10-K` keeps matching all
    of `ANNUAL_FORMS` as today.
11. **Stand-in feeds.** Tests feed EDGAR and XBRL data without network: `EdgarDocumentSource` and `XbrlFactSource`
    read `submissions/<CIK10>.json`, `company_tickers.json`, `companyfacts/<CIK10>.json` and each filing body
    `archives/<CIK int>/<accession without dashes>/<primaryDocument>` from `settings.edgar_standins_dir` (new setting,
    env `ARP_EDGAR_STANDINS_DIR`, default unset = network as today). ESEF facts in unit tests need no new mechanism: the
    pipeline builds them from the kept documents (`esef_fact_sources(kept)`), so the test gives the company one stand-in
    ESEF `SourceDocument` (its `full_text` prints each fact's span) with its facts JSON, as the existing ESEF tests do.
12. **Fiscal years without documents.** When a company has no kept documents but the extraction is asked for a fiscal
    year (`--period FY2025` / the run's `fiscal_years`), that year's period end (from `company.fiscal_year_end`,
    default `12-31`) is added to `planned_periods`, so `_try_tagged` can serve tagged fields. Fields without a tagged
    fact are then `not_found`, with no LLM call.
13. **Ticker resolution for `fetch-edgar`.** `--ticker TST` resolves to the registry company with a current `TICKER`
    identifier `TST`; none → exit 2, stderr `unknown ticker: TST`. The CIK comes from `company_tickers.json`. The CLI uses that company's current `UNIVERSE`
    identifier as `CompanyRef.company_id` (the id `register_document` and `GET /api/documents/{company_id}` key on);
    none → exit 2, stderr `no universe id for ticker: TST`. Each stored filing is a `documents` row registered
    through the content store with `documents.published_at` = the submissions `filingDate`: `register_document`
    (`arp/db/documents.py`) gains an optional `published_at: date | None` argument, which `EdgarDocumentSource` now
    passes for every form (annual ones included, from the date part of `acceptanceDateTime`, so the existing
    `SourceDocument.published_at` string is unchanged).

## Slice 1: GPU model tier

- `arp/llm/openai_compat_client.py::OpenAICompatClient` implementing `LLMClient` (decisions 1 to 3); `LLMUsage.provider =
  "vllm"`, `model` = the full `vllm:` id, tokens from the response `usage`. The disk cache works as in `GeminiClient`
  (same `cache_dir`, key includes the model id; a hit sets `usage.cached = True`).
- `build_llm_client` routes `vllm:` ids to it (after the existing `standins_dir` short-cut, which still wins);
  `NotConfigured("ARP_VLLM_BASE_URL is not set, and the run uses the model <id>.")` when the URL is missing.
  `build_verifier_llm_client` therefore returns an `OpenAICompatClient` when `llm_verifier_model` is a `vllm:` id.
- `arp/llm/families.py::model_family` (decision 4); `check_model_diversity` uses it when `verifier_distinct_family`.
- `GET /api/argus/model-roles` (existing `model_roles()` output, `arp/api/routers/argus.py`) gains `family` per role.

## Slice 2: fundamentals_core preset

| field_id | data type | US-GAAP tags (in order) | IFRS tags (in order) |
|---|---|---|---|
| revenue | currency_amount | us-gaap:Revenues, us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax | ifrs-full:Revenue |
| operating_income | currency_amount | us-gaap:OperatingIncomeLoss | ifrs-full:ProfitLossFromOperatingActivities |
| net_income | currency_amount | us-gaap:NetIncomeLoss | ifrs-full:ProfitLossAttributableToOwnersOfParent |
| total_assets | currency_amount | us-gaap:Assets | ifrs-full:Assets |
| total_liabilities | currency_amount | us-gaap:Liabilities | ifrs-full:Liabilities |
| total_equity | currency_amount | us-gaap:StockholdersEquity | ifrs-full:EquityAttributableToOwnersOfParent |
| cash_from_operations | currency_amount | us-gaap:NetCashProvidedByUsedInOperatingActivities | ifrs-full:CashFlowsFromUsedInOperatingActivities |
| capex | currency_amount | us-gaap:PaymentsToAcquirePropertyPlantAndEquipment | ifrs-full:PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities |
| rnd_expense | currency_amount | us-gaap:ResearchAndDevelopmentExpense | ifrs-full:ResearchAndDevelopmentExpense |
| shares_outstanding | number (unit `shares`) | us-gaap:CommonStockSharesOutstanding, dei:EntityCommonStockSharesOutstanding | ifrs-full:NumberOfSharesOutstanding |
| employees | number (unit `employees`) | dei:EntityNumberOfEmployees | (none) |

Schema id `sch_fundamentals_core`, name `Fundamentals (core)`, registered in `PRESETS` under that id (the `PRESETS`
keys are schema ids), so `arp extract presets install sch_fundamentals_core` installs it.

## Slice 3: point-in-time feed

Decisions 7 to 9 in `arp/publish/reader.py` and `arp/api/routers/publish.py`. `known_at` must be `YYYY-MM-DD`, else
`400` with detail `bad known_at: <value>`.

## Slice 4: quarterly and current filings

Decision 10. New command `arp documents fetch-edgar --forms <list> --ticker <T>` (added to `documents_app` in
`arp/cli/documents.py`) stores the newest filing of each form as a document with `doc_type` `10-Q` / `8-K` and
`published_at` = the filing date. An unknown form writes the error to stderr and exits 2. Stored documents are listed by
`GET /api/documents/{company_id}` under `registered`.

## Non-goals

- Running vLLM itself, choosing open-weight models, GPU sizing (operations).
- Segment, ESRS or GHG tags (stream 2 `esg-data-core`), EDINET and UK NSM (later), Parquet (CSV first).
- A new UI. Changing which values get published (the publish gate stays as it is).

## Test setup

Holdout rows on the publish layer (AC-16 to AC-24, AC-33, AC-34, AC-36 to AC-38) seed their state the same way: with the
e2e app running, the test inserts rows directly into Postgres via `ARP_POSTGRES_DSN` (tables `companies`,
`company_identifiers`, `documents`, `releases`, `published_facts`), with fixed `valid_from` strings (e.g.
`2026-05-01T00:00:00+00:00`) and fixed `fact_id`s, then calls the API. It never publishes through a run, so the publisher's
clock plays no part. Each test deletes its own rows afterwards.

## Acceptance

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | `standins_dir` unset; `ARP_VLLM_BASE_URL` points to a fake OpenAI-compatible server that answers `{"answer": "x"}` with usage 10/5 | `build_llm_client(settings, model="vllm:qwen2.5-72b").complete_structured(..., output_model=<model with field answer>)` | returns `answer == "x"`; usage `provider == "vllm"`, `model == "vllm:qwen2.5-72b"`, `input_tokens == 10`, `output_tokens == 5` | unit |
| AC-2 | `standins_dir` unset; same fake server | a call with `images=[<png bytes>]` | the request body's last user message has an `image_url` part whose URL starts `data:image/png;base64,` before the text part | unit |
| AC-3 | `standins_dir` unset; fake server answers invalid JSON once, then valid | `complete_structured(max_validation_retries=2)` | returns the valid answer; `usage.attempts == 2` | unit |
| AC-4 | `standins_dir` unset; `ARP_VLLM_BASE_URL` unset | `build_llm_client(settings, model="vllm:qwen2.5-72b")` | raises `NotConfigured` with message `ARP_VLLM_BASE_URL is not set, and the run uses the model vllm:qwen2.5-72b.` | unit |
| AC-5 | — | `model_family` on `claude-sonnet-5-5`, `gemini-4-argon-eu`, `vllm:Qwen2.5-VL-72B`, `vllm:gemma-3-27b`, `vllm:my-model`, `stand-in` | `anthropic`, `google`, `qwen`, `google`, `other:my-model`, `stand-in` | unit |
| AC-6 | `verifier_distinct_family=False`; extractor `gemini-3.8-flash-eu`, verifier `gemini-4-argon-eu` | layer-5 checks run on a field | `model_diversity` outcome `pass` | unit |
| AC-7 | `verifier_distinct_family=True`; same models as AC-6 | layer-5 checks run | `model_diversity` outcome `fail`, severity `warn`, detail `extractor and verifier are both google models` | unit |
| AC-8 | `verifier_distinct_family=True`; extractor `gemini-3.8-flash-eu`, verifier `vllm:Qwen2.5-72B` | layer-5 checks run | `model_diversity` outcome `pass` | unit |
| AC-9 | must not change: `verifier_distinct_family=False`; extractor and verifier both `gemini-3.8-flash` | layer-5 checks run | outcome `fail`, detail `extractor and verifier ran on gemini-3.8-flash` | unit |
| AC-9b | `verifier_distinct_family=True`; extractor and verifier both `gemini-3.8-flash` | layer-5 checks run | outcome `fail`, detail `extractor and verifier ran on gemini-3.8-flash` | unit |
| AC-10 | app running, default settings | `GET /api/argus/model-roles` | each of the 6 roles has a `family` string; the verifier role's family is `google` | holdout |
| AC-11 | must not change: `standins_dir` unset, `ARP_GEMINI_API_KEY=test`, `ARP_VLLM_BASE_URL` = fake server, `llm_model=gemini-3.8-flash` | `build_llm_client(settings)` | returns a `GeminiClient`; the fake server has received 0 requests | unit |
| AC-12 | app running; `arp extract presets install sch_fundamentals_core` exited 0 | `GET /api/extraction/schemas/sch_fundamentals_core` | `200`; 11 fields in the order of the slice 2 table; field `revenue` has `xbrl_tags` `["us-gaap:Revenues", "us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax", "ifrs-full:Revenue"]` | holdout |
| AC-13 | `ARP_EDGAR_STANDINS_DIR` holds `companyfacts/<CIK10>.json` with `us-gaap:Assets` 100, `us-gaap:Liabilities` 60, `us-gaap:StockholdersEquity` 40 for FY2025; no documents; stand-in LLM | extraction of `sch_fundamentals_core` for that company with fiscal year FY2025 (decision 12) | `total_assets` 100, `total_liabilities` 60, `total_equity` 40, each `value_state` `found`, `grounded` true, with the citation `XbrlFact.as_citation()` gives; the stand-in LLM recorded 0 calls for these three field ids | unit |
| AC-14 | same, but `us-gaap:StockholdersEquity` 30 | extraction | check `rule.balance_identity` on `total_assets` has outcome `fail`; its detail ends with `Expected 90.` (today's wording) | unit |
| AC-15 | the company's one kept document is a stand-in ESEF `SourceDocument` whose facts JSON has `ifrs-full:Revenue` 5,000,000 EUR FY2025 (decision 11); no SEC facts; stand-in LLM | extraction of `revenue` | value 5,000,000, unit `EUR`, `value_state` `found`, citation from the ESEF fact; 0 LLM calls for `revenue` | unit |
| AC-16 | (Test setup) two published facts for issuer I, field F, period 2025-12-31: version 1 cites doc D1 (`published_at` 2026-03-01), version 2 cites D2 (`published_at` 2026-04-15), both `valid_from` before today | `GET /api/publish/facts?issuer_key=I&field_id=F&known_at=2026-03-31` | one fact, version 1 | holdout |
| AC-17 | same data | `GET /api/publish/facts?issuer_key=I&field_id=F&known_at=2026-04-15` | one fact, version 2 | holdout |
| AC-18 | same data | `GET /api/publish/facts?issuer_key=I&field_id=F&known_at=2026-02-28` | `facts` is `[]` | holdout |
| AC-19 | a published fact whose document has `published_at` null | `GET /api/publish/facts?known_at=2026-12-31` | that fact is not in `facts` | holdout |
| AC-20 | any data | `GET /api/publish/facts?known_at=31.12.2026` | `400`, detail `bad known_at: 31.12.2026` | holdout |
| AC-21 | must not change: same data as AC-16 | `GET /api/publish/facts?issuer_key=I&field_id=F` (no `known_at`) | one fact, version 2 (today's behaviour) | holdout |
| AC-22 | company of issuer I has current identifiers ISIN `US0000000001` and CIK `0000000001`, no LEI | `GET /api/publish/facts?issuer_key=I` | each fact has `identifiers == {"ISIN": "US0000000001", "CIK": "0000000001"}` | holdout |
| AC-23 | same data as AC-16 and AC-22 | `GET /api/publish/facts.csv?issuer_key=I&known_at=2026-03-31` | `200`, `Content-Type` starts with `text/csv`; header line exactly the decision 9 columns; one data row with `isin` `US0000000001`, `lei` empty, `version` `1`, `published_at` `2026-03-01` | holdout |
| AC-24 | no published facts | `GET /api/publish/facts.csv` | `200`; body is the header line only | holdout |
| AC-25 | `ARP_EDGAR_STANDINS_DIR` with `company_tickers.json` mapping `TST` and `submissions/<CIK10>.json` listing a 10-Q with `filingDate` 2026-11-05 and an 8-K with `filingDate` 2026-12-01, each with its body under `archives/`; a registry company with `TICKER` `TST` | `arp documents fetch-edgar --forms 10-Q,8-K --ticker TST` | two documents stored: `doc_type` `10-Q` with `published_at` 2026-11-05, `doc_type` `8-K` with `published_at` 2026-12-01; exit code 0 | unit |
| AC-26 | must not change: same stand-in, also listing a 10-K and a DEF 14A | `EdgarDocumentSource.fetch(...)` with no `forms` | stored `doc_type`s are a subset of {`10-K`, `DEF-14A`}; no `10-Q` or `8-K` document; the returned 10-K `SourceDocument.published_at` equals the stand-in's `acceptanceDateTime` string | unit |
| AC-27 | same stand-in | `arp documents fetch-edgar --forms 10-X --ticker TST` | exit code 2; stderr contains exactly `unknown form: 10-X (use 10-K, 20-F, 40-F, 10-Q, 8-K, DEF14A)` | unit |
| AC-28 | — | `model_family("vllm:qwen-llama-distill")` and `model_family("gpt-4o")` | `qwen` and `other:gpt-4o` | unit |
| AC-29 | `ComputedRule` `balance_identity` with `tolerance_pct=1`; `total_assets` 100, `total_liabilities` 60, `total_equity` 39.5 | layer-3 checks run | `rule.balance_identity` outcome `pass` | unit |
| AC-30 | must not change: an existing `ComputedRule` with `tolerance=0.5` and no `tolerance_pct`; expected 10 | layer-3 checks run on value 10.4, then on 10.6 | outcome `pass`, then `fail` | unit |
| AC-31 | `standins_dir` unset; fake server; cache on | the same `complete_structured` call twice | the fake server received 1 request; the second result's `usage.cached` is true | unit |
| AC-32 | `standins_dir` unset; `ARP_VLLM_BASE_URL` = fake server; `llm_verifier_model=vllm:Qwen2.5-72B` | `build_verifier_llm_client(settings)` then one call | the call reaches the fake server and reports `usage.model == "vllm:Qwen2.5-72B"` | unit |
| AC-33 | company of issuer I has current ISINs `US0000000002` and `US0000000001` | `GET /api/publish/facts?issuer_key=I` | each fact has `identifiers.ISIN == "US0000000001"` | holdout |
| AC-34 | a published fact whose `value` is `a,b "c"` | `GET /api/publish/facts.csv` | that row's `value` cell is `"a,b ""c"""` (RFC 4180) | holdout |
| AC-35 | same stand-in as AC-25, after `arp documents fetch-edgar --forms 10-Q --ticker TST` | `GET /api/documents/<TST's UNIVERSE id>` | `registered` holds one document with `doc_type` `10-Q`, `published_at` starting `2026-11-05` | unit |
| AC-36 | (Test setup) one published fact, version 1, citing a document with `published_at` 2026-03-01, in a release whose `withdrawn_at` is set; no restored copy | `GET /api/publish/facts?issuer_key=I&known_at=2026-12-31` | `facts` is `[]` | holdout |
| AC-37 | (Test setup) a published fact whose citation `doc_id` has no `documents` row | `GET /api/publish/facts?known_at=2026-12-31` | that fact is not in `facts` | holdout |
| AC-38 | (Test setup) a published fact with `company_id` null | `GET /api/publish/facts?issuer_key=<its key>` | the fact has `identifiers == {}` | holdout |
| AC-39 | (Test setup) published facts with `value` 100 (integer), 39.5 and `true` | `GET /api/publish/facts.csv` | their `value` cells are `100`, `39.5` and `true` | holdout |
| AC-40 | `standins_dir` unset; fake server records the request | one `complete_structured` call | request body `response_format.type == "json_schema"` and `response_format.json_schema.strict == true` | unit |
| AC-41 | same, with `ARP_VLLM_API_KEY=k` | one call | request header `Authorization: Bearer k` | unit |
| AC-42 | `standins_dir` unset; fake server answers `500`; Gemini and Anthropic keys set | one call through `build_llm_client(settings, model="vllm:qwen2.5-72b")` | the call raises; no Gemini or Anthropic request is made | unit |
| AC-43 | same stand-in as AC-25, also listing a DEF 14A with its body | `arp documents fetch-edgar --forms DEF14A --ticker TST` | exit 0; one stored document with `doc_type` `DEF-14A` | unit |
| AC-44 | `ARP_EDGAR_STANDINS_DIR` as in AC-25, no registry company with `TICKER` `UNK` | `arp documents fetch-edgar --forms 10-Q --ticker UNK` | exit 2; stderr contains exactly `unknown ticker: UNK` | unit |
| AC-45 | stand-in submissions listing a 10-K and a 20-F | `EdgarDocumentSource.fetch(..., forms=["20-F"])` | exactly one stored document, from the 20-F filing | unit |
| AC-46 | (Test setup) a published fact for FY2024 whose citation is an `XbrlFact.as_citation` with `filed` 2025-02-20 (`filed_at` 2025-02-20), cited document = the companyfacts document with `published_at` null | `GET /api/publish/facts?known_at=2025-03-01` | the fact is in `facts` | holdout |
| AC-47 | same fact | `GET /api/publish/facts?known_at=2025-02-19` | the fact is not in `facts` | holdout |
| AC-48 | same stand-in as AC-26 | `EdgarDocumentSource.fetch(...)` with no `forms` | the 10-K's `documents` row has `published_at` = the date part of its `acceptanceDateTime` | unit |
| AC-49 | registry company with `TICKER` `TST` but no `UNIVERSE` identifier | `arp documents fetch-edgar --forms 10-Q --ticker TST` | exit 2; stderr `no universe id for ticker: TST`; no `documents` row | unit |
| AC-50 | stand-in companyfacts with `us-gaap:CommonStockSharesOutstanding` 1,000 at 2025-12-31 and `dei:EntityCommonStockSharesOutstanding` 990 at 2026-02-10 | extraction of `shares_outstanding`, FY2025 | value 1000 | unit |
| AC-51 | (Test setup) published fact with `value` stored as JSON `100.0` | `GET /api/publish/facts.csv` | its `value` cell is `100` | holdout |

Must not change: AC-9, AC-11, AC-21, AC-26, AC-30. `fetch-edgar` is a CLI-only path with no screen, so its end-to-end
row AC-35 is `unit`: the holdout app (`e2e_stack.sh up`) cannot be pointed at the EDGAR stand-ins after start.
