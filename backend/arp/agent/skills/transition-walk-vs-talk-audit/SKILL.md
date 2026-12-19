---
name: transition-walk-vs-talk-audit
description: Compare an issuer's stated transition targets against reported capex, emissions and transition plan assessments.
routes: read, code
capabilities: resolve_entities, query_facts, query_transition_plan, search_sections
triggers: walk vs talk, transition credibility, capex alignment audit
---
Audit whether a company's transition commitments match its disclosed capital allocation and emissions trajectory.

Steps:
1. Resolve the company via `resolve_entities` when only a name or ticker is given.
2. Read the latest transition plan assessment (`query_transition_plan`) and multi-year disclosed facts (`query_facts`).
3. Cross-check qualitative claims against primary filing passages (`search_sections`).
4. Flag any gap between stated targets and realized capex/emissions, citing period end and trust tier for every figure.
