import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";

export type OpenApiOperation = Record<string, unknown>;
export type OpenApiDoc = {
  openapi?: string;
  paths: Record<string, Record<string, OpenApiOperation>>;
  components?: {
    schemas?: Record<string, unknown>;
  };
};

export type PackageVersionAudit = {
  frontendZenVersion: string;
  backendZenSpec: string;
  lockstepMatch: boolean;
};

export type ZenWasmEvaluator = {
  engineVersion: string;
  evaluate: (
    graph: Record<string, unknown>,
    context: Record<string, unknown>,
  ) => Promise<Record<string, unknown>>;
};

export type CoalitionRole =
  | "N/A (Individual)"
  | "Lead Engager"
  | "Co-Lead"
  | "Active Participant"
  | "Passive Signatory";

export type ExitReasonCode =
  | "objectives_met"
  | "below_threshold_divested"
  | "unresponsive_exhausted"
  | "exclusion_referral"
  | "consolidated";

export type BarrierRating = "H" | "M" | "L";
export type BarrierRegion = "EU" | "US" | "China";
export type BarrierPillar = "Technology" | "Regulation" | "Demand & Economics";

export type SampleIssuer = {
  companyUuid: string;
  issuerName: string;
  ticker: string;
  lei: string;
  isin: string;
  sector: string;
  region: BarrierRegion;
  portfolioId: string;
  portfoliosHolding: number;
  aggregatedEur: number;
  equityEur: number;
  fixedIncomeEur: number;
  waci: number;
  financedEmissionsKt: number;
  walkScore: number;
  talkScore: number;
  walkTalkGap: number;
  compositeRisk: number;
  greenCapexPct: number;
  stalledDays: number;
  tier: "bilateral" | "letter" | "monitor";
  interactionClass: "Engagement" | "Dialogue";
  coalitionRole: CoalitionRole;
  escalationStep: number;
  programmes: string[];
  programmeGaps: Record<string, number>;
  normSeverity: number;
  barriers: Record<BarrierRegion, BarrierRating>;
  npxAccessions: string[];
};

export const CANONICAL_7_WORKSPACES = [
  "Triage Inbox",
  "Portfolio Monitor",
  "Selection Workbench",
  "Issuer War-Room",
  "Policy Simulator",
  "Client Overlay",
  "Reporting",
] as const;

export const CANONICAL_6_PROGRAMMES = [
  "climate",
  "nature",
  "governance",
  "ai",
  "supply_chain",
  "norm_violations",
] as const;

export const CANONICAL_5_COALITION_ROLES: readonly CoalitionRole[] = [
  "N/A (Individual)",
  "Lead Engager",
  "Co-Lead",
  "Active Participant",
  "Passive Signatory",
] as const;

export const COALITION_ROLE_MAX_INFLUENCE: Record<CoalitionRole, number> = {
  "N/A (Individual)": 5,
  "Lead Engager": 5,
  "Co-Lead": 5,
  "Active Participant": 4,
  "Passive Signatory": 2,
};

export const CANONICAL_5_EXIT_REASONS: readonly ExitReasonCode[] = [
  "objectives_met",
  "below_threshold_divested",
  "unresponsive_exhausted",
  "exclusion_referral",
  "consolidated",
] as const;

export const CANONICAL_6_TRIAGE_CATEGORIES = [
  "Broken Commitment",
  "Proxy Conflict Shield",
  "VOICE L3+ Validation",
  "Outreach Approval (E6)",
  "SLA Stall Trigger",
  "PM Voice Capture",
] as const;

export const CANONICAL_4_LAYER_B_FRAMEWORKS = [
  "fir_voice",
  "case_study",
  "uksc_pdca",
  "client_brief",
] as const;

export const CANONICAL_6_LAYER_B_TOGGLES = [
  "include_engagement",
  "include_voting",
  "include_escalation",
  "include_evidence_triad",
  "include_peer_benchmark",
  "anonymise",
] as const;

export const CANONICAL_3_BARRIER_PILLARS: readonly BarrierPillar[] = [
  "Technology",
  "Regulation",
  "Demand & Economics",
] as const;

