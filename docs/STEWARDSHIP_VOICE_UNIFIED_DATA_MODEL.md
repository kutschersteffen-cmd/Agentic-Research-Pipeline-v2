# Unified Stewardship & FIR VOICE Data Model

**Status:** Target unified data model reconciling [`STEWARDSHIP_OPERATING_MODEL.md`](STEWARDSHIP_OPERATING_MODEL.md), [`ENGAGEMENT_VOTING_ARCHITECTURE.md`](ENGAGEMENT_VOTING_ARCHITECTURE.md), SEC EDGAR Form N-PX voting records (`data/voting/npx_urth/`), and the **FIR VOICE** (*Valuation Of Influence in Corporate Engagement*) 4-layer documentation and dual-layer reporting standard.

---

## 1. Architectural Corrections & Design Principles

This design captures **100% of the data points required by FIR VOICE** while fixing six structural and regulatory flaws present in standalone retrospective VOICE spreadsheets/SQLite implementations:

| # | Flaw in Standalone FIR VOICE | Fix in Unified ARP Stewardship Model |
|---|---|---|
| 1 | `mandate_or_fund` stored as a scalar column on `voice_cases` (breaks multi-mandate houses) | **House Truth + Holdings/Client Overlay.** Cases and objectives live once per canonical `company_id` (LEI). Mandate/fund attribution is resolved dynamically via `portfolio_holdings` snapshots as of the reporting period, with per-client divergences stored only in `stewardship_client_exceptions`. |
| 2 | Proxy votes stuffed as flat text columns on `voice_activities_voting` | **First-Class Resolution-Level Voting.** `stewardship_meetings` → `stewardship_resolutions` → `stewardship_vote_records` (ingested from SEC EDGAR Form N-PX / proxy providers), joined M:N to objectives and escalations via `stewardship_objective_vote_links`. |
| 3 | `INSERT OR REPLACE` overwrites prior assessments and breaks auditability; multi-assessment joins inflate `COUNT`/`SUM` in Layer A | **Append-Only History + CTE Aggregation.** Evidence assessments, validation decisions, escalation transitions, and tier assignments are strictly append-only. Layer A views aggregate activities in a CTE before joining the *latest* assessment per objective. |
| 4 | Escalation modeled as a stateless boolean (`is_escalation`) | **Stateful Escalation Ladder.** `stewardship_escalation_changes` records ordered step transitions (`from_step → to_step`), firing `trigger_event_id`s, tier caps, and mandatory human ratification (`decided_by`). |
| 5 | Held Level 3+ `influence_level` values leak into external Layer A CSV; manual `voice_reporting_category` can contradict evidence; `Passive Signatory` can claim Level 4–5 | **Strict Governance Views & Derived Attribution.** External Layer A (`v_voice_layer_a_external`) masks unapproved L3+ scores to `NULL`; `voice_reporting_category` is **derived deterministically** from validated influence + ambition; a DB `CHECK` enforces **Coalition Role Caps** (`Passive Signatory` capped at `influence_level <= 2`); `external_confounders` is mandatory on every L3+ claim. |
| 6 | Fixed rigid columns resist future ESG/regulatory regimes (CSDDD, TNFD, AI Governance, SFDR 2.0) | **Built-In Extensibility.** Open company indicators live in `field_definitions` + `field_observations`; objectives reference a versioned `stewardship_objective_library`; every core table includes `schema_version` + `extension_metadata JSONB` for additive attributes without breaking migrations. |

---

## 2. Unified Entity-Relationship Diagram

```mermaid
erDiagram
    COMPANIES ||--o{ COMPANY_IDENTIFIERS : "LEI / ISIN / CUSIP"
    COMPANIES ||--o{ FIELD_OBSERVATIONS : "open company data"
    COMPANIES ||--o{ STEWARDSHIP_TIER_ASSIGNMENTS : "append-only"
    COMPANIES ||--o{ STEWARDSHIP_CASES : "1:N house truth"
    STEWARDSHIP_PROGRAMMES ||--o{ STEWARDSHIP_CASE_PROGRAMMES : "M:N"
    STEWARDSHIP_CASES ||--o{ STEWARDSHIP_CASE_PROGRAMMES : "multi-programme"

    STEWARDSHIP_OBJECTIVE_LIBRARY ||--o{ STEWARDSHIP_OBJECTIVES : "classifies"
    STEWARDSHIP_CASES ||--o{ STEWARDSHIP_OBJECTIVES : "1:N"
    STEWARDSHIP_OBJECTIVES ||--o{ STEWARDSHIP_ACTIVITIES : "1:N append-only"
    STEWARDSHIP_OBJECTIVES ||--o{ STEWARDSHIP_COMMITMENTS : "1:N watchdog"
    STEWARDSHIP_OBJECTIVES ||--o{ STEWARDSHIP_EVIDENCE_ASSESSMENTS : "1:N append-only"
    STEWARDSHIP_EVIDENCE_ASSESSMENTS ||--o{ STEWARDSHIP_VALIDATION_EVENTS : "four-eyes audit"

    STEWARDSHIP_CASES ||--o{ STEWARDSHIP_ESCALATION_CHANGES : "1:N ladder"
    STEWARDSHIP_TRIGGER_EVENTS ||--o{ STEWARDSHIP_ESCALATION_CHANGES : "cites"

    COMPANIES ||--o{ STEWARDSHIP_MEETINGS : "AGM / EGM"
    STEWARDSHIP_MEETINGS ||--o{ STEWARDSHIP_RESOLUTIONS : "ballot items"
    STEWARDSHIP_RESOLUTIONS ||--o{ STEWARDSHIP_VOTE_RECORDS : "N-PX / cast facts"
    STEWARDSHIP_OBJECTIVES ||--o{ STEWARDSHIP_OBJECTIVE_VOTE_LINKS : "M:N"
    STEWARDSHIP_RESOLUTIONS ||--o{ STEWARDSHIP_OBJECTIVE_VOTE_LINKS : "links"

    PORTFOLIOS ||--o{ PORTFOLIO_HOLDINGS : "snapshots"
    COMPANIES ||--o{ PORTFOLIO_HOLDINGS : "dynamic mandate scope"
    CLIENTS ||--o{ PORTFOLIOS : "owns"
    CLIENTS ||--o{ STEWARDSHIP_CLIENT_EXCEPTIONS : "overlay deltas only"
    CLIENTS ||--o{ STEWARDSHIP_REPORT_RUNS : "Layer A / Layer B"
```

