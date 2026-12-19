---
name: stewardship-case-study-draft
description: Assemble a grounded stewardship case study from approved engagements, milestones, commitments and voting history.
routes: read, documents
capabilities: resolve_entities, query_stewardship, query_facts, search_sections
triggers: stewardship case study, engagement case study
---
Draft a stewardship case study grounded exclusively in approved StewardIQ engagements, commitments, and voting records.

Steps:
1. Resolve the issuer via `resolve_entities` and pull its full engagement timeline via `query_stewardship`.
2. Pair engagement milestones with verified issuer progress metrics from `query_facts` and filing excerpts from `search_sections`.
3. Distinguish clearly between issuer commitments (target) and verified outcomes (accepted/published facts).
