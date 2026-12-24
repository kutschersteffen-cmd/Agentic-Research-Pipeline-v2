---
type: integration
title: LLM clients and evidence retrieval
description: The single structured-output LLMClient interface and its Anthropic, batch, Gemini and stand-in implementations, covering the disk cache, prompt versioning, validation retries, the separate verifier model and cost accounting, plus how evidence passages are indexed in Postgres and ranked (full-text, MiniLM vectors, optional rerank) before a model sees them.
tags: [llm, anthropic, cache, cost, retrieval, bm25, embeddings, evidence]
sources:
  - id: openwiki-source-07e1021d4b7b6b7207c06144
    resource: repo://backend/arp/config.py
  - id: openwiki-source-81b18e1c7ad40a56b094e1ee
    resource: repo://backend/arp/extraction/field_graph.py
  - id: openwiki-source-302a686ac8375c4020b07303
    resource: repo://backend/arp/extraction/model_roles.py
  - id: openwiki-source-6b74f752172a2ed83724ba43
    resource: repo://backend/arp/extraction/page_evidence.py
  - id: openwiki-source-5fbdedabbedd53f2d251a2ae
    resource: repo://backend/arp/ingestion/parsing.py
  - id: openwiki-source-1644e91bb747ad171b51d51f
    resource: repo://backend/arp/llm/batching_client.py
  - id: openwiki-source-0a6d88e6a2e05005324efd30
    resource: repo://backend/arp/llm/cache.py
  - id: openwiki-source-aa1e0c5fe845b9b0b5558eb6
    resource: repo://backend/arp/llm/factory.py
  - id: openwiki-source-5badb95370e0200431922aad
    resource: repo://backend/arp/llm/fallback_client.py
  - id: openwiki-source-0ff89ce8c53fb6e7ebaf17ee
    resource: repo://backend/arp/llm/gemini_client.py
  - id: openwiki-source-d2f87b2c7e00e6f5fc038ece
    resource: repo://backend/arp/llm/langchain_client.py
  - id: openwiki-source-157a2e2bf39cc37f0cd9eb33
    resource: repo://backend/arp/platform/cost_tracker.py
  - id: openwiki-source-6499fc5ebc06985d7f61e60d
    resource: repo://backend/arp/platform/llm/base.py
  - id: openwiki-source-028343a5c0666df381eb175a
    resource: repo://backend/arp/research/authority_taxonomy/extract.py
  - id: openwiki-source-fb5757041d749fb183423547
    resource: repo://backend/arp/retrieval/evidence.py
  - id: openwiki-source-c94f8680b0d779e100125ada
    resource: repo://backend/arp/retrieval/index.py
  - id: openwiki-source-ab84503b0d170c08c4fb1a42
    resource: repo://backend/arp/retrieval/sections.py
  - id: openwiki-source-3b5d1bc3b85c193f0eab87ef
    resource: repo://backend/arp/retrieval/select_evidence.py
  - id: openwiki-source-67326e4c01cb5f7c327da2f7
    resource: repo://backend/arp/standins.py
generated: { by: "claude-code", at: "2026-12-24T21:43:41.614Z" }
verified:
  - by: openwiki/0.7.2
    at: 2026-12-24T21:43:41.614Z
---

# LLM clients and evidence retrieval

Every model call in `backend/arp` goes through one narrow interface, and every extraction prompt contains only a ranked
handful of passages instead of whole filings. This page covers both layers. How their output is used is described in
[Data-point extraction engine](../pipeline/extraction.md).

## The `LLMClient` interface

`backend/arp/platform/llm/base.py` defines `LLMClient` as a `Protocol` with a single method:

```python
async def complete_structured(*, system, prompt, output_model, max_validation_retries=2,
                              temperature=0.0, max_tokens=8192, images=None) -> tuple[T, LLMUsage]
```

Agents never ask for free text. They pass a Pydantic `output_model` and get back a validated instance plus an
`LLMUsage`. `LLMUsage` carries tokens, including the cache read and write tokens, which are already counted inside
`input_tokens`. It also carries `cached`, `batch`, `attempts`, `provider`, `fallback_from` (the Claude model a Gemini
call replaced), `dropped_items`, the producing `model`, and a `prompt_version`, a short hash of the system prompt.
Provenance records the model and prompt version of every extracted value, so output from a later prompt edit can be
told apart from earlier output. The interface moved from `arp/llm/base.py` to the platform layer so domains and
platform code can use it without importing a legacy package; the implementations stay in `backend/arp/llm/`.