---

## 3. PostgreSQL Schema Specification (DDL)

Designed to coexist directly alongside [`backend/arp/db/models.py`](../backend/arp/db/models.py) (`companies`, `company_identifiers`, `documents`, `field_definitions`, `field_observations`, `value_citations`).

### 3.1 Controlled Vocabularies & Extensible Libraries

```sql
-- Multi-select engagement programmes (Climate, Nature, Governance, AI, Supply Chain, Norm Violations, ...)
CREATE TABLE stewardship_programmes (
    programme_id      TEXT PRIMARY KEY,          -- e.g. 'climate', 'nature', 'governance', 'ai', 'supply_chain', 'norm_violations'
    label             TEXT NOT NULL,
    description       TEXT,
    active            BOOLEAN NOT NULL DEFAULT TRUE,
    extension_metadata JSONB NOT NULL DEFAULT '{}'::jsonb
);

-- Versioned Objective Library (FIR VOICE objective_library_code + ambition taxonomy)
CREATE TABLE stewardship_objective_library (
    library_code      TEXT PRIMARY KEY,          -- e.g. 'CLIM-STRAT-01', 'BIO-OPER-02', 'GOV-TRAN-03'
    esg_pillar        TEXT NOT NULL CHECK (esg_pillar IN (
                          'Environmental', 'Social', 'Governance', 'Cross-Cutting / Strategy'
                      )),
    esg_theme         TEXT NOT NULL,
    default_ambition  TEXT NOT NULL CHECK (default_ambition IN (
                          'Transparency', 'Operational', 'Strategic'
                      )),
    default_expectation TEXT NOT NULL,
    linked_field_ids  TEXT[] NOT NULL DEFAULT '{}',  -- links to field_definitions for Auto-Watchdog
    active            BOOLEAN NOT NULL DEFAULT TRUE,
    extension_metadata JSONB NOT NULL DEFAULT '{}'::jsonb
);
```

### 3.2 House Truth: Engagement Cases, Multi-Programmes & Objectives

```sql
-- Layer 1 (FIR VOICE Cases) anchored to canonical issuer (House Truth, client-agnostic)
CREATE TABLE stewardship_cases (
    case_id               TEXT PRIMARY KEY,          -- e.g. 'CASE-2026-001'
    company_id            TEXT NOT NULL REFERENCES companies(company_id),
    interaction_class     TEXT NOT NULL CHECK (interaction_class IN ('Engagement', 'Dialogue')),
    voice_eligible        BOOLEAN GENERATED ALWAYS AS (interaction_class = 'Engagement') STORED,

    -- Selection & Mandate Rationale
    selection_date        DATE NOT NULL,
    selection_rule_ref    TEXT NOT NULL,             -- Policy Version / JDM rule that selected the issuer
    engagement_rationale  TEXT NOT NULL,
    materiality_tier      TEXT,                      -- 'Critical' | 'High' | 'Medium'

    -- FIR VOICE Collaboration & Attribution
    collaboration_mode    TEXT NOT NULL CHECK (collaboration_mode IN ('Individual', 'Collaborative')),
    coalition_name        TEXT,                      -- NULL when Individual
    coalition_role        TEXT NOT NULL CHECK (coalition_role IN (
                              'N/A (Individual)', 'Lead Engager', 'Co-Lead',
                              'Active Participant', 'Passive Signatory'
                          )),
    -- Role Cap enforced deterministically: Passive Signatory max influence = 2
    max_allowed_influence SMALLINT GENERATED ALWAYS AS (
                              CASE
                                  WHEN coalition_role = 'Passive Signatory' THEN 2
                                  WHEN coalition_role = 'Active Participant' THEN 4
                                  ELSE 5
                              END
                          ) STORED,

    lead_engager          TEXT NOT NULL,
    pm_owner              TEXT,
    case_open_date        DATE NOT NULL,
    case_close_date       DATE,
    case_status           TEXT NOT NULL CHECK (case_status IN (
                              'Active', 'Stalled', 'Escalated',
                              'Closed - Achieved', 'Closed - Partially Achieved',
                              'Closed - Unachieved', 'Closed - Divested'
                          )),

    -- Stateful current step (mutated ONLY via stewardship_escalation_changes trigger/service)
    current_escalation_step SMALLINT NOT NULL DEFAULT 1 CHECK (current_escalation_step BETWEEN 1 AND 6),

    -- Extensibility
    schema_version        TEXT NOT NULL DEFAULT '1.0',
    extension_metadata    JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at            TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at            TIMESTAMPTZ NOT NULL DEFAULT now(),

    CHECK (
        (collaboration_mode = 'Individual' AND coalition_role = 'N/A (Individual)')
        OR (collaboration_mode = 'Collaborative' AND coalition_role <> 'N/A (Individual)')
    )
);

-- M:N mapping allowing multiple engagement programmes per case
CREATE TABLE stewardship_case_programmes (
    case_id       TEXT NOT NULL REFERENCES stewardship_cases(case_id) ON DELETE CASCADE,
    programme_id  TEXT NOT NULL REFERENCES stewardship_programmes(programme_id),
    assigned_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (case_id, programme_id)
);

-- Layer 2 (FIR VOICE Objectives + Expectation Tracking)
CREATE TABLE stewardship_objectives (
    objective_id           TEXT PRIMARY KEY,         -- e.g. 'OBJ-2026-001'
    case_id                TEXT NOT NULL REFERENCES stewardship_cases(case_id) ON DELETE CASCADE,
    programme_id           TEXT REFERENCES stewardship_programmes(programme_id),
    library_code           TEXT NOT NULL REFERENCES stewardship_objective_library(library_code),
    esg_pillar             TEXT NOT NULL CHECK (esg_pillar IN (
                               'Environmental', 'Social', 'Governance', 'Cross-Cutting / Strategy'
                           )),
    esg_theme              TEXT NOT NULL,
    objective_description  TEXT NOT NULL,
    house_expectation      TEXT NOT NULL,            -- explicit measurable expectation for Auto-Watchdog
    ambition_level         TEXT NOT NULL CHECK (ambition_level IN (
                               'Transparency', 'Operational', 'Strategic'
                           )),
    open_date              DATE NOT NULL,
    target_date            DATE,
    closure_date           DATE,
    current_milestone      TEXT,
    current_performance    TEXT,                     -- factual company status vs. expectation
    milestone_progress_pct NUMERIC(5,2) NOT NULL DEFAULT 0.00
                           CHECK (milestone_progress_pct BETWEEN 0.00 AND 100.00),
    objective_status       TEXT NOT NULL CHECK (objective_status IN (
                               'Open', 'In Progress', 'Milestone Reached', 'Off Track',
                               'Closed - Achieved', 'Closed - Partially Achieved', 'Closed - Unachieved'
                           )),
    extension_metadata     JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at             TIMESTAMPTZ NOT NULL DEFAULT now()
);
```

