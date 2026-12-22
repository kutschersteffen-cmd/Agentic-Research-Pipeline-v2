import "../styles/themeLabProposalD.css";
import { useContext, useEffect, useMemo, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useLocation, useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { typedApi, unwrap } from "../api/typedClient";
import type { components } from "../api/schema.gen";
import { LeftPane } from "../components/workbench/WorkbenchShell";
import { PanelHost, PanelPortal } from "../components/PanelHost";
import { SignalChart } from "../components/workbench/SignalChart";
import { PanelShownContext, PanelShowContext, useContextSelection, type PanelSelection } from "../lib/contextPanel";
import { useStableCallback } from "../lib/useStableCallback";
import { errorDetail } from "../lib/themeLayers";
import { AskPanelContext } from "../lib/useAskChat";
import { useRadar } from "../lib/useRadar";
import { useThemeGraph } from "../lib/useThemeGraph";
import { useMe } from "../lib/reviewer";
import { useThemeReview } from "../lib/useThemeReview";
import { useGlasboxRun } from "../lib/useGlasboxRun";
import { useReview } from "../components/ThemeGraphReview";
import { exposureTableRows, useThemeBoms, useThemeExposure, useThemeScope } from "../lib/useThemeLabData";
import { flaggedFirst, latestThemes, readStoredDataRules, storedDataRules, type OverrideLogEntry } from "../lib/themeLab";
import { flagLabel, flagLine, statusLabel } from "../lib/radar";
import {
  ThemeLabLeftPane,
  type BuilderStep,
  type DotState,
  type ResearchStepNum,
  type WorkbenchScreen,
} from "../components/theme_lab/ThemeLabLeftPane";
import { AuditPane, NodePane, SourcePane, SummaryPane, type InspectorPane } from "../components/theme_lab/ThemeLabInspector";
import { ThemeLabSaveMenu } from "../components/theme_lab/ThemeLabSaveMenu";
import { ThemeLabBuilderSteps } from "../components/theme_lab/ThemeLabBuilderSteps";
import {
  ThemeLabGlasboxPane,
  ThemeLabPortfoliosPane,
  ResearchStepsPane,
  ThemeLabReviewQueuePane,
} from "../components/theme_lab/ThemeLabOperations";
import {
  DEFAULT_FUNNEL_PARAMS,
  DEFAULT_STD_FIELDS,
  type ActivityScopeRule,
  type AuditTrailEntry,
  type ExposureBucket,
  type ExposureRow,
  type AuthoritySourceItem,
  type CustomKpiDef,
  type FunnelParams,
  type ProposalDGraphNode,
  type RoleMode,
  type SchemaFieldDef,
  type StandardizedDataRule,
  type Step2SchemaConfig,
} from "../components/theme_lab/themeLabModel";
import type { RadarTheme, Taxonomy } from "../types";

type ThemeWorkspace = components["schemas"]["ThemeWorkspace"];
type UniverseSourceOption = { source_id: string; name: string; company_count: number | null };

function parseCandidateParam(): string | null {
  const hash = window.location.hash;
  const qIdx = hash.indexOf("?");
  if (qIdx === -1) return null;
  return new URLSearchParams(hash.slice(qIdx + 1)).get("candidate");
}

const DEFAULT_SCHEMA_CONFIG: Step2SchemaConfig = {
  funnelParams: DEFAULT_FUNNEL_PARAMS,
  stdFields: DEFAULT_STD_FIELDS,
  customKpis: [],
  addonPresets: ["eu_tax_dnsh", "crit_minerals"],
  status: "Draft",
};

/** Full 1:1 Proposal D (Meridian Research v2 x ARP v2 Argus View) 3-pane Theme Lab Workbench (#/rdLab). */
const SCREENS: WorkbenchScreen[] = ["overview", "builder", "research", "glasbox", "review", "portfolio"];

/** Where an address points: `#/rdLab?theme=<taxonomy_id>&screen=<overview|builder|research|glasbox|review|portfolio>&step=<n>`. Older links
 * carry the screen and step in the path (`#/rdLab/builder/2`) and no theme; they still open the same place. */
function parseThemeLabAddress(pathname: string, search: string): { theme: string; screen: WorkbenchScreen; builderStep: BuilderStep; researchStep: ResearchStepNum } {
  const query = new URLSearchParams(search);
  const [, , seg, num] = pathname.split("/");
  const named = query.get("screen") ?? seg;
  const screen = SCREENS.find((x) => x === named) ?? "overview";
  const n = Number(query.has("screen") ? query.get("step") : num);
  return {
    theme: query.get("theme") ?? "",
    screen,
    builderStep: (screen === "builder" && n >= 1 && n <= 4 ? n : 1) as BuilderStep,
    researchStep: (screen === "research" && n >= 1 && n <= 5 ? n : 1) as ResearchStepNum,
  };
}

/** One or two sentences under a step's title: what the step is for and what to do on it. The other screens explain themselves. */
function stepIntro(screen: WorkbenchScreen, builderStep: BuilderStep, researchStep: ResearchStepNum, step2Tab: "graph" | "schema", ratified: boolean): string {
  if (screen === "builder") {
    if (builderStep === 1) {
      return ratified
        ? "This theme is ratified, so its activities are fixed. What is left to do here: choose which companies it looks at. Pick an index or portfolio and exclude what you don't want."
        : "Choose which companies this theme looks at, then write down what belongs to the theme and what doesn't. Save the draft before you go on.";
    }
    if (builderStep === 2) {
      return step2Tab === "graph"
        ? "The Theme Graph shows how the theme's materials, technologies and activities feed into each other: inputs on the left, core activities in the middle, uses on the right. Click a box to see its source and approve it."
        : "The schema is the list of values to look for in each company's filings. Switch off what you don't need and add your own KPIs.";
    }
    return builderStep === 3
      ? "These companies pass the filters of Define & Pre-Screen. Check the list, switch single companies in or out, then start the run that reads their filings."
      : `The result of the latest run: how much each company does in this theme. Check the ratings, correct what is wrong with Override, then submit ${ratified ? "the ratings" : "the theme"} for approval at the bottom.`;
  }
  if (screen === "research") {
    return [
      "Pick the questions your memo should cover. The selection is the memo's outline: the questions are listed at its top, and no model answers them for you.",
      "The target MW sets the platinum and iridium need shown in Findings. The other settings are written into the memo as assumptions.",
      "Nothing to do here: Findings reads the latest finished run of the theme. Start a new run in the Theme Builder under Issuer Scope & Filings.",
      "The facts for your memo, for all your questions together: the rating per company from the latest run, and the material need from the bill of materials.",
      "Write your conclusion and export it. The memo is not stored in ARP, so export before you leave.",
    ][researchStep - 1];
  }
  return "";
}

/** The context panel's tab for a screen: the graph step is about its node, the evidence step and Research's findings about a source,
 * the review queue about the audit trail; every other screen about its scope. */
function inspectorFor(screen: WorkbenchScreen, builderStep: BuilderStep, researchStep: ResearchStepNum): InspectorPane {
  if (screen === "builder") return builderStep === 2 ? "node" : builderStep === 4 ? "source" : "summary";
  if (screen === "research") return researchStep === 4 ? "source" : "summary";
  return screen === "review" ? "audit" : "summary";
}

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
  // The theme, screen and step are the address, so a reload, Back and a shared link open the same place.
  const location = useLocation();
  const navigate = useNavigate();
  const { theme: addressTheme, screen, builderStep, researchStep } = parseThemeLabAddress(location.pathname, location.search);
  const activeTheme = themes.find((t) => t.taxonomy_id === addressTheme) ?? themes[0] ?? null;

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
  const lastStep = useRef({ builder: 1, research: 1 });
  if (screen === "builder") lastStep.current.builder = builderStep;
  if (screen === "research") lastStep.current.research = researchStep;
  const goTo = useStableCallback((to: WorkbenchScreen, step?: number, theme?: string, view?: "schema") => {
    const n = step ?? (to === "builder" ? lastStep.current.builder : to === "research" ? lastStep.current.research : undefined);
    const query = new URLSearchParams();
    const id = theme ?? activeTheme?.taxonomy_id;
    if (id) query.set("theme", id);
    query.set("screen", to);
    if (n !== undefined) query.set("step", String(n));
    if (view) query.set("view", view);
    navigate(`/rdLab?${query}`);
  });
  const setScreen = (to: WorkbenchScreen) => goTo(to);
  const setBuilderStep = (n: number) => goTo("builder", n);
  // The second step has two views, also in the address: the graph (its start) and the schema.
  const onSchema = screen === "builder" && builderStep === 2 && new URLSearchParams(location.search).get("view") === "schema";
  const step2Tab = onSchema ? "schema" : "graph";
  const setStep2Tab = (tab: "graph" | "schema") => goTo("builder", 2, undefined, tab === "schema" ? tab : undefined);
  const setResearchStep = (n: number) => goTo("research", n);
  const [builderOpen, setBuilderOpen] = useState(true);
  const [researchOpen, setResearchOpen] = useState(false);
  // An open panel shows what relates to the screen: moving to another screen or step opens the tab that screen is about.
  const panelShown = useContext(PanelShownContext);
  const followScreen = useStableCallback((tab: InspectorPane) => { if (panelShown) showPanel(`tl-${tab}`); });
  useEffect(() => { followScreen(inspectorFor(screen, builderStep, researchStep)); }, [screen, builderStep, researchStep, followScreen]);
  // The signed-in user's role (`GET /api/me`); signed out or still loading reads as viewer.
  const role: RoleMode = useMe()?.role ?? "viewer";
  const [scopeLens, setScopeLens] = useState<"activity" | "risk">("activity");
  const [activeRunMeta, setActiveRunMeta] = useState<{
    runId: string;
    mode: "delta" | "full" | "risk";
    companyCount?: number;
    taxonomyId?: string;
  } | null>(null);
  const readOnly = role === "viewer";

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
  const [authoritySources, setAuthoritySources] = useState<AuthoritySourceItem[]>([]);
  // The Granular rule and the rules Step 1 cannot edit, as the workspace stored them; a save writes them back.
  const [storedGranular, setStoredGranular] = useState<Record<string, unknown> | null>(null);
  const [otherDataRules, setOtherDataRules] = useState<Record<string, unknown>[]>([]);
  const [thesis, setThesis] = useState("");
  const [activityRules, setActivityRules] = useState<ActivityScopeRule[]>([]);

  // Step 2 graph & schema state
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [schemaConfig, setSchemaConfig] = useState<Step2SchemaConfig>(DEFAULT_SCHEMA_CONFIG);
  const [selectedSchemaFieldId, setSelectedSchemaFieldId] = useState<string | null>(null);

  // Step 3, 4, Glasbox & Review state
  const [scopeOverrides, setScopeOverrides] = useState<Record<string, "in" | "out">>({});
  const [overrideKey, setOverrideKey] = useState<string | null>(null);
  const [overrideError, setOverrideError] = useState<string | null>(null);
  const [nodeError, setNodeError] = useState<string | null>(null);

  // Right panel inspection targets
  const [selectedAuthority, setSelectedAuthority] = useState<AuthoritySourceItem | null>(null);
  const [selectedActivityRule, setSelectedActivityRule] = useState<ActivityScopeRule | null>(null);
  const [selectedSourceCitation, setSelectedSourceCitation] = useState<{ title: string; passage: string } | null>(null);

  // Hydrate from persisted workspace JSONB on load
  useEffect(() => {
    const ws = workspaceQ.data as (ThemeWorkspace & Record<string, unknown>) | undefined;
    if (!ws) return;
    // A theme without a saved value shows none, not the value of the theme viewed before.
    setSelectedUniverseId(ws.universe_source_id ?? "");
    setExcludedRegions(Array.isArray(ws.regions_excluded) ? ws.regions_excluded : []);
    setExcludedSectors(Array.isArray(ws.sectors_excluded) ? ws.sectors_excluded : []);
    setMcapMin(ws.market_cap_min_usd_m != null ? String(ws.market_cap_min_usd_m) : "");
    setMcapMax(ws.market_cap_max_usd_m != null ? String(ws.market_cap_max_usd_m) : "");
    setReuseCachedFilings(typeof ws.reuse_cached_filings === "boolean" ? ws.reuse_cached_filings : true);
    setThesis(typeof ws.thesis_text === "string" ? ws.thesis_text : "");
    const stored = readStoredDataRules(ws.data_rules);
    setDataRules(stored.rules);
    setStoredGranular(stored.granular);
    setGranularGraphRuleActive(stored.granular ? stored.granular.enabled !== false : true);
    setOtherDataRules(stored.other);
    const labels = (x: unknown) => (Array.isArray(x) ? x.filter((l): l is string => typeof l === "string") : []);
    setActivityRules([
      ...labels(ws.inclusion_rules).map((label, i): ActivityScopeRule => ({ id: `act_in_${i}`, label, kind: "include", rationale: "" })),
      ...labels(ws.exclusion_rules).map((label, i): ActivityScopeRule => ({ id: `act_ex_${i}`, label, kind: "exclude", rationale: "" })),
    ]);
    setScopeOverrides(ws.scope_overrides && typeof ws.scope_overrides === "object" ? (ws.scope_overrides as Record<string, "in" | "out">) : {});
    // Read back what Save Draft stores, so the next save cannot overwrite it with defaults.
    setAuthoritySources(Array.isArray(ws.authority_sources) ? (ws.authority_sources as unknown as AuthoritySourceItem[]) : []);
    const sc = ws.schema_config as unknown as Step2SchemaConfig | null | undefined;
    // A partial stored config (written through the API) gets the defaults for what it lacks, so the Schema tab cannot crash.
    setSchemaConfig(
      sc && Array.isArray(sc.stdFields) && sc.funnelParams
        ? {
            ...DEFAULT_SCHEMA_CONFIG,
            ...sc,
            customKpis: Array.isArray(sc.customKpis) ? sc.customKpis : [],
            addonPresets: Array.isArray(sc.addonPresets) ? sc.addonPresets : [],
            // The server stores `released` / `draft`; the screen says `Released` / `Draft`.
            status: String(sc.status).toLowerCase() === "released" ? "Released" : "Draft",
          }
        : DEFAULT_SCHEMA_CONFIG,
    );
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
            hasQuote: (n.sources ?? []).some((s) => Boolean(s.quote?.trim())),
          };
        })
      : [];

  // Stored statuses are lower case (`approved`, `proposed`, `rejected`); the screen shows them capitalised.
  const graphNodes: ProposalDGraphNode[] = rawGraphNodes.map((n) => ({
    ...n,
    status: n.status ? n.status.charAt(0).toUpperCase() + n.status.slice(1) : "Approved",
  }));
  const graphEdges = (graphQ.data?.edges ?? []).filter((e) => e.status !== "rejected").map((e) => ({ from: e.from_node_id, to: e.to_node_id }));
  const graphReady = graphNodes.length > 0;
  const selectedNode = graphNodes.find((n) => n.id === selectedNodeId) ?? null;

  const scope = useThemeScope(activeTheme?.taxonomy_id, selectedUniverseId, {
    regionsExcluded: excludedRegions,
    sectorsExcluded: excludedSectors,
    mcapMin,
    mcapMax,
    dataRules,
    scopeOverrides,
    saved: workspaceQ.data
      ? {
          version: workspaceQ.data.version,
          regionsExcluded: workspaceQ.data.regions_excluded ?? [],
          sectorsExcluded: workspaceQ.data.sectors_excluded ?? [],
          mcapMin: workspaceQ.data.market_cap_min_usd_m ?? null,
          mcapMax: workspaceQ.data.market_cap_max_usd_m ?? null,
        }
      : null,
  });
  const exposure = useThemeExposure(activeTheme?.taxonomy_id);
  const { boms, error: bomError } = useThemeBoms(activeTheme?.taxonomy_id ?? "", activeTheme?.version ?? 1);
  const overrideLog = useMemo(
    () => (workspaceQ.data?.override_log ?? []) as OverrideLogEntry[],
    [workspaceQ.data?.override_log],
  );
  const exposureRows = useMemo(() => exposureTableRows(exposure, scope, overrideLog), [exposure, scope, overrideLog]);
  const review = useThemeReview(exposure.runId, (msg) => showToast(msg));
  const reviewGraph = useReview(activeTheme?.taxonomy_id ?? "", activeTheme?.version ?? 1);
  const auditEntries: AuditTrailEntry[] = useMemo(
    () =>
      [...overrideLog].reverse().map((e, i) => ({
        id: e.override_id ?? `ovr_${i}`,
        timestamp: (e.at ?? "").replace("T", " ").slice(0, 19),
        actor: e.actor ?? "",
        target: exposureRows.find((r) => r.id === e.company_id)?.name ?? e.company_id ?? "",
        action: `${e.old_tier} → ${e.new_tier}`,
        rationale: e.rationale ?? "",
      })),
    [overrideLog, exposureRows],
  );
  const overrideRow = exposureRows.find((r) => r.key === overrideKey) ?? null;

  const overrideMut = useMutation({
    mutationFn: async (v: { row: ExposureRow; tier: ExposureBucket; rationale: string }) =>
      unwrap(
        await typedApi.POST("/api/rd-lab/workspaces/{taxonomy_id}/override", {
          params: { path: { taxonomy_id: activeTheme!.taxonomy_id } },
          body: {
            expected_version: workspaceQ.data?.version ?? 0,
            company_id: v.row.id,
            activity_id: v.row.matchedActivityIds[0] ?? "",
            old_tier: v.row.bucket ?? "",
            new_tier: v.tier,
            rationale: v.rationale,
            mnpi: false,
          },
        }),
      ),
    onSuccess: async () => {
      setOverrideError(null);
      await qc.invalidateQueries({ queryKey: ["rd-lab-workspace", activeTheme?.taxonomy_id] });
      showToast("Saved the audited override.");
    },
    onError: (err) => setOverrideError(errorDetail(err)),
  });
  const approveNodeMut = useMutation({
    mutationFn: (node: ProposalDGraphNode) => reviewGraph(node.id, "approve", "Approved in Theme Lab."),
    onSuccess: () => {
      setNodeError(null);
      showToast("Node approved.");
    },
    onError: (err) => setNodeError(errorDetail(err)),
  });

  // Save Draft mutation (persists full Proposal D state to Postgres JSONB)
  const saveMut = useMutation({
    mutationFn: async (release?: boolean | void) => {
      if (!activeTheme) return null;
      const ws = workspaceQ.data;
      const status = release || schemaConfig.status === "Released" ? "released" : "draft";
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
            data_rules: storedDataRules(dataRules, { raw: storedGranular, active: granularGraphRuleActive }, otherDataRules),
            lifecycle_state: ws?.lifecycle_state ?? "draft",
            taxonomy_version: activeTheme.version,
            reuse_cached_filings: reuseCachedFilings,
            thesis_text: thesis,
            authority_sources: authoritySources as unknown as Array<Record<string, unknown>>,
            schema_config: { ...schemaConfig, status } as unknown as Record<string, unknown>,
            scope_overrides: scopeOverrides,
          },
        }),
      );
    },
    onSuccess: (_saved, release) => {
      void qc.invalidateQueries({ queryKey: ["rd-lab-workspace", activeTheme?.taxonomy_id] });
      showToast(release ? "Schema released." : "Saved draft workspace to Postgres.");
    },
    onError: (err) => showToast(`Save failed: ${errorDetail(err)}`),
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
    onError: (err) => showToast(`Discovery failed: ${errorDetail(err)}`),
  });

  // Starts the theme's graph (its theme node); the nodes are proposed, reviewed and approved on the graph page.
  const startGraphMut = useMutation({
    mutationFn: async () => {
      if (!activeTheme) return null;
      return unwrap(
        await typedApi.POST("/api/theme-graph/{taxonomy_id}/{version}/init", {
          params: { path: { taxonomy_id: activeTheme.taxonomy_id, version: activeTheme.version } },
        }),
      );
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["theme-graph", activeTheme?.taxonomy_id, activeTheme?.version] });
      showToast("Started the ThemeGraph.");
    },
    onError: (err) => showToast(`Start graph failed: ${errorDetail(err)}`),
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
        url: path, // the server path travels with the item, it is not shown (F4-16)
        selected: true,
        sections: [{ heading: "Uploaded Document", text: "Uploaded." }],
      };
      setAuthoritySources((prev) => [item, ...prev]);
      showToast(`Uploaded authority document "${name}".`);
    },
    onError: (err) => showToast(`PDF upload failed: ${errorDetail(err)}`),
  });

  const launchBatchMut = useMutation({
    mutationFn: async (mode: "delta" | "full") => {
      const inScope = scope.rows.filter((c) => scope.inScopeIds.has(c.id));
      if (scopeLens === "risk") {
        const res = unwrap(
          await typedApi.POST("/api/themes/risk-runs", {
            body: {
              batch: false,
              topic: activeTheme?.name ?? "Clean Hydrogen Economy",
              search_terms: activityRules.filter((r) => r.kind === "include").map((r) => r.label),
              companies: inScope.map((c) => ({ company_id: c.id, name: c.name, nace_rev: "2" as const })),
            },
          }),
        );
        return { runId: res.run_id, mode: "risk" as const, companyCount: res.company_count };
      }
      const res = await api.startThemeRun({
        taxonomy_id: activeTheme?.taxonomy_id,
        companies: inScope.map((c) => ({ company_id: c.id, name: c.name, ...(c.sector ? { sector: c.sector } : {}) })),
        reuse_cached: mode === "delta",
      });
      return { runId: res.run_id, mode, companyCount: res.company_count };
    },
    onSuccess: (res) => {
      setActiveRunMeta({ ...res, taxonomyId: activeTheme?.taxonomy_id });
      void qc.invalidateQueries({ queryKey: ["rd-lab-theme-runs"] });
      setScreen("glasbox");
      showToast(`Started live ${res.mode} run (${res.runId}).`);
    },
    onError: (err) => showToast(`Run start failed: ${errorDetail(err)}`),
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
      api.promoteEmergingThemeCandidate(cand.run_id, cand.theme_id, "Promoted from Theme Lab Radar", null),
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

  const startedHere = activeRunMeta?.taxonomyId === activeTheme?.taxonomy_id ? activeRunMeta : null; // a run started on another theme is not this one's
  const glasbox = useGlasboxRun(activeTheme?.taxonomy_id, startedHere?.runId ?? null);

  // Radar candidates table
  const radarThemes: RadarTheme[] = useMemo(() => flaggedFirst(radarQ.data?.themes ?? []), [radarQ.data]);
  const selectedCandidateId =
    new URLSearchParams(location.search).get("candidate") ?? parseCandidateParam();
  const selectedCandidate =
    radarThemes.find((t) => t.radar_id === selectedCandidateId) ?? null;

  // The inspector's panes keep their state here, so the selection holds only stable hosts (see PanelHost) and repeats nothing.
  const contextSelection = useMemo<PanelSelection>(() => ({
    title: selectedCandidate?.label ?? "Inspector",
    detail: selectedCandidate ? flagLine(selectedCandidate) : undefined,
    tabs: {},
    panes: [
      ...(selectedCandidate
        ? [{
            id: "theme",
            label: "Theme",
            content: (
              <div style={{ display: "grid", gap: 8 }}>
                <p className="muted" style={{ margin: 0 }}>{flagLine(selectedCandidate)}</p>
                <SignalChart theme={selectedCandidate} label={selectedCandidate.label} />
              </div>
            ),
          }]
        : []),
      { id: "tl-summary", label: "Summary", content: <PanelHost id="tl-summary" className="tl-pd-pane" /> },
      { id: "tl-node", label: "Node", content: <PanelHost id="tl-node" className="tl-pd-pane" /> },
      { id: "tl-source", label: "Source", content: <PanelHost id="tl-source" className="tl-pd-pane" /> },
      { id: "tl-audit", label: "Audit", content: <PanelHost id="tl-audit" className="tl-pd-pane" /> },
    ],
  }), [selectedCandidate]);
  useContextSelection(contextSelection);

  // Screen headline text (locked 44px .tl-pd-screen-head)
  const screenTitle =
    screen === "overview"
      ? "Themes & Radar"
      : screen === "builder"
        ? builderStep === 1
          ? "Define & Pre-Screen"
          : builderStep === 2
            ? "Theme Graph"
            : builderStep === 3
              ? "Issuer Scope & Filings"
              : "Analytics & Ratify"
        : screen === "research"
          ? researchStep === 1
            ? "Select Questions"
            : researchStep === 2
              ? "Design & Method"
              : researchStep === 3
                ? "Execute Research"
                : researchStep === 4
                  ? "Findings & Evidence"
                  : "Memo & Hypothesis"
          : screen === "glasbox"
            ? "Glasbox Batch"
            : screen === "review"
              ? "Review & Overrides"
              : "Portfolios & Export";

  const screenSubtitle =
    screen === "builder"
      ? "Theme Builder"
      : screen === "research"
        ? "Research"
        : screen === "overview"
          ? ""
          : "Operations";
  const intro = stepIntro(screen, builderStep, researchStep, step2Tab, activeTheme?.status === "ratified");

  const cmdkActions = [
    { label: "Go to Themes & Radar", run: () => setScreen("overview") },
    { label: "Theme Builder: Define & Pre-Screen", run: () => { goTo("builder", 1); } },
    { label: "Theme Builder: Theme Graph & Schema", run: () => { goTo("builder", 2); } },
    { label: "Theme Builder: Issuer Scope & Filings", run: () => { goTo("builder", 3); } },
    { label: "Theme Builder: Analytics & Ratify", run: () => { goTo("builder", 4); } },
    { label: "Research: Select Questions", run: () => { goTo("research", 1); } },
    { label: "Research: Findings & Evidence", run: () => { goTo("research", 4); } },
    { label: "Operations: Glasbox Batch", run: () => setScreen("glasbox") },
    { label: "Operations: Review & Overrides", run: () => setScreen("review") },
    { label: "Operations: Portfolios & Export", run: () => setScreen("portfolio") },
    { label: "Action: Save Draft Workspace", run: () => saveMut.mutate() },
    { label: "Action: Start ThemeGraph", run: () => startGraphMut.mutate() },
  ].filter((a) => !cmdkQuery.trim() || a.label.toLowerCase().includes(cmdkQuery.toLowerCase()));

  const universeList: UniverseSourceOption[] = (universeSourcesQ.data?.sources ?? []).map((u) => ({
    source_id: u.source_id,
    name: u.name,
    company_count: u.company_count ?? null,
  }));
  const selectedUniverseName =
    universeList.find((u) => u.source_id === selectedUniverseId)?.name ?? "";

  const stepDots: Record<BuilderStep, DotState> = {
    1: "done",
    2: graphReady ? "done" : "idle",
    3: scope.inScopeIds.size > 0 ? "done" : "idle",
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
      <LeftPane>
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
            goTo("builder", st);
          }}
          onResearchStep={(st) => {
            goTo("research", st);
          }}
          stepDots={stepDots}
          researchDots={researchDots}
          glasboxDot="idle"
          reviewDot={review.items.some((r) => r.status === "Pending") ? "warn" : "done"}
          portfolioDot="done"
        />
      </LeftPane>

      <div className="tl-pd-body">
        {screen !== "overview" && (
        <div className="tl-pd-screen-head page-bar">
          <div className="tl-pd-head-l">
            <h1>{screenTitle}</h1>
            <span className="muted">{screenSubtitle}</span>
          </div>
          <div className="page-bar-end">
            {screen === "builder" && builderStep > 1 && (
              <button
                type="button"
                className="tl-pd-btn"
                onClick={() => (onSchema ? setStep2Tab("graph") : builderStep === 3 ? setStep2Tab("schema") : setBuilderStep(builderStep - 1))}
              >
                Back
              </button>
            )}
            {screen === "builder" && builderStep < 4 && (
              <button
                type="button"
                className="tl-pd-btn pri"
                onClick={() => (builderStep === 2 && !onSchema ? setStep2Tab("schema") : setBuilderStep((builderStep + 1) as 2 | 3 | 4))}
              >
                Next:{" "}
                {builderStep === 1
                  ? "Theme Graph"
                  : builderStep === 2
                    ? onSchema ? "Issuer Scope" : "Schema"
                    : "Analytics & Ratify"}
              </button>
            )}
            {screen === "builder" && builderStep === 4 && (
              <button
                type="button"
                className="tl-pd-btn pri"
                onClick={() => {
                  goTo("research", 1);
                }}
              >
                Open Research
              </button>
            )}
            {screen === "research" && researchStep > 1 && (
              <button
                type="button"
                className="tl-pd-btn"
                onClick={() => setResearchStep((researchStep - 1) as 1 | 2 | 3 | 4)}
              >
                Back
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
                  ? "Design & Method"
                  : researchStep === 2
                    ? "Execute Research"
                    : researchStep === 3
                      ? "Findings & Evidence"
                      : "Memo & Hypothesis"}
              </button>
            )}
          </div>
        </div>
        )}
        {/* Themes & Radar is about all themes: its title takes the place of the theme picker, and there is nothing to save. */}
        <header className={screen === "overview" ? "tl-pd-topbar tl-pd-screen-head page-bar" : "tl-pd-topbar"}>
          {screen === "overview" ? (
            <div className="tl-pd-head-l">
              <h1>{screenTitle}</h1>
            </div>
          ) : (
            <div className="tl-pd-brand">
              <select
                aria-label="Active theme"
                className="tl-pd-select"
                value={activeTheme?.taxonomy_id ?? ""}
                onChange={(e) => goTo(screen, undefined, e.target.value)}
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
          )}
          <div className="tl-pd-top-actions">
            <button type="button" className="tl-pd-btn tl-pd-top-extra" title="Open command palette" onClick={() => setCmdkOpen(true)}>
              Jump to… ⌘K
            </button>
            {canAsk && (
              <button type="button" className="tl-pd-btn tl-pd-top-extra" onClick={ask.show}>
                Ask about Theme Lab
              </button>
            )}
            <button type="button" className={`tl-pd-btn ${screen === "overview" ? "pri" : "tl-pd-top-extra"}`} onClick={() => { window.location.hash = "#/rdLab/new"; }}>
              New theme
            </button>
            {screen !== "overview" && (
              <ThemeLabSaveMenu
                items={[
                  {
                    label: saveMut.isPending ? "Saving…" : "Save draft",
                    disabled: readOnly || saveMut.isPending || workspaceQ.isPending,
                    onSelect: () => saveMut.mutate(),
                  },
                  {
                    label: "Publish theme",
                    disabled: readOnly,
                    onSelect: () => {
                      goTo("builder", 4);
                      showToast(
                        role === "approver"
                          ? "Submit or ratify the theme at the bottom of Analytics & Ratify."
                          : "Opened Analytics & Ratify. Publishing needs the approver role.",
                      );
                    },
                  },
                ]}
              />
            )}
          </div>
        </header>

        <section className="tl-pd-center" aria-label="Theme Lab workspace">

          <div className="tl-pd-center-body">
            {intro && <p className="tl-pd-intro">{intro}</p>}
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
                      <a href="#/taxonomy/library" className="tl-pd-btn">
                        Library &amp; Compare
                      </a>
                    </div>
                  </div>
                  <div className="scroll-box">
                    <table className="tl-pd-table" aria-label="Active Research Themes">
                      <thead>
                        <tr>
                          <th>Theme</th>
                          <th style={{ width: 84 }}>Kind</th>
                          <th style={{ width: 64 }}>Ver</th>
                          <th style={{ width: 84 }}>Status</th>
                          <th style={{ width: 80, textAlign: "right" }}>Activities</th>
                        </tr>
                      </thead>
                      <tbody>
                        {themes.length === 0 ? (
                          <tr>
                            <td colSpan={5} className="muted" style={{ textAlign: "center", padding: 14 }}>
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
                                  goTo("builder", 1, t.taxonomy_id);
                                }}
                              >
                                <td>
                                  <button type="button" className="tl-pd-link">{t.name}</button>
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
                              </tr>
                            );
                          })
                        )}
                      </tbody>
                    </table>
                  </div>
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
                        Schedules &amp; Signal Health
                      </a>
                    </div>
                  </div>
                  {radarQ.isError && (
                    <p role="alert" className="tl-pd-card" style={{ margin: "0 0 8px" }}>
                      The radar could not be loaded: {errorDetail(radarQ.error)}
                    </p>
                  )}
                  <div className="scroll-box">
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
                                showPanel("tl-source");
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
                                  <a
                                    href={`#/rdLab/new?name=${encodeURIComponent(t.label)}`}
                                    className="tl-pd-btn"
                                    title="Start a new theme with this signal's name"
                                    onClick={(e) => e.stopPropagation()}
                                  >
                                    New theme
                                  </a>
                                </div>
                              </td>
                            </tr>
                          ))
                        )}
                      </tbody>
                    </table>
                  </div>
                </section>
              </div>
            )}

            {screen === "builder" && (
              <div className={builderStep === 1 ? undefined : "tl-pd-pad"}>
                <ThemeLabBuilderSteps
                  step={builderStep}
                  step2Tab={step2Tab}
                  onStep2Tab={setStep2Tab}
                  activeTheme={activeTheme}
                  workspace={workspaceQ.data ?? null}
                  readOnly={readOnly}
                  scopeLens={scopeLens}
                  onChangeScopeLens={setScopeLens}
                  universeSources={universeList}
                  selectedUniverseId={selectedUniverseId}
                  onSelectUniverseId={setSelectedUniverseId}
                  excludedRegions={excludedRegions}
                  onToggleRegion={(reg) => {
                    const prev = excludedRegions;
                    const next = prev.includes(reg) ? prev.filter((x) => x !== reg) : [...prev, reg];
                    setExcludedRegions(next);
                    showToast(
                      next.includes(reg) ? `Excluded region ${reg}.` : `Restored region ${reg}.`,
                      () => setExcludedRegions(prev),
                    );
                  }}
                  excludedSectors={excludedSectors}
                  onToggleSector={(sec) => {
                    const prev = excludedSectors;
                    const next = prev.includes(sec) ? prev.filter((x) => x !== sec) : [...prev, sec];
                    setExcludedSectors(next);
                    showToast(
                      next.includes(sec) ? `Excluded sector ${sec}.` : `Restored sector ${sec}.`,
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
                    showToast(`Added data rule: ${rule.field} ${rule.op} ${rule.value}.`);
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
                  onShowFilters={() => showPanel("tl-summary")}
                  authoritySources={authoritySources}
                  onToggleAuthority={(id) =>
                    setAuthoritySources((prev) => prev.map((a) => (a.id === id ? { ...a, selected: !a.selected } : a)))
                  }
                  onInspectAuthority={(src) => {
                    setSelectedAuthority(src);
                    setSelectedActivityRule(null);
                    setSelectedSourceCitation(null);
                    showPanel("tl-source");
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
                    showPanel("tl-source");
                  }}
                  graphNodes={graphNodes}
                  graphEdges={graphEdges}
                  selectedNodeId={selectedNodeId}
                  onSelectNode={(node) => {
                    setSelectedNodeId(node.id);
                    showPanel("tl-node");
                  }}
                  onStartGraph={() => startGraphMut.mutate()}
                  startingGraph={startGraphMut.isPending}
                  onReleaseSchema={() => saveMut.mutate(true)}
                  releaseBusy={saveMut.isPending || workspaceQ.isPending}
                  schemaConfig={schemaConfig}
                  selectedSchemaFieldId={selectedSchemaFieldId}
                  onSelectSchemaField={(id) => {
                    setSelectedSchemaFieldId(id);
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
                  scope={scope}
                  exposure={exposure}
                  exposureRows={exposureRows}
                  onOverrideRow={(row) => {
                    setOverrideKey(row.key);
                    setOverrideError(null);
                    showPanel("tl-audit");
                  }}
                  onToggleScopeOverride={(issuerId, currentlyIn) => {
                    const prev = scopeOverrides;
                    setScopeOverrides({ ...prev, [issuerId]: currentlyIn ? "out" : "in" });
                    showToast(
                      currentlyIn ? "Manually excluded issuer from scope." : "Manually included issuer in scope.",
                      () => setScopeOverrides(prev),
                    );
                  }}
                  onLaunchBatch={(mode) => launchBatchMut.mutate(mode)}
                  launchingBatch={launchBatchMut.isPending}
                  onInspectCitation={(title, passage) => {
                    setSelectedAuthority(null);
                    setSelectedActivityRule(null);
                    setSelectedSourceCitation({ title, passage });
                    showPanel("tl-source");
                  }}
                />
              </div>
            )}

            {screen === "research" && (
              <div className="tl-pd-pad">
                <ResearchStepsPane
                  step={researchStep}
                  activeThemeName={activeTheme ? `${activeTheme.name} v${activeTheme.version}` : "Clean Hydrogen Economy v1"}
                  readOnly={readOnly}
                  exposure={exposure}
                  exposureRows={exposureRows}
                  boms={boms}
                  bomError={bomError}
                  onInspectCitation={(title, passage) => {
                    setSelectedAuthority(null);
                    setSelectedActivityRule(null);
                    setSelectedSourceCitation({ title, passage });
                    showPanel("tl-source");
                  }}
                  onNotify={(m) => showToast(m)}
                />
              </div>
            )}

            {screen === "glasbox" && (
              <div className="tl-pd-pad">
                <ThemeLabGlasboxPane run={glasbox} startedMode={startedHere?.mode ?? null} />
              </div>
            )}

            {screen === "review" && (
              <div className="tl-pd-pad">
                <ThemeLabReviewQueuePane
                  items={review.items}
                  readOnly={readOnly}
                  error={review.error}
                  loading={review.loading}
                  noRun={review.noRun}
                  deciding={review.deciding}
                  onDecide={review.decide}
                  onInspectSource={(title, passage) => {
                    setSelectedAuthority(null);
                    setSelectedActivityRule(null);
                    setSelectedSourceCitation({ title, passage });
                    showPanel("tl-source");
                  }}
                />
              </div>
            )}

            {screen === "portfolio" && (
              <div className="tl-pd-pad">
                <ThemeLabPortfoliosPane activeTheme={activeTheme} exposureRows={exposureRows} />
              </div>
            )}
          </div>
        </section>

      </div>

      <PanelPortal id="tl-summary">
        <SummaryPane
          activeTheme={activeTheme}
          selectedUniverseName={selectedUniverseName}
          cascadeSteps={scope.steps}
          inScopeCount={scope.inScopeIds.size}
          totalUniverseCount={scope.baseCount}
          regionsExcludedCount={excludedRegions.length}
          sectorsExcludedCount={excludedSectors.length}
          mcapMin={mcapMin}
          mcapMax={mcapMax}
        />
      </PanelPortal>
      <PanelPortal id="tl-node">
        <NodePane selectedNode={selectedNode} role={role} approving={approveNodeMut.isPending} error={nodeError} onApprove={(n) => approveNodeMut.mutate(n)} />
      </PanelPortal>
      <PanelPortal id="tl-source">
        <SourcePane
          selectedAuthority={selectedAuthority}
          selectedActivityRule={selectedActivityRule}
          selectedSourceCitation={selectedSourceCitation}
          selectedCandidateLabel={selectedCandidate?.label ?? null}
          selectedCandidateTheme={selectedCandidate ?? undefined}
        />
      </PanelPortal>
      <PanelPortal id="tl-audit">
        <AuditPane
          selectedRow={overrideRow}
          readOnly={readOnly}
          saving={overrideMut.isPending}
          error={overrideError}
          onReload={() => {
            setOverrideError(null);
            void qc.invalidateQueries({ queryKey: ["rd-lab-workspace", activeTheme?.taxonomy_id] });
          }}
          onSaveOverride={(row, tier, rationale) => overrideMut.mutate({ row, tier, rationale })}
          auditEntries={auditEntries}
        />
      </PanelPortal>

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
