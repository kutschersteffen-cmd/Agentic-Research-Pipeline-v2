# Legacy packages are mapped to domains, and their cross-domain imports only shrink

Most backend code still lives in top-level packages (`arp.extraction`, `arp.research`, `arp.stewardship`, ...), not under `arp/domains/`. The layer rule "cross-domain only via `arp.domains.<B>.public`" therefore covered almost nothing. `arch_guard.py` now maps every top-level legacy package to one of the five bounded contexts or to the shared kernel (`LEGACY_DOMAINS`), and treats an import from a package of domain A into a package of domain B as a cross-domain edge. Calls into another domain go through `arp.domains.<B>.public`; shared-kernel packages (db, storage, schemas, config, llm, ingestion, discovery, retrieval, job_runtime, orchestration, reporting, ...) may be imported from any domain.

The 39 edges that existed when the map landed are listed module by module in `.github/arch_domain_baseline.json`. The baseline is a ratchet: a new edge fails CI (also under `--strict`), a removed edge that is still listed fails too until `python3 .github/scripts/arch_guard.py --prune-domain-baseline` drops it, and a new top-level package fails until it is added to the map. Pruning never adds edges; adding one means editing the JSON by hand, which shows up in the diff of a `risk:high` PR.

Edges at baseline, by direction:

| From → to | Edges | Main source |
|---|---|---|
| transition → argus | 10 | `transition_barrier`, `transition_data`, `transition_alignment` use `checks`, `extraction`, `presets` |
| argus → transition | 9 | `checks.action_check` and `review` read `transition_data` / `transition_barrier` |
| data_hub → stewardiq | 9 | `portfolio` (8) and `showcase` (1) import `stewardship` |
| rd_lab → argus | 5 | `research` calls `extraction` |
| argus → data_hub | 3 | `extraction` uses `publish`, `review` reads `holdings` |
| rd_lab → data_hub | 2 | `research` reads `portfolio` |
| stewardiq → argus | 1 | `engagement.research_agent` uses `extraction` |

The map is a judgement call. Putting `discovery` and `ingestion` in argus instead of the shared kernel would raise rd_lab → argus to 39 edges and the total to 81; we keep them shared because research, extraction and XBRL all fetch documents through them. Moving a package to another domain is a one-line change in `LEGACY_DOMAINS` plus a regenerated baseline. Shared-kernel packages importing domain packages (for example `orchestration` → `extraction`) are not checked yet.

`risk_view` (v1 port P2) is mapped to `rd_lab`.
