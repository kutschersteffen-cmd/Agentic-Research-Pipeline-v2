---
name: xbrl-extraction-reconciliation
description: Reconcile XBRL tagged figures against LLM-extracted disclosures and flag material variances.
routes: read, code, plan
capabilities: resolve_entities, query_facts, search_metrics, xbrl_facts, extraction
triggers: xbrl reconciliation, xbrl vs extraction, tagged fact reconciliation
---
Compare XBRL-tagged financial/ESG facts against document-extracted observations for the same issuer and period.

Steps:
1. Use `search_metrics` to confirm metric ids and XBRL tags, then read both sources via `query_facts`.
2. In code mode, align on `(company_id, metric_id, period_end, unit)` and compute absolute and percentage variances.
3. If XBRL or extracted facts are missing for the target issuers, draft a plan using `xbrl_facts` and `extraction`.
4. Never overwrite a tagged XBRL value silently; report both values with their trust tier and source provenance.