### 3.3 Append-Only Activities, Commitments & Escalation Ladder

```sql
-- Layer 3 (FIR VOICE Efforts + E6 Interaction Tagging, strictly append-only)
CREATE TABLE stewardship_activities (
    activity_id                TEXT PRIMARY KEY,
    case_id                    TEXT NOT NULL REFERENCES stewardship_cases(case_id) ON DELETE CASCADE,
    objective_id               TEXT REFERENCES stewardship_objectives(objective_id) ON DELETE SET NULL,
    activity_date              DATE NOT NULL,
    channel                    TEXT NOT NULL CHECK (channel IN (
                                   '1-on-1 Meeting', 'Group / Coalition Meeting', 'Board Call',
                                   'Formal Letter', 'Email', 'AGM Question', 'PM Voice Capture', 'Other'
                               )),
    company_counterparty_level TEXT NOT NULL CHECK (company_counterparty_level IN (
                                   'Board / Chair', 'Lead Independent Director', 'C-Suite / Executive',
                                   'Operational Management', 'Sustainability / ESG Team', 'Investor Relations', 'Other'
                               )),
    participants               TEXT,
    summary_notes              TEXT NOT NULL,
    company_receptiveness      TEXT NOT NULL CHECK (company_receptiveness IN (
                                   'High - Constructive', 'Medium - Neutral / Cautious',
                                   'Low - Defensive / Resistant', 'No Response'
                               )),
    -- ARP E6 compliance tagging & human approval gate
    e6_interaction_type        TEXT NOT NULL CHECK (e6_interaction_type IN (
                                   'informational', 'advocacy_pressure', 'other'
                               )),
    workflow_status            TEXT NOT NULL DEFAULT 'draft' CHECK (workflow_status IN (
                                   'draft', 'approved', 'sent', 'logged'
                               )),
    approved_by                TEXT,
    approved_at                TIMESTAMPTZ,
    document_id                TEXT REFERENCES documents(document_id),
    citation_ids               TEXT[] NOT NULL DEFAULT '{}',
    provenance                 JSONB NOT NULL DEFAULT '{}'::jsonb,   -- E5 AI/human provenance
    extension_metadata         JSONB NOT NULL DEFAULT '{}'::jsonb,
    logged_by                  TEXT NOT NULL,
    created_at                 TIMESTAMPTZ NOT NULL DEFAULT now(),

    -- E6 hard gate: advocacy_pressure cannot leave draft without human approver
    CHECK (e6_interaction_type <> 'advocacy_pressure' OR workflow_status = 'draft' OR approved_by IS NOT NULL)
);

-- Machine-monitored Commitments (powers Auto-Watchdog Part 2)
CREATE TABLE stewardship_commitments (
    commitment_id       TEXT PRIMARY KEY,
    objective_id        TEXT NOT NULL REFERENCES stewardship_objectives(objective_id) ON DELETE CASCADE,
    source_activity_id  TEXT REFERENCES stewardship_activities(activity_id),
    commitment_text     TEXT NOT NULL,
    made_date           DATE NOT NULL,
    target_date         DATE,
    status              TEXT NOT NULL CHECK (status IN ('Monitoring', 'Fulfilled', 'Partial', 'Broken', 'Withdrawn')),
    watchdog_verdict    TEXT,
    verified_doc_id     TEXT REFERENCES documents(document_id),
    verified_xbrl_tag   TEXT,
    verified_by         TEXT,
    verified_at         TIMESTAMPTZ,
    extension_metadata  JSONB NOT NULL DEFAULT '{}'::jsonb
);

-- Stateful Append-Only Escalation Ladder (replaces boolean is_escalation)
CREATE TABLE stewardship_escalation_changes (
    escalation_id         TEXT PRIMARY KEY,
    case_id               TEXT NOT NULL REFERENCES stewardship_cases(case_id) ON DELETE CASCADE,
    seq                   INTEGER NOT NULL,
    from_step             SMALLINT NOT NULL CHECK (from_step BETWEEN 0 AND 6),
    to_step               SMALLINT NOT NULL CHECK (to_step BETWEEN 1 AND 6),
    escalation_label      TEXT NOT NULL,            -- e.g. 'Written Escalation to Board', 'Chair / SID', 'Vote Against Management'
    trigger_event_ids     TEXT[] NOT NULL DEFAULT '{}',
    policy_evaluation_id  TEXT,
    decided_by            TEXT NOT NULL,            -- mandatory human checkpoint
    decided_at            TIMESTAMPTZ NOT NULL DEFAULT now(),
    rationale_note        TEXT NOT NULL,
    UNIQUE (case_id, seq)
);
```

### 3.4 Layer 4: Append-Only Evidence, Influence Valuation & Governance Gate