## Anthropic client

`LangChainAnthropicClient` (`backend/arp/llm/langchain_client.py`) implements the interface for Claude models. Despite
its name, it calls the `anthropic` SDK's `AsyncAnthropic` directly. A call works as follows:

1. **Disk cache lookup.** `DiskLLMCache` (`backend/arp/llm/cache.py`) keys on the sha256 of model, system, prompt,
   output schema name and shape, temperature and image hashes. A hit returns at once with `cached=True` and costs
   nothing. A "refresh" mode never reads the cache but still writes to it, so a step restarted from the UI calls the
   model again and leaves its answer for later steps.
2. **Structured output via one tool.** The output schema is offered as a single tool with `tool_choice: auto`. The
   code comments say the current Claude models reject a forced tool choice and a non-default temperature, so
   `temperature` is not sent. It stays in the signature and in the cache key, and the cache is what makes runs
   reproducible.
3. **Prompt caching.** When enabled (`llm_prompt_cache_enabled`), the system prompt and the latest message are marked
   as Anthropic cache breakpoints.
4. **Validation loop.** If the model answers without the tool, it is re-prompted. If the tool input fails Pydantic
   validation, the client first tries to drop just the invalid list items (counted in `dropped_items`). If that is not
   possible, it sends the errors back as an `is_error` `tool_result` and retries, up to `max_validation_retries` more
   attempts, then raises the last validation error. Network and rate-limit retries are handled by the SDK client.
5. The validated result and usage are written to the disk cache.

## Factory, Gemini, stand-ins and the verifier model

`build_llm_client` in `backend/arp/llm/factory.py` picks the implementation:

- With `standins_dir` set (`ARP_STANDINS_DIR`), it returns `StandInLLMClient` from `backend/arp/standins.py`, which
  answers every model call from fixture files and logs it. Tests and the verify stack use this, so runs and Ask can be
  walked through without a model.
- For `gemini-*` model ids it returns a `GeminiClient` (`backend/arp/llm/gemini_client.py`). That needs a Gemini key
  (`ARP_GEMINI_API_KEY`) unless a gateway is configured: `gemini_base_url` and `gemini_token_provider` (a
  `module:Name` whose `token` attribute is read before every call, loaded lazily so a broken setting leaves Claude runs
  alone) route calls through a corporate gateway, and `gemini_use_vertex` uses Vertex.
- For a Claude model id with no Anthropic key but a Gemini key, it logs a warning and returns a `GeminiClient` on
  `gemini_fallback_model` (`gemini_fallback_verifier_model` for the verifier). With neither key it raises
  `NotConfigured`. With an Anthropic key and a Gemini key available, the Anthropic client is wrapped in
  `FallbackLLMClient` (`backend/arp/llm/fallback_client.py`), which switches to Gemini for good once Anthropic refuses a
  call for credit or authentication reasons.
- When `llm_batch` is set it returns `BatchingLLMClient` instead of the plain Anthropic client.

`build_verifier_llm_client` builds a second client on `llm_verifier_model`. The defaults in `backend/arp/config.py` are
Gemini models (`llm_model` `gemini-3.8-flash`, `llm_verifier_model` `gemini-helium`), and the two are kept
different on purpose: an extractor and a verifier on identical weights tend to miss the same mistakes. Both clients
share one cache directory, which is safe because the cache key includes the model id. `build_router_llm_client` builds
the fast client the agent turn router uses (`agent_router_model`).

An extraction run has six model roles (`backend/arp/extraction/model_roles.py`): extractor, verifier, adjudicator, vision,
evidence gate and summary. Adjudicator and vision use the verifier's model unless `adjudicator_model` or `vision_model`
names another. Only entrypoints, the runtime layer and the modules frozen in `.github/arch_frozen.json` may build a client;
any other module takes it as an argument.

`BatchingLLMClient` (`backend/arp/llm/batching_client.py`) sends Claude requests through the Message Batches API at
half the price. It queues concurrent calls and flushes them as one batch, matches results back by a deterministic
`custom_id`, splits requests that would exceed the API's size limit for one batch (page images fill it quickly), and logs
each submitted batch first, so a restarted client reattaches to its own run's batch instead of
paying twice. `llm_batch` can only be set per run (`batch_settings`). There is no Gemini batch client, so a batch run
sends Gemini calls one by one.