export const CANONICAL_3_BARRIER_REGIONS: readonly BarrierRegion[] = [
  "EU",
  "US",
  "China",
] as const;

/** Exact 52 external columns reconciled in PROJECT.md Interface Contracts #4. */
export const CANONICAL_LAYER_A_EXTERNAL_52_COLS = [
  "case_id",
  "company_id",
  "issuer_name",
  "lei",
  "isin",
  "sector",
  "domicile",
  "coverage_tier",
  "selection_date",
  "selection_rule_ref",
  "interaction_class",
  "voice_eligible",
  "collaboration_mode",
  "coalition_name",
  "coalition_role",
  "max_allowed_influence_cap",
  "role_cap_check_pass",
  "current_escalation_step",
  "case_status",
  "objective_id",
  "library_code",
  "esg_pillar",
  "esg_theme",
  "ambition_level",
  "objective_description",
  "house_expectation",
  "current_performance",
  "milestone_progress_pct",
  "objective_status",
  "total_activities",
  "advocacy_activities",
  "last_activity_date",
  "linked_votes_count",
  "votes_against_mgmt",
  "sec_npx_accessions",
  "assessment_id",
  "assessment_date",
  "assessed_by",
  "triad_investor_outputs",
  "triad_company_acknowledgment",
  "triad_verifiable_outcomes",
  "external_confounders",
  "supporting_artifact_ref",
  "influence_rationale",
  "validation_required_l3_plus",
  "validation_status",
  "validator_name",
  "validation_date",
  "reportable_influence_level",
  "reporting_gate_status",
  "derived_voice_category",
  "voice_derivation_formula",
] as const;

export const CANONICAL_LAYER_A_INTERNAL_53_COLS = [
  ...CANONICAL_LAYER_A_EXTERNAL_52_COLS,
  "proposed_influence_level",
] as const;

export const RETIRED_TIER_KEYS = [
  "priority_bilateral",
  "scaled_baseline",
  "systemic",
  "thematic_collaborative",
] as const;

export const E8_BLOCKLIST_TEST_PHRASES: readonly { category: string; phrase: string; sampleText: string }[] = [
  {
    category: "overclaiming",
    phrase: "forced management to guarantee",
    sampleText: "Our dialogue forced management to guarantee full coal exit disclosure by 2028.",
  },
  {
    category: "unsupported_claim",
    phrase: "solely caused",
    sampleText: "Our stewardship letters solely caused the issuer to cut Scope 1 emissions by 40%.",
  },
  {
    category: "regulated_term",
    phrase: "guaranteed net-zero",
    sampleText: "The portfolio now offers a guaranteed net-zero outcome for all institutional investors.",
  },
  {
    category: "legal_risk",
    phrase: "fraudulent disclosure",
    sampleText: "Management published a fraudulent disclosure regarding lignite capital expenditure.",
  },
  {
    category: "other",
    phrase: "risk-free transition",
    sampleText: "Engaging this issuer creates a risk-free transition path for European bondholders.",
  },
];

