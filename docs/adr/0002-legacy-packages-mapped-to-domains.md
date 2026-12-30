# Legacy packages are mapped to domains, and their cross-domain imports only shrink

Most backend code still lives in top-level packages (`arp.extraction`, `arp.research`, `arp.stewardship`, ...), not under `arp/domains/`. The layer rule "cross-domain only via `arp.domains.<B>.public`" therefore covered almost nothing. `arch_guard.py` now maps every top-level legacy package to one of the five bounded contexts or to the shared kernel (`LEGACY_DOMAINS`), and treats an import from a package of domain A into a package of domain B as a cross-domain edge. Calls into another domain go through `arp.domains.<B>.public`; shared-kernel packages (db, storage, schemas, config, llm, ingestion, discovery, retrieval, job_runtime, orchestration, reporting, ...) may be imported from any domain.

The 39 edges that existed when the map landed (36 on 2026-11-29, plus the 27 shared-kernel edges below) are listed module by module in `.github/arch_domain_baseline.json`. The baseline is a ratchet: a new edge fails CI (also under `--strict`), a removed edge that is still listed fails too until `python3 .github/scripts/arch_guard.py --prune-domain-baseline` drops it, and a new top-level package fails until it is added to the map. Pruning never adds edges; adding one means editing the JSON by hand, which shows up in the diff; review any PR that adds a line. Importing another domain's internals (`arp.domains.<B>.<not public>`) from a legacy or shared-kernel package is a cross-domain edge too.

Edges at baseline, by direction:

| From → to | Edges | Main source |
|---|---|---|
| transition → argus | 10 | `transition_barrier`, `transition_data`, `transition_alignment` use `checks`, `extraction`, `presets` |
| argus → transition | 9 | `checks.action_check` and `review` read `transition_data` / `transition_barrier` |
| data_hub → stewardiq | 9 | `portfolio` (8) and `showcase` (1) import `stewardship` |
| rd_lab → argus | 5 | `research` calls `extraction` |
| argus → data_hub | 3 | `extraction` uses `publish`, `review` reads `holdings` |
| rd_lab → data_hub | 2 | `research` reads `portfolio` |

The map is a judgement call. Putting `discovery` and `ingestion` in argus instead of the shared kernel would raise rd_lab → argus to 39 edges and the total to 81; we keep them shared because research, extraction and XBRL all fetch documents through them. Moving a package to another domain is a one-line change in `LEGACY_DOMAINS` plus a regenerated baseline. Shared-kernel packages importing domain packages (for example `orchestration` → `extraction`) count as cross-domain edges too since 2026-11-29: 27 edges are baselined, so the baseline holds 63.

| Shared kernel → domain | Edges | Main source |
|---|---|---|
| `orchestration` → argus, rd_lab, data_hub | 12 | `plan_steps`, `resume` call `extraction`, `research`, `xbrl_pipeline`; `publishing_scheduler`, `reground` call `publish` |
| `golden_set` → argus, stewardiq, rd_lab | 9 | `precision`, `retrieval`, `runner` call `extraction`; `refine`, `role_runner` |
| `ask` → data_hub, argus | 3 | `portfolio.qa_agent`, `smart_search`, `review.items` |
| `discovery` → data_hub | 2 | `holdings.validate` |
| `scale` → argus | 1 | `extraction.pipeline` |

## Plan to reach zero (after the demo, one PR per group)

Run `--prune-domain-baseline` after each; the list shrinks visibly.

1. **transition ↔ argus (19).** Most of it is transition code living in argus packages: move `presets/transition_*` and `checks.action_check` into the transition domain, move `checks.numeric` and `extraction.field_graph` into the shared kernel, and let `review.decide` and `review.items` read ratings through `arp.domains.transition.public`.
2. **data_hub → stewardiq (9).** `portfolio.monthly_run` and the monitoring scheduler are StewardIQ orchestration: move them into the stewardiq domain, or have stewardiq register them through `arp.platform.hooks`. `showcase.load` then uses `stewardiq.public`.
3. **Shared kernel → domains (27).** `orchestration` and `golden_set` are composition code: register the extraction, research and publish runners through `arp.platform.hooks` in `wire()` (as `register_extraction_runner` already does) instead of importing the packages. `ask`, `discovery` and `scale` go through the `public` facades: that removes the edge from the baseline but keeps the shared kernel depending on a domain, a deliberate trade-off for these three small cases; if it hurts, give them hooks too.
4. **rd_lab → argus (5).** `research` uses the existing extraction-runner hook or `argus.public`.
5. **argus → data_hub (3) and rd_lab → data_hub (2).** Go through `data_hub.public`; `portfolio.climate.schemas` and `datapoint_mapping` move into `schemas` in the shared kernel.

