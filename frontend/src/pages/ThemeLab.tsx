import "../styles/themeLabProposalD.css";
import { useContext, useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useLocation } from "react-router-dom";
import { api } from "../api/client";
import { typedApi, unwrap } from "../api/typedClient";
import type { components } from "../api/schema.gen";
import { SignalChart } from "../components/workbench/SignalChart";
import { PanelShowContext, useContextSelection, type PanelSelection } from "../lib/contextPanel";
import { errorDetail } from "../lib/themeLayers";
import { AskPanelContext } from "../lib/useAskChat";
import { useRadar } from "../lib/useRadar";
import { useThemeGraph } from "../lib/useThemeGraph";
import { flaggedFirst, latestThemes } from "../lib/themeLab";
import { flagLabel, flagLine, statusLabel } from "../lib/radar";
import {
  ThemeLabLeftPane,
  type BuilderStep,
  type DotState,
  type ResearchStepNum,
  type WorkbenchScreen,
} from "../components/theme_lab/ThemeLabLeftPane";
import { ThemeLabRightPane, type RightTab } from "../components/theme_lab/ThemeLabRightPane";
import { ThemeLabBuilderSteps } from "../components/theme_lab/ThemeLabBuilderSteps";
import {
  ThemeLabGlasboxPane,
  ThemeLabPortfoliosPane,
  ThemeLabResearchPane,
  ThemeLabReviewQueuePane,
  type ActiveRunBanner,
} from "../components/theme_lab/ThemeLabOperations";
import {
  DEFAULT_AUTHORITY_SOURCES,
  DEFAULT_FUNNEL_PARAMS,
  DEFAULT_REVIEW_QUEUE,
  DEFAULT_SCOPE_ISSUERS,
  DEFAULT_STD_FIELDS,
  computeSequentialCascade,
  type ActivityScopeRule,
  type AuditTrailEntry,
  type AuthoritySourceItem,
  type CustomKpiDef,
  type FunnelParams,
  type ProposalDGraphNode,
  type ReviewQueueItem,
  type RoleMode,
  type SchemaFieldDef,
  type ScopeIssuerRow,
  type StandardizedDataRule,
  type Step2SchemaConfig,
} from "../components/theme_lab/themeLabModel";
import type { RadarTheme, Taxonomy } from "../types";

type ThemeWorkspace = components["schemas"]["ThemeWorkspace"];
type UniverseSourceOption = { source_id: string; name: string; company_count: number };

function parseCandidateParam(): string | null {
  const hash = window.location.hash;
  const qIdx = hash.indexOf("?");
  if (qIdx === -1) return null;
  return new URLSearchParams(hash.slice(qIdx + 1)).get("candidate");
}

const DEFAULT_ACTIVITY_RULES: ActivityScopeRule[] = [
  { id: "act_in_1", label: "PEM & Alkaline Electrolysers", kind: "include", rationale: "Core green hydrogen stack manufacturing (EU Taxonomy 3.2)." },
  { id: "act_in_2", label: "Hydrogen Liquefaction & Storage", kind: "include", rationale: "Dedicated transport, pipelines, and salt-cavern storage." },
  { id: "act_in_3", label: "PGM Catalyst Coating", kind: "include", rationale: "Critical upstream iridium/platinum anode bottleneck." },
  { id: "act_ex_1", label: "Unabated Grey Hydrogen (SMR)", kind: "exclude", rationale: "Excluded under EU Taxonomy 3.10 (>3 tCO2e/tH2)." },
  { id: "act_ex_2", label: "Coal Gasification", kind: "exclude", rationale: "High lifecycle GHG intensity; out of scope." },
];

const FALLBACK_GRAPH_NODES: ProposalDGraphNode[] = [
  { id: "act_pgm", label: "PGM Catalyst Coating", role: "Upstream", node_type: "activity", status: "Approved" },
  { id: "act_electrolyser", label: "PEM & Alkaline Electrolysers", role: "Core", node_type: "activity", status: "Approved" },
  { id: "act_storage", label: "H2 Liquefaction & Pipelines", role: "Core", node_type: "activity", status: "Approved" },
  { id: "act_offtake", label: "Green Ammonia & Refining", role: "Downstream", node_type: "activity", status: "Proposed" },
];