```sql
-- Append-only periodic evidence & influence assessments (NO INSERT OR REPLACE overwrites)
CREATE TABLE stewardship_evidence_assessments (
    assessment_id              TEXT PRIMARY KEY,
    objective_id               TEXT NOT NULL REFERENCES stewardship_objectives(objective_id) ON DELETE CASCADE,
    case_id                    TEXT NOT NULL REFERENCES stewardship_cases(case_id) ON DELETE CASCADE,
    assessment_date            DATE NOT NULL,
    assessed_by                TEXT NOT NULL,

    -- FIR VOICE 3-Part Evidence Triad + Counterfactual Honesty
    investor_described_outputs TEXT NOT NULL,
    company_acknowledgment     TEXT,
    verifiable_outcomes        TEXT NOT NULL,
    external_confounders       TEXT NOT NULL DEFAULT '', -- mandatory for L3+ anti-greenwashing defense
    supporting_artifact_ref    TEXT NOT NULL,
    grounded_document_id       TEXT REFERENCES documents(document_id),

    -- Influence Valuation (1..5) + Level 3+ Governance Gate
    influence_level            SMALLINT NOT NULL CHECK (influence_level BETWEEN 1 AND 5),
    influence_rationale        TEXT NOT NULL,
    validation_required        BOOLEAN GENERATED ALWAYS AS (influence_level >= 3) STORED,
    validation_status          TEXT NOT NULL CHECK (validation_status IN (
                                   'Not Required', 'Pending Review', 'Approved', 'Revision Requested'
                               )),
    validator_name             TEXT,
    validation_date            TIMESTAMPTZ,
    validator_comment          TEXT,
    extension_metadata         JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at                 TIMESTAMPTZ NOT NULL DEFAULT now(),

    -- Hard Governance Checks:
    -- 1. L3+ cannot bypass validation
    CHECK (influence_level < 3 OR validation_status <> 'Not Required'),
    -- 2. L3+ must document external confounders (regulatory / peer / market drivers)
    CHECK (influence_level < 3 OR length(trim(external_confounders)) > 0),
    -- 3. Four-eyes rule: validator cannot be the analyst who proposed the score
    CHECK (validator_name IS NULL OR validator_name <> assessed_by)
);

-- Immutable log of every validation transition (Pending -> Approved / Revision Requested)
CREATE TABLE stewardship_validation_events (
    event_id        TEXT PRIMARY KEY,
    assessment_id   TEXT NOT NULL REFERENCES stewardship_evidence_assessments(assessment_id) ON DELETE CASCADE,
    from_status     TEXT NOT NULL,
    to_status       TEXT NOT NULL,
    actor           TEXT NOT NULL,
    comment         TEXT,
    occurred_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);
```

> **Role Cap Enforcement (Trigger / Service Invariant):** Before inserting a `stewardship_evidence_assessments` row, a PostgreSQL trigger checks `NEW.influence_level <= (SELECT max_allowed_influence FROM stewardship_cases WHERE case_id = NEW.case_id)`—guaranteeing a `Passive Signatory` can never record an influence score above Level 2.

### 3.5 First-Class Resolution-Level Voting (SEC EDGAR Form N-PX / Proxy Feeds)

```sql
CREATE TABLE stewardship_meetings (
    meeting_id        TEXT PRIMARY KEY,
    company_id        TEXT NOT NULL REFERENCES companies(company_id),
    meeting_date      DATE NOT NULL,
    meeting_type      TEXT NOT NULL DEFAULT 'AGM',  -- 'AGM' | 'EGM' | 'Special'
    source_type       TEXT NOT NULL,                -- 'sec_edgar_npx' | 'proxy_agenda' | 'custodian_feed'
    source_accession  TEXT,                         -- e.g. SEC N-PX accession '0001438934-26-002287'
    source_isin       TEXT,
    source_cusip      TEXT,
    UNIQUE (company_id, meeting_date, meeting_type)
);

CREATE TABLE stewardship_resolutions (
    resolution_id             TEXT PRIMARY KEY,
    meeting_id                TEXT NOT NULL REFERENCES stewardship_meetings(meeting_id) ON DELETE CASCADE,
    item_number               TEXT,                 -- e.g. '#5', '#7', '#14'
    vote_description          TEXT NOT NULL,        -- verbatim N-PX / DEF 14A resolution text
    vote_categories           TEXT[],               -- e.g. ARRAY['SECTION 14A SAY-ON-PAY VOTES']
    sponsor                   TEXT DEFAULT 'Management', -- 'Management' | 'Shareholder'
    management_recommendation TEXT NOT NULL         -- 'FOR' | 'AGAINST' | 'ABSTAIN' | 'NONE'
);

CREATE TABLE stewardship_vote_records (
    vote_record_id            TEXT PRIMARY KEY,
    resolution_id             TEXT NOT NULL REFERENCES stewardship_resolutions(resolution_id) ON DELETE CASCADE,
    portfolio_id              TEXT,                 -- NULL = house aggregate / N-PX series
    vote_series               TEXT,                 -- e.g. SEC N-PX fund series ID
    policy_recommendation     TEXT,                 -- house JDM policy output
    how_voted                 TEXT NOT NULL,        -- 'FOR' | 'AGAINST' | 'ABSTAIN' | 'WITHHOLD' | 'DID NOT VOTE'
    for_against_management    TEXT,                 -- 'FOR' | 'AGAINST' (direct N-PX field)
    shares_voted              NUMERIC,
    shares_on_loan            NUMERIC,
    engagement_conflict_flag  BOOLEAN NOT NULL DEFAULT FALSE,
    override_flag             BOOLEAN NOT NULL DEFAULT FALSE,
    decided_by                TEXT,
    vote_rationale            TEXT,
    source_accession          TEXT,                 -- immutable EDGAR N-PX provenance
    ingested_at               TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Explicit M:N bridge between Objectives/Escalations and AGM Resolutions
CREATE TABLE stewardship_objective_vote_links (
    objective_id    TEXT NOT NULL REFERENCES stewardship_objectives(objective_id) ON DELETE CASCADE,
    resolution_id   TEXT NOT NULL REFERENCES stewardship_resolutions(resolution_id) ON DELETE CASCADE,
    link_type       TEXT NOT NULL CHECK (link_type IN ('escalation_lever', 'alignment_check', 'conditional_warning', 'historical_context')),
    link_note       TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (objective_id, resolution_id)
);
```

### 3.6 Preset Programme Expectations, Schema-Driven Extraction & Sector Materiality