/** Valid GoRules JDM v2.4 coverage decision graph for real 2.0.2 WASM evaluation. */
export const SAMPLE_JDM_COVERAGE_GRAPH: Record<string, unknown> = {
  nodes: [
    {
      id: "input-1",
      name: "IssuerContext",
      type: "inputNode",
      position: { x: 0, y: 0 },
    },
    {
      id: "dt-coverage",
      name: "StewardIQ Coverage Policy v2.4",
      type: "decisionTableNode",
      position: { x: 240, y: 0 },
      content: {
        hitPolicy: "first",
        inputs: [
          { id: "in_eur", name: "Exposure EUR M", field: "exposure_eur_m" },
          { id: "in_risk", name: "Composite Risk", field: "composite_risk" },
          { id: "in_gap", name: "Walk Talk Gap", field: "walk_talk_gap" },
          { id: "in_step", name: "Escalation Step", field: "escalation_step" },
        ],
        outputs: [
          { id: "out_tier", name: "Tier", field: "tier" },
          { id: "out_trigger", name: "Trigger", field: "trigger_flag" },
          { id: "out_chair", name: "Chair Vote Flag", field: "chair_vote_flag" },
        ],
        rules: [
          {
            _id: "rule_bilateral_esc",
            in_eur: ">= 75",
            in_risk: ">= 70",
            in_gap: ">= 20",
            in_step: ">= 3",
            out_tier: "\"bilateral\"",
            out_trigger: "true",
            out_chair: "true",
          },
          {
            _id: "rule_bilateral_base",
            in_eur: ">= 75",
            in_risk: ">= 70",
            in_gap: "",
            in_step: "",
            out_tier: "\"bilateral\"",
            out_trigger: "false",
            out_chair: "false",
          },
          {
            _id: "rule_letter",
            in_eur: ">= 25",
            in_risk: ">= 50",
            in_gap: "",
            in_step: "",
            out_tier: "\"letter\"",
            out_trigger: "false",
            out_chair: "false",
          },
          {
            _id: "rule_monitor",
            in_eur: "",
            in_risk: "",
            in_gap: "",
            in_step: "",
            out_tier: "\"monitor\"",
            out_trigger: "false",
            out_chair: "false",
          },
        ],
      },
    },
    {
      id: "output-1",
      name: "CoverageDecision",
      type: "outputNode",
      position: { x: 480, y: 0 },
    },
  ],
  edges: [
    { id: "e-in-dt", sourceId: "input-1", targetId: "dt-coverage" },
    { id: "e-dt-out", sourceId: "dt-coverage", targetId: "output-1" },
  ],
};

/** Tightened GoRules JDM v2.5-rc1 policy graph (Bilateral >= EUR 50M, Hard CapEx Gate < 25%). */
export const SAMPLE_JDM_V25_GRAPH: Record<string, unknown> = {
  nodes: [
    {
      id: "input-1",
      name: "IssuerContext",
      type: "inputNode",
      position: { x: 0, y: 0 },
    },
    {
      id: "dt-coverage-v25",
      name: "StewardIQ Coverage Policy v2.5-rc1",
      type: "decisionTableNode",
      position: { x: 240, y: 0 },
      content: {
        hitPolicy: "first",
        inputs: [
          { id: "in_eur", name: "Exposure EUR M", field: "exposure_eur_m" },
          { id: "in_risk", name: "Composite Risk", field: "composite_risk" },
          { id: "in_capex", name: "Green CapEx Pct", field: "green_capex_pct" },
          { id: "in_step", name: "Escalation Step", field: "escalation_step" },
        ],
        outputs: [
          { id: "out_tier", name: "Tier", field: "tier" },
          { id: "out_trigger", name: "Trigger", field: "trigger_flag" },
          { id: "out_chair", name: "Chair Vote Flag", field: "chair_vote_flag" },
        ],
        rules: [
          {
            _id: "rule_bilateral_capex",
            in_eur: ">= 50",
            in_risk: ">= 65",
            in_capex: "< 25",
            in_step: ">= 3",
            out_tier: "\"bilateral\"",
            out_trigger: "true",
            out_chair: "true",
          },
          {
            _id: "rule_bilateral_tight",
            in_eur: ">= 50",
            in_risk: ">= 65",
            in_capex: "",
            in_step: "",
            out_tier: "\"bilateral\"",
            out_trigger: "true",
            out_chair: "false",
          },
          {
            _id: "rule_letter_v25",
            in_eur: ">= 20",
            in_risk: ">= 45",
            in_capex: "",
            in_step: "",
            out_tier: "\"letter\"",
            out_trigger: "false",
            out_chair: "false",
          },
          {
            _id: "rule_monitor_v25",
            in_eur: "",
            in_risk: "",
            in_capex: "",
            in_step: "",
            out_tier: "\"monitor\"",
            out_trigger: "false",
            out_chair: "false",
          },
        ],
      },
    },
    {
      id: "output-1",
      name: "CoverageDecision",
      type: "outputNode",
      position: { x: 480, y: 0 },
    },
  ],
  edges: [
    { id: "e-in-dt", sourceId: "input-1", targetId: "dt-coverage-v25" },
    { id: "e-dt-out", sourceId: "dt-coverage-v25", targetId: "output-1" },
  ],
};

