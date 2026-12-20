/** Shared data models, defaults, and deterministic evaluators for the Proposal D Theme Lab Workbench. */

export type RoleMode = "analyst" | "approver" | "viewer";

interface ProposalDBomLine {
  component: string;
  share_pct?: number | null;
  source_ref?: string | null;
}

export interface ProposalDGraphNode {
  id: string;
  label: string;
  role?: string | null;
  node_type?: string | null;
  status?: string | null;
  bom_lines?: ProposalDBomLine[];
}

export interface StandardizedDataRule {
  id: string;
  field: string;
  op: ">=" | "<=" | ">" | "<" | "=";
  value: number;
  unit: string;
  enabled: boolean;
  missingPolicy: "keep" | "exclude";
}

export interface ActivityScopeRule {
  id: string;
  label: string;
  kind: "include" | "exclude";
  rationale: string;
}

export interface AuthoritySourceItem {
  id: string;
  title: string;
  authority: string;
  url?: string;
  selected: boolean;
  sections: Array<{ heading: string; text: string }>;
}

export interface FunnelParams {
  k1: number;
  k2: number;
  tRerank: number;
  tEntail: number;
  passageSentences: number;
  multilingual: boolean;
  crossVerify: boolean;
}

export interface SchemaFieldDef {
  id: string;
  group: "financials" | "capex" | "technology" | "governance";
  name: string;
  dataType: string;
  unit: string;
  searchQueries: string;
  enabled: boolean;
}

export interface CustomKpiDef {
  id: string;
  name: string;
  dataType: string;
  unit: string;
  searchQueries: string;
  enabled: boolean;
}

export interface Step2SchemaConfig {
  funnelParams: FunnelParams;
  stdFields: SchemaFieldDef[];
  customKpis: CustomKpiDef[];
  addonPresets: string[];
  status: "Draft" | "Released";
}

export interface ScopeIssuerRow {
  id: string;
  name: string;
  ticker: string;
  region: string;
  sector: string;
  mcapM: number;
  revenueM: number;
  capexM: number;
  greenRevPct: number;
  doc: string;
  docClass: "Public" | "MNPI";
  cached: boolean;
  exposureBucket: "Pure Play" | "Leader" | "Enabler" | "Transition" | "Excluded";
  revenueSharePct: number;
  confidence: number;
  matchedActivityIds: string[];
  evidencePassage: string;
  gbStage: number;
  failed: boolean;
}

export interface ReviewQueueItem {
  id: string;
  issuerId: string;
  issuerName: string;
  claim: string;
  extractedValue: string;
  confidence: number;
  sourceDoc: string;
  passage: string;
  status: "Pending" | "Approved" | "Overridden" | "Rejected";
  rationale?: string;
}

export interface AuditTrailEntry {
  id: string;
  timestamp: string;
  actor: string;
  target: string;
  action: string;
  rationale: string;
}

export const REGIONS = ["North America", "Europe", "APAC Developed", "EM / RoW"] as const;

export const GICS_SECTORS = [
  "Industrials",
  "Utilities",
  "Energy",
  "Materials",
  "Information Technology",
  "Financials",
  "Health Care",
  "Consumer Staples",
] as const;

export const STANDARDIZED_FIELDS: Array<{ key: string; label: string; unit: string; defaultVal: number }> = [
  { key: "revenue_m", label: "Revenue ($M)", unit: "$M", defaultVal: 100 },
  { key: "capex_m", label: "CapEx ($M)", unit: "$M", defaultVal: 25 },
  { key: "rd_intensity_pct", label: "R&D Intensity (%)", unit: "%", defaultVal: 2 },
  { key: "green_rev_pct", label: "Green Revenue Share (%)", unit: "%", defaultVal: 10 },
  { key: "capex_rev_pct", label: "CapEx / Revenue (%)", unit: "%", defaultVal: 8 },
  { key: "ebitda_margin_pct", label: "EBITDA Margin (%)", unit: "%", defaultVal: 10 },
  { key: "net_debt_ebitda", label: "Net Debt / EBITDA", unit: "x", defaultVal: 4 },
  { key: "scope12_intensity", label: "Scope 1+2 Intensity", unit: "tCO2e/$M", defaultVal: 250 },
  { key: "eu_tax_aligned_pct", label: "EU Taxonomy Aligned (%)", unit: "%", defaultVal: 15 },
  { key: "patents_5y", label: "Theme Patents (5Y)", unit: "count", defaultVal: 3 },
];

export const SCHEMA_DATA_TYPES = ["percentage", "currency_m", "number", "string", "boolean", "enum", "date"] as const;