`risk_view` (v1 port P2) is mapped to `rd_lab`.

## Update 2026-12-20: frozen package list, LLM client ratchet, feature packages mapped

Audit finding B1-07/08/12/18 (`/mnt/project-files/audit-2026-12-20/B1.md`). Three changes to `arch_guard.py`:

- **No new top-level package.** Mapping a new package in `LEGACY_DOMAINS` was enough to pass, so two packages (`provider_benchmark`, `compliance`) appeared after the rule "new code goes into its domain". The packages that exist are now frozen in `.github/arch_frozen.json` (`top_level_packages`). A new one fails; a moved or deleted one has to leave the list.
- **No new ad-hoc LLM client.** The 18 modules outside the entrypoints (`api`, `cli`, `worker`) and `arp.runtime` that call `build_llm_client`, `build_verifier_llm_client` or `build_router_llm_client` are listed in the same file (`llm_client_modules`). A new caller takes the client as an argument; a module that stops calling leaves the list.
- **The baselines only shrink in a PR.** CI runs the guard with `--growth-base origin/main`: an entry added to `arch_frozen.json` or `arch_domain_baseline.json` fails, unless the owner puts the label `arch-baseline-grows` on the PR (dropped again on the next push, like `tests-weakened-ok`).
- **Feature packages with domain code are mapped.** `orchestration`, `golden_set` and `scale` call argus code (extraction, XBRL, presets) and are now argus, so their edges into argus are no longer "shared kernel → domain" edges: 12 baseline edges went, 2 new ones show `agent.presentation.sources` reading `orchestration.ask_store` and `plan_store`. The map had two dead entries (`errors`, `data`); `test_domain_boundaries` now fails on any map entry without a package. `reporting`, `agent`, `agent_board` and `discovery` stay shared: they are used by several domains.

## Update 2026-12-30: transition moved into its domain

Step 1 of the plan above is done, with one difference. 17 edges went, 29 are left.

- `transition_barrier` and `transition_alignment` are now `arp.domains.transition.barrier` and `.alignment`; `transition_plan` is gone (its indicator list lives in `transition_data`).
- `transition_data` is shared kernel, not transition: Argus extracts and checks with the rule book, the benchmarks and the `transition_*` field definitions, Transition Intel rates with them. The field definitions moved from `presets/` to `transition_data/presets/`. So `checks.action_check`, `checks.numeric` and `extraction.field_graph` stay where they are.
- Transition calls Argus through `arp.domains.argus.public`. `review.decide` reads the current barrier rating through the hook `register_barrier_rating` in `arp.platform.hooks`.

## Update 2026-12-30: monthly run and publishing moved, 12 edges left

- The monthly run and its schedule (`portfolio.monthly_run`, `portfolio.monitoring.scheduler`) combine portfolio alerts with StewardIQ triggers. They are now `arp.domains.stewardiq.monthly_run` and `.monthly_schedule` and call the portfolio code through `data_hub.public` (step 2 above).
- Re-checking published values after a parser change and publishing on a schedule (`orchestration.reground`, `orchestration.publishing_scheduler`) are now `arp.domains.data_hub.publishing`.
- The ISIN check and the month ends are in `arp.core` (`isin.py`, `months.py`).
- The 12 edges left are calls in code that combines domains on purpose: resuming runs and plans (`orchestration` → `research`, 3), `ask` (3), the presentation sources (2), the golden set (2), and the published values an extraction compares with (2). They stay; the baseline still lets no new one in. The Data Hub already calls `argus.public`, so sending the extraction's two through `data_hub.public` would close a cycle.
