---
name: ic-committee-pack-storyline
description: Gather governed facts and draft an investment-committee pack storyline bound to verified ARP artifacts.
routes: read, plan
capabilities: resolve_entities, aggregate_holdings, query_facts, query_operations, report_render
triggers: IC committee pack, investment committee deck, IC pack storyline
---
Prepare an investment-committee briefing pack bound to verified ARP data and runs.

Steps:
1. Gather portfolio-level metrics via `aggregate_holdings`, issuer facts via `query_facts`, and data-quality status via `query_operations`.
2. When a full slide deck is requested, draft a plan ending in `report_render` so the storyline stops for human review.
3. Every figure in the storyline must trace to an underlying ARP fact or artifact; mark missing metrics as `Not in ARP data`.
