---
name: monthly-alert-triage
description: Triage open Data Hub issues, feed freshness lags and catalog anomalies into an actionable summary.
routes: read, code
capabilities: query_operations, query_facts, resolve_entities
triggers: monthly alert triage, data hub alerts, feed freshness triage
---
Triage operational alerts across Data Hub feeds, open data-quality issues, and output catalog status.

Steps:
1. Call `query_operations` to inspect open issues, feed freshness, and catalog coverage.
2. Group alerts by severity, affected feed/source, and impacted issuers.
3. Highlight stale feeds and blocked publications first; do not invent remediation statuses not present in Data Hub.