/** Canonical spotlight issuers including verified SEC EDGAR Form N-PX issuers. */
export const SPOTLIGHT_ISSUERS: readonly SampleIssuer[] = [
  {
    companyUuid: "11111111-1111-4111-8111-111111111101",
    issuerName: "RWE AG",
    ticker: "RWE",
    lei: "529900GB7KCA94ACC940",
    isin: "DE0007037129",
    sector: "Power & Utilities",
    region: "EU",
    portfolioId: "eur_transition_eq",
    portfoliosHolding: 4,
    aggregatedEur: 165_000_000,
    equityEur: 115_000_000,
    fixedIncomeEur: 50_000_000,
    waci: 420.5,
    financedEmissionsKt: 69.38,
    walkScore: 54,
    talkScore: 82,
    walkTalkGap: 28,
    compositeRisk: 82,
    greenCapexPct: 22,
    stalledDays: 20,
    tier: "bilateral",
    interactionClass: "Engagement",
    coalitionRole: "Lead Engager",
    escalationStep: 2,
    programmes: ["climate", "governance"],
    programmeGaps: { climate: 68, nature: 74, governance: 42, ai: 25, supply_chain: 48, norm_violations: 40 },
    normSeverity: 2,
    barriers: { EU: "M", US: "M", China: "H" },
    npxAccessions: ["0001021408-24-004974", "0001438934-25-002318"],
  },
  {
    companyUuid: "11111111-1111-4111-8111-111111111102",
    issuerName: "TotalEnergies SE",
    ticker: "TTE",
    lei: "529900S21EQ1BO4ESM68",
    isin: "FR0000120271",
    sector: "Oil & Gas Upstream",
    region: "EU",
    portfolioId: "eur_transition_eq",
    portfoliosHolding: 5,
    aggregatedEur: 188_000_000,
    equityEur: 138_000_000,
    fixedIncomeEur: 50_000_000,
    waci: 510.0,
    financedEmissionsKt: 95.88,
    walkScore: 46,
    talkScore: 78,
    walkTalkGap: 32,
    compositeRisk: 86,
    greenCapexPct: 18,
    stalledDays: 65,
    tier: "bilateral",
    interactionClass: "Engagement",
    coalitionRole: "Co-Lead",
    escalationStep: 3,
    programmes: ["climate", "governance"],
    programmeGaps: { climate: 78, nature: 62, governance: 55, ai: 20, supply_chain: 52, norm_violations: 60 },
    normSeverity: 3,
    barriers: { EU: "L", US: "L", China: "M" },
    npxAccessions: ["0001438934-25-002318", "0001438934-26-002287"],
  },
  {
    companyUuid: "11111111-1111-4111-8111-111111111103",
    issuerName: "Heidelberg Materials AG",
    ticker: "HEI",
    lei: "LZ2C6E0W5W7LQMX5ZI37",
    isin: "DE0006047004",
    sector: "Cement",
    region: "EU",
    portfolioId: "global_ig_credit",
    portfoliosHolding: 3,
    aggregatedEur: 62_000_000,
    equityEur: 22_000_000,
    fixedIncomeEur: 40_000_000,
    waci: 640.0,
    financedEmissionsKt: 39.68,
    walkScore: 61,
    talkScore: 76,
    walkTalkGap: 15,
    compositeRisk: 74,
    greenCapexPct: 21,
    stalledDays: 18,
    tier: "letter",
    interactionClass: "Engagement",
    coalitionRole: "Active Participant",
    escalationStep: 1,
    programmes: ["climate"],
    programmeGaps: { climate: 64, nature: 58, governance: 30, ai: 18, supply_chain: 44, norm_violations: 20 },
    normSeverity: 1,
    barriers: { EU: "L", US: "L", China: "M" },
    npxAccessions: ["0001021408-24-004974"],
  },
  {
    companyUuid: "11111111-1111-4111-8111-111111111104",
    issuerName: "Siemens Energy AG",
    ticker: "ENR",
    lei: "5299005CHJZ14D4FDJ62",
    isin: "DE000ENER6Y0",
    sector: "Power & Utilities",
    region: "EU",
    portfolioId: "eur_transition_eq",
    portfoliosHolding: 2,
    aggregatedEur: 84_000_000,
    equityEur: 64_000_000,
    fixedIncomeEur: 20_000_000,
    waci: 112.0,
    financedEmissionsKt: 9.41,
    walkScore: 72,
    talkScore: 80,
    walkTalkGap: 8,
    compositeRisk: 54,
    greenCapexPct: 48,
    stalledDays: 12,
    tier: "letter",
    interactionClass: "Engagement",
    coalitionRole: "N/A (Individual)",
    escalationStep: 1,
    programmes: ["governance", "supply_chain"],
    programmeGaps: { climate: 28, nature: 34, governance: 56, ai: 35, supply_chain: 60, norm_violations: 20 },
    normSeverity: 1,
    barriers: { EU: "H", US: "M", China: "H" },
    npxAccessions: ["0001438934-26-002287"],
  },
  {
    companyUuid: "11111111-1111-4111-8111-111111111105",
    issuerName: "Glencore plc",
    ticker: "GLEN",
    lei: "2138002658CPO9NBH955",
    isin: "JE00B4T3BW64",
    sector: "Critical Minerals & Mining",
    region: "EU",
    portfolioId: "global_ig_credit",
    portfoliosHolding: 3,
    aggregatedEur: 118_000_000,
    equityEur: 58_000_000,
    fixedIncomeEur: 60_000_000,
    waci: 485.0,
    financedEmissionsKt: 57.23,
    walkScore: 41,
    talkScore: 74,
    walkTalkGap: 33,
    compositeRisk: 88,
    greenCapexPct: 14,
    stalledDays: 72,
    tier: "bilateral",
    interactionClass: "Engagement",
    coalitionRole: "Passive Signatory",
    escalationStep: 3,
    programmes: ["climate", "norm_violations"],
    programmeGaps: { climate: 72, nature: 76, governance: 64, ai: 15, supply_chain: 80, norm_violations: 100 },
    normSeverity: 5,
    barriers: { EU: "L", US: "M", China: "H" },
    npxAccessions: [],
  },
  {
    companyUuid: "11111111-1111-4111-8111-111111111106",
    issuerName: "Veloce Cloud Systems SA",
    ticker: "VCS",
    lei: "549300VELOCECLOUD001",
    isin: "FR001400VCS1",
    sector: "Technology",
    region: "EU",
    portfolioId: "eur_transition_eq",
    portfoliosHolding: 1,
    aggregatedEur: 32_000_000,
    equityEur: 32_000_000,
    fixedIncomeEur: 0,
    waci: 42.0,
    financedEmissionsKt: 1.34,
    walkScore: 68,
    talkScore: 72,
    walkTalkGap: 4,
    compositeRisk: 38,
    greenCapexPct: 55,
    stalledDays: 10,
    tier: "monitor",
    interactionClass: "Dialogue",
    coalitionRole: "N/A (Individual)",
    escalationStep: 1,
    programmes: [],
    programmeGaps: { climate: 22, nature: 18, governance: 30, ai: 66, supply_chain: 25, norm_violations: 20 },
    normSeverity: 1,
    barriers: { EU: "H", US: "H", China: "M" },
    npxAccessions: [],
  },
];