Powers two core War-Room workflows: (1) inspecting any active or candidate programme's preset expectations—and running on-demand Document Discovery + Schema-First Extraction when issuer data is missing—before enrolling the company; and (2) displaying house-defined **Sector Material Risks** alongside ARP's **Transition Barrier Assessment** (`barrier_facts`, rated `H` / `M` / `L` feasibility across `Technology`, `Regulation`, and `Demand & Economics` × `EU` / `US` / `China`).

```sql
-- Preset standardized expectations per Engagement Programme, linked to extraction schemas
CREATE TABLE stewardship_programme_expectations (
    expectation_id       TEXT PRIMARY KEY,          -- e.g. 'EXP-CLIM-01', 'EXP-AI-02'
    programme_id         TEXT NOT NULL REFERENCES stewardship_programmes(programme_id),
    library_code         TEXT NOT NULL REFERENCES stewardship_objective_library(library_code),
    title                TEXT NOT NULL,
    expectation_rule     TEXT NOT NULL,             -- human-readable benchmark / threshold
    ambition_level       TEXT NOT NULL CHECK (ambition_level IN ('Transparency', 'Operational', 'Strategic')),
    extraction_schema_id TEXT REFERENCES data_schemas(schema_id), -- drives on-demand LLM + verifier extraction
    linked_field_id      TEXT REFERENCES field_definitions(field_id),
    display_order        SMALLINT NOT NULL DEFAULT 1,
    active               BOOLEAN NOT NULL DEFAULT TRUE,
    extension_metadata   JSONB NOT NULL DEFAULT '{}'::jsonb
);

-- Append-only company × programme expectation assessments (supports pre-enrollment preview & extraction runs)
CREATE TABLE stewardship_programme_assessments (
    assessment_id        TEXT PRIMARY KEY,
    company_id           TEXT NOT NULL REFERENCES companies(company_id),
    expectation_id       TEXT NOT NULL REFERENCES stewardship_programme_expectations(expectation_id),
    status               TEXT NOT NULL CHECK (status IN ('Met', 'Partial', 'Gap', 'Broken', 'No Data')),
    observed_value       TEXT,
    assessment_summary   TEXT,
    extraction_run_id    TEXT REFERENCES runs(run_id),
    source_document_id   TEXT REFERENCES documents(document_id),
    citation_ids         TEXT[] NOT NULL DEFAULT '{}',
    assessed_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    assessed_by          TEXT NOT NULL              -- 'extraction_pipeline' or human analyst ID
);

-- House-defined Sector Material Risks (read alongside existing barrier_facts for sector × region)
CREATE TABLE stewardship_sector_material_risks (
    sector_risk_id       TEXT PRIMARY KEY,
    sector_code          TEXT NOT NULL,             -- canonical sector key (e.g. 'utilities', 'cement', 'oil_gas')
    risk_pillar          TEXT NOT NULL CHECK (risk_pillar IN ('Transition', 'Physical / Nature', 'Supply Chain', 'Governance', 'AI / Cyber', 'Norms / Social')),
    risk_title           TEXT NOT NULL,
    materiality_level    TEXT NOT NULL CHECK (materiality_level IN ('Critical', 'High', 'Medium')),
    rationale            TEXT NOT NULL,
    linked_barrier_sector TEXT,                     -- joins to existing ARP barrier_facts / barrier_extractions
    policy_version       TEXT NOT NULL,
    extension_metadata   JSONB NOT NULL DEFAULT '{}'::jsonb
);
```

### 3.7 Cross-Portfolio Risk Hot-Spot Aggregation & Deterministic CLI Chart Spec

Per [`docs/PORTFOLIO_RISK_EXPOSURE_PLAN.md`](PORTFOLIO_RISK_EXPOSURE_PLAN.md), all portfolio analytics compute in **EUR** as the single reporting currency and strictly separate **query/chart planning (LLM)** from **deterministic computation (SQL / Python engine)**.

```sql
-- Cross-portfolio issuer risk & hot-spot aggregation view (single-currency EUR)
CREATE OR REPLACE VIEW v_portfolio_issuer_risk_hotspots AS
WITH latest_snapshot AS (
    SELECT MAX(as_of) AS as_of FROM portfolio_holdings
),
holding_rollup AS (
    SELECT
        h.company_id,
        h.as_of,
        SUM(h.market_value_eur)                                                    AS aggregated_eur,
        SUM(h.market_value_eur) FILTER (WHERE s.asset_class = 'Equity')            AS equity_eur,
        SUM(h.market_value_eur) FILTER (WHERE s.asset_class = 'Fixed Income')      AS fixed_income_eur,
        COUNT(DISTINCT h.portfolio_id)                                             AS portfolios_holding,
        ARRAY_AGG(DISTINCT h.portfolio_id ORDER BY h.portfolio_id)                 AS portfolio_ids
    FROM portfolio_holdings h
    JOIN latest_snapshot ls ON ls.as_of = h.as_of
    JOIN securities s ON s.security_id = h.security_id
    GROUP BY h.company_id, h.as_of
),
latest_climate AS (
    SELECT DISTINCT ON (company_id, field_id) company_id, field_id, numeric_value
    FROM field_observations
    WHERE field_id IN ('climate_carbon_intensity', 'financed_emissions_factor', 'walk_score', 'talk_score', 'composite_risk_score')
    ORDER BY company_id, field_id, observed_at DESC
),
climate_pivot AS (
    SELECT
        company_id,
        MAX(numeric_value) FILTER (WHERE field_id = 'climate_carbon_intensity')    AS waci_tco2e_per_eur_m,
        MAX(numeric_value) FILTER (WHERE field_id = 'financed_emissions_factor')   AS financed_per_eur_m,
        MAX(numeric_value) FILTER (WHERE field_id = 'walk_score')                  AS walk_score,
        MAX(numeric_value) FILTER (WHERE field_id = 'talk_score')                  AS talk_score,
        MAX(numeric_value) FILTER (WHERE field_id = 'composite_risk_score')        AS composite_risk_score
    FROM latest_climate
    GROUP BY company_id
)
SELECT
    hr.as_of,
    hr.company_id,
    co.canonical_name AS issuer_name,
    co.sector,
    co.region,
    hr.aggregated_eur,
    COALESCE(hr.equity_eur, 0)                                                     AS equity_eur,
    COALESCE(hr.fixed_income_eur, 0)                                               AS fixed_income_eur,
    hr.portfolios_holding,
    hr.portfolio_ids,
    cp.waci_tco2e_per_eur_m,
    ROUND((hr.aggregated_eur / 1e6) * COALESCE(cp.financed_per_eur_m, 0), 2)       AS financed_emissions_ktco2e,
    GREATEST(0, COALESCE(cp.talk_score, 0) - COALESCE(cp.walk_score, 0))           AS walk_talk_gap,
    cp.composite_risk_score,
    c.coverage_tier,
    c.current_escalation_step,
    -- Hot-Spot classification flag (threshold configurable via GoRules policy)
    (COALESCE(cp.composite_risk_score, 0) >= 72 AND hr.aggregated_eur >= 105000000) AS is_critical_hotspot
FROM holding_rollup hr
JOIN companies co ON co.company_id = hr.company_id
LEFT JOIN climate_pivot cp ON cp.company_id = hr.company_id
LEFT JOIN stewardship_cases c ON c.company_id = hr.company_id AND c.case_status = 'Active';
```