API routers never construct clients after creating a run. `schedule_job` builds the clients first and the job worker
rebuilds them from the stored settings (see [System architecture](../architecture/overview.md) and
[Runtime, worker and the job engine](../architecture/runtime-and-jobs.md)).

## Cost accounting

`estimate_cost_usd` (`backend/arp/platform/cost_tracker.py`) prices each call against the model that actually produced
it, after stripping a `-eu` suffix, at the list price of the day of the call. A cached call costs 0. Cache reads and writes use their own multipliers, and batch
calls are halved. `combine_usage` sums only the calls that hit the API. The extraction pipeline prices extractor and
verifier calls separately for this reason (`_extract_company` in `backend/arp/extraction/pipeline.py`), and the batch
runner adds the cost to run progress.

## Evidence retrieval

Retrieval is no longer an in-memory BM25 over freshly cut chunks. Documents are indexed once into Postgres and every
workspace asks one service for passages.

1. **Indexing.** `index_documents` (`backend/arp/retrieval/index.py`) cuts each parsed document into sections and
   chunks (`backend/arp/retrieval/sections.py`, chunker version 2: heading-aware sections, chunks limited to a token
   budget, footnotes carried with the chunk) and stores them in `document_sections`, `document_chunks` and MiniLM
   vectors in `chunk_embeddings`. A document that is already indexed under the same parser version is skipped, and that
   version is marked as the current one. Chat-only
   Research Desk uploads are never searched across companies.
2. **Routing.** `route_documents` (`backend/arp/planning/doc_routing.py`) narrows the documents a field reads before
   the service is called.
3. **Search.** `field_evidence` (`backend/arp/extraction/field_graph.py`) builds an `EvidenceRequest` from the field
   (name and description, search queries, ESRS references, seed keywords with German variants) and calls
   `find_evidence` (`backend/arp/retrieval/evidence.py`). Stages: a section map, Postgres full-text matching with BM25
   weights, then, unless the profile is `fulltext`, a MiniLM vector ranking fused with it by reciprocal rank fusion
   (statutory ESRS tags add a small boost), and with the `rerank` profile a cross-encoder reorders the top passages.
   `evidence_profile` defaults to `lean` (full-text plus vectors, no PyTorch). A failing vector or rerank stage is
   recorded in `fallbacks` and the earlier order is kept. A passage that contains one of the field's `exclusion_keywords`
   is no candidate at any stage.
4. **Selection.** The best `evidence_max_chunks` passages (default 12) go to the extractor, each with a context window
   around it. `spread` skips a passage whose window mostly repeats a better one. For a numeric field, up to a quarter of the
   places go to the best-matching tables.
   With `evidence_reading` set to `pages` (default `passages`) the same ranking picks whole pages instead, at most
   `evidence_max_pages` (default 6), and the model reads each as text and image (`backend/arp/extraction/page_evidence.py`).
5. **Fallback.** When nothing matched and the field is high-risk, `first_passages` hands the documents' first chunks to
   the extractor instead of nothing, and the extraction graph then flags a "not found" on such evidence for review,
   because agreement between extractor and verifier that nothing is there proves nothing when the evidence was unranked.
   An optional evidence gate (`evidence_gate_enabled`, off by default) lets a cheap model drop passages that cannot
   help before extraction.

The older BM25 selector `select_relevant_chunks` (`backend/arp/retrieval/select_evidence.py`) is still used by a few
callers such as RFP drafting and the research taxonomy extractors. The Data Library and the agent search the same stored
chunks through `backend/arp/retrieval/section_search.py`, without a model call. It ranks chunks in memory by BM25 and can fuse a
local embedding ranking when `hybrid_retrieval_enabled` is on (default true). OpenSearch is gone in v2; full-text search
is Postgres. `chunk_document` (`backend/arp/ingestion/parsing.py`) is the older sentence-aware cutter with deterministic
chunk ids that those callers still use, and it also adds each table as a whole passage.

Retrieval only decides what the model sees. Whatever was retrieved, every citation is still grounded against the
document's full text (and the passages shown) by `backend/arp/grounding.py`. See
[Citation grounding](../pipeline/grounding.md).