const OPENAPI_URL = new URL("../../src/api/openapi.json", import.meta.url);
const FRONTEND_PKG_URL = new URL("../../package.json", import.meta.url);
const BACKEND_PYPROJECT_URL = new URL("../../../backend/pyproject.toml", import.meta.url);

export function loadOpenApi(): OpenApiDoc {
  const raw = readFileSync(OPENAPI_URL, "utf8");
  return JSON.parse(raw) as OpenApiDoc;
}

export function assertOpenApiRoute(
  doc: OpenApiDoc,
  pathPattern: string,
  method?: "get" | "post" | "put" | "delete" | "patch",
): Record<string, OpenApiOperation> {
  const exact = doc.paths[pathPattern];
  const matchedKey =
    exact !== undefined
      ? pathPattern
      : Object.keys(doc.paths).find((p) => {
          const normCandidate = p.replace(/\{[^}]+\}/g, "{}");
          const normExpected = pathPattern.replace(/\{[^}]+\}/g, "{}");
          return normCandidate === normExpected;
        });

  assert.ok(
    matchedKey !== undefined,
    `Expected OpenAPI path "${pathPattern}" to be present in frontend/src/api/openapi.json`,
  );

  const ops = doc.paths[matchedKey];
  if (method) {
    assert.ok(
      ops[method] !== undefined,
      `Expected HTTP ${method.toUpperCase()} operation on OpenAPI path "${matchedKey}" (found: ${Object.keys(ops).join(", ")})`,
    );
  }
  return ops;
}