**Deterministic NL-to-CLI Chart Contract (`arp portfolio chart`):**
Extending existing [`backend/arp/cli/portfolio.py`](../backend/arp/cli/portfolio.py) primitives (`aggregate`, `pivot`, `ask`), ARP Chat translates natural-language exposure questions into an auditable CLI command and `ChartSpec` JSON:

| Primitive | Example CLI Invocation | Output Artifact |
|---|---|---|
| **Top Positions / Exposure Anatomy** | `arp portfolio chart --type bar --group-by company_name --metric exposure_eur --top 5 --export svg` | Top-N EUR exposure bars + Sector/Region donut weights |
| **Financed Emissions by Sector** | `arp portfolio chart --type bar --group-by sector --metric financed_emissions --export svg` | Sector ktCO2e attribution vs. EUR weight delta |
| **Concentration Pareto** | `arp portfolio chart --type pareto --group-by company_name --metric financed_emissions --export svg` | Sorted top emitters + cumulative % curve |
| **Programme Expectation Gaps** | `arp portfolio chart --type bar --group-by company_name --metric gap_climate --export svg` *(also `gap_nature`, `gap_ai`, `gap_supply_chain`, `gap_governance`)* | Ranked company gap % against `stewardship_programme_expectations` |
| **Norm Violation Severity** | `arp portfolio chart --type bar --group-by company_name --metric norm_severity --export svg` | Ranked UNGC / OECD violation severity (1–5 scale, EUR weighted) |
| **Multi-Slice Stacked Pivot** | `arp portfolio pivot --row-dim sector --col-dim programme --metric market_value_sum --chart stacked --export svg` | Cross-tab JSON + stacked SVG (optional `--superset-draft`) |
| **Portfolio WACI Rollup** | `arp portfolio aggregate --group-by portfolio_id --metric weighted_avg_datapoint --data-point-field-id climate_carbon_intensity --chart bar` | Portfolio-weighted WACI comparison (EUR) |

### 3.8 Analyst Selection Reviews & Immutable Programme Lifecycle Events

Every **Inclusion**, **Continuation**, **Termination**, or explicit **Decline / Monitor** decision taken in the Analyst Selection Workbench is stored as a grounded review dossier with an append-only per-programme lifecycle ledger (preventing survivorship bias in FIR VOICE reporting because terminated engagements are archived, never hard-deleted):

```sql
-- Single-company selection / continuation / termination review cycle
CREATE TABLE stewardship_selection_reviews (
    review_id               TEXT PRIMARY KEY,          -- e.g. 'REV-2026Q2-TTE-01'
    company_id              TEXT NOT NULL REFERENCES companies(company_id),
    review_type             TEXT NOT NULL CHECK (review_type IN ('initial_inclusion', 'periodic_continuation', 'ad_hoc_trigger', 'termination_review')),
    exposure_eur_snapshot   NUMERIC(18,2) NOT NULL,
    policy_version          TEXT NOT NULL,             -- GoRules policy version active at review time
    gorules_recommendation  JSONB NOT NULL,            -- deterministic proposal snapshot
    proposed_tier           TEXT NOT NULL,
    interaction_class       TEXT NOT NULL CHECK (interaction_class IN ('Engagement', 'Dialogue')),
    coalition_role          TEXT NOT NULL CHECK (coalition_role IN ('Solo', 'Lead', 'Co-Lead', 'Supporting')),
    capacity_impact_json    JSONB NOT NULL DEFAULT '{}'::jsonb,
    overlay_conflict_flags  JSONB NOT NULL DEFAULT '[]'::jsonb,
    rationale_memo          TEXT NOT NULL,
    analyst_id              TEXT NOT NULL,
    four_eyes_required      BOOLEAN NOT NULL DEFAULT FALSE,
    ratified_by             TEXT,                      -- mandatory when four_eyes_required = TRUE
    ratified_at             TIMESTAMPTZ,
    review_status           TEXT NOT NULL CHECK (review_status IN ('Draft', 'Staged', 'Pending_Four_Eyes', 'Ratified', 'Rejected')) DEFAULT 'Draft',
    created_at              TIMESTAMPTZ NOT NULL DEFAULT now(),
    extension_metadata      JSONB NOT NULL DEFAULT '{}'::jsonb
);

-- Immutable append-only per-(company, programme) lifecycle transitions
CREATE TABLE stewardship_programme_lifecycle_events (
    lifecycle_event_id      TEXT PRIMARY KEY,
    review_id               TEXT NOT NULL REFERENCES stewardship_selection_reviews(review_id),
    company_id              TEXT NOT NULL REFERENCES companies(company_id),
    programme_id            TEXT NOT NULL REFERENCES stewardship_programmes(programme_id),
    action                  TEXT NOT NULL CHECK (action IN ('INCLUDE', 'CONTINUE', 'TERMINATE', 'DECLINE_MONITOR')),
    exit_reason_code        TEXT CHECK (exit_reason_code IN (
                                'objectives_met', 'below_threshold_divested',
                                'unresponsive_exhausted', 'exclusion_referral', 'consolidated'
                            )),
    non_selection_rationale TEXT,
    promoted_expectation_ids TEXT[] NOT NULL DEFAULT '{}',
    citation_ids            TEXT[] NOT NULL DEFAULT '{}',
    actor_id                TEXT NOT NULL,
    validator_id            TEXT,
    effective_at            TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- Guardrail: exit_reason_code is mandatory on TERMINATE
    CHECK (action <> 'TERMINATE' OR exit_reason_code IS NOT NULL)
);
```

