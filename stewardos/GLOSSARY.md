# StewardOS Domain Glossary

Canonical ubiquitous language for StewardOS (aligned with `Agentic-Research-Pipeline-v2` integration contracts).

- **CorporateGroup**: Ultimate parent corporate entity rolling up equity and credit exposures across subsidiaries (`group_id`, `ultimate_lei`).
- **Issuer**: Legal entity issuing securities (equities, bonds, loans), linked to a `CorporateGroup`, with `lei`, `cik` (SEC), and `ticker`.
- **Security**: Tradable instrument (`isin`, `asset_class`: `EQUITY` | `CORPORATE_BOND` | `LOAN`) linked to an `Issuer`.
- **ValueChainNode**: Node in the Economic Value-Chain Ontology (`UPSTREAM` | `MIDSTREAM` | `DOWNSTREAM` | `ENABLER`) with directed weighted edges (`SUPPLIES_TO` | `DEPENDS_ON` | `SUBSTITUTES`).
- **IssuerValueChainLink**: Bitemporal bridge mapping an `Issuer` to a `ValueChainNode` with `role`, `revenue_share_est`, `confidence_score`, and verification `status` (`AUTO_PROPOSED` | `ANALYST_VERIFIED` | `REJECTED`).
- **CompanyKPIObservation**: Bitemporal, source-attributed company performance metric (financial, climate/WACI, governance, transition score) used for both peer benchmarking and engagement outcome tracking.
- **ProxyMeeting & ProxyResolution**: Annual/Extraordinary General Meeting (AGM/EGM) and individual ballot items parsed from DEF 14A / AGM notices.
- **GovernanceFact**: Deterministic, source-linked objective fact extracted from filings (e.g., `director_overboarded`, `board_independence_pct`, `audit_tenure_years`, `ceo_pay_ratio`, `say_on_pay_support_pct`).
- **VoteRecommendation**: Policy-evaluated voting recommendation (`FOR` | `AGAINST` | `ABSTAIN` | `WITHHOLD`) with exact rule trace (`rule_ids`, `policy_version`, `escalated_from_engagement_id`). **StewardOS stops at approved recommendation; it never executes votes externally.**
- **Engagement**: Multi-year structured dialogue with an `Issuer` (or thematic `ValueChainNode`) following a strict milestone FSM (`STAGE_1_OBJECTIVE_SET` -> `STAGE_2_ACKNOWLEDGED` -> `STAGE_3_STRATEGY_COMMITTED` -> `STAGE_4_DEMONSTRATED_OUTCOME`, plus `STALLED` and `ESCALATED`).
- **EngagementCommitment**: Concrete management commitment extracted from an outreach/call note with `owner`, `target_date`, `linked_kpi_code`, and verification status.
- **StagedAction**: Proposal created by an AI workflow (or draft UI action) held in `staged_actions` until verified by the deterministic citation/metric verifier and explicitly approved by an authenticated human.
- **AudienceScope**: Chinese-wall classification (`PUBLIC_STEWARDSHIP`, `PRIVATE_CREDIT`, `RESTRICTED`) enforced via Postgres RLS on `research_chunks` and stamped on every `StagedAction`.
- **StewardshipAuditLog**: Append-only immutable provenance ledger recording every committed human decision with `actor_id`, `policy_version`, `as_of_timestamp`, `before_state`, `after_state`, and `cited_chunk_ids`.