export const STD_FIELD_GROUPS: Array<{ id: SchemaFieldDef["group"]; label: string }> = [
  { id: "financials", label: "Financials & Revenue Attribution" },
  { id: "capex", label: "CapEx, Capacity & Order Backlog" },
  { id: "technology", label: "Technology, Role-NLI & Milestones" },
  { id: "governance", label: "Taxonomy, Compliance & BoM" },
];

export const DEFAULT_FUNNEL_PARAMS: FunnelParams = {
  k1: 40,
  k2: 8,
  tRerank: 1.5,
  tEntail: 0.65,
  passageSentences: 3,
  multilingual: true,
  crossVerify: true,
};

export const DEFAULT_STD_FIELDS: SchemaFieldDef[] = [
  { id: "sf_rev_share", group: "financials", name: "Activity Revenue Share", dataType: "percentage", unit: "%", searchQueries: "segment revenue, product line sales", enabled: true },
  { id: "sf_rev_abs", group: "financials", name: "Activity Revenue ($M)", dataType: "currency_m", unit: "$M", searchQueries: "revenue breakdown, net sales by segment", enabled: true },
  { id: "sf_rev_yoy", group: "financials", name: "Activity Revenue YoY Growth", dataType: "percentage", unit: "%", searchQueries: "year-over-year growth, organic growth", enabled: true },
  { id: "sf_gross_margin", group: "financials", name: "Segment Gross Margin", dataType: "percentage", unit: "%", searchQueries: "gross profit margin, segment EBITDA", enabled: true },
  { id: "sf_capex_share", group: "capex", name: "Activity CapEx Share", dataType: "percentage", unit: "%", searchQueries: "capital expenditure allocation, green capex", enabled: true },
  { id: "sf_capex_abs", group: "capex", name: "Activity CapEx ($M)", dataType: "currency_m", unit: "$M", searchQueries: "growth capex, facility investment", enabled: true },
  { id: "sf_backlog", group: "capex", name: "Order Backlog / Book-to-Bill", dataType: "number", unit: "x", searchQueries: "order intake, backlog, book-to-bill", enabled: true },
  { id: "sf_capacity", group: "capex", name: "Installed / Planned Capacity", dataType: "number", unit: "MW", searchQueries: "manufacturing capacity, GW, annual output", enabled: true },
  { id: "sf_role", group: "technology", name: "Value-Chain Role (Role-NLI)", dataType: "enum", unit: "role", searchQueries: "manufacturer, OEM, supplier, customer", enabled: true },
  { id: "sf_trl", group: "technology", name: "Technology Readiness / Commercial Stage", dataType: "enum", unit: "TRL", searchQueries: "commercial scale, pilot plant, FID", enabled: true },
  { id: "sf_rd_focus", group: "technology", name: "R&D & Patent Focus", dataType: "string", unit: "text", searchQueries: "R&D pipeline, next-generation stack", enabled: true },
  { id: "sf_milestone", group: "technology", name: "FID / Commissioning Target Year", dataType: "date", unit: "year", searchQueries: "final investment decision, COD, target 2028", enabled: true },
  { id: "sf_eu_tax", group: "governance", name: "EU Taxonomy Eligibility / Alignment", dataType: "percentage", unit: "%", searchQueries: "Article 8, taxonomy aligned turnover", enabled: true },
  { id: "sf_bom_mat", group: "governance", name: "Critical Material Intensity (BoM)", dataType: "number", unit: "kg/MW", searchQueries: "iridium, platinum, rare earths, bill of materials", enabled: true },
  { id: "sf_supply_risk", group: "governance", name: "Supply Chain Bottleneck Flag", dataType: "boolean", unit: "bool", searchQueries: "single-source supplier, export control", enabled: false },
  { id: "sf_mnpi_flag", group: "governance", name: "MNPI / Restricted Source Isolation", dataType: "boolean", unit: "bool", searchQueries: "confidential, broker note, private call", enabled: true },
];

export const ADDON_PRESETS: Array<{ id: string; name: string; fieldCount: number; note: string }> = [
  { id: "eu_tax_dnsh", name: "EU Taxonomy DNSH & Minimum Safeguards", fieldCount: 6, note: "Article 9 / SFDR regulatory disclosure fields." },
  { id: "crit_minerals", name: "Critical Minerals & BoM Traceability", fieldCount: 5, note: "PGM, lithium, cobalt, and rare-earth intensity per MW." },
  { id: "carbon_s123", name: "Carbon Intensity (Scope 1, 2 & 3)", fieldCount: 4, note: "GHG intensity and avoided-emissions attribution." },
  { id: "supply_conc", name: "Supply Chain Geographic Concentration", fieldCount: 4, note: "Facility country exposure and trade-tariff sensitivity." },
];