export function loadPackageVersions(): PackageVersionAudit {
  const pkg = JSON.parse(readFileSync(FRONTEND_PKG_URL, "utf8")) as {
    dependencies?: Record<string, string>;
  };
  const frontendZenVersion = pkg.dependencies?.["@gorules/zen-engine-wasm32-wasi"] ?? "";
  const pyproject = readFileSync(BACKEND_PYPROJECT_URL, "utf8");
  const match = pyproject.match(/"(zen-engine==[^"]+)"/);
  const backendZenSpec = match ? match[1] : "";
  const backendPin = backendZenSpec.replace(/^zen-engine==/, "");
  return {
    frontendZenVersion,
    backendZenSpec,
    lockstepMatch: frontendZenVersion === "2.0.2" && backendPin === "2.0.2",
  };
}

export async function requireLibModule(relPath: string): Promise<Record<string, unknown>> {
  const normalized = relPath.endsWith(".ts") || relPath.endsWith(".tsx") ? relPath : `${relPath}.ts`;
  const url = new URL(`../../src/lib/${normalized}`, import.meta.url);
  try {
    return (await import(url.href)) as Record<string, unknown>;
  } catch (err) {
    assert.fail(
      `Expected StewardIQ frontend module src/lib/${normalized} to exist and load cleanly: ${String(err)}`,
    );
  }
}

export async function requireContextModule(relPath: string): Promise<Record<string, unknown>> {
  const url = new URL(`../../src/context/${relPath}`, import.meta.url);
  try {
    return (await import(url.href)) as Record<string, unknown>;
  } catch (err) {
    assert.fail(
      `Expected StewardIQ frontend context module src/context/${relPath} to exist and load cleanly: ${String(err)}`,
    );
  }
}

export function resolveExport<T = unknown>(
  mod: Record<string, unknown>,
  candidateNames: readonly string[],
  label?: string,
): T {
  for (const name of candidateNames) {
    if (name in mod && mod[name] !== undefined) {
      return mod[name] as T;
    }
  }
  const def = mod.default;
  if (def && typeof def === "object") {
    const defObj = def as Record<string, unknown>;
    for (const name of candidateNames) {
      if (name in defObj && defObj[name] !== undefined) {
        return defObj[name] as T;
      }
    }
  }
  const available = Object.keys(mod).sort().join(", ");
  assert.fail(
    `Missing expected export (${label ?? candidateNames.join(" | ")}). Available exports: [${available}]`,
  );
}

let cachedZenEvaluator: ZenWasmEvaluator | null = null;

/**
 * Loads @gorules/zen-engine-wasm32-wasi directly in Node (never importing
 * frontend/src/lib/zenEngine.ts which uses Vite `?url` and browser Worker).
 * Fails loudly if the package is missing or fails WASM instantiation.
 */