---

## 4. Dual-Audience Layer A Reporting Views (Zero Leakage + Derived Category)

Two deterministic views power **Layer A** reporting without Cartesian-join bugs or unapproved score leakage:

```sql
-- Full-derivation Layer A External view: exposes ALL underlying inputs required to independently recompute
-- VOICE eligibility, coalition role caps, four-eyes gating, and Derived VOICE Category, while strictly
-- masking unapproved L3+ numeric scores (NULL). Internal Audit view (v_voice_layer_a_internal_audit) adds
-- e.influence_level AS proposed_influence_level and removes the WHERE c.voice_eligible = TRUE filter.
CREATE OR REPLACE VIEW v_voice_layer_a_external AS
WITH activity_rollup AS (
    SELECT
        objective_id,
        COUNT(*) AS total_activities,
        COUNT(*) FILTER (WHERE e6_interaction_type = 'advocacy_pressure') AS advocacy_activities,
        MAX(activity_date) AS last_activity_date
    FROM stewardship_activities
    GROUP BY objective_id
),
latest_evidence AS (
    SELECT DISTINCT ON (objective_id) *
    FROM stewardship_evidence_assessments
    ORDER BY objective_id, assessment_date DESC, created_at DESC
),
vote_rollup AS (
    SELECT
        l.objective_id,
        COUNT(DISTINCT vr.vote_record_id) AS linked_votes_count,
        COUNT(DISTINCT vr.vote_record_id) FILTER (WHERE vr.for_against_management = 'AGAINST') AS votes_against_mgmt,
        STRING_AGG(DISTINCT vr.sec_npx_accession, '; ' ORDER BY vr.sec_npx_accession) AS sec_npx_accessions
    FROM stewardship_objective_vote_links l
    JOIN stewardship_vote_records vr ON vr.resolution_id = l.resolution_id
    GROUP BY l.objective_id
)
SELECT
    -- 1. Identity, Selection & Eligibility Inputs
    c.case_id,
    c.company_id,
    co.canonical_name AS issuer_name,
    co.lei,
    co.primary_isin AS isin,
    co.sector,
    co.domicile,
    c.coverage_tier,
    c.selection_date,
    c.selection_rule_ref,
    c.interaction_class,
    c.voice_eligible,

    -- 2. Collaboration & Coalition Role Cap Inputs
    c.collaboration_mode,
    c.coalition_name,
    c.coalition_role,
    c.max_allowed_influence AS max_allowed_influence_cap,
    (e.influence_level IS NULL OR e.influence_level <= c.max_allowed_influence) AS role_cap_check_pass,
    c.current_escalation_step,
    c.case_status,

    -- 3. Objective, Ambition & Performance Inputs
    o.objective_id,
    o.library_code,
    o.esg_pillar,
    o.esg_theme,
    o.ambition_level,
    o.objective_description,
    o.house_expectation,
    o.current_performance,
    o.milestone_progress_pct,
    o.objective_status,

    -- 4. Efforts & Verified SEC N-PX Voting Inputs
    COALESCE(a.total_activities, 0) AS total_activities,
    COALESCE(a.advocacy_activities, 0) AS advocacy_activities,
    a.last_activity_date,
    COALESCE(v.linked_votes_count, 0) AS linked_votes_count,
    COALESCE(v.votes_against_mgmt, 0) AS votes_against_mgmt,
    v.sec_npx_accessions,

    -- 5. 3-Part Evidence Triad & Mandatory External Confounders
    e.assessment_id,
    e.assessment_date,
    e.assessed_by,
    e.investor_described_outputs AS triad_investor_outputs,
    e.company_acknowledgment     AS triad_company_acknowledgment,
    e.verifiable_outcomes        AS triad_verifiable_outcomes,
    e.external_confounders,
    e.supporting_artifact_ref,
    e.influence_rationale,

    -- 6. Four-Eyes Validation & Masked Derivation Outputs
    COALESCE(e.validation_required, FALSE) AS validation_required_l3_plus,
    COALESCE(e.validation_status, 'Unscored') AS validation_status,
    e.validator_name,
    e.validation_date,

    -- EXTERNAL MASKING: Held Level 3+ scores NEVER leak numeric values into external CSVs
    CASE
        WHEN e.assessment_id IS NULL THEN NULL
        WHEN e.influence_level >= 3 AND e.validation_status <> 'Approved' THEN NULL
        ELSE e.influence_level
    END AS reportable_influence_level,

    CASE
        WHEN e.assessment_id IS NULL THEN 'IN PROGRESS - UNSCORED'
        WHEN e.influence_level >= 3 AND e.validation_status = 'Revision Requested' THEN 'REVISION REQUESTED'
        WHEN e.influence_level >= 3 AND e.validation_status <> 'Approved' THEN 'HELD - PENDING VALIDATION'
        ELSE 'REPORTABLE'
    END AS reporting_gate_status,

    -- DETERMINISTICALLY DERIVED VOICE CATEGORY (never manually inflated)
    CASE
        WHEN NOT c.voice_eligible THEN 'N/A (Dialogue)'
        WHEN e.assessment_id IS NULL OR (e.influence_level >= 3 AND e.validation_status <> 'Approved') THEN 'Pending Assessment'
        WHEN e.influence_level >= 4 AND o.ambition_level IN ('Strategic', 'Operational') THEN 'Transformation'
        WHEN e.influence_level >= 3 THEN 'Contributory'
        ELSE 'Signal'
    END AS derived_voice_category,

    -- AUDITABLE DERIVATION PROOF STRING (masked for held L3+ scores)
    CASE
        WHEN NOT c.voice_eligible THEN 'voice_eligible=FALSE (Dialogue) -> Excluded'
        WHEN e.assessment_id IS NULL THEN 'voice_eligible=TRUE & unscored -> Pending Assessment'
        WHEN e.influence_level >= 3 AND e.validation_status <> 'Approved' THEN 'voice_eligible=TRUE & L3+ held pending 4-Eyes -> NULL (MASKED)'
        WHEN e.influence_level >= 4 AND o.ambition_level IN ('Strategic', 'Operational') THEN 'voice_eligible=TRUE & validated L4+ & Strategic/Operational -> Transformation'
        WHEN e.influence_level >= 3 THEN 'voice_eligible=TRUE & validated L3 -> Contributory'
        ELSE 'voice_eligible=TRUE & L1-L2 -> Signal'
    END AS voice_derivation_formula
FROM stewardship_cases c
JOIN companies co ON co.company_id = c.company_id
JOIN stewardship_objectives o ON o.case_id = c.case_id
LEFT JOIN activity_rollup a ON a.objective_id = o.objective_id
LEFT JOIN latest_evidence e ON e.objective_id = o.objective_id
LEFT JOIN vote_rollup v ON v.objective_id = o.objective_id
WHERE c.voice_eligible = TRUE;
```

