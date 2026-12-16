---
name: value-chain-shock-modeling
description: Trace upstream and downstream supply-chain, driver and EXIOBASE value-chain exposures for a shock scenario.
routes: read, code
capabilities: resolve_entities, traverse_relations, ontology_context, aggregate_holdings
triggers: value chain shock, supply chain shock, upstream shock, EXIOBASE shock
---
Model how an input, regulatory, or sector shock propagates through company relations, ontology context, and portfolio holdings.

Steps:
1. Resolve target companies and inspect approved theme/BoM context via `resolve_entities` and `ontology_context`.
2. Traverse `SUPPLIES_TO`, `PPA_SUPPLIES_TO`, `PARENT_OF`, and (when available) `FLOWS_TO` via `traverse_relations` (depth <= 3).
3. If an optional graph store reports `available: false`, state `unavailable_reason` explicitly rather than guessing links.
4. Aggregate affected issuers against portfolio weights using `aggregate_holdings` when a portfolio is in scope.