export async function loadZenWasmInNode(): Promise<ZenWasmEvaluator> {
  if (cachedZenEvaluator) return cachedZenEvaluator;

  const req = createRequire(import.meta.url);
  let pkgJson: { version?: string };
  try {
    pkgJson = req("@gorules/zen-engine-wasm32-wasi/package.json") as { version?: string };
  } catch (err) {
    assert.fail(
      `Expected @gorules/zen-engine-wasm32-wasi@2.0.2 to be installed in frontend/node_modules: ${String(err)}`,
    );
  }

  const engineVersion = pkgJson.version ?? "";
  assert.equal(
    engineVersion,
    "2.0.2",
    `Expected @gorules/zen-engine-wasm32-wasi version 2.0.2 lockstep, got "${engineVersion}"`,
  );

  let zenMod: { ZenEngine?: new () => { createDecision: (g: object) => { evaluate: (ctx: unknown) => Promise<{ result: Record<string, unknown> }> } } };
  try {
    zenMod = req("@gorules/zen-engine-wasm32-wasi") as typeof zenMod;
  } catch (err) {
    assert.fail(
      `Failed to instantiate @gorules/zen-engine-wasm32-wasi@${engineVersion} in Node (check @napi-rs/wasm-runtime / @emnapi ABI compatibility): ${String(err)}`,
    );
  }

  assert.equal(
    typeof zenMod.ZenEngine,
    "function",
    "Expected @gorules/zen-engine-wasm32-wasi to export ZenEngine constructor",
  );
  const engine = new zenMod.ZenEngine();
  cachedZenEvaluator = {
    engineVersion,
    evaluate: async (graph, context) => {
      const decision = engine.createDecision(JSON.parse(JSON.stringify(graph)) as object);
      const response = await decision.evaluate(context);
      return response.result;
    },
  };
  return cachedZenEvaluator;
}

function collectStrings(value: unknown, out: string[]): void {
  if (typeof value === "string") {
    out.push(value);
    return;
  }
  if (Array.isArray(value)) {
    for (const item of value) collectStrings(item, out);
    return;
  }
  if (value && typeof value === "object") {
    for (const [k, v] of Object.entries(value)) {
      out.push(k);
      collectStrings(v, out);
    }
  }
}

const NON_EUR_DELIMITED_RE = /[$£]|(?:^|[^a-z])(?:usd|gbp)(?:$|[^a-z])/i;
const NON_EUR_CAMEL_RE =
  /(?:^|[^a-zA-Z])(?:usd|gbp|Usd|Gbp|USD|GBP)(?=[A-Z])|[a-z](?:Usd|Gbp|USD|GBP)(?:$|[^a-z])/;

/**
 * Enforces Architecture Rule R5 (EUR single reporting currency):
 * zero `$`, `£`, `USD`, or `GBP` currency drift; optionally requires EUR/`€`.
 */
export function assertStrictEurOnly(
  value: unknown,
  options?: { requireEurMarker?: boolean; label?: string },
): void {
  const strings: string[] = [];
  collectStrings(value, strings);
  const combined = strings.join(" | ");
  const ctx = options?.label ? ` [${options.label}]` : "";

  assert.equal(
    NON_EUR_DELIMITED_RE.test(combined) || NON_EUR_CAMEL_RE.test(combined),
    false,
    `R5 EUR-only violation${ctx}: found non-EUR currency symbol/code in: ${combined.slice(0, 300)}`,
  );

  if (options?.requireEurMarker) {
    assert.equal(
      /€|\bEUR\b/i.test(combined),
      true,
      `R5 EUR-only violation${ctx}: expected EUR or € marker in: ${combined.slice(0, 300)}`,
    );
  }
}

/** Normalizes a string or structured badge object returned by formatBarrier into inspectable text. */
export function stringifyBarrierOutput(value: unknown): string {
  if (typeof value === "string") return value;
  if (value === null || value === undefined) return "";
  return JSON.stringify(value);
}

/**
 * Enforces Architecture Rule R8 (Transition Barrier Polarity):
 * H = High feasibility (low structural barrier),
 * M = Moderate feasibility,
 * L = Low feasibility (high structural barrier).
 */
