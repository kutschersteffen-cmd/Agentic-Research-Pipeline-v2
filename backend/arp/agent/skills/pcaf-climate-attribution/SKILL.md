---
name: pcaf-climate-attribution
description: Portfolio PCAF financed emissions and WACI attribution using governed holdings and emissions metrics.
routes: read, code
capabilities: resolve_entities, search_metrics, aggregate_holdings, query_facts
triggers: PCAF, financed emissions, WACI attribution, carbon attribution
---
Compute PCAF financed emissions or WACI attribution over portfolio holdings using only governed semantic primitives.

Steps:
1. Discover exact metric ids via `search_metrics` (never guess metric slugs).
2. Use `aggregate_holdings` for weighted averages and totals under each metric's server-side `AggregationPolicy`.
3. In code mode, report covered weight %, unresolved weight %, and any simulated or proxy data caveats alongside the table.
4. Never interpolate missing issuer emissions or re-weight holdings outside the reported coverage denominator.
