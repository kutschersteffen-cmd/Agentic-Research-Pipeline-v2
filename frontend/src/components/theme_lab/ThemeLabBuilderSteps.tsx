import { useRef, useState } from "react";
import type { components } from "../../api/schema.gen";
import { PreFlightCheck } from "../PreFlightCheck";
import { GovernanceControls } from "../GovernanceControls";
import { ThemeLabFilingCell } from "./ThemeLabFilingCell";
import { ThemeLabValueChainSvg } from "./ThemeLabValueChainSvg";
import { ThemeLabSchemaPanel } from "./ThemeLabSchemaPanel";
import {
  GICS_SECTORS,
  REGIONS,
  STANDARDIZED_FIELDS,
  deriveSchemaStats,
  type ActivityScopeRule,
  type AuthoritySourceItem,
  type CustomKpiDef,
  type FunnelParams,
  type ProposalDGraphNode,
  type SchemaFieldDef,
  type ExposureBucket,
  type ExposureRow,
  type StandardizedDataRule,
  type Step2SchemaConfig,
} from "./themeLabModel";
import { schemaHref, WORKBENCH } from "../../lib/schemaAddress";
import { handoffRows } from "../../lib/themeLab";
import type { ThemeExposure, ThemeScope } from "../../lib/useThemeLabData";
import type { Taxonomy } from "../../types";

/** Step 3 looks up the stored filings of the first rows only: each lookup reads the whole document registry. */
const FILING_LOOKUPS = 50;

type UniverseSourceOption = { source_id: string; name: string; company_count: number | null };
type ThemeWorkspace = components["schemas"]["ThemeWorkspace"];

export interface ThemeLabBuilderStepsProps {
  step: 1 | 2 | 3 | 4;
  /** Step 2 shows the graph or the schema; the header\'s Next and Back move between them too. */
  step2Tab: "graph" | "schema";
  onStep2Tab: (tab: "graph" | "schema") => void;
  activeTheme: Taxonomy | null;
  workspace: ThemeWorkspace | null;
  readOnly: boolean;
  scopeLens: "activity" | "risk";
  onChangeScopeLens: (lens: "activity" | "risk") => void;
  // Step 1
  universeSources: UniverseSourceOption[];
  selectedUniverseId: string;
  onSelectUniverseId: (id: string) => void;
  excludedRegions: string[];
  onToggleRegion: (region: string) => void;
  excludedSectors: string[];
  onToggleSector: (sector: string) => void;
  mcapMin: string;
  mcapMax: string;
  onChangeMcapMin: (v: string) => void;
  onChangeMcapMax: (v: string) => void;
  dataRules: StandardizedDataRule[];
  onAddDataRule: (rule: Omit<StandardizedDataRule, "id">) => void;
  onToggleDataRule: (id: string) => void;
  onToggleDataRuleMissing: (id: string) => void;
  onRemoveDataRule: (id: string) => void;
  /** Opens the panel that lists what each filter removes. */
  onShowFilters: () => void;
  authoritySources: AuthoritySourceItem[];
  onToggleAuthority: (id: string) => void;
  onInspectAuthority: (src: AuthoritySourceItem) => void;
  onAddAuthority: (title: string, authority: string) => void;
  onUploadAuthorityPdf: (file: File) => void;
  uploadingPdf: boolean;
  onDiscoverSources: () => void;
  discovering: boolean;
  thesis: string;
  onChangeThesis: (v: string) => void;
  activityRules: ActivityScopeRule[];
  onAddActivityRule: (label: string, kind: "include" | "exclude", rationale: string) => void;
  onRemoveActivityRule: (id: string) => void;
  onInspectActivityRule: (rule: ActivityScopeRule) => void;
  // Step 2
  graphNodes: ProposalDGraphNode[];
  /** The graph's stored, not rejected links between `graphNodes` ids. */
  graphEdges: Array<{ from: string; to: string }>;
  selectedNodeId: string | null;
  onSelectNode: (node: ProposalDGraphNode) => void;
  onStartGraph: () => void;
  startingGraph: boolean;
  schemaConfig: Step2SchemaConfig;
  selectedSchemaFieldId: string | null;
  onSelectSchemaField: (id: string) => void;
  onUpdateFunnelParam: <K extends keyof FunnelParams>(key: K, value: FunnelParams[K]) => void;
  onToggleStdField: (id: string, enabled: boolean) => void;
  onToggleGroupFields: (group: SchemaFieldDef["group"], enabled: boolean) => void;
  onUpdateStdField: (id: string, key: "name" | "dataType" | "unit" | "searchQueries", value: string) => void;
  onAddCustomKpi: (kpi: Omit<CustomKpiDef, "id" | "enabled">) => void;
  onUpdateCustomKpi: (id: string, key: keyof CustomKpiDef, value: string | boolean) => void;
  onRemoveCustomKpi: (id: string) => void;
  onToggleAddonPreset: (presetId: string) => void;
  onReleaseSchema: () => void;
  /** A save is running or the workspace has not loaded: Release Schema waits, so one click sends one PUT. */
  releaseBusy: boolean;
  // Step 3 & 4
  scope: ThemeScope;
  exposure: ThemeExposure;
  exposureRows: ExposureRow[];
  /** Opens the audit tab with the override form for one Step 4 row. */
  onOverrideRow: (row: ExposureRow) => void;
  onToggleScopeOverride: (issuerId: string, currentlyIn: boolean) => void;
  onLaunchBatch: (mode: "delta" | "full") => void;
  launchingBatch: boolean;
  onInspectCitation: (title: string, passage: string) => void;
}