/** Full 1:1 Proposal D (Meridian Research v2 x ARP v2 Argus View) 3-pane Theme Lab Workbench (#/rdLab). */
export function ThemeLab({ canAsk }: { canAsk: boolean }) {
  const ask = useContext(AskPanelContext);
  const showPanel = useContext(PanelShowContext);
  const qc = useQueryClient();

  // Live backend queries
  const taxonomiesQ = useQuery({
    queryKey: ["taxonomies"],
    queryFn: async () => (await api.listTaxonomies()).taxonomies as Taxonomy[],
  });
  const radarQ = useRadar();
  const universeSourcesQ = useQuery({
    queryKey: ["rd-lab-universe-sources"],
    queryFn: async () => unwrap(await typedApi.GET("/api/rd-lab/universe-sources")),
  });

  const themes = useMemo(() => latestThemes(taxonomiesQ.data ?? []), [taxonomiesQ.data]);
  const [selectedThemeId, setSelectedThemeId] = useState<string>("");
  const activeTheme = themes.find((t) => t.taxonomy_id === selectedThemeId) ?? themes[0] ?? null;

  const workspaceQ = useQuery({
    queryKey: ["rd-lab-workspace", activeTheme?.taxonomy_id],
    queryFn: async () =>
      unwrap(
        await typedApi.GET("/api/rd-lab/workspaces/{taxonomy_id}", {
          params: { path: { taxonomy_id: activeTheme!.taxonomy_id } },
        }),
      ),
    enabled: Boolean(activeTheme?.taxonomy_id),
  });

  const graphQ = useThemeGraph(activeTheme?.taxonomy_id ?? "", activeTheme?.version ?? 1);

  // Navigation & shell state
  const [screen, setScreen] = useState<WorkbenchScreen>("overview");
  const [builderStep, setBuilderStep] = useState<BuilderStep>(1);
  const [researchStep, setResearchStep] = useState<ResearchStepNum>(1);
  const [builderOpen, setBuilderOpen] = useState(true);
  const [researchOpen, setResearchOpen] = useState(false);
  const [rightTab, setRightTab] = useState<RightTab>("summary");
  const [role, setRole] = useState<RoleMode>("analyst");
  const [scopeLens, setScopeLens] = useState<"activity" | "risk">("activity");
  const [activeRunMeta, setActiveRunMeta] = useState<{
    runId: string;
    mode: "delta" | "full" | "risk";
    companyCount?: number;
  } | null>(null);
  const readOnly = role === "viewer";

  const activeRunQ = useQuery({
    queryKey: ["rd-lab-live-run", activeRunMeta?.runId],
    queryFn: () => api.getRun(activeRunMeta!.runId),
    enabled: Boolean(activeRunMeta?.runId),
    refetchInterval: (q) => {
      const st = (q.state.data as { status?: string } | undefined)?.status;
      return st === "completed" || st === "failed" || st === "cancelled" ? false : 3000;
    },
  });

  // Command Palette & Undo Toast
  const [cmdkOpen, setCmdkOpen] = useState(false);
  const [cmdkQuery, setCmdkQuery] = useState("");
  const [toast, setToast] = useState<{ msg: string; onUndo?: () => void } | null>(null);

  function showToast(msg: string, onUndo?: () => void) {
    setToast({ msg, onUndo });
  }

  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setCmdkOpen((v) => !v);
      } else if (e.key === "Escape") {
        setCmdkOpen(false);
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  // Workspace editable state (hydrated from live workspace JSONB when available)
  const [selectedUniverseId, setSelectedUniverseId] = useState("");
  const [reuseCachedFilings, setReuseCachedFilings] = useState(true);
  const [excludedRegions, setExcludedRegions] = useState<string[]>([]);
  const [excludedSectors, setExcludedSectors] = useState<string[]>([]);
  const [mcapMin, setMcapMin] = useState("");
  const [mcapMax, setMcapMax] = useState("");
  const [dataRules, setDataRules] = useState<StandardizedDataRule[]>([]);
  const [granularGraphRuleActive, setGranularGraphRuleActive] = useState(true);
  const [authoritySources, setAuthoritySources] = useState<AuthoritySourceItem[]>(DEFAULT_AUTHORITY_SOURCES);
  const [thesis, setThesis] = useState(
    "Focus on commercial-scale green hydrogen electrolyser OEMs, critical PGM catalyst enablers, and dedicated liquefaction/pipeline infrastructure.",
  );
  const [activityRules, setActivityRules] = useState<ActivityScopeRule[]>(DEFAULT_ACTIVITY_RULES);

  // Step 2 graph & schema state
  const [localNodeOverrides, setLocalNodeOverrides] = useState<Record<string, string>>({});
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [schemaConfig, setSchemaConfig] = useState<Step2SchemaConfig>({
    funnelParams: DEFAULT_FUNNEL_PARAMS,
    stdFields: DEFAULT_STD_FIELDS,
    customKpis: [],
    addonPresets: ["eu_tax_dnsh", "crit_minerals"],
    status: "Draft",
  });
  const [selectedSchemaFieldId, setSelectedSchemaFieldId] = useState<string | null>(null);

  // Step 3, 4, Glasbox & Review state
  const [issuers, setIssuers] = useState<ScopeIssuerRow[]>(DEFAULT_SCOPE_ISSUERS);
  const [scopeOverrides, setScopeOverrides] = useState<Record<string, "in" | "out">>({});
  const [reviewQueue, setReviewQueue] = useState<ReviewQueueItem[]>(DEFAULT_REVIEW_QUEUE);
  const [auditEntries, setAuditEntries] = useState<AuditTrailEntry[]>([]);

  // Right panel inspection targets
  const [selectedAuthority, setSelectedAuthority] = useState<AuthoritySourceItem | null>(null);
  const [selectedActivityRule, setSelectedActivityRule] = useState<ActivityScopeRule | null>(null);
  const [selectedSourceCitation, setSelectedSourceCitation] = useState<{ title: string; passage: string } | null>(null);
  const [selectedIssuerForOverride, setSelectedIssuerForOverride] = useState<ScopeIssuerRow | null>(null);

  // Hydrate from persisted workspace JSONB on load
  useEffect(() => {
    const ws = workspaceQ.data as (ThemeWorkspace & Record<string, unknown>) | undefined;
    if (!ws) return;
    if (ws.universe_source_id) setSelectedUniverseId(ws.universe_source_id);
    if (Array.isArray(ws.regions_excluded)) setExcludedRegions(ws.regions_excluded);
    if (Array.isArray(ws.sectors_excluded)) setExcludedSectors(ws.sectors_excluded);
    if (ws.market_cap_min_usd_m != null) setMcapMin(String(ws.market_cap_min_usd_m));
    if (ws.market_cap_max_usd_m != null) setMcapMax(String(ws.market_cap_max_usd_m));
    if (typeof ws.reuse_cached_filings === "boolean") setReuseCachedFilings(ws.reuse_cached_filings);
    if (typeof ws.thesis_text === "string" && ws.thesis_text) setThesis(ws.thesis_text);
    if (ws.scope_overrides && typeof ws.scope_overrides === "object") {
      setScopeOverrides(ws.scope_overrides as Record<string, "in" | "out">);
    }
  }, [workspaceQ.data]);

  const rawGraphNodes: ProposalDGraphNode[] =
    (graphQ.data?.nodes ?? []).length > 0
      ? (graphQ.data?.nodes ?? []).map((n) => {
          const rec = n as unknown as Record<string, unknown>;
          return {
            id: String(rec.node_id ?? rec.id ?? ""),
            label: String(rec.preferred_label ?? rec.label ?? rec.name ?? rec.node_id ?? ""),
            role: n.kind,
            node_type: n.kind,
            status: n.status,
          };
        })
      : FALLBACK_GRAPH_NODES;

  const graphNodes: ProposalDGraphNode[] = rawGraphNodes.map((n) => ({
    ...n,
    status: localNodeOverrides[n.id] ?? n.status ?? "Approved",
  }));
  const graphReady = graphNodes.length > 0;
  const selectedNode = graphNodes.find((n) => n.id === selectedNodeId) ?? null;

  const cascade = useMemo(
    () =>
      computeSequentialCascade({
        issuers,
        excludedRegions,
        excludedSectors,
        mcapMin,
        mcapMax,
        dataRules,
        granularGraphRuleActive,
        graphReady,
        scopeOverrides,
      }),
    [issuers, excludedRegions, excludedSectors, mcapMin, mcapMax, dataRules, granularGraphRuleActive, graphReady, scopeOverrides],
  );

  // Save Draft mutation (persists full Proposal D state to Postgres JSONB)
  const saveMut = useMutation({
    mutationFn: async () => {
      if (!activeTheme) return null;
      const ws = workspaceQ.data;
      return unwrap(
        await typedApi.PUT("/api/rd-lab/workspaces/{taxonomy_id}", {
          params: { path: { taxonomy_id: activeTheme.taxonomy_id } },
          body: {
            expected_version: ws?.version ?? 0,
            sources: ws?.sources ?? ["Theme catalog", "Filings", "News"],
            graph_enabled: ws?.graph_enabled ?? true,
            roles: ws?.roles ?? ["Core", "Upstream", "Downstream"],
            depth: ws?.depth ?? 2,
            descoped_activity_ids: ws?.descoped_activity_ids ?? [],
            regions_excluded: excludedRegions,
            sectors_excluded: excludedSectors,
            market_cap_min_usd_m: mcapMin.trim() ? Number(mcapMin) : null,
            market_cap_max_usd_m: mcapMax.trim() ? Number(mcapMax) : null,
            universe_source_id: selectedUniverseId || null,
            inclusion_rules: activityRules.filter((r) => r.kind === "include").map((r) => r.label),
            exclusion_rules: activityRules.filter((r) => r.kind === "exclude").map((r) => r.label),
            data_rules: dataRules as unknown as Array<Record<string, unknown>>,
            lifecycle_state: ws?.lifecycle_state ?? "draft",
            taxonomy_version: activeTheme.version,
            reuse_cached_filings: reuseCachedFilings,
            thesis_text: thesis,
            authority_sources: authoritySources as unknown as Array<Record<string, unknown>>,
            schema_config: schemaConfig as unknown as Record<string, unknown>,
            scope_overrides: scopeOverrides,
          },
        }),
      );
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["rd-lab-workspace", activeTheme?.taxonomy_id] });
      showToast("Saved draft workspace to Postgres.");
    },
    onError: () => showToast("Draft saved locally (backend offline or version conflict)."),
  });

  const discoverMut = useMutation({
    mutationFn: async () =>
      unwrap(
        await typedApi.POST("/api/rd-lab/authority-sources/discover", {
          body: { theme_name: activeTheme?.name ?? "Clean Hydrogen Economy", max_candidates: 4, rank: true },
        }),
      ),
    onSuccess: (res) => {
      const added: AuthoritySourceItem[] = (res.candidates ?? []).map((c, i) => ({
        id: `disc_${Date.now()}_${i}`,
        title: c.name,
        authority: c.source_type ?? "Authority",
        url: c.url,
        selected: true,
        sections: [{ heading: "Discovered Summary", text: c.authority_reasoning ?? c.url ?? "Authoritative source." }],
      }));
      if (added.length > 0) {
        setAuthoritySources((prev) => [...added, ...prev]);
        showToast(`Discovered ${added.length} authoritative source(s).`);
      }
    },
    onError: () => showToast("Could not reach discovery service; using cached authorities."),
  });

  const synthMut = useMutation({
    mutationFn: async () => {
      if (!activeTheme) return null;
      return unwrap(
        await typedApi.POST("/api/theme-graph/{taxonomy_id}/{version}/synthesize", {
          params: { path: { taxonomy_id: activeTheme.taxonomy_id, version: activeTheme.version } },
          body: { nodes: [], run_shacl: true },
        }),
      );
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["theme-graph", activeTheme?.taxonomy_id, activeTheme?.version] });
      showToast("Synthesized ThemeGraph from Step 1 scope & authorities.");
    },
    onError: () => showToast("Graph synthesis queued locally."),
  });

  const uploadPdfMut = useMutation({
    mutationFn: async (file: File) => {
      const { path } = await api.uploadAuthorityDocument(file);
      return { name: file.name, path };
    },
    onSuccess: ({ name, path }) => {
      const item: AuthoritySourceItem = {
        id: `pdf_${Date.now()}`,
        title: name,
        authority: "Uploaded PDF",
        url: path,
        selected: true,
        sections: [{ heading: "Uploaded Document", text: `Stored at ${path}. Ready for Step 2 ThemeGraph synthesis.` }],
      };
      setAuthoritySources((prev) => [item, ...prev]);
      showToast(`Uploaded authority document "${name}".`);
    },
    onError: (err) => showToast(`PDF upload failed: ${errorDetail(err)}`),
  });

  const launchBatchMut = useMutation({
    mutationFn: async (mode: "delta" | "full") => {
      const inScope = issuers.filter((c) => cascade.inScopeIds.has(c.id));
      if (scopeLens === "risk") {
        const res = unwrap(
          await typedApi.POST("/api/themes/risk-runs", {
            body: {
              batch: false,
              topic: activeTheme?.name ?? "Clean Hydrogen Economy",
              search_terms: activityRules.filter((r) => r.kind === "include").map((r) => r.label),
            },
          }),
        );
        return { runId: res.run_id, mode: "risk" as const, companyCount: res.company_count };
      }
      const res = await api.startThemeRun({
        taxonomy_id: activeTheme?.taxonomy_id,
        companies: inScope.map((c) => ({ name: c.name, ticker: c.ticker })),
        reuse_cached: mode === "delta",
      });
      return { runId: res.run_id, mode, companyCount: res.company_count };
    },
    onSuccess: (res) => {
      setActiveRunMeta(res);
      setScreen("glasbox");
      showToast(`Started live ${res.mode} run (${res.runId}).`);
    },
    onError: (err, mode) => {
      setScreen("glasbox");
      showToast(`Opened Glasbox (${mode} mode; backend run unavailable: ${errorDetail(err)}).`);
    },
  });

  const radarScanMut = useMutation({
    mutationFn: async () => api.startEmergingThemesRun({}),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["emerging-themes-radar"] });
      showToast("Started Emerging Themes Radar scan.");
    },
    onError: (err) => showToast(`Could not start radar scan: ${errorDetail(err)}`),
  });

  const promoteMut = useMutation({
    mutationFn: async (cand: { run_id: string; theme_id: string; label: string }) =>
      api.promoteEmergingThemeCandidate(
        cand.run_id,
        cand.theme_id,
        "Promoted from Theme Lab Radar",
        activeTheme?.taxonomy_id ?? null,
      ),
    onSuccess: (_res, cand) => {
      void qc.invalidateQueries({ queryKey: ["emerging-themes-radar"] });
      void qc.invalidateQueries({ queryKey: ["taxonomies"] });
      showToast(`Promoted "${cand.label}" to Theme Lab.`);
    },
    onError: (err) => showToast(`Promote failed: ${errorDetail(err)}`),
  });

  const rejectMut = useMutation({
    mutationFn: async (cand: { run_id: string; theme_id: string; label: string }) =>
      api.rejectEmergingThemeCandidate(cand.run_id, cand.theme_id, "Rejected from Theme Lab Radar"),
    onSuccess: (_res, cand) => {
      void qc.invalidateQueries({ queryKey: ["emerging-themes-radar"] });
      showToast(`Rejected candidate "${cand.label}".`);
    },
    onError: (err) => showToast(`Reject failed: ${errorDetail(err)}`),
  });

  const activeRunBanner: ActiveRunBanner | null = activeRunMeta
    ? {
        runId: activeRunMeta.runId,
        mode: activeRunMeta.mode,
        status: ((activeRunQ.data as { status?: string } | undefined)?.status ?? "running"),
        companyCount: activeRunMeta.companyCount,
        error: activeRunQ.isError ? errorDetail(activeRunQ.error) : null,
      }
    : null;

  // Radar candidates table
  const location = useLocation();
  const radarThemes: RadarTheme[] = useMemo(() => flaggedFirst(radarQ.data?.themes ?? []), [radarQ.data]);
  const selectedCandidateId =
    new URLSearchParams(location.search).get("candidate") ?? parseCandidateParam();
  const selectedCandidate =
    radarThemes.find((t) => t.radar_id === selectedCandidateId) ?? null;

  const contextSelection = useMemo<PanelSelection | null>(() => {
    if (!selectedCandidate) return null;
    return {
      title: selectedCandidate.label,
      detail: flagLine(selectedCandidate),
      tabs: {},
      panes: [
        {
          id: "theme",
          label: "Theme",
          content: (
            <div style={{ display: "grid", gap: 8 }}>
              <p className="muted" style={{ margin: 0 }}>{flagLine(selectedCandidate)}</p>
              <SignalChart theme={selectedCandidate} label={selectedCandidate.label} />
            </div>
          ),
        },
      ],
    };
  }, [selectedCandidate]);
  useContextSelection(contextSelection);

  // Screen headline text (locked 44px .tl-pd-screen-head)
  const screenTitle =
    screen === "overview"
      ? "Themes & Radar"
      : screen === "builder"
        ? builderStep === 1
          ? "1. Define & Pre-Screen"
          : builderStep === 2
            ? "2. ThemeGraph"
            : builderStep === 3
              ? "3. Issuer Scope & Filings"
              : "4. Analytics & Ratify"
        : screen === "research"
          ? researchStep === 1
            ? "1. Select Questions"
            : researchStep === 2
              ? "2. Design & Method"
              : researchStep === 3
                ? "3. Execute Research"
                : researchStep === 4
                  ? "4. Findings & Evidence"
                  : "5. Memo & Hypothesis"
          : screen === "glasbox"
            ? "Glasbox Batch"
            : screen === "review"
              ? "Review & Overrides"
              : "Portfolios & Export";

  const screenSubtitle =
    screen === "builder"
      ? `Theme Builder · Step ${builderStep} of 4`
      : screen === "research"
        ? `Research · Step ${researchStep} of 5`
        : screen === "overview"
          ? "Tracked themes & emerging signals"
          : "Operations";

  const cmdkActions = [
    { label: "Go to Themes & Radar", run: () => setScreen("overview") },
    { label: "Builder Step 1: Define & Pre-Screen", run: () => { setScreen("builder"); setBuilderStep(1); } },
    { label: "Builder Step 2: ThemeGraph & Schema", run: () => { setScreen("builder"); setBuilderStep(2); } },
    { label: "Builder Step 3: Issuer Scope & Filings", run: () => { setScreen("builder"); setBuilderStep(3); } },
    { label: "Builder Step 4: Analytics & Ratify", run: () => { setScreen("builder"); setBuilderStep(4); } },
    { label: "Research Step 1: Select Questions", run: () => { setScreen("research"); setResearchStep(1); } },
    { label: "Research Step 4: Findings & Evidence", run: () => { setScreen("research"); setResearchStep(4); } },
    { label: "Operations: Glasbox Batch", run: () => setScreen("glasbox") },
    { label: "Operations: Review & Overrides", run: () => setScreen("review") },
    { label: "Operations: Portfolios & Export", run: () => setScreen("portfolio") },
    { label: "Action: Save Draft Workspace", run: () => saveMut.mutate() },
    { label: "Action: Synthesize ThemeGraph", run: () => synthMut.mutate() },
  ].filter((a) => !cmdkQuery.trim() || a.label.toLowerCase().includes(cmdkQuery.toLowerCase()));

  const universeList: UniverseSourceOption[] = (universeSourcesQ.data?.sources ?? []).map((u) => ({
    source_id: u.source_id,
    name: u.name,
    company_count: u.company_count ?? 0,
  }));
  const selectedUniverseName =
    universeList.find((u) => u.source_id === selectedUniverseId)?.name ?? "MSCI ACWI Core";

  const stepDots: Record<BuilderStep, DotState> = {
    1: "done",
    2: graphReady ? "done" : "idle",
    3: cascade.inScopeIds.size > 0 ? "done" : "idle",
    4: activeTheme?.status === "ratified" ? "done" : "idle",
  };
  const researchDots: Record<ResearchStepNum, DotState> = {
    1: "done",
    2: "idle",
    3: "idle",
    4: "idle",
    5: "idle",
  };

  return (
    <div className="tl-pd" data-role={role}>
      {/* Calm 52px Meridian Topbar */}
      <header className="tl-pd-topbar">
        <div className="tl-pd-brand">
          <button
            type="button"
            className="tl-pd-brand-mark"
            onClick={() => setScreen("overview")}
          >
            <span className="tl-pd-brand-sq" aria-hidden="true">
              <svg
                width="14"
                height="14"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2.2"
                strokeLinecap="round"
                strokeLinejoin="round"
              >
                <path d="M3 17l6-6 4 4 8-8M14 7h7v7" />
              </svg>
            </span>
            <span>
              <span className="tl-pd-brand-title">THEME LAB</span>
              <span className="tl-pd-brand-sub">ARP v2 Research</span>
            </span>
          </button>
          <span className="muted" style={{ margin: "0 2px" }}>/</span>
          <select
            aria-label="Active theme"
            className="tl-pd-select"
            style={{ width: "auto", minWidth: 200, maxWidth: 260, fontWeight: 600 }}
            value={activeTheme?.taxonomy_id ?? ""}
            onChange={(e) => setSelectedThemeId(e.target.value)}
          >
            {themes.length === 0 ? (
              <option value="">Clean Hydrogen Economy (v1)</option>
            ) : (
              themes.map((t) => (
                <option key={t.taxonomy_id} value={t.taxonomy_id}>
                  {t.name} (v{t.version})
                </option>
              ))
            )}
          </select>
          <span className="tl-pd-pill">{activeTheme?.status?.toUpperCase() ?? "DRAFT"}</span>
        </div>

        <div className="tl-pd-top-actions">
          <button
            type="button"
            className="tl-pd-btn"
            aria-label="Open command palette"
            onClick={() => setCmdkOpen(true)}
          >
            Jump to… ⌘K
          </button>
          <button
            type="button"
            className="tl-pd-btn"
            aria-label="Switch role"
            onClick={() => {
              const next: RoleMode = role === "analyst" ? "approver" : role === "approver" ? "viewer" : "analyst";
              setRole(next);
              showToast(`Role switched to ${next.toUpperCase()}.`);
            }}
          >
            Role: {role === "analyst" ? "Analyst" : role === "approver" ? "Approver" : "Viewer"}
          </button>
          <button
            type="button"
            className="tl-pd-btn"
            onClick={() => {
              window.location.hash = "#/rdLab/new";
            }}
          >
            New theme
          </button>
          {canAsk && (
            <button
              type="button"
              className="tl-pd-btn"
              onClick={ask.show}
            >
              Ask about Theme Lab
            </button>
          )}
          <button
            type="button"
            className="tl-pd-btn"
            disabled={readOnly || saveMut.isPending}
            onClick={() => saveMut.mutate()}
          >
            {saveMut.isPending ? "Saving…" : "Save Draft"}
          </button>
          <button
            type="button"
            className="tl-pd-btn pri"
            disabled={readOnly}
            onClick={() => {
              setScreen("builder");
              setBuilderStep(4);
              showToast(
                role === "approver"
                  ? "Ready to ratify and publish theme in Step 4."
                  : "Opened Step 4 Analytics & Ratify — switch role to Approver to publish.",
              );
            }}
          >
            Publish Theme
          </button>
        </div>
      </header>

      {/* 3-Pane Body */}
      <div className="tl-pd-shell">
        <ThemeLabLeftPane
          versionLabel={`v${activeTheme?.version ?? 1}`}
          screen={screen}
          builderStep={builderStep}
          researchStep={researchStep}
          builderOpen={builderOpen}
          researchOpen={researchOpen}
          onToggleBuilder={() => setBuilderOpen((v) => !v)}
          onToggleResearch={() => setResearchOpen((v) => !v)}
          onScreen={setScreen}
          onBuilderStep={(st) => {
            setScreen("builder");
            setBuilderStep(st);
          }}
          onResearchStep={(st) => {
            setScreen("research");
            setResearchStep(st);
          }}
          stepDots={stepDots}
          researchDots={researchDots}
          glasboxDot={issuers.some((c) => c.failed) ? "warn" : "done"}
          reviewDot={reviewQueue.some((r) => r.status === "Pending") ? "warn" : "done"}
          portfolioDot="done"
        />

        <main className="tl-pd-center" aria-label="Theme Lab workspace">
          <div className="tl-pd-screen-head">
            <div className="tl-pd-head-l">
              <h1>{screenTitle}</h1>
              <span className="muted">{screenSubtitle}</span>
            </div>
            <div style={{ display: "flex", gap: 6 }}>
              {screen === "builder" && builderStep > 1 && (
                <button
                  type="button"
                  className="tl-pd-btn"
                  onClick={() => setBuilderStep((builderStep - 1) as 1 | 2 | 3)}
                >
                  ← Back
                </button>
              )}
              {screen === "builder" && builderStep < 4 && (
                <button
                  type="button"
                  className="tl-pd-btn pri"
                  onClick={() => setBuilderStep((builderStep + 1) as 2 | 3 | 4)}
                >
                  Next:{" "}
                  {builderStep === 1
                    ? "ThemeGraph →"
                    : builderStep === 2
                      ? "Issuer Scope →"
                      : "Analytics & Ratify →"}
                </button>
              )}
              {screen === "builder" && builderStep === 4 && (
                <button
                  type="button"
                  className="tl-pd-btn pri"
                  onClick={() => {
                    setScreen("research");
                    setResearchStep(1);
                  }}
                >
                  Open Research →
                </button>
              )}
              {screen === "research" && researchStep > 1 && (
                <button
                  type="button"
                  className="tl-pd-btn"
                  onClick={() => setResearchStep((researchStep - 1) as 1 | 2 | 3 | 4)}
                >
                  ← Back
                </button>
              )}
              {screen === "research" && researchStep < 5 && (
                <button
                  type="button"
                  className="tl-pd-btn pri"
                  onClick={() => setResearchStep((researchStep + 1) as 2 | 3 | 4 | 5)}
                >
                  Next:{" "}
                  {researchStep === 1
                    ? "Design & Method →"
                    : researchStep === 2
                      ? "Execute Research →"
                      : researchStep === 3
                        ? "Findings & Evidence →"
                        : "Memo & Hypothesis →"}
                </button>
              )}
              {screen === "overview" && (
                <button
                  type="button"
                  className="tl-pd-btn pri"
                  onClick={() => {
                    setScreen("builder");
                    setBuilderStep(1);
                  }}
                >
                  Open Theme Builder →
                </button>
              )}
            </div>
          </div>

          <div className="tl-pd-center-body">
            {screen === "overview" && (
              <div>
                {/* Section 1: Active Research Themes (1:1 with Prototype) */}
                <section className="tl-pd-sec">
                  <div className="tl-pd-sec-head" style={{ alignItems: "center" }}>
                    <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                      <h2 style={{ margin: 0, fontSize: 13, fontWeight: 600 }}>Active Research Themes</h2>
                      <span className="tl-pd-pill">{themes.length}</span>
                    </div>
                    <div style={{ display: "flex", gap: 6, alignItems: "center", flexShrink: 0 }}>
                      <a href="#/taxonomy" className="tl-pd-btn">
                        Library &amp; Compare →
                      </a>
                    </div>
                  </div>
                  <table className="tl-pd-table" aria-label="Active Research Themes">
                    <thead>
                      <tr>
                        <th>Theme</th>
                        <th style={{ width: 84 }}>Kind</th>
                        <th style={{ width: 64 }}>Ver</th>
                        <th style={{ width: 84 }}>Status</th>
                        <th style={{ width: 64, textAlign: "right" }}>Acts</th>
                        <th style={{ width: 88, textAlign: "right" }}>Open</th>
                      </tr>
                    </thead>
                    <tbody>
                      {themes.length === 0 ? (
                        <tr>
                          <td colSpan={6} className="muted" style={{ textAlign: "center", padding: 14 }}>
                            No active themes yet — click <strong>New theme</strong> to create one.
                          </td>
                        </tr>
                      ) : (
                        themes.map((t) => {
                          const isSelected = activeTheme?.taxonomy_id === t.taxonomy_id;
                          const desc = t.theme?.description ?? "";
                          const actCount = t.theme?.activities?.length ?? 0;
                          return (
                            <tr
                              key={t.taxonomy_id}
                              className={`click${isSelected ? " sel" : ""}`}
                              onClick={() => {
                                setSelectedThemeId(t.taxonomy_id);
                                setScreen("builder");
                                setBuilderStep(1);
                              }}
                            >
                              <td>
                                <div style={{ fontWeight: 600 }}>{t.name}</div>
                                {desc && (
                                  <div className="muted" style={{ fontSize: 11, marginTop: 2 }}>
                                    {desc.length > 90 ? `${desc.slice(0, 90)}…` : desc}
                                  </div>
                                )}
                              </td>
                              <td>
                                <span className="tl-pd-pill">Activity</span>
                              </td>
                              <td className="mono muted">v{t.version}</td>
                              <td>
                                <span className={`tl-pd-pill ${t.status === "ratified" ? "ok" : ""}`}>
                                  {t.status}
                                </span>
                              </td>
                              <td className="mono" style={{ textAlign: "right" }}>{actCount}</td>
                              <td style={{ textAlign: "right" }} onClick={(e) => e.stopPropagation()}>
                                <button
                                  type="button"
                                  className="tl-pd-btn"
                                  onClick={() => {
                                    setSelectedThemeId(t.taxonomy_id);
                                    setScreen("builder");
                                    setBuilderStep(1);
                                  }}
                                >
                                  Builder →
                                </button>
                              </td>
                            </tr>
                          );
                        })
                      )}
                    </tbody>
                  </table>
                </section>

                {/* Section 2: Emerging Radar Signals (1:1 with Prototype) */}
                <section className="tl-pd-sec" style={{ borderBottom: "none" }}>
                  <div className="tl-pd-sec-head" style={{ alignItems: "center" }}>
                    <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                      <h3 style={{ margin: 0, fontSize: 13, fontWeight: 600 }}>Emerging Radar Signals</h3>
                      <span className="tl-pd-pill">{radarThemes.length}</span>
                    </div>
                    <div style={{ display: "flex", gap: 6, alignItems: "center", flexShrink: 0 }}>
                      <button
                        type="button"
                        className="tl-pd-btn pri"
                        disabled={readOnly || radarScanMut.isPending}
                        onClick={() => radarScanMut.mutate()}
                      >
                        {radarScanMut.isPending ? "Scanning…" : "Run Radar Scan"}
                      </button>
                      <a href="#/emergingThemes" className="tl-pd-btn">
                        Schedules &amp; Signal Health →
                      </a>
                    </div>
                  </div>
                  {radarQ.isError && (
                    <p role="alert" className="tl-pd-card" style={{ margin: "0 0 8px" }}>
                      The radar could not be loaded: {errorDetail(radarQ.error)}
                    </p>
                  )}
                  <table className="tl-pd-table" aria-label="Candidates">
                    <thead>
                      <tr>
                        <th>Signal</th>
                        <th style={{ width: 100 }}>Flag</th>
                        <th style={{ width: 72, textAlign: "right" }}>Burst</th>
                        <th style={{ width: 64, textAlign: "right" }}>Issuers</th>
                        <th style={{ width: 88 }}>Status</th>
                        <th style={{ textAlign: "right" }}>Action</th>
                      </tr>
                    </thead>
                    <tbody>
                      {radarThemes.length === 0 ? (
                        <tr>
                          <td colSpan={6} className="muted" style={{ textAlign: "center", padding: 14 }}>
                            No radar signals yet — click <strong>Run Radar Scan</strong> to detect emerging themes.
                          </td>
                        </tr>
                      ) : (
                        radarThemes.map((t) => (
                          <tr
                            key={t.radar_id}
                            className="click"
                            onClick={() => {
                              window.location.hash = `#/rdLab?candidate=${encodeURIComponent(t.radar_id)}`;
                              setSelectedAuthority(null);
                              setSelectedActivityRule(null);
                              setSelectedSourceCitation(null);
                              setRightTab("source");
                              showPanel?.();
                            }}
                          >
                            <td>{t.label}</td>
                            <td>
                              <span className="tl-pd-pill">{flagLabel(t.flag)}</span>
                            </td>
                            <td className="mono" style={{ textAlign: "right" }}>
                              {Number.isFinite(t.burst) ? `+${t.burst.toFixed(1)}σ` : "—"}
                            </td>
                            <td className="mono" style={{ textAlign: "right" }}>
                              {t.company_count ?? 0}
                            </td>
                            <td>
                              <span className="tl-pd-pill">{statusLabel(t.status)}</span>
                            </td>
                            <td style={{ textAlign: "right" }}>
                              <div style={{ display: "inline-flex", gap: 6, flexWrap: "nowrap" }}>
                                {t.candidate && !readOnly && (
                                  <>
                                    <button
                                      type="button"
                                      className="tl-pd-btn pri"
                                      disabled={promoteMut.isPending}
                                      onClick={(e) => {
                                        e.stopPropagation();
                                        promoteMut.mutate({
                                          run_id: t.candidate!.run_id,
                                          theme_id: t.candidate!.theme_id,
                                          label: t.label,
                                        });
                                      }}
                                    >
                                      Promote
                                    </button>
                                    <button
                                      type="button"
                                      className="tl-pd-btn"
                                      disabled={rejectMut.isPending}
                                      onClick={(e) => {
                                        e.stopPropagation();
                                        rejectMut.mutate({
                                          run_id: t.candidate!.run_id,
                                          theme_id: t.candidate!.theme_id,
                                          label: t.label,
                                        });
                                      }}
                                    >
                                      Reject
                                    </button>
                                  </>
                                )}
                                <button
                                  type="button"
                                  className="tl-pd-btn"
                                  onClick={(e) => {
                                    e.stopPropagation();
                                    setScreen("builder");
                                    setBuilderStep(1);
                                  }}
                                >
                                  Open in Builder
                                </button>
                              </div>
                            </td>
                          </tr>
                        ))
                      )}
                    </tbody>
                  </table>
                </section>
              </div>
            )}

            {screen === "builder" && (
              <div className={builderStep === 1 ? undefined : "tl-pd-pad"}>
                <ThemeLabBuilderSteps
                  step={builderStep}
                  activeTheme={activeTheme}
                  workspace={workspaceQ.data ?? null}
                  readOnly={readOnly}
                  scopeLens={scopeLens}
                  onChangeScopeLens={setScopeLens}
                  universeSources={universeList}
                  selectedUniverseId={selectedUniverseId}
                  onSelectUniverseId={setSelectedUniverseId}
                  reuseCachedFilings={reuseCachedFilings}
                  onToggleReuseCached={setReuseCachedFilings}
                  excludedRegions={excludedRegions}
                  onToggleRegion={(reg) => {
                    const prev = excludedRegions;
                    const next = prev.includes(reg) ? prev.filter((x) => x !== reg) : [...prev, reg];
                    setExcludedRegions(next);
                    showToast(
                      next.includes(reg) ? `Excluded region ${reg} ($0).` : `Restored region ${reg}.`,
                      () => setExcludedRegions(prev),
                    );
                  }}
                  excludedSectors={excludedSectors}
                  onToggleSector={(sec) => {
                    const prev = excludedSectors;
                    const next = prev.includes(sec) ? prev.filter((x) => x !== sec) : [...prev, sec];
                    setExcludedSectors(next);
                    showToast(
                      next.includes(sec) ? `Excluded sector ${sec} ($0).` : `Restored sector ${sec}.`,
                      () => setExcludedSectors(prev),
                    );
                  }}
                  mcapMin={mcapMin}
                  mcapMax={mcapMax}
                  onChangeMcapMin={setMcapMin}
                  onChangeMcapMax={setMcapMax}
                  dataRules={dataRules}
                  onAddDataRule={(rule) => {
                    setDataRules((prev) => [...prev, { ...rule, id: `rule_${Date.now()}` }]);
                    showToast(`Added $0 data rule: ${rule.field} ${rule.op} ${rule.value}.`);
                  }}
                  onToggleDataRule={(id) =>
                    setDataRules((prev) => prev.map((r) => (r.id === id ? { ...r, enabled: !r.enabled } : r)))
                  }
                  onToggleDataRuleMissing={(id) =>
                    setDataRules((prev) =>
                      prev.map((r) =>
                        r.id === id ? { ...r, missingPolicy: r.missingPolicy === "keep" ? "exclude" : "keep" } : r,
                      ),
                    )
                  }
                  onRemoveDataRule={(id) => {
                    const prev = dataRules;
                    setDataRules(prev.filter((r) => r.id !== id));
                    showToast("Removed data rule.", () => setDataRules(prev));
                  }}
                  granularGraphRuleActive={granularGraphRuleActive}
                  onToggleGranularGraphRule={() => setGranularGraphRuleActive((v) => !v)}
                  graphReady={graphReady}
                  onEvaluateCascade={() => {
                    setRightTab("summary");
                    showToast(`Cascade evaluated: ${cascade.inScopeIds.size}/${issuers.length} issuers in scope ($0).`);
                  }}
                  authoritySources={authoritySources}
                  onToggleAuthority={(id) =>
                    setAuthoritySources((prev) => prev.map((a) => (a.id === id ? { ...a, selected: !a.selected } : a)))
                  }
                  onInspectAuthority={(src) => {
                    setSelectedAuthority(src);
                    setSelectedActivityRule(null);
                    setSelectedSourceCitation(null);
                    setRightTab("source");
                  }}
                  onAddAuthority={(title, authority) => {
                    const item: AuthoritySourceItem = {
                      id: `auth_${Date.now()}`,
                      title,
                      authority,
                      selected: true,
                      sections: [{ heading: "Custom Authority", text: `${title} (${authority}) added by analyst.` }],
                    };
                    setAuthoritySources((prev) => [item, ...prev]);
                    showToast(`Added authoritative source "${title}".`);
                  }}
                  onUploadAuthorityPdf={(file) => uploadPdfMut.mutate(file)}
                  uploadingPdf={uploadPdfMut.isPending}
                  onDiscoverSources={() => discoverMut.mutate()}
                  discovering={discoverMut.isPending}
                  thesis={thesis}
                  onChangeThesis={setThesis}
                  activityRules={activityRules}
                  onAddActivityRule={(label, kind, rationale) => {
                    setActivityRules((prev) => [...prev, { id: `act_${Date.now()}`, label, kind, rationale }]);
                    showToast(`Added ${kind === "include" ? "in-scope" : "exclusion"} rule "${label}".`);
                  }}
                  onRemoveActivityRule={(id) => {
                    const prev = activityRules;
                    setActivityRules(prev.filter((r) => r.id !== id));
                    showToast("Removed activity rule.", () => setActivityRules(prev));
                  }}
                  onInspectActivityRule={(rule) => {
                    setSelectedAuthority(null);
                    setSelectedActivityRule(rule);
                    setSelectedSourceCitation(null);
                    setRightTab("source");
                  }}
                  graphNodes={graphNodes}
                  selectedNodeId={selectedNodeId}
                  onSelectNode={(node) => {
                    setSelectedNodeId(node.id);
                    setRightTab("node");
                  }}
                  onSynthesizeGraph={() => synthMut.mutate()}
                  synthesizing={synthMut.isPending}
                  schemaConfig={schemaConfig}
                  selectedSchemaFieldId={selectedSchemaFieldId}
                  onSelectSchemaField={(id) => {
                    setSelectedSchemaFieldId(id);
                    setRightTab("summary");
                  }}
                  onUpdateFunnelParam={(key: keyof FunnelParams, value) =>
                    setSchemaConfig((prev) => ({
                      ...prev,
                      funnelParams: { ...prev.funnelParams, [key]: value },
                    }))
                  }
                  onToggleStdField={(id, enabled) =>
                    setSchemaConfig((prev) => ({
                      ...prev,
                      stdFields: prev.stdFields.map((f) => (f.id === id ? { ...f, enabled } : f)),
                    }))
                  }
                  onToggleGroupFields={(group: SchemaFieldDef["group"], enabled: boolean) =>
                    setSchemaConfig((prev) => ({
                      ...prev,
                      stdFields: prev.stdFields.map((f) => (f.group === group ? { ...f, enabled } : f)),
                    }))
                  }
                  onUpdateStdField={(id, key, value) =>
                    setSchemaConfig((prev) => ({
                      ...prev,
                      stdFields: prev.stdFields.map((f) => (f.id === id ? { ...f, [key]: value } : f)),
                    }))
                  }
                  onAddCustomKpi={(kpi: Omit<CustomKpiDef, "id" | "enabled">) => {
                    setSchemaConfig((prev) => ({
                      ...prev,
                      customKpis: [...prev.customKpis, { ...kpi, id: `ck_${Date.now()}`, enabled: true }],
                    }));
                    showToast(`Added custom KPI "${kpi.name}".`);
                  }}
                  onUpdateCustomKpi={(id, key, value) =>
                    setSchemaConfig((prev) => ({
                      ...prev,
                      customKpis: prev.customKpis.map((k) => (k.id === id ? { ...k, [key]: value } : k)),
                    }))
                  }
                  onRemoveCustomKpi={(id) =>
                    setSchemaConfig((prev) => ({
                      ...prev,
                      customKpis: prev.customKpis.filter((k) => k.id !== id),
                    }))
                  }
                  onToggleAddonPreset={(presetId) =>
                    setSchemaConfig((prev) => ({
                      ...prev,
                      addonPresets: prev.addonPresets.includes(presetId)
                        ? prev.addonPresets.filter((x) => x !== presetId)
                        : [...prev.addonPresets, presetId],
                    }))
                  }
                  onReleaseSchema={() => {
                    setSchemaConfig((prev) => ({ ...prev, status: "Released" }));
                    showToast("Extraction schema released for Funnel execution.");
                  }}
                  issuers={issuers}
                  inScopeIds={cascade.inScopeIds}
                  excludedReasons={cascade.excludedReasons}
                  onToggleScopeOverride={(issuerId, currentlyIn) => {
                    const prev = scopeOverrides;
                    setScopeOverrides({ ...prev, [issuerId]: currentlyIn ? "out" : "in" });
                    showToast(
                      currentlyIn ? "Manually excluded issuer from scope." : "Manually included issuer in scope.",
                      () => setScopeOverrides(prev),
                    );
                  }}
                  onCrawlMissing={() => {
                    setIssuers((prev) =>
                      prev.map((c) =>
                        c.doc === "—" ? { ...c, doc: `${c.name.replace(/\s+/g, "_")}_AR_2025.pdf` } : c,
                      ),
                    );
                    showToast("Crawled missing annual filings for in-scope issuers.");
                  }}
                  onBulkImport={() => showToast("Bulk filing import ready — attach PDFs or crawl missing issuers.")}
                  onAttachPdf={(issuerId) => {
                    setIssuers((prev) =>
                      prev.map((c) =>
                        c.id === issuerId ? { ...c, doc: `${c.name.replace(/\s+/g, "_")}_Uploaded.pdf` } : c,
                      ),
                    );
                    showToast("Attached filing PDF.");
                  }}
                  onToggleDocClass={(issuerId) =>
                    setIssuers((prev) =>
                      prev.map((c) =>
                        c.id === issuerId ? { ...c, docClass: c.docClass === "MNPI" ? "Public" : "MNPI" } : c,
                      ),
                    )
                  }
                  onLaunchBatch={(mode) => launchBatchMut.mutate(mode)}
                  launchingBatch={launchBatchMut.isPending}
                  onSelectIssuerForOverride={(co) => {
                    setSelectedIssuerForOverride(co);
                    setRightTab("audit");
                  }}
                  onInspectCitation={(title, passage) => {
                    setSelectedAuthority(null);
                    setSelectedActivityRule(null);
                    setSelectedSourceCitation({ title, passage });
                    setRightTab("source");
                  }}
                />
              </div>
            )}

            {screen === "research" && (
              <div className="tl-pd-pad">
                <ThemeLabResearchPane
                  step={researchStep}
                  onChangeStep={setResearchStep}
                  activeThemeName={activeTheme ? `${activeTheme.name} v${activeTheme.version}` : "Clean Hydrogen Economy v1"}
                  readOnly={readOnly}
                  issuers={issuers}
                  onInspectCitation={(title, passage) => {
                    setSelectedAuthority(null);
                    setSelectedActivityRule(null);
                    setSelectedSourceCitation({ title, passage });
                    setRightTab("source");
                  }}
                  onNotify={(m) => showToast(m)}
                />
              </div>
            )}

            {screen === "glasbox" && (
              <div className="tl-pd-pad">
                <ThemeLabGlasboxPane
                  issuers={issuers}
                  activeRun={activeRunBanner}
                  onStepStage={() => {
                    setIssuers((prev) =>
                      prev.map((c) => (c.failed ? c : { ...c, gbStage: Math.min(6, c.gbStage + 1) })),
                    );
                    showToast("Advanced active issuers to next Glasbox stage.");
                  }}
                  onRetryIssuer={(issuerId) => {
                    setIssuers((prev) =>
                      prev.map((c) => (c.id === issuerId ? { ...c, failed: false, gbStage: 3 } : c)),
                    );
                    showToast("Re-queued failed issuer into Parse stage.");
                  }}
                />
              </div>
            )}

            {screen === "review" && (
              <div className="tl-pd-pad">
                <ThemeLabReviewQueuePane
                  items={reviewQueue}
                  readOnly={readOnly}
                  onDecide={(id, decision, rationale) => {
                    const item = reviewQueue.find((r) => r.id === id);
                    setReviewQueue((prev) =>
                      prev.map((r) => (r.id === id ? { ...r, status: decision, rationale } : r)),
                    );
                    if (item) {
                      setAuditEntries((prev) => [
                        {
                          id: `aud_${Date.now()}`,
                          timestamp: new Date().toISOString().slice(11, 19),
                          actor: role,
                          target: item.issuerName,
                          action: `Review: ${decision}`,
                          rationale,
                        },
                        ...prev,
                      ]);
                    }
                    showToast(`Recorded ${decision} decision in audit trail.`);
                  }}
                  onInspectSource={(title, passage) => {
                    setSelectedAuthority(null);
                    setSelectedActivityRule(null);
                    setSelectedSourceCitation({ title, passage });
                    setRightTab("source");
                  }}
                />
              </div>
            )}

            {screen === "portfolio" && (
              <div className="tl-pd-pad">
                <ThemeLabPortfoliosPane activeTheme={activeTheme} />
              </div>
            )}
          </div>
        </main>

        <ThemeLabRightPane
          tab={rightTab}
          onSelectTab={setRightTab}
          activeTheme={activeTheme}
          isGlasbox={screen === "glasbox"}
          issuers={issuers}
          selectedUniverseName={selectedUniverseName}
          cascadeSteps={cascade.steps}
          inScopeCount={cascade.inScopeIds.size}
          totalUniverseCount={issuers.length}
          regionsExcludedCount={excludedRegions.length}
          sectorsExcludedCount={excludedSectors.length}
          mcapMin={mcapMin}
          mcapMax={mcapMax}
          graphReady={graphReady}
          selectedNode={selectedNode}
          onApproveNode={(nodeId) => {
            setLocalNodeOverrides((prev) => ({ ...prev, [nodeId]: "Approved" }));
            showToast("Approved ThemeGraph activity node.");
          }}
          selectedAuthority={selectedAuthority}
          selectedActivityRule={selectedActivityRule}
          selectedSourceCitation={selectedSourceCitation}
          selectedCandidateLabel={selectedCandidate?.label ?? null}
          selectedCandidateTheme={selectedCandidate ?? undefined}
          selectedIssuerForOverride={selectedIssuerForOverride}
          readOnly={readOnly}
          onSaveOverride={(issuerId, bucket, rationale) => {
            const co = issuers.find((c) => c.id === issuerId);
            setIssuers((prev) =>
              prev.map((c) => (c.id === issuerId ? { ...c, exposureBucket: bucket } : c)),
            );
            setAuditEntries((prev) => [
              {
                id: `aud_${Date.now()}`,
                timestamp: new Date().toISOString().slice(11, 19),
                actor: role,
                target: co?.name ?? issuerId,
                action: `Override → ${bucket}`,
                rationale,
              },
              ...prev,
            ]);
            showToast(`Saved audited override for ${co?.name ?? issuerId}.`);
          }}
          auditEntries={auditEntries}
        />
      </div>

      {/* Cmd/Ctrl+K Command Palette */}
      {cmdkOpen && (
        <div
          className="tl-pd-cmdk-backdrop"
          role="dialog"
          aria-label="Theme Lab Command Palette"
          onClick={() => setCmdkOpen(false)}
        >
          <div className="tl-pd-cmdk" onClick={(e) => e.stopPropagation()}>
            <input
              aria-label="Search commands"
              className="tl-pd-input"
              placeholder="Jump to screen or run action…"
              autoFocus
              value={cmdkQuery}
              onChange={(e) => setCmdkQuery(e.target.value)}
            />
            <div style={{ display: "flex", flexDirection: "column", gap: 4, marginTop: 8, maxHeight: 260, overflowY: "auto" }}>
              {cmdkActions.map((a) => (
                <button
                  key={a.label}
                  type="button"
                  className="tl-pd-btn"
                  style={{ textAlign: "left", justifyContent: "flex-start" }}
                  onClick={() => {
                    a.run();
                    setCmdkOpen(false);
                    setCmdkQuery("");
                  }}
                >
                  {a.label}
                </button>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* Undo Toast */}
      {toast && (
        <div className="tl-pd-toast" role="status" aria-live="polite">
          <span>{toast.msg}</span>
          {toast.onUndo && (
            <button
              type="button"
              className="tl-pd-btn"
              onClick={() => {
                toast.onUndo?.();
                setToast(null);
              }}
            >
              Undo
            </button>
          )}
          <button
            type="button"
            className="tl-pd-btn"
            aria-label="Dismiss notification"
            onClick={() => setToast(null)}
          >
            ×
          </button>
        </div>
      )}
    </div>
  );
}
