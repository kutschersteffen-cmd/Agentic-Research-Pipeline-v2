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
  /** False when no source of the node carries a quote; the server refuses to approve such a node. */
  hasQuote?: boolean;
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

/** How a run's `exposure_estimate` reads on screen: pure_play High, significant Medium, minor Low, none None. */
export type ExposureBucket = "High" | "Medium" | "Low" | "None";

/** One issuer of the theme's saved universe that passed the Step 1 pre-filters (Step 3). */
export interface ScopeCompany {
  id: string;
  name: string;
  region: string;
  sector: string;
  mcapM: number | null;
}

/** One Step 4 / Research step 4 row: a match of the taxonomy's latest completed run, or (no run yet) a scoped issuer. */
export interface ExposureRow {
  key: string;
  id: string;
  name: string;
  ticker: string;
  matchedActivityIds: string[];
  /** `null` until a run has matched the company. */
  bucket: ExposureBucket | null;
  revenueLabel: string;
  confidenceLabel: string;
  rationale: string;
  /** True when an audited override in the workspace changed `bucket`. */
  overridden?: boolean;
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
  status: "Pending" | "Approved" | "Overridden" | "Rejected" | "Escalated";
  /** The stored decision (`approve`, `edit`, `reject`, `escalate`), the comment and who decided; only on decided items. */
  decision?: string;
  rationale?: string;
  decidedBy?: string;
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