export const DEFAULT_AUTHORITY_SOURCES: AuthoritySourceItem[] = [
  {
    id: "auth_eu_tax",
    title: "EU Taxonomy Delegated Act — Manufacture of Hydrogen & Equipment",
    authority: "European Commission (Art. 9)",
    url: "https://ec.europa.eu/sustainable-finance-taxonomy",
    selected: true,
    sections: [
      {
        heading: "3.2 Manufacture of equipment for the production and use of hydrogen",
        text: "Economic activities manufacturing PEM, alkaline, and solid-oxide electrolysers and dedicated hydrogen compression/storage hardware qualify as enabling activities when lifecycle GHG savings exceed 73.4%.",
      },
      {
        heading: "3.10 Manufacture of hydrogen — Technical Screening Criteria",
        text: "Lifecycle GHG emissions of hydrogen production must be below 3 tCO2e/tH2. Grey hydrogen via unabated steam methane reforming (SMR) is explicitly out of scope.",
      },
    ],
  },
  {
    id: "auth_iea_h2",
    title: "IEA Global Hydrogen Review — Value-Chain & BoM Benchmarks",
    authority: "International Energy Agency",
    url: "https://www.iea.org/reports/global-hydrogen-review",
    selected: true,
    sections: [
      {
        heading: "Electrolyser Stack Bill of Materials (PGM Loading)",
        text: "Current PEM electrolysers require ~0.45 kg Platinum and ~0.12 kg Iridium per MW of installed capacity, creating upstream PGM refining bottlenecks at GW deployment scale.",
      },
      {
        heading: "Industrial Offtake & Ammonia Synthesis",
        text: "Refining and green ammonia synthesis account for over 65% of bankable FID offtake agreements through 2030.",
      },
    ],
  },
];

export const DEFAULT_SCOPE_ISSUERS: ScopeIssuerRow[] = [
  {
    id: "co_nel",
    name: "Nel ASA",
    ticker: "NEL.OL",
    region: "Europe",
    sector: "Industrials",
    mcapM: 940,
    revenueM: 185,
    capexM: 42,
    greenRevPct: 96,
    doc: "Nel_ASA_AR_2025.pdf",
    docClass: "Public",
    cached: true,
    exposureBucket: "Pure Play",
    revenueSharePct: 96,
    confidence: 0.94,
    matchedActivityIds: ["act_electrolyser", "act_fueling"],
    evidencePassage: "Alkaline and PEM electrolyser manufacturing generated 96% of FY2025 consolidated revenue with 1.5 GW Herøya capacity.",
    gbStage: 6,
    failed: false,
  },
  {
    id: "co_itm",
    name: "ITM Power plc",
    ticker: "ITM.L",
    region: "Europe",
    sector: "Industrials",
    mcapM: 520,
    revenueM: 38,
    capexM: 19,
    greenRevPct: 92,
    doc: "ITM_Power_FY25.pdf",
    docClass: "Public",
    cached: true,
    exposureBucket: "Pure Play",
    revenueSharePct: 92,
    confidence: 0.91,
    matchedActivityIds: ["act_electrolyser"],
    evidencePassage: "NEPTUNE V 5MW containerized PEM electrolyser units reached commercial delivery across European industrial hubs.",
    gbStage: 6,
    failed: false,
  },
  {
    id: "co_linde",
    name: "Linde plc",
    ticker: "LIN",
    region: "North America",
    sector: "Materials",
    mcapM: 218000,
    revenueM: 33000,
    capexM: 4100,
    greenRevPct: 14,
    doc: "Linde_10K_2025.pdf",
    docClass: "Public",
    cached: true,
    exposureBucket: "Leader",
    revenueSharePct: 14,
    confidence: 0.89,
    matchedActivityIds: ["act_storage", "act_offtake"],
    evidencePassage: "Operates 1,000+ km of hydrogen pipelines and committed $3.2B in clean hydrogen liquefaction and storage backlog.",
    gbStage: 6,
    failed: false,
  },
  {
    id: "co_airliq",
    name: "Air Liquide SA",
    ticker: "AI.PA",
    region: "Europe",
    sector: "Materials",
    mcapM: 98500,
    revenueM: 29400,
    capexM: 3700,
    greenRevPct: 12,
    doc: "AirLiquide_URD_2025.pdf",
    docClass: "Public",
    cached: false,
    exposureBucket: "Leader",
    revenueSharePct: 12,
    confidence: 0.87,
    matchedActivityIds: ["act_electrolyser", "act_storage"],
    evidencePassage: "Normand'Hy 200 MW electrolyser project with Siemens Energy JV reached construction milestone in Q3.",
    gbStage: 4,
    failed: false,
  },
  {
    id: "co_heraeus",
    name: "Heraeus Precious Metals",
    ticker: "HERA.DE",
    region: "Europe",
    sector: "Materials",
    mcapM: 6400,
    revenueM: 2800,
    capexM: 290,
    greenRevPct: 24,
    doc: "Heraeus_Catalyst_Brief.pdf",
    docClass: "MNPI",
    cached: false,
    exposureBucket: "Enabler",
    revenueSharePct: 24,
    confidence: 0.86,
    matchedActivityIds: ["act_pgm"],
    evidencePassage: "Proprietary low-iridium PEM anode catalyst coating cuts iridium loading by 65% per MW (restricted analyst call).",
    gbStage: 5,
    failed: false,
  },
  {
    id: "co_cummins",
    name: "Cummins Inc. (Accelera)",
    ticker: "CMI",
    region: "North America",
    sector: "Industrials",
    mcapM: 46200,
    revenueM: 34100,
    capexM: 1200,
    greenRevPct: 6,
    doc: "—",
    docClass: "Public",
    cached: false,
    exposureBucket: "Transition",
    revenueSharePct: 6,
    confidence: 0.78,
    matchedActivityIds: ["act_electrolyser", "act_fueling"],
    evidencePassage: "Accelera zero-emissions segment scaling 500 MW PEM electrolyser manufacturing in Guadalajara and Fridley.",
    gbStage: 2,
    failed: true,
  },
];