/** Steps 1–4 of the Proposal D Theme Builder with full prototype parity. */
export function ThemeLabBuilderSteps(props: ThemeLabBuilderStepsProps) {
  const {
    step,
    step2Tab,
    onStep2Tab,
    activeTheme,
    workspace,
    readOnly,
    scopeLens,
    onChangeScopeLens,
    universeSources,
    selectedUniverseId,
    onSelectUniverseId,
    excludedRegions,
    onToggleRegion,
    excludedSectors,
    onToggleSector,
    mcapMin,
    mcapMax,
    onChangeMcapMin,
    onChangeMcapMax,
    dataRules,
    onAddDataRule,
    onToggleDataRule,
    onToggleDataRuleMissing,
    onRemoveDataRule,
    onShowFilters,
    authoritySources,
    onToggleAuthority,
    onInspectAuthority,
    onAddAuthority,
    onUploadAuthorityPdf,
    uploadingPdf,
    onDiscoverSources,
    discovering,
    thesis,
    onChangeThesis,
    activityRules,
    onAddActivityRule,
    onRemoveActivityRule,
    onInspectActivityRule,
    graphNodes,
    graphEdges,
    selectedNodeId,
    onSelectNode,
    onStartGraph,
    startingGraph,
    onReleaseSchema,
    releaseBusy,
    schemaConfig,
    selectedSchemaFieldId,
    onSelectSchemaField,
    onUpdateFunnelParam,
    onToggleStdField,
    onToggleGroupFields,
    onUpdateStdField,
    onAddCustomKpi,
    onUpdateCustomKpi,
    onRemoveCustomKpi,
    onToggleAddonPreset,
    scope,
    exposure,
    exposureRows,
    onOverrideRow,
    onToggleScopeOverride,
    onLaunchBatch,
    launchingBatch,
    onInspectCitation,
  } = props;

  // Step 1 local form states
  const pdfInputRef = useRef<HTMLInputElement | null>(null);
  const [newRuleField, setNewRuleField] = useState(STANDARDIZED_FIELDS[0].label);
  const [newRuleOp, setNewRuleOp] = useState<StandardizedDataRule["op"]>(">=");
  const [newRuleVal, setNewRuleVal] = useState("100");
  const [addAuthOpen, setAddAuthOpen] = useState(false);
  const [newAuthTitle, setNewAuthTitle] = useState("");
  const [newAuthOrg, setNewAuthOrg] = useState("EU Commission");
  const [newActLabel, setNewActLabel] = useState("");
  const [newActKind, setNewActKind] = useState<"include" | "exclude">("include");
  const [newActRationale, setNewActRationale] = useState("");

  // Step 2 local states
  const [graphCompanyMode, setGraphCompanyMode] = useState<"all" | "selected" | "off">("selected");
  const [graphDirection, setGraphDirection] = useState<"Upstream" | "Both" | "Downstream">("Both");
  const [graphStatusFilter, setGraphStatusFilter] = useState<"All" | "Approved" | "Proposed">("All");
  const [expandedNodeIds, setExpandedNodeIds] = useState<Set<string>>(() => new Set());

  // Step 4 local states
  const [step4View, setStep4View] = useState<"table" | "graph">("table");
  const [bucketFilter, setBucketFilter] = useState<"All" | ExposureBucket>("All");
  const [expandedCompanyIds, setExpandedCompanyIds] = useState<Set<string>>(() => new Set());

  function toggleExpandNode(id: string) {
    setExpandedNodeIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  function toggleExpandCompany(id: string) {
    setExpandedCompanyIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  if (step === 1) {
    const includeRules = activityRules.filter((r) => r.kind === "include");
    const excludeRules = activityRules.filter((r) => r.kind === "exclude");

    return (
      <div>
        {/* 1A: Theme Scope, Universe & Pre-Filters */}
        <section className="tl-pd-sec" aria-label="Theme Scope, Universe and Pre-Filters">
          <div className="tl-pd-sec-head">
            <div>
              <h3>Theme scope, universe &amp; pre-filters</h3>
              <p className="tl-pd-sec-sub">
                Pick the list of companies to start from. All regions and sectors are included; click one to leave it out.
              </p>
            </div>
            <div className="tl-pd-seg" role="tablist" aria-label="Scope lens" title="What a run looks for in the filings: Activity finds how much business a company does in the theme, Risk finds the risks it names.">
              <button
                type="button"
                role="tab"
                aria-selected={scopeLens === "activity"}
                className={scopeLens === "activity" ? "on" : ""}
                onClick={() => onChangeScopeLens("activity")}
              >
                Activity
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={scopeLens === "risk"}
                className={scopeLens === "risk" ? "on" : ""}
                onClick={() => onChangeScopeLens("risk")}
              >
                Risk
              </button>
            </div>
          </div>

          <div>
            <label className="tl-pd-field-col">
              <span className="tl-pd-field-label">Base Index / Portfolio</span>
              <select
                aria-label="Base Index or Portfolio"
                className="tl-pd-select"
                value={selectedUniverseId}
                disabled={readOnly}
                onChange={(e) => onSelectUniverseId(e.target.value)}
              >
                <option value="">Select stored index, portfolio, or saved universe…</option>
                {universeSources.map((u) => (
                  <option key={u.source_id} value={u.source_id}>
                    {u.company_count == null ? u.name : `${u.name} (${u.company_count} issuers)`}
                  </option>
                ))}
              </select>
            </label>
          </div>

          <div className="tl-pd-2col">
            <div>
              <div className="tl-pd-field-label" style={{ marginBottom: 6 }}>
                Regions
              </div>
              <div className="tl-pd-excl-grid">
                {REGIONS.map((reg) => {
                  const isExcluded = excludedRegions.includes(reg);
                  return (
                    <button
                      key={reg}
                      type="button"
                      className={`tl-pd-excl${isExcluded ? " excluded" : ""}`}
                      aria-pressed={isExcluded}
                      disabled={readOnly}
                      onClick={() => onToggleRegion(reg)}
                    >
                      {reg}
                    </button>
                  );
                })}
              </div>
            </div>

            <div>
              <div className="tl-pd-field-label" style={{ marginBottom: 6 }}>
                GICS Sectors
              </div>
              <div className="tl-pd-excl-grid">
                {GICS_SECTORS.map((sec) => {
                  const isExcluded = excludedSectors.includes(sec);
                  return (
                    <button
                      key={sec}
                      type="button"
                      className={`tl-pd-excl${isExcluded ? " excluded" : ""}`}
                      aria-pressed={isExcluded}
                      disabled={readOnly}
                      onClick={() => onToggleSector(sec)}
                    >
                      {sec}
                    </button>
                  );
                })}
              </div>
            </div>
          </div>

          <div className="tl-pd-2col">
            <div>
              <div className="tl-pd-field-label" style={{ marginBottom: 6 }}>
                Market cap in USD billion (optional)
              </div>
              <div className="tl-pd-mcap">
                <McapInput label="Market cap from (USD bn)" placeholder="From, e.g. 0.5" valueM={mcapMin} disabled={readOnly} onChangeM={onChangeMcapMin} />
                <span className="muted">to</span>
                <McapInput label="Market cap to (USD bn)" placeholder="To, e.g. 250" valueM={mcapMax} disabled={readOnly} onChangeM={onChangeMcapMax} />
              </div>
            </div>
            <div>
              <div className="tl-pd-field-label" style={{ marginBottom: 6 }}>
                Companies left after the filters
              </div>
              <div className="tl-pd-row">
                <span>
                  {scope.status === "ready"
                    ? `${scope.inScopeIds.size} of ${scope.baseCount}`
                    : scope.status === "no-universe"
                      ? "Pick an index or portfolio first"
                      : scope.status === "error"
                        ? "Could not be loaded"
                        : "Loading…"}
                </span>
                <button type="button" className="tl-pd-btn" onClick={onShowFilters}>
                  Show each filter
                </button>
              </div>
            </div>
          </div>

          {/* Standardized Company Data Rules */}
          <div>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 6 }}>
              <span className="tl-pd-field-label">Filter by company figures (optional)</span>
              <span className="muted" style={{ fontSize: 11.5 }}>
                {dataRules.filter((r) => r.enabled).length} active
              </span>
            </div>

            <p className="tl-pd-sec-sub" style={{ margin: "0 0 8px" }}>
              Keep only companies whose stored figures meet a rule, for example Revenue ≥ 100. For each rule you decide whether a company without that figure stays.
            </p>
            <div style={{ display: "flex", flexDirection: "column", gap: 6, marginBottom: dataRules.length > 0 ? 8 : 0 }}>
              {dataRules.map((r) => (
                <div
                  key={r.id}
                  className="tl-pd-card"
                  style={{
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "center",
                    gap: 8,
                    padding: "6px 10px",
                    opacity: r.enabled ? 1 : 0.55,
                  }}
                >
                  <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                    <input
                      type="checkbox"
                      aria-label={`Enable rule ${r.field}`}
                      checked={r.enabled}
                      disabled={readOnly}
                      onChange={() => onToggleDataRule(r.id)}
                    />
                    <span style={{ fontSize: 12 }}>
                      {r.field} <strong>{r.op}</strong> {r.value} {r.unit}
                    </span>
                  </div>
                  <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                    <button
                      type="button"
                      className="tl-pd-btn"
                      disabled={readOnly}
                      onClick={() => onToggleDataRuleMissing(r.id)}
                    >
                      {r.missingPolicy === "keep" ? "Keep if missing" : "Exclude if missing"}
                    </button>
                    <button
                      type="button"
                      className="tl-pd-btn"
                      aria-label={`Remove rule ${r.field}`}
                      disabled={readOnly}
                      onClick={() => onRemoveDataRule(r.id)}
                    >
                      ×
                    </button>
                  </div>
                </div>
              ))}
            </div>

            <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
              <select
                aria-label="Standardized field"
                className="tl-pd-select"
                style={{ flex: 1, minWidth: 160 }}
                value={newRuleField}
                disabled={readOnly}
                onChange={(e) => setNewRuleField(e.target.value)}
              >
                {STANDARDIZED_FIELDS.map((f) => (
                  <option key={f.key} value={f.label}>
                    {f.label}
                  </option>
                ))}
              </select>
              <select
                aria-label="Rule operator"
                className="tl-pd-select"
                style={{ width: 64 }}
                value={newRuleOp}
                disabled={readOnly}
                onChange={(e) => setNewRuleOp(e.target.value as StandardizedDataRule["op"])}
              >
                {(">=" + "," + "<=" + "," + ">" + "," + "<" + "," + "=").split(",").map((op) => (
                  <option key={op} value={op}>
                    {op}
                  </option>
                ))}
              </select>
              <input
                aria-label="Rule value"
                className="tl-pd-input"
                style={{ width: 76 }}
                value={newRuleVal}
                disabled={readOnly}
                onChange={(e) => setNewRuleVal(e.target.value)}
              />
              <button
                type="button"
                className="tl-pd-btn"
                disabled={readOnly}
                onClick={() => {
                  const num = Number(newRuleVal);
                  if (!Number.isFinite(num)) return;
                  const meta = STANDARDIZED_FIELDS.find((f) => f.label === newRuleField);
                  onAddDataRule({
                    field: newRuleField,
                    op: newRuleOp,
                    value: num,
                    unit: meta?.unit ?? "",
                    enabled: true,
                    missingPolicy: "keep",
                  });
                }}
              >
                + Add rule
              </button>
            </div>
          </div>
        </section>

        {/* 1B: Definition & Investment Thesis */}
        <section className="tl-pd-sec" aria-label="Definition and Investment Thesis">
          <div className="tl-pd-sec-head">
            <div>
              <h3>Definition &amp; investment thesis</h3>
              <p className="tl-pd-sec-sub">
                First describe the theme in a few sentences, then list the documents your definition is based on. Both are kept with the theme for reference; a run does not read them.
              </p>
            </div>
          </div>

          <label className="tl-pd-field-col">
            <span className="tl-pd-field-label">Thesis &amp; Scope Description</span>
            <textarea
              aria-label="Thesis and Scope Description"
              className="tl-pd-textarea"
              placeholder="Define the investable scope, value-chain boundaries, and key exclusions…"
              value={thesis}
              disabled={readOnly}
              onChange={(e) => onChangeThesis(e.target.value)}
            />
          </label>

          <div>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 6 }}>
              <span className="tl-pd-field-label">Authoritative Sources</span>
              <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                <input
                  ref={pdfInputRef}
                  type="file"
                  aria-label="Upload authority PDF"
                  accept=".pdf,.txt,.md"
                  style={{ display: "none" }}
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) onUploadAuthorityPdf(f);
                    e.target.value = "";
                  }}
                />
                <button
                  type="button"
                  className="tl-pd-btn"
                  disabled={readOnly || uploadingPdf}
                  onClick={() => pdfInputRef.current?.click()}
                >
                  {uploadingPdf ? "Uploading…" : "Upload PDF"}
                </button>
                <button
                  type="button"
                  className="tl-pd-btn"
                  disabled={readOnly}
                  onClick={() => setAddAuthOpen((v) => !v)}
                >
                  + Add Source
                </button>
                <button
                  type="button"
                  className="tl-pd-btn"
                  disabled={readOnly || discovering}
                  onClick={onDiscoverSources}
                >
                  {discovering ? "Discovering…" : "✦ Discover Sources"}
                </button>
              </div>
            </div>

            {addAuthOpen && (
              <div style={{ display: "flex", gap: 6, marginBottom: 8 }}>
                <input
                  aria-label="Custom authority title"
                  className="tl-pd-input"
                  style={{ flex: 2 }}
                  placeholder="Document or standard title…"
                  value={newAuthTitle}
                  onChange={(e) => setNewAuthTitle(e.target.value)}
                />
                <input
                  aria-label="Authority issuer"
                  className="tl-pd-input"
                  style={{ flex: 1 }}
                  placeholder="Authority"
                  value={newAuthOrg}
                  onChange={(e) => setNewAuthOrg(e.target.value)}
                />
                <button
                  type="button"
                  className="tl-pd-btn pri"
                  onClick={() => {
                    if (!newAuthTitle.trim()) return;
                    onAddAuthority(newAuthTitle.trim(), newAuthOrg.trim() || "Custom");
                    setNewAuthTitle("");
                    setAddAuthOpen(false);
                  }}
                >
                  Add
                </button>
              </div>
            )}

            {authoritySources.length === 0 && <p className="muted" style={{ margin: 0 }}>No sources yet. Upload a PDF, add a title by hand, or let ARP search for official documents.</p>}
            <div className="tl-pd-scroll-box" hidden={authoritySources.length === 0}>
              {authoritySources.map((src) => (
                <div
                  key={src.id}
                  style={{
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    gap: 8,
                    padding: "6px 8px",
                    borderBottom: "1px solid var(--arp-line)",
                    cursor: "pointer",
                  }}
                  onClick={() => onInspectAuthority(src)}
                >
                  <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                    <input
                      type="checkbox"
                      aria-label={`Select authority ${src.title}`}
                      checked={src.selected}
                      disabled={readOnly}
                      onClick={(e) => e.stopPropagation()}
                      onChange={() => onToggleAuthority(src.id)}
                    />
                    <div>
                      <div style={{ fontSize: 12.5, fontWeight: 500 }}>{src.title}</div>
                      <div className="muted" style={{ fontSize: 11 }}>
                        {src.authority} · Click to read in Right Panel
                      </div>
                    </div>
                  </div>
                  <span className="tl-pd-pill">Inspect</span>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* 1C: Inclusion & Exclusion of Activities */}
        <section className="tl-pd-sec" style={{ borderBottom: "none" }} aria-label="Inclusion and Exclusion of Activities">
          <div className="tl-pd-sec-head">
            <div>
              <h3>Inclusion &amp; exclusion of activities</h3>
              <p className="tl-pd-sec-sub">
                Write down what counts as this theme and what doesn't, one activity at a time: choose In-Scope or Out-of-Scope, type the activity, add it. A Risk run searches the filings for the in-scope words; an Activity run uses the activities of the ratified theme.
              </p>
            </div>
          </div>

          <div style={{ display: "flex", gap: 6, marginBottom: 10, flexWrap: "wrap" }}>
            <select
              aria-label="Activity rule kind"
              className="tl-pd-select"
              style={{ width: 126 }}
              value={newActKind}
              disabled={readOnly}
              onChange={(e) => setNewActKind(e.target.value as "include" | "exclude")}
            >
              <option value="include">In-Scope (+)</option>
              <option value="exclude">Out-of-Scope (−)</option>
            </select>
            <input
              aria-label="Activity rule label"
              className="tl-pd-input"
              style={{ flex: 1, minWidth: 160 }}
              placeholder="Activity keyword or rule (e.g. PEM Electrolysers)…"
              value={newActLabel}
              disabled={readOnly}
              onChange={(e) => setNewActLabel(e.target.value)}
            />
            <input
              aria-label="Activity rule rationale"
              className="tl-pd-input"
              style={{ flex: 1, minWidth: 140 }}
              placeholder="Short rationale (optional)…"
              value={newActRationale}
              disabled={readOnly}
              onChange={(e) => setNewActRationale(e.target.value)}
            />
            <button
              type="button"
              className="tl-pd-btn"
              disabled={readOnly}
              onClick={() => {
                if (!newActLabel.trim()) return;
                onAddActivityRule(
                  newActLabel.trim(),
                  newActKind,
                  newActRationale.trim() || "Analyst scope rule defined in Define & Pre-Screen.",
                );
                setNewActLabel("");
                setNewActRationale("");
              }}
            >
              + Add Activity
            </button>
          </div>

          <div className="tl-pd-2col">
            <div>
              <div className="tl-pd-field-label" style={{ marginBottom: 6 }}>
                In-Scope / Inclusion ({includeRules.length})
              </div>
              <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
                {includeRules.map((r) => (
                  <div key={r.id} className="tl-pd-chip">
                    <button
                      type="button"
                      style={{ background: "none", border: "none", padding: 0, cursor: "pointer", font: "inherit" }}
                      onClick={() => onInspectActivityRule(r)}
                    >
                      {r.label}
                    </button>
                    {!readOnly && (
                      <button
                        type="button"
                        aria-label={`Remove ${r.label}`}
                        style={{ background: "none", border: "none", padding: "0 2px", cursor: "pointer" }}
                        onClick={() => onRemoveActivityRule(r.id)}
                      >
                        ×
                      </button>
                    )}
                  </div>
                ))}
              </div>
            </div>

            <div>
              <div className="tl-pd-field-label" style={{ marginBottom: 6 }}>
                Out-of-Scope / Exclusion ({excludeRules.length})
              </div>
              <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
                {excludeRules.map((r) => (
                  <div key={r.id} className="tl-pd-chip excluded">
                    <button
                      type="button"
                      style={{ background: "none", border: "none", padding: 0, cursor: "pointer", font: "inherit" }}
                      onClick={() => onInspectActivityRule(r)}
                    >
                      {r.label}
                    </button>
                    {!readOnly && (
                      <button
                        type="button"
                        aria-label={`Remove ${r.label}`}
                        style={{ background: "none", border: "none", padding: "0 2px", cursor: "pointer" }}
                        onClick={() => onRemoveActivityRule(r.id)}
                      >
                        ×
                      </button>
                    )}
                  </div>
                ))}
              </div>
            </div>
          </div>
        </section>
      </div>
    );
  }

  if (step === 2) {
    const approvedCount = graphNodes.filter((n) => !n.status || n.status === "Approved").length;
    const schemaStats = deriveSchemaStats(schemaConfig, approvedCount || 3);

    return (
      <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
        <div
          style={{
            display: "flex",
            flexDirection: "column",
            gap: 8,
            paddingBottom: 10,
            borderBottom: "1px solid var(--arp-line)",
          }}
        >
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <div className="tl-pd-seg" role="tablist" aria-label="Step 2 view">
                <button
                  type="button"
                  role="tab"
                  aria-selected={step2Tab === "graph"}
                  className={step2Tab === "graph" ? "on" : ""}
                  onClick={() => onStep2Tab("graph")}
                >
                  Graph ({graphNodes.length} nodes)
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={step2Tab === "schema"}
                  className={step2Tab === "schema" ? "on" : ""}
                  onClick={() => onStep2Tab("schema")}
                >
                  Schema ({schemaStats.fieldCount} fields)
                </button>
              </div>
              <span className={`tl-pd-pill ${schemaConfig.status === "Released" ? "ok" : "warn"}`}>
                Schema: {schemaConfig.status}
              </span>
            </div>

            <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
              {step2Tab === "graph" ? (
                <>
                  {graphNodes.length === 0 && (
                    <button type="button" className="tl-pd-btn pri" disabled={readOnly || startingGraph || !activeTheme} onClick={onStartGraph}>
                      {startingGraph ? "Starting…" : "Start graph"}
                    </button>
                  )}
                  {activeTheme && (
                    <a
                      href={`#/taxonomy/graph/${encodeURIComponent(activeTheme.taxonomy_id)}/${activeTheme.version}`}
                      className="tl-pd-btn"
                    >
                      Advanced Graph &amp; NACE Coder
                    </a>
                  )}
                </>
              ) : (
                <>
                  {schemaConfig.status !== "Released" && (
                    <button type="button" className="tl-pd-btn pri" disabled={readOnly || releaseBusy} onClick={onReleaseSchema}>
                      Release Schema
                    </button>
                  )}
                  <a
                    href={activeTheme?.status === "ratified" ? schemaHref(`sch_${activeTheme.taxonomy_id}_v${activeTheme.version}`) : `#${WORKBENCH}`}
                    className="tl-pd-btn"
                  >
                    Open in Schema Workbench
                  </a>
                </>
              )}
            </div>
          </div>

          {step2Tab === "schema" && (
            <p className="muted" style={{ margin: 0, fontSize: 11.5 }}>
              This list is your working copy. A run reads the theme's own schema, which ARP generates from the ratified activities; the approved boxes of the Theme Graph can add their search words to it. You read, change and release that one in Design Studio: use Open in Schema Workbench.
            </p>
          )}

          {step2Tab === "graph" && (
            <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
              <span className="muted">Companies</span>
              <div className="tl-pd-seg" aria-label="Connected issuers mode">
                {(["all", "selected", "off"] as const).map((m) => (
                  <button
                    key={m}
                    type="button"
                    className={graphCompanyMode === m ? "on" : ""}
                    onClick={() => setGraphCompanyMode(m)}
                  >
                    {m === "all" ? "On every box" : m === "selected" ? "On the selected box" : "Hidden"}
                  </button>
                ))}
              </div>
              <span className="muted">Links</span>
              <div className="tl-pd-seg" aria-label="Direction filter">
                {(["Upstream", "Both", "Downstream"] as const).map((d) => (
                  <button
                    key={d}
                    type="button"
                    className={graphDirection === d ? "on" : ""}
                    onClick={() => setGraphDirection(d)}
                  >
                    {d === "Upstream" ? "Inputs" : d === "Downstream" ? "Uses" : "Both"}
                  </button>
                ))}
              </div>
              <span className="muted">Status</span>
              <div className="tl-pd-seg" aria-label="Status filter">
                {(["All", "Approved", "Proposed"] as const).map((s) => (
                  <button
                    key={s}
                    type="button"
                    className={graphStatusFilter === s ? "on" : ""}
                    onClick={() => setGraphStatusFilter(s)}
                  >
                    {s}
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>

        {step2Tab === "graph" && graphNodes.length === 0 ? (
          <div className="tl-pd-card muted">No graph yet. Start graph creates it with the theme as its first box; you then add and approve the others in Advanced Graph.</div>
        ) : step2Tab === "graph" ? (
          <ThemeLabValueChainSvg
            nodes={graphNodes}
            edges={graphEdges}
            companies={exposureRows}
            selectedNodeId={selectedNodeId}
            onSelectNode={onSelectNode}
            companyMode={graphCompanyMode}
            direction={graphDirection}
            statusFilter={graphStatusFilter}
            expandedNodeIds={expandedNodeIds}
            onToggleExpandNode={toggleExpandNode}
            onSelectCompany={(co) => onInspectCitation(co.name, co.rationale)}
          />
        ) : (
          <ThemeLabSchemaPanel
            config={schemaConfig}
            approvedActivities={approvedCount || 3}
            readOnly={readOnly}
            selectedFieldId={selectedSchemaFieldId}
            onSelectField={onSelectSchemaField}
            onUpdateFunnelParam={onUpdateFunnelParam}
            onToggleStdField={onToggleStdField}
            onToggleGroupFields={onToggleGroupFields}
            onUpdateStdField={onUpdateStdField}
            onAddCustomKpi={onAddCustomKpi}
            onUpdateCustomKpi={onUpdateCustomKpi}
            onRemoveCustomKpi={onRemoveCustomKpi}
            onToggleAddonPreset={onToggleAddonPreset}
          />
        )}
      </div>
    );
  }

  if (step === 3) {
    const inScopeList = scope.rows.filter((c) => scope.inScopeIds.has(c.id));
    const impact = scope.summary;
    const netNew = impact && scope.preflightCurrent ? ` (${impact.entering_funnel})` : "";

    return (
      <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
        <div className="tl-pd-sec-head">
          <div>
            <h3>Companies in this theme</h3>
            <p className="tl-pd-sec-sub">
              Run Delta Only reads the companies without a stored result. Run Full Re-Extract reads all of them again.
            </p>
          </div>
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            <button
              type="button"
              className="tl-pd-btn pri"
              disabled={readOnly || launchingBatch}
              onClick={() => onLaunchBatch("delta")}
            >
              {launchingBatch
                ? "Launching…"
                : scopeLens === "risk"
                  ? `Run Risk Analysis${netNew}`
                  : `Run Delta Only${netNew}`}
            </button>
            <button
              type="button"
              className="tl-pd-btn"
              disabled={readOnly || launchingBatch}
              onClick={() => onLaunchBatch("full")}
            >
              Run Full Re-Extract
            </button>
          </div>
        </div>

        {scope.status === "no-universe" && <p className="muted">Pick a base index or portfolio in Define &amp; Pre-Screen to list its issuers.</p>}
        {scope.status === "loading" && <p className="muted">Loading issuers…</p>}
        {scope.status === "error" && <p role="alert">Could not load the issuers: {scope.error}</p>}

        {impact && !scope.preflightCurrent && <p className="muted">Save Draft to update the pre-flight counts.</p>}
        {impact && scope.preflightCurrent && (
          <div className="tl-pd-impact" aria-label="Pre-flight impact">
            <div className="tl-pd-impact-cell" data-metric="total_companies">
              <div className="lbl">All companies</div>
              <div className="val">{impact.total_companies}</div>
            </div>
            <div className="tl-pd-impact-cell" data-metric="excluded_pre_funnel">
              <div className="lbl">Filtered out</div>
              <div className="val">{impact.excluded_pre_funnel}</div>
            </div>
            <div className="tl-pd-impact-cell" data-metric="db_reused">
              <div className="lbl">Already have a result</div>
              <div className="val">{impact.db_reused}</div>
            </div>
            <div className="tl-pd-impact-cell" data-metric="entering_funnel">
              <div className="lbl">To be read</div>
              <div className="val">{impact.entering_funnel}</div>
            </div>
          </div>
        )}

        <div className="scroll-box">
          <table className="tl-pd-table" aria-label="Issuer Scope and Filings">
            <thead>
              <tr>
                <th>Issuer</th>
                <th>Region / Sector</th>
                <th>Scope</th>
                <th>Filing Document</th>
              </tr>
            </thead>
            <tbody>
              {scope.rows.map((co, index) => {
                const isIn = scope.inScopeIds.has(co.id);
                return (
                  <tr key={co.id} data-company-id={co.id} style={{ opacity: isIn ? 1 : 0.6 }}>
                    <td>
                      <div style={{ fontWeight: 600 }}>{co.name}</div>
                      <div className="muted" style={{ fontSize: 11 }}>
                        {co.id}
                        {co.mcapM != null ? ` · $${co.mcapM.toLocaleString()}M` : ""}
                      </div>
                    </td>
                    <td>
                      <div>{co.region}</div>
                      <div className="muted" style={{ fontSize: 11 }}>{co.sector}</div>
                    </td>
                    <td>
                      <button
                        type="button"
                        className="tl-pd-btn"
                        disabled={readOnly}
                        onClick={() => onToggleScopeOverride(co.id, isIn)}
                      >
                        {isIn ? "In Scope" : `Out (${scope.excludedReasons[co.id] || "Manual"})`}
                      </button>
                    </td>
                    <td>
                      <ThemeLabFilingCell companyId={co.id} name={co.name} readOnly={readOnly} lookUp={index < FILING_LOOKUPS} />
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>

        {activeTheme && (
          <PreFlightCheck
            taxonomyId={activeTheme.taxonomy_id}
            activityCount={graphNodes.length}
            companies={inScopeList.map((c) => ({ company_id: c.id, name: c.name }))}
          />
        )}
      </div>
    );
  }

  // Step 4: Analytics & Ratify
  const buckets = ["All", "High", "Medium", "Low", "None"] as const;
  const visibleRows = exposureRows.filter((co) => bucketFilter === "All" || co.bucket === bucketFilter);

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      {exposure.status === "error" && <p role="alert">Could not load the run: {exposure.error}</p>}
      {exposure.failedCount > 0 && <p role="status">{exposure.failedCount} failed in this run</p>}
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          flexWrap: "wrap",
          gap: 8,
        }}
      >
        <div className="tl-pd-seg" role="tablist" aria-label="Step 4 view">
          <button
            type="button"
            role="tab"
            aria-selected={step4View === "table"}
            className={step4View === "table" ? "on" : ""}
            onClick={() => setStep4View("table")}
          >
            Table ({visibleRows.length})
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={step4View === "graph"}
            className={step4View === "graph" ? "on" : ""}
            onClick={() => setStep4View("graph")}
          >
            Value-Chain Graph
          </button>
        </div>

        <div style={{ display: "flex", gap: 4, flexWrap: "wrap" }}>
          {buckets.map((b) => (
            <button
              key={b}
              type="button"
              className={`tl-pd-btn${bucketFilter === b ? " pri" : ""}`}
              onClick={() => setBucketFilter(b)}
            >
              {b}
            </button>
          ))}
        </div>
      </div>

      {step4View === "table" ? (
        <div className="scroll-box">
        <table className="tl-pd-table" aria-label="Analytics Exposure Table">
          <thead>
            <tr>
              <th>Issuer</th>
              <th>Bucket</th>
              <th>Rev Share</th>
              <th>Confidence</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {visibleRows.map((co) => {
              const expanded = expandedCompanyIds.has(co.key);
              return [
                <tr key={co.key} data-company-id={co.id} data-bucket={co.bucket ?? ""}>
                  <td>
                    <button
                      type="button"
                      style={{
                        background: "none",
                        border: "none",
                        padding: 0,
                        fontSize: 12.5,
                        fontWeight: 600,
                        textAlign: "left",
                        cursor: "pointer",
                        color: "var(--arp-ink)",
                      }}
                      onClick={() => toggleExpandCompany(co.key)}
                    >
                      {expanded ? "▾ " : "▸ "}
                      {co.name}
                    </button>
                  </td>
                  <td>
                    <span className="tl-pd-pill">{co.bucket ? `${co.bucket}${co.overridden ? " (overridden)" : ""}` : "—"}</span>
                  </td>
                  <td style={{ fontVariantNumeric: "tabular-nums" }}>{co.revenueLabel}</td>
                  <td style={{ fontVariantNumeric: "tabular-nums" }}>{co.confidenceLabel}</td>
                  <td>
                    <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                      <button
                        type="button"
                        className="tl-pd-btn"
                        disabled={!co.rationale}
                        onClick={() => onInspectCitation(co.name, co.rationale)}
                      >
                        Source
                      </button>
                      <button
                        type="button"
                        className="tl-pd-btn"
                        disabled={readOnly || !co.bucket}
                        title={co.bucket ? undefined : "No run has assessed this issuer yet."}
                        onClick={() => onOverrideRow(co)}
                      >
                        Override
                      </button>
                    </div>
                  </td>
                </tr>,
                expanded ? (
                  <tr key={`${co.key}-exp`} style={{ background: "var(--arp-band)" }}>
                    <td colSpan={5} style={{ fontSize: 12, padding: "8px 12px" }}>
                      <strong>Rationale:</strong> {co.rationale || "No run has assessed this issuer yet."}
                    </td>
                  </tr>
                ) : null,
              ];
            })}
          </tbody>
        </table>
        </div>
      ) : (
        <ThemeLabValueChainSvg
          nodes={graphNodes}
          edges={graphEdges}
          companies={visibleRows}
          selectedNodeId={selectedNodeId}
          onSelectNode={onSelectNode}
          companyMode="all"
          direction="Both"
          statusFilter="All"
          expandedNodeIds={expandedNodeIds}
          onToggleExpandNode={toggleExpandNode}
          onSelectCompany={(co) => onInspectCitation(co.name, co.rationale)}
        />
      )}

      {activeTheme && workspace && (
        <GovernanceControls
          key={workspace.version}
          themeRatified={activeTheme.status === "ratified"}
          taxonomyId={activeTheme.taxonomy_id}
          initialWorkspace={workspace}
          companyCount={visibleRows.length}
          exportRows={handoffRows(visibleRows).filter((r) => r.status === "verified").map((r) => ({ ...r, stale: false }))}
        />
      )}
    </div>
  );
}

/** A market cap typed in USD billion; the workspace stores USD million. */
function McapInput({ label, placeholder, valueM, disabled, onChangeM }: { label: string; placeholder: string; valueM: string; disabled: boolean; onChangeM: (valueM: string) => void }) {
  const toM = (bn: string) => (bn.trim() ? String(Number((Number(bn) * 1000).toFixed(3))) : "");
  const toBn = (m: string) => (m.trim() ? String(Number(m) / 1000) : "");
  const [bn, setBn] = useState(() => toBn(valueM));
  const [shownM, setShownM] = useState(valueM);
  // The stored value changed (another theme, a reload): show it. While typing, "0.0" stays as typed.
  if (valueM !== shownM) {
    setShownM(valueM);
    if (toM(bn) !== valueM) setBn(toBn(valueM));
  }
  return (
    <input
      type="number"
      min={0}
      step="any"
      aria-label={label}
      className="tl-pd-input"
      placeholder={placeholder}
      value={bn}
      disabled={disabled}
      onChange={(e) => {
        setBn(e.target.value);
        onChangeM(toM(e.target.value));
      }}
    />
  );
}
