# Wave 1 foundation: GPU model tier, fundamentals from tags, point-in-time feed, quarterly filings

Status: Draft 2026-12-19 (owner go 2026-12-19 23:54 Berlin, feature branch only, not reviewed by spec-critic yet: owner token limit 2026-12-19)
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
   `internvl`→`internvl`, `phi`→`microsoft`, else `other:<served name>`. `stand-in` → `stand-in`.
5. **Family rule is opt-in.** New setting `verifier_distinct_family: bool = False` (`ARP_VERIFIER_DISTINCT_FAMILY`).
   When `True`, `check_model_diversity` also fails when both models are of the same family; the detail says
   `extractor and verifier are both <family> models`. When `False`, behaviour is unchanged.
6. **`fundamentals_core` fields** (all `required=False`, period = fiscal year, `high_risk=False`):
   `revenue`, `operating_income`, `net_income`, `total_assets`, `total_liabilities`, `total_equity`,
   `cash_from_operations`, `capex`, `rnd_expense`, `shares_outstanding`, `employees`. Each lists US-GAAP tags first,
   then `ifrs-full` tags, in the order of the table in slice 2. Two `ComputedRule` identities with a 1 % tolerance:
   `total_assets = total_liabilities + total_equity` and none other (segment sums belong to a later spec).
7. **Point-in-time by publication.** New query parameter `known_at` on `GET /api/publish/facts`: a fact is visible when
   its `valid_from <= as_of bound` (as today) **and** its citation's document has `published_at <= known_at` (a date).
   A fact whose document has no `published_at` is not visible under `known_at`. Without `known_at` nothing changes.
8. **Identifiers on facts.** Each fact in `GET /api/publish/facts` gains `identifiers: {"ISIN": …, "LEI": …, "CIK": …}`
   (only schemes the company has, current rows), read at request time; `issuer_key` stays.
9. **CSV export** `GET /api/publish/facts.csv` with the same filters, columns in this order: `fact_id, issuer_key, isin,
   lei, cik, field_id, period_end, basis, value, unit, canonical_value, canonical_unit, state, version, valid_from,
   doc_id, page, published_at`. Empty cells for missing values. Header row always present.
10. **10-Q and 8-K** map to new `DocType` values `QUARTERLY_10Q = "10-Q"` and `CURRENT_8K = "8-K"`; they are fetched
    only when asked for by form (`EdgarDocumentSource` gains a `forms` argument); default fetching stays annual + DEF 14A.

## Slice 1: GPU model tier

- `arp/llm/openai_compat_client.py::OpenAICompatClient` implementing `LLMClient` (decisions 1 to 3); `LLMUsage.provider =
  "vllm"`, `model` = the full `vllm:` id, tokens from the response `usage`. The disk cache works as in `GeminiClient`.
- `build_llm_client` routes `vllm:` ids to it; `NotConfigured("ARP_VLLM_BASE_URL is not set, and the run uses the model
  <id>.")` when the URL is missing.
- `arp/llm/families.py::model_family` (decision 4); `check_model_diversity` uses it when `verifier_distinct_family`.
- `GET /api/extraction/model-roles` (existing `model_roles()` output) gains `family` per role.

## Slice 2: fundamentals_core preset

| field_id | unit | US-GAAP tags (in order) | IFRS tags (in order) |
|---|---|---|---|
| revenue | currency | us-gaap:Revenues, us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax | ifrs-full:Revenue |
| operating_income | currency | us-gaap:OperatingIncomeLoss | ifrs-full:ProfitLossFromOperatingActivities |
| net_income | currency | us-gaap:NetIncomeLoss | ifrs-full:ProfitLossAttributableToOwnersOfParent |
| total_assets | currency | us-gaap:Assets | ifrs-full:Assets |
| total_liabilities | currency | us-gaap:Liabilities | ifrs-full:Liabilities |
| total_equity | currency | us-gaap:StockholdersEquity | ifrs-full:EquityAttributableToOwnersOfParent |
| cash_from_operations | currency | us-gaap:NetCashProvidedByUsedInOperatingActivities | ifrs-full:CashFlowsFromUsedInOperatingActivities |
| capex | currency | us-gaap:PaymentsToAcquirePropertyPlantAndEquipment | ifrs-full:PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities |
| rnd_expense | currency | us-gaap:ResearchAndDevelopmentExpense | ifrs-full:ResearchAndDevelopmentExpense |
| shares_outstanding | shares | dei:EntityCommonStockSharesOutstanding | ifrs-full:NumberOfSharesOutstanding |
| employees | count | dei:EntityNumberOfEmployees | (none) |