export const DEFAULT_REVIEW_QUEUE: ReviewQueueItem[] = [
  {
    id: "rq_1",
    issuerId: "co_heraeus",
    issuerName: "Heraeus Precious Metals",
    claim: "Upstream PGM Catalyst Enabler — 24% Theme-Aligned Revenue",
    extractedValue: "24% Rev · 0.12 kg Ir/MW",
    confidence: 0.86,
    sourceDoc: "Heraeus_Catalyst_Brief.pdf (MNPI)",
    passage: "Proprietary low-iridium PEM anode catalyst coating cuts iridium loading by 65% per MW across Tier-1 European electrolyser OEMs.",
    status: "Pending",
  },
  {
    id: "rq_2",
    issuerId: "co_cummins",
    issuerName: "Cummins Inc. (Accelera)",
    claim: "Transition Bucket — 6% Accelera Electrolyser Revenue Share",
    extractedValue: "6% Rev · 500 MW Capacity",
    confidence: 0.78,
    sourceDoc: "Cummins_10K_2025.pdf",
    passage: "Accelera segment booked $410M in electrolyser and fuel-cell orders; core diesel engine business remains 91% of revenue.",
    status: "Pending",
  },
];

export const GLASBOX_STAGES = [
  { id: 1, label: "Queued", detail: "Scope locked & deduplicated" },
  { id: 2, label: "Fetch", detail: "10-K / URD / PDF retrieval" },
  { id: 3, label: "Parse", detail: "Table-aware chunking" },
  { id: 4, label: "Role-NLI", detail: "Producer vs. Customer filter" },
  { id: 5, label: "Extract", detail: "Schema KPI & BoM extraction" },
  { id: 6, label: "Verify", detail: "Cross-model citation check" },
] as const;

export interface CascadeStepResult {
  id: string;
  label: string;
  removed: number;
  remaining: number;
  statusTag?: string;
}