export function assertBarrierPolarityR8(rating: BarrierRating, labelText: string): void {
  const lower = labelText.toLowerCase();
  if (rating === "H") {
    assert.equal(
      /high\s+(structural\s+)?barrier|low\s+feasib|\b(?:not|un|in|non)[-\s]*feasib/.test(lower),
      false,
      `R8 polarity inversion: rating "H" must NEVER be labeled High Barrier, Low Feasibility, or Not/Un/Infeasible (got "${labelText}")`,
    );
    assert.equal(
      /high\s+feasib|low\s+(structural\s+)?barrier|enabling|\bfeasible\b/.test(lower),
      true,
      `R8 polarity violation: rating "H" must convey High Feasibility / Low Barrier (got "${labelText}")`,
    );
  } else if (rating === "L") {
    assert.equal(
      /high\s+feasib|low\s+(structural\s+)?barrier|low\s+risk/.test(lower),
      false,
      `R8 polarity inversion: rating "L" must NEVER be labeled High Feasibility, Low Barrier, or Low Risk (got "${labelText}")`,
    );
    assert.equal(
      /low\s+feasib|high\s+(structural\s+)?barrier|constrained|severe\s+barrier/.test(lower),
      true,
      `R8 polarity violation: rating "L" must convey Low Feasibility / High Barrier (got "${labelText}")`,
    );
  } else {
    assert.equal(
      /moderate|partial|medium/.test(lower),
      true,
      `R8 polarity violation: rating "M" must convey Moderate feasibility (got "${labelText}")`,
    );
  }
}

/**
 * Enforces Architecture Rule R7 (Zero-Leakage Held L3+ Masking):
 * verifies raw unapproved influence digit never leaks into external text/JSON/CSV
 * while permitting the canonical "L3+ held pending 4-Eyes -> NULL (MASKED)" threshold token.
 */
export function assertNoHeldScoreLeakage(serialized: string, secretLevel: 3 | 4 | 5): void {
  const proseRe = new RegExp(`\\b(L${secretLevel}(?!\\+)|Level\\s*${secretLevel}(?!\\+))\\b`, "i");
  assert.equal(
    proseRe.test(serialized),
    false,
    `R7 Zero-Leakage violation: raw unapproved level ${secretLevel} leaked in external payload: ${serialized.slice(0, 300)}`,
  );

  const fieldRe = new RegExp(
    `"(?:(?:proposed_|reportable_)?influence_level|(?:proposed|reportable)?[Ii]nfluenceLevel)"\\s*:\\s*"?${secretLevel}"?(?!\\d)`,
    "i",
  );
  assert.equal(
    fieldRe.test(serialized),
    false,
    `R7 Zero-Leakage violation: numeric unapproved influence_level ${secretLevel} field leaked in external payload: ${serialized.slice(0, 300)}`,
  );
}

const ESCALATION_WARNING_KEY_RE = /warn|escalat|alert|danger|critical/i;
const ESCALATION_WARNING_VAL_RE = /warn|amber|red|danger|escalat|critical|alert/i;

function hasActiveEscalationWarning(value: unknown): boolean {
  if (typeof value === "string") {
    return ESCALATION_WARNING_VAL_RE.test(value);
  }
  if (Array.isArray(value)) {
    return value.some((item) => hasActiveEscalationWarning(item));
  }
  if (value && typeof value === "object") {
    for (const [k, v] of Object.entries(value)) {
      if (typeof v === "boolean" && v === true && ESCALATION_WARNING_KEY_RE.test(k)) {
        return true;
      }
      if (hasActiveEscalationWarning(v)) {
        return true;
      }
    }
  }
  return false;
}

/** Enforces that escalation step >= 3 surfaces an active warning/escalated state (never passing on bare digit "3" or warning:false). */
export function assertEscalationWarningState(ladder: unknown, label?: string): void {
  const ctx = label ? ` [${label}]` : "";
  assert.equal(
    hasActiveEscalationWarning(ladder),
    true,
    `Escalation step >= 3 must reflect an active warning/escalated state${ctx} (got ${JSON.stringify(ladder).slice(0, 300)})`,
  );
}

/** RFC-4180 single-line CSV parser for opaque-box CSV export assertions. */
export function parseCsvLine(line: string): string[] {
  const fields: string[] = [];
  let cur = "";
  let inQuotes = false;
  for (let i = 0; i < line.length; i += 1) {
    const ch = line[i];
    if (inQuotes) {
      if (ch === "\"") {
        if (line[i + 1] === "\"") {
          cur += "\"";
          i += 1;
        } else {
          inQuotes = false;
        }
      } else {
        cur += ch;
      }
    } else if (ch === "\"") {
      inQuotes = true;
    } else if (ch === ",") {
      fields.push(cur);
      cur = "";
    } else {
      cur += ch;
    }
  }
  fields.push(cur);
  return fields;
}