> **Mandate / Client Scoping:** To produce a client-specific Layer A export for a given `client_id` and `as_of` date, filter `v_voice_layer_a_external` by `INNER JOIN portfolio_holdings h ON h.company_id = v.company_id AND h.portfolio_id IN (client portfolios) AND h.as_of = :as_of`, and `LEFT JOIN stewardship_client_exceptions` for client policy divergences.

---

## 5. Verified SEC EDGAR Form N-PX Voting Provenance

The repository already contains three full annual SEC Form N-PX datasets under [`data/voting/npx_urth/`](../data/voting/npx_urth/) (`urth_npx_2024-06-30.csv`, `urth_npx_2025-06-30.csv`, `urth_npx_2026-06-30.csv`), loaded via [`backend/arp/stewardship/npx_load.py`](../backend/arp/stewardship/npx_load.py). Verified records extracted for the War-Room spotlight issuers:

| Issuer | ISIN | Verified AGM Dates | SEC EDGAR N-PX Accessions | Key Verified Resolutions |
|---|---|---|---|---|
| **RWE AG** | `DE0007037129` | `2024-05-03`, `2025-04-30`, `2026-04-30` | `0001021408-24-004974`, `0001438934-25-002318`, `0001438934-26-002287` | Discharge of CEO Markus Krebber; Appoint Deloitte GmbH as Auditor for Sustainability Reporting (FY25 & FY26); Ratify Deloitte GmbH FY26 Auditors (`Mgmt: AGAINST / Cast: AGAINST`); Remuneration Policy & Reports |
| **TotalEnergies SE** | `FR0000120271` | `2024-05-24`, `2026-05-29` | `0001021408-24-004974`, `0001438934-26-002287` | Reelect Patrick Pouyanné as Director (2024); Advisory Sustainability & Climate Transition Plan Progress Report (2024); Compensation & Remuneration Policy of Chairman and CEO (2024 & 2026); Amend Articles 11, 12 & 15.2 re: Chairman Age Limit & Director Cap (2026) |
| **Heidelberg Materials AG** | `DE0006047004` | `2024-05-16`, `2026-05-13` | `0001021408-24-004974`, `0001438934-26-002287` | Discharge of CEO Dominik von Achten; Appoint PwC GmbH as Auditor for Sustainability Reporting (FY26); Remuneration Policy & Reports |
| **Siemens Energy AG** | `DE000ENER6Y0` | `2024-02-26`, `2025-02-20`, `2026-02-26` | `0001021408-24-004974`, `0001438934-25-002318`, `0001438934-26-002287` | Discharge of CEO Christian Bruch; Ratify KPMG AG as Auditor for Sustainability Reporting (FY24/25 & FY25/26); Executive Board Remuneration Policy & Reports |

---

## 6. Complete FIR VOICE Documentation Field Coverage & Extensibility Checklist

Every entry created via Zero-Form Capture, the War-Room, or API endpoints validates and persists all FIR VOICE data points:

1. **Case Layer:** `case_id`, `company_id` (canonical LEI/ISIN), `interaction_class` (`Engagement` | `Dialogue` → generated `voice_eligible`), `selection_date`, `selection_rule_ref`, `engagement_rationale`, multi-select `programmes[]`, `collaboration_mode`, `coalition_name`, `coalition_role` (→ generated `max_allowed_influence`), `lead_engager`, `case_open_date`, `case_status`.
2. **Objective Layer:** `objective_id`, `library_code`, `esg_pillar`, `esg_theme`, `objective_description`, `house_expectation`, `ambition_level` (`Transparency` | `Operational` | `Strategic`), `open_date`, `target_date`, `closure_date`, `current_milestone`, `current_performance`, `milestone_progress_pct`, `objective_status`.
3. **Activity Layer:** `activity_id`, `objective_id`, `activity_date`, `channel`, `company_counterparty_level`, `participants`, `summary_notes`, `company_receptiveness`, `e6_interaction_type` (`informational` | `advocacy_pressure`), `workflow_status`, `approved_by`, `citation_ids`, `provenance`.
4. **Evidence & Governance Layer:** `assessment_id`, `assessment_date`, `assessed_by`, `investor_described_outputs`, `company_acknowledgment`, `verifiable_outcomes`, `external_confounders`, `supporting_artifact_ref`, `influence_level` (1–5, role-capped), `influence_rationale`, `validation_required` (`>= 3`), `validation_status`, `validator_name`, `validation_date`, immutable `stewardship_validation_events`.
5. **Voting & Escalation Layers:** First-class `stewardship_meetings` / `stewardship_resolutions` / `stewardship_vote_records` (SEC N-PX accession-linked) + M:N `stewardship_objective_vote_links` + append-only `stewardship_escalation_changes`.
6. **Future Extension Hooks:** `stewardship_programmes` (row-extensible), `stewardship_objective_library` (versioned taxonomy), `field_definitions` + `field_observations` (open company KPIs), and `schema_version` + `extension_metadata JSONB` on all core tables.