/** Computes exact sequential reduced-universe counts after every active Step 1 pre-filter. */
export function computeSequentialCascade(args: {
  issuers: ScopeIssuerRow[];
  excludedRegions: string[];
  excludedSectors: string[];
  mcapMin: string;
  mcapMax: string;
  dataRules: StandardizedDataRule[];
  granularGraphRuleActive: boolean;
  graphReady: boolean;
  scopeOverrides: Record<string, "in" | "out">;
}): { steps: CascadeStepResult[]; inScopeIds: Set<string>; excludedReasons: Record<string, string> } {
  const {
    issuers,
    excludedRegions,
    excludedSectors,
    mcapMin,
    mcapMax,
    dataRules,
    granularGraphRuleActive,
    graphReady,
    scopeOverrides,
  } = args;

  let active = [...issuers];
  const excludedReasons: Record<string, string> = {};
  const steps: CascadeStepResult[] = [
    { id: "base", label: "Base Universe", removed: 0, remaining: active.length },
  ];

  if (excludedRegions.length > 0) {
    const before = active.length;
    active = active.filter((c) => {
      const ok = !excludedRegions.includes(c.region);
      if (!ok) excludedReasons[c.id] = `Region excluded (${c.region})`;
      return ok;
    });
    steps.push({
      id: "regions",
      label: `Regions (-${excludedRegions.length})`,
      removed: before - active.length,
      remaining: active.length,
    });
  }

  if (excludedSectors.length > 0) {
    const before = active.length;
    active = active.filter((c) => {
      const ok = !excludedSectors.includes(c.sector);
      if (!ok) excludedReasons[c.id] = `Sector excluded (${c.sector})`;
      return ok;
    });
    steps.push({
      id: "sectors",
      label: `GICS Sectors (-${excludedSectors.length})`,
      removed: before - active.length,
      remaining: active.length,
    });
  }

  const minVal = mcapMin.trim() ? Number(mcapMin) : null;
  const maxVal = mcapMax.trim() ? Number(mcapMax) : null;
  if ((minVal !== null && Number.isFinite(minVal)) || (maxVal !== null && Number.isFinite(maxVal))) {
    const before = active.length;
    active = active.filter((c) => {
      const okMin = minVal === null || !Number.isFinite(minVal) || c.mcapM >= minVal;
      const okMax = maxVal === null || !Number.isFinite(maxVal) || c.mcapM <= maxVal;
      if (!okMin || !okMax) excludedReasons[c.id] = `Market cap ($${c.mcapM}M)`;
      return okMin && okMax;
    });
    steps.push({
      id: "mcap",
      label: `Market Cap (${mcapMin || "0"}–${mcapMax || "∞"} $M)`,
      removed: before - active.length,
      remaining: active.length,
    });
  }

  for (const rule of dataRules.filter((r) => r.enabled)) {
    const before = active.length;
    active = active.filter((c) => {
      const metric =
        rule.field === "Revenue ($M)"
          ? c.revenueM
          : rule.field === "CapEx ($M)"
            ? c.capexM
            : rule.field === "Green Revenue Share (%)"
              ? c.greenRevPct
              : null;
      if (metric === null) {
        if (rule.missingPolicy === "exclude") {
          excludedReasons[c.id] = `Missing ${rule.field}`;
          return false;
        }
        return true;
      }
      const pass =
        rule.op === ">="
          ? metric >= rule.value
          : rule.op === "<="
            ? metric <= rule.value
            : rule.op === ">"
              ? metric > rule.value
              : rule.op === "<"
                ? metric < rule.value
                : metric === rule.value;
      if (!pass) excludedReasons[c.id] = `${rule.field} ${rule.op} ${rule.value}`;
      return pass;
    });
    steps.push({
      id: rule.id,
      label: `${rule.field} ${rule.op} ${rule.value}`,
      removed: before - active.length,
      remaining: active.length,
    });
  }

  if (granularGraphRuleActive) {
    const before = active.length;
    if (graphReady) {
      active = active.filter((c) => {
        const ok = c.matchedActivityIds.length > 0;
        if (!ok) excludedReasons[c.id] = "0% granular activity overlap";
        return ok;
      });
    }
    steps.push({
      id: "granular_graph",
      label: "Granular Activity vs. Graph",
      removed: before - active.length,
      remaining: active.length,
      statusTag: graphReady ? "READY" : "Pending Step 2",
    });
  }

  const inScopeIds = new Set(active.map((c) => c.id));
  for (const [cid, ov] of Object.entries(scopeOverrides)) {
    if (ov === "in") {
      inScopeIds.add(cid);
      delete excludedReasons[cid];
    } else if (ov === "out") {
      inScopeIds.delete(cid);
      excludedReasons[cid] = "Manual override (Out)";
    }
  }

  return { steps, inScopeIds, excludedReasons };
}

export function deriveSchemaStats(config: Step2SchemaConfig, approvedActivities: number) {
  const enabledStdCount = config.stdFields.filter((f) => f.enabled).length;
  const enabledCustomCount = config.customKpis.filter((k) => k.enabled).length;
  const presetFieldCount = ADDON_PRESETS.filter((p) => config.addonPresets.includes(p.id)).reduce(
    (acc, p) => acc + p.fieldCount,
    0,
  );
  const acts = Math.max(1, approvedActivities);
  return {
    enabledStdCount,
    enabledCustomCount,
    presetFieldCount,
    approvedActs: acts,
    fieldCount: enabledStdCount * acts + enabledCustomCount + presetFieldCount,
  };
}