Schema id `sch_fundamentals_core`, name `Fundamentals (core)`, registered in `PRESETS`.

## Slice 3: point-in-time feed

Decisions 7 to 9 in `arp/publish/reader.py` and `arp/api/routers/publish.py`. `known_at` must be `YYYY-MM-DD`, else
`400` with detail `bad known_at: <value>`.

## Slice 4: quarterly and current filings

Decision 10. CLI `arp documents fetch-edgar --forms 10-Q,8-K --ticker <T>` stores the newest filing of each form as a
document with `doc_type` `10-Q` / `8-K` and `published_at` = the filing date.

## Non-goals

- Running vLLM itself, choosing open-weight models, GPU sizing (operations).
- Segment, ESRS or GHG tags (stream 2 `esg-data-core`), EDINET and UK NSM (later), Parquet (CSV first).
- A new UI. Changing which values get published (the publish gate stays as it is).

## Acceptance

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | `ARP_VLLM_BASE_URL` points to a fake OpenAI-compatible server that answers `{"answer": "x"}` with usage 10/5 | `build_llm_client(settings, model="vllm:qwen2.5-72b").complete_structured(..., output_model=<model with field answer>)` | returns `answer == "x"`; usage `provider == "vllm"`, `model == "vllm:qwen2.5-72b"`, `input_tokens == 10`, `output_tokens == 5` | unit |
| AC-2 | same fake server | a call with `images=[<png bytes>]` | the request body's last user message has an `image_url` part whose URL starts `data:image/png;base64,` before the text part | unit |
| AC-3 | fake server answers invalid JSON once, then valid | `complete_structured(max_validation_retries=2)` | returns the valid answer; `usage.attempts == 2` | unit |
| AC-4 | `ARP_VLLM_BASE_URL` unset | `build_llm_client(settings, model="vllm:qwen2.5-72b")` | raises `NotConfigured` with message `ARP_VLLM_BASE_URL is not set, and the run uses the model vllm:qwen2.5-72b.` | unit |
| AC-5 | — | `model_family` on `claude-sonnet-5-5`, `gemini-4-argon-eu`, `vllm:Qwen2.5-VL-72B`, `vllm:gemma-3-27b`, `vllm:my-model`, `stand-in` | `anthropic`, `google`, `qwen`, `google`, `other:my-model`, `stand-in` | unit |
| AC-6 | `verifier_distinct_family=False`; extractor `gemini-3.8-flash-eu`, verifier `gemini-4-argon-eu` | layer-5 checks run on a field | `model_diversity` outcome `pass` | unit |
| AC-7 | `verifier_distinct_family=True`; same models as AC-6 | layer-5 checks run | `model_diversity` outcome `fail`, severity `warn`, detail `extractor and verifier are both google models` | unit |
| AC-8 | `verifier_distinct_family=True`; extractor `gemini-3.8-flash-eu`, verifier `vllm:Qwen2.5-72B` | layer-5 checks run | `model_diversity` outcome `pass` | unit |
| AC-9 | must not change: extractor and verifier both `gemini-3.8-flash` | layer-5 checks run (either setting) | outcome `fail`, detail `extractor and verifier ran on gemini-3.8-flash` | unit |
| AC-10 | app running, default settings | `GET /api/extraction/model-roles` | each of the 6 roles has a `family` string; the verifier role's family is `google` | holdout |
| AC-11 | must not change: no model id starts with `vllm:` | any extraction run with stand-ins | no request goes to `ARP_VLLM_BASE_URL` (even when set) | unit |
| AC-12 | app running | `GET /api/extraction/schemas/sch_fundamentals_core` after `arp presets install sch_fundamentals_core` | `200`; 11 fields in the order of the slice 2 table; field `revenue` has `xbrl_tags` `["us-gaap:Revenues", "us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax", "ifrs-full:Revenue"]` | holdout |
| AC-13 | a stand-in SEC companyfacts JSON with `us-gaap:Assets` 100, `us-gaap:Liabilities` 60, `us-gaap:StockholdersEquity` 40 for FY2025, no documents | extraction of `sch_fundamentals_core` for that company, FY2025 | `total_assets`, `total_liabilities`, `total_equity` are found with method `xbrl`; no LLM call is made for them | unit |
| AC-14 | same, but `us-gaap:StockholdersEquity` 30 | extraction | the identity rule on `total_assets` fails (difference 10 %, tolerance 1 %); the field is routed to review | unit |
| AC-15 | an ESEF fact source with `ifrs-full:Revenue` 5,000,000 EUR FY2025 and no SEC facts | extraction of `revenue` | value 5,000,000, unit `EUR`, method `xbrl` | unit |
| AC-16 | two published facts for issuer I, field F, period 2025-12-31: version 1 cites doc D1 (`published_at` 2026-03-01), version 2 cites D2 (`published_at` 2026-04-15), both `valid_from` before today | `GET /api/publish/facts?issuer_key=I&field_id=F&known_at=2026-03-31` | one fact, version 1 | holdout |
| AC-17 | same data | `GET /api/publish/facts?issuer_key=I&field_id=F&known_at=2026-04-15` | one fact, version 2 | holdout |
| AC-18 | same data | `GET /api/publish/facts?issuer_key=I&field_id=F&known_at=2026-02-28` | `facts` is `[]` | holdout |
| AC-19 | a published fact whose document has `published_at` null | `GET /api/publish/facts?known_at=2026-12-31` | that fact is not in `facts` | holdout |
| AC-20 | any data | `GET /api/publish/facts?known_at=31.12.2026` | `400`, detail `bad known_at: 31.12.2026` | holdout |
| AC-21 | must not change: same data as AC-16 | `GET /api/publish/facts?issuer_key=I&field_id=F` (no `known_at`) | one fact, version 2 (today's behaviour) | holdout |
| AC-22 | company of issuer I has current identifiers ISIN `US0000000001` and CIK `0000000001`, no LEI | `GET /api/publish/facts?issuer_key=I` | each fact has `identifiers == {"ISIN": "US0000000001", "CIK": "0000000001"}` | holdout |
| AC-23 | same data as AC-16 and AC-22 | `GET /api/publish/facts.csv?issuer_key=I&known_at=2026-03-31` | `200`, `text/csv`; header line exactly the decision 9 columns; one data row with `isin` `US0000000001`, `lei` empty, `version` `1`, `published_at` `2026-03-01` | holdout |
| AC-24 | no published facts | `GET /api/publish/facts.csv` | `200`; body is the header line only | holdout |
| AC-25 | a stand-in EDGAR submissions JSON listing a 10-Q filed 2026-11-05 and an 8-K filed 2026-12-01 | `arp documents fetch-edgar --forms 10-Q,8-K --ticker TST` | two documents stored: `doc_type` `10-Q` with `published_at` 2026-11-05, `doc_type` `8-K` with `published_at` 2026-12-01; exit code 0 | unit |
| AC-26 | must not change: same stand-in, no `--forms` | the existing annual fetch | only 10-K/20-F/40-F and DEF 14A documents are stored | unit |
| AC-27 | `--forms 10-X` | the CLI | exit code 2, message `unknown form: 10-X (use 10-K, 20-F, 40-F, 10-Q, 8-K, DEF 14A)` | unit |
