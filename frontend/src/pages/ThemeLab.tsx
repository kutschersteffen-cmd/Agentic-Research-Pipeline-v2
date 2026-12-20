import "../styles/themeLabProposalD.css";
import { useContext, useEffect, useMemo, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useLocation } from "react-router-dom";
import { api } from "../api/client";
import { typedApi, unwrap } from "../api/typedClient";
import type { components } from "../api/schema.gen";
import { DownstreamHandoffPanel } from "../components/DownstreamHandoffPanel";
import { GovernanceControls } from "../components/GovernanceControls";
import { ThemeConcentrationPanel } from "../components/ThemeConcentrationPanel";
import { ThemeLabBuilderSteps } from "../components/theme_lab/ThemeLabBuilderSteps";
import {
  ThemeLabLeftPane,
  type BuilderStep,
  type DotState,
  type ResearchStepNum,
  type WorkbenchScreen,
} from "../components/theme_lab/ThemeLabLeftPane";
import {
  ThemeLabRightPane,
  type InspectedNode,
  type InspectedSource,
  type RightTab,
} from "../components/theme_lab/ThemeLabRightPane";
import { SignalChart } from "../components/workbench/SignalChart";
import { activatable } from "../lib/activatable";
import { PanelShowContext, useContextSelection, type PanelSelection } from "../lib/contextPanel";
import { flagLabel, flagLine, one, statusLabel } from "../lib/radar";
import { labHref, labSelection } from "../lib/themeFlow";
import { flaggedFirst, latestThemes, signalOf } from "../lib/themeLab";
import { errorDetail } from "../lib/themeLayers";
import { useThemeSetup } from "../lib/themeSetup";
import { AskPanelContext } from "../lib/useAskChat";
import { useRadar } from "../lib/useRadar";
import { useThemeGraph } from "../lib/useThemeGraph";
import type { RadarTheme, Taxonomy } from "../types";

const NONE: RadarTheme[] = [];

const GLASBOX_STAGES = [
  ["01 · Rules & Cheap Filters", "$0 deterministic pre-funnel & L1 reuse"],
  ["02 · Read & Parse", "Docling / hybrid PDF & HTML chunking"],
  ["03 · Funnel (Embed → Rerank → Role-NLI)", "Producer vs Customer vs Future JV"],
  ["04 · Extract", "LLM extraction on passing pairs only"],
  ["05 · Cross-Model Verify", "Independent citation & math verification"],
  ["06 · Tiering & Audit Commit", "Deterministic buckets & JSONB commit"],
] as const;

const RESEARCH_QUESTIONS: Array<[string, string, string, "Supported" | "Partial" | "Missing"]> = [
  ["Q1", "Structure", "Which activities sit Upstream, Core, and Downstream?", "Supported"],
  ["Q2", "Structure", "Which NACE 2.1 / CPA 2.1 / HS 2022 codes map to each activity?", "Supported"],
  ["Q3", "Coverage", "Which issuers are excluded at $0 via 100%-covered granular data?", "Supported"],
  ["Q4", "Materiality", "What share of issuer revenue & CapEx is attributable to in-scope activities?", "Partial"],
  ["Q5", "Momentum", "Which issuers show accelerating YoY revenue/order intake & BtB ≥ gate?", "Supported"],
  ["Q6", "Commitment", "Which diversified issuers commit CapEx share above revenue share?", "Supported"],
  ["Q7", "Transmission", "How does a supply shock propagate hop-by-hop across the ThemeGraph?", "Supported"],
  ["Q8", "Materials", "Which critical materials and cited BoM intensities bottleneck target tech?", "Supported"],
  ["Q9", "Scenario", "What material tonnage is required at a target MW deployment scale?", "Supported"],
  ["Q10", "Roles", "Does Role-NLI separate Active Producers from Customers and Future JVs?", "Supported"],
  ["Q11", "Staleness", "Which verified issuers have newer filings requiring delta re-extraction?", "Partial"],
  ["Q12", "Portfolio", "What is deduplicated vs. raw-sum portfolio concentration across themes?", "Supported"],
  ["Q13", "Portfolio", "How much portfolio weight remains unquantified in the denominator?", "Supported"],
  ["Q14", "Governance", "Are all exposure overrides backed by rationale and Four-Eyes sign-off?", "Supported"],
  ["Q15", "Compliance", "Are MNPI-derived citations isolated and redacted on public exports?", "Supported"],
  ["Q16", "Research", "What IC-ready thesis, risks, and explicit data gaps remain pinned?", "Supported"],
];

type CascadeResult = components["schemas"]["PreFilterCascadeResult"];
type BomLine = components["schemas"]["BomLine"];

/** `#/rdLab` — Proposal D Unified Theme Lab Workbench (Meridian Research v2 × ARP v2 Argus View). */
export function ThemeLab({ canAsk }: { canAsk: boolean }) {
  const ask = useContext(AskPanelContext);
  const showPanel = useContext(PanelShowContext);
  const queryClient = useQueryClient();

  const [screen, setScreen] = useState<WorkbenchScreen>("overview");
  const [builderStep, setBuilderStep] = useState<BuilderStep>(1);
  const [researchStep, setResearchStep] = useState<ResearchStepNum>(1);
  const [builderOpen, setBuilderOpen] = useState(true);
  const [researchOpen, setResearchOpen] = useState(false);
  const [rightTab, setRightTab] = useState<RightTab>("summary");
  const [query, setQuery] = useState("");
  const [activeThemeId, setActiveThemeId] = useState<string>("");
  const [cascade, setCascade] = useState<CascadeResult | null>(null);
  const [inspectedNode, setInspectedNode] = useState<InspectedNode | null>(null);
  const [inspectedSource, setInspectedSource] = useState<InspectedSource | null>(null);
  const [synthesizing, setSynthesizing] = useState(false);
  const [toast, setToast] = useState<string | null>(null);

  // 5-step Research state
  const [selectedQs, setSelectedQs] = useState<string[]>(["Q1", "Q5", "Q6", "Q8", "Q9", "Q12", "Q16"]);
  const [mwScale, setMwScale] = useState(1000);
  const [btbGate, setBtbGate] = useState(1.15);
  const [researchRan, setResearchRan] = useState(false);
  const [memoDraft, setMemoDraft] = useState("");
  const [savedMemos, setSavedMemos] = useState<string[]>([]);

  const taxonomies = useQuery({
    queryKey: ["taxonomies"],
    queryFn: async () => (await api.listTaxonomies()).taxonomies as Taxonomy[],
  });
  const radar = useRadar();
  const selected = labSelection(useLocation().search);
  const showRef = useRef(showPanel);
  showRef.current = showPanel;
  const selectedKey = selected ? `${selected.kind}:${selected.id}` : null;
  useEffect(() => {
    if (selectedKey) showRef.current();
  }, [selectedKey]);

  const allThemes = latestThemes(taxonomies.data ?? []);
  const radarThemes = radar.data?.themes ?? NONE;
  const allCandidates = flaggedFirst(radarThemes);
  const q = query.trim().toLowerCase();
  const themes = q ? allThemes.filter((t) => t.name.toLowerCase().includes(q) || t.status.toLowerCase().includes(q)) : allThemes;
  const candidates = q ? allCandidates.filter((c) => c.label.toLowerCase().includes(q) || (c.flag ?? "").toLowerCase().includes(q)) : allCandidates;

  const activeTheme = allThemes.find((t) => t.taxonomy_id === activeThemeId) ?? allThemes[0] ?? null;
  const selectedTheme = selected?.kind === "theme" ? allThemes.find((t) => t.taxonomy_id === selected.id) : undefined;
  const selectedCandidate = selected?.kind === "candidate" ? radarThemes.find((t) => t.radar_id === selected.id) : undefined;

  const setup = useThemeSetup(activeTheme?.taxonomy_id ?? "draft_theme");
  const graph = useThemeGraph(activeTheme?.taxonomy_id ?? "", activeTheme?.version ?? 1);
  const graphNodes = useMemo(
    () => ((graph.data as { nodes?: Array<Record<string, unknown>> } | undefined)?.nodes ?? []) as Array<{
      node_id?: string;
      id?: string;
      label?: string;
      name?: string;
      kind?: string;
      status?: string;
      description?: string;
    }>,
    [graph.data],
  );
  const hasGraph = graphNodes.length > 0;

  const bomsQuery = useQuery({
    queryKey: ["theme-boms", activeTheme?.taxonomy_id, activeTheme?.version],
    enabled: Boolean(activeTheme),
    queryFn: async () => {
      if (!activeTheme) return [] as BomLine[];
      const res = await typedApi.GET("/api/boms/{taxonomy_id}/{version}", {
        params: { path: { taxonomy_id: activeTheme.taxonomy_id, version: activeTheme.version } },
      });
      const boms = (res.data as { boms?: Array<{ lines?: BomLine[] }> } | undefined)?.boms ?? [];
      return boms.flatMap((b) => b.lines ?? []);
    },
  });

  // Keep ContextPanel selection synced for `#/rdLab?candidate=...` / `#/rdLab?theme=...`
  const panel = useMemo<PanelSelection | null>(() => {
    if (selectedTheme) {
      return {
        title: selectedTheme.name,
        detail: `v${selectedTheme.version} · ${selectedTheme.status}`,
        tabs: {},
        panes: [
          {
            id: "theme",
            label: "Theme",
            content: <ThemeDetail theme={selectedTheme} signal={signalOf(selectedTheme.name, radarThemes)} />,
          },
        ],
      };
    }
    if (selectedCandidate) {
      return {
        title: selectedCandidate.label,
        detail: flagLine(selectedCandidate),
        tabs: {},
        panes: [{ id: "theme", label: "Theme", content: <CandidateDetail theme={selectedCandidate} /> }],
      };
    }
    return null;
  }, [selectedTheme, selectedCandidate, radarThemes]);
  useContextSelection(panel);

  const select = (kind: "theme" | "candidate", id: string) => {
    window.location.hash = labHref(kind, id);
    if (kind === "candidate") setRightTab("source");
  };

  async function synthesizeGraph() {
    if (!activeTheme) return;
    setSynthesizing(true);
    try {
      unwrap(
        await typedApi.POST("/api/theme-graph/{taxonomy_id}/{version}/synthesize", {
          params: { path: { taxonomy_id: activeTheme.taxonomy_id, version: activeTheme.version } },
          body: { run_shacl: true },
        }),
      );
      await queryClient.invalidateQueries({ queryKey: ["theme-graph", activeTheme.taxonomy_id, activeTheme.version] });
      setToast("ThemeGraph synthesized.");
    } catch (err) {
      setToast(`Synthesis failed: ${errorDetail(err)}`);
    } finally {
      setSynthesizing(false);
    }
  }

  const stepDots: Record<BuilderStep, DotState> = {
    1: activeTheme?.theme.description ? "done" : "run",
    2: hasGraph ? "done" : "idle",
    3: cascade ? "done" : "idle",
    4: activeTheme?.status === "ratified" ? "done" : "idle",
  };
  const researchDots: Record<ResearchStepNum, DotState> = {
    1: selectedQs.length > 0 ? "done" : "warn",
    2: "done",
    3: researchRan ? "done" : "idle",
    4: researchRan ? "done" : "idle",
    5: savedMemos.length > 0 ? "done" : "idle",
  };

  const headMeta = (() => {
    if (screen === "overview") {
      return {
        title: "Theme Lab",
        sub: `Themes & Radar · ${allThemes.length} themes · ${allCandidates.length} candidates`,
        action: (
          <button type="button" className="tl-pd-btn pri" onClick={() => { setScreen("builder"); setBuilderStep(1); }}>
            Open Theme Builder →
          </button>
        ),
      };
    }
    if (screen === "builder") {
      const titles: Record<BuilderStep, [string, string]> = {
        1: ["1. Define & Pre-Screen", "Theme Builder · Step 1 of 4"],
        2: ["2. ThemeGraph", "Theme Builder · Step 2 of 4"],
        3: ["3. Issuer Scope & Filings", "Theme Builder · Step 3 of 4"],
        4: ["4. Analytics & Ratify", "Theme Builder · Step 4 of 4"],
      };
      const [title, sub] = titles[builderStep];
      return {
        title,
        sub,
        action: (
          <>
            {builderStep > 1 && (
              <button type="button" className="tl-pd-btn" onClick={() => setBuilderStep((builderStep - 1) as BuilderStep)}>
                ← Back
              </button>
            )}
            {builderStep < 4 ? (
              <button type="button" className="tl-pd-btn pri" onClick={() => setBuilderStep((builderStep + 1) as BuilderStep)}>
                {builderStep === 1 ? "Next: ThemeGraph →" : builderStep === 2 ? "Next: Issuer Scope →" : "Next: Analytics & Ratify →"}
              </button>
            ) : (
              <button type="button" className="tl-pd-btn pri" onClick={() => { setScreen("research"); setResearchOpen(true); }}>
                Open Research →
              </button>
            )}
          </>
        ),
      };
    }
    if (screen === "research") {
      return {
        title: `${researchStep}. ${["Select Questions", "Design & Method", "Execute Research", "Findings & Evidence", "Memo & Hypothesis"][researchStep - 1]}`,
        sub: `Research · Step ${researchStep} of 5 · ${selectedQs.length} questions`,
        action: (
          <>
            {researchStep > 1 && (
              <button type="button" className="tl-pd-btn" onClick={() => setResearchStep((researchStep - 1) as ResearchStepNum)}>
                ← Back
              </button>
            )}
            {researchStep < 5 && (
              <button type="button" className="tl-pd-btn pri" onClick={() => setResearchStep((researchStep + 1) as ResearchStepNum)}>
                Next Step →
              </button>
            )}
          </>
        ),
      };
    }
    if (screen === "glasbox") {
      return {
        title: "Glasbox Batch",
        sub: "6-stage transparent pipeline (Rules → Parse → Funnel Role-NLI → Extract → Verify → Commit)",
        action: <a className="tl-pd-btn pri" href="#/rdLab/match">Open Live Runs →</a>,
      };
    }
    if (screen === "review") {
      return {
        title: "Review & Overrides",
        sub: "Mandatory-rationale overrides & Four-Eyes governance",
        action: null,
      };
    }
    return {
      title: "Portfolios & Export",
      sub: "Deduplicated cross-theme concentration & StewardIQ cohort handoff",
      action: null,
    };
  })();

  return (
    <div className="tl-pd">
      <header className="tl-pd-topbar">
        <div className="tl-pd-brand-wrap">
          <button type="button" className="tl-pd-brand-mark" onClick={() => setScreen("overview")}>
            <span className="tl-pd-brand-sq" aria-hidden="true">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
                <path d="M3 17l6-6 4 4 8-8M14 7h7v7" />
              </svg>
            </span>
            <span>
              <span className="tl-pd-brand-title">THEME LAB</span>
              <span className="tl-pd-brand-sub">ARP v2 Research</span>
            </span>
          </button>
          <span className="dim">/</span>
          <select
            className="tl-pd-inp"
            aria-label="Switch active theme"
            value={activeTheme?.taxonomy_id ?? ""}
            onChange={(e) => setActiveThemeId(e.target.value)}
          >
            {allThemes.length === 0 ? (
              <option value="">No saved themes yet</option>
            ) : (
              allThemes.map((t) => (
                <option key={t.taxonomy_id} value={t.taxonomy_id}>
                  {t.name} (v{t.version})
                </option>
              ))
            )}
          </select>
          <span className={`tl-pd-badge ${activeTheme?.status === "ratified" ? "grn" : "acc"}`}>
            {activeTheme?.status ?? "draft"}
          </span>
        </div>

        <div className="tl-pd-top-actions">
          <button type="button" className="tl-pd-btn pri" onClick={() => { window.location.hash = "#/rdLab/new"; }}>
            New theme
          </button>
          {canAsk && (
            <button type="button" className="tl-pd-btn" onClick={ask.show}>
              Ask about Theme Lab
            </button>
          )}
          <button
            type="button"
            className="tl-pd-btn"
            onClick={() => setToast(`Draft state synced (${setup.synced ? `v${setup.version}` : "local"}).`)}
          >
            Save Draft
          </button>
        </div>
      </header>

      <div className="tl-pd-workspace">
        <ThemeLabLeftPane
          versionLabel={activeTheme ? `v${activeTheme.version}` : "v1"}
          screen={screen}
          builderStep={builderStep}
          researchStep={researchStep}
          builderOpen={builderOpen}
          researchOpen={researchOpen}
          onToggleBuilder={() => setBuilderOpen((v) => !v)}
          onToggleResearch={() => setResearchOpen((v) => !v)}
          onScreen={(s) => {
            setScreen(s);
            if (s === "builder") setBuilderOpen(true);
            if (s === "research") setResearchOpen(true);
          }}
          onBuilderStep={(n) => {
            setScreen("builder");
            setBuilderOpen(true);
            setBuilderStep(n);
          }}
          onResearchStep={(n) => {
            setScreen("research");
            setResearchOpen(true);
            setResearchStep(n);
          }}
          stepDots={stepDots}
          researchDots={researchDots}
          glasboxDot="idle"
          reviewDot="done"
          portfolioDot="done"
        />

        <div className="tl-pd-center">
          <div className="tl-pd-screen-head">
            <div className="tl-pd-head-l">
              <h1>{headMeta.title}</h1>
              <span className="mono dim" style={{ fontSize: 11 }}>{headMeta.sub}</span>
            </div>
            <div className="tl-pd-head-r">
              {toast && <span className="mono dim" role="status">{toast}</span>}
              {headMeta.action}
            </div>
          </div>

          <div className="tl-pd-scroll">
            {screen === "overview" && (
              <>
                <section className="tl-pd-sec" aria-labelledby="tl-themes">
                  <div className="tl-pd-sec-head">
                    <h2 id="tl-themes" className="tl-pd-sec-title">
                      Themes <span className="mono dim">{themes.length}</span>
                    </h2>
                    <input
                      type="search"
                      className="tl-pd-inp"
                      style={{ width: 240 }}
                      aria-label="Filter themes and candidates"
                      placeholder="Filter themes or radar candidates…"
                      value={query}
                      onChange={(e) => setQuery(e.target.value)}
                    />
                  </div>
                  {taxonomies.isError && (
                    <p className="error-text" role="alert">The themes could not be loaded: {errorDetail(taxonomies.error)}</p>
                  )}
                  <table className="tl-pd-table" aria-label="Themes">
                    <thead>
                      <tr>
                        <th>Theme</th>
                        <th>Version</th>
                        <th>Status</th>
                        <th>Activities</th>
                        <th>Action</th>
                      </tr>
                    </thead>
                    <tbody>
                      {themes.map((t) => (
                        <tr
                          key={t.taxonomy_id}
                          className={`click${activeTheme?.taxonomy_id === t.taxonomy_id ? " sel" : ""}`}
                          {...activatable(() => {
                            setActiveThemeId(t.taxonomy_id);
                            select("theme", t.taxonomy_id);
                          })}
                        >
                          <td><strong>{t.name}</strong></td>
                          <td className="mono">v{t.version}</td>
                          <td>
                            <span className={`tl-pd-badge ${t.status === "ratified" ? "grn" : "acc"}`}>
                              {t.status === "ratified" && t.ratified_by ? `ratified by ${t.ratified_by}` : t.status}
                            </span>
                          </td>
                          <td className="mono">{t.theme.activities.length}</td>
                          <td>
                            <button
                              type="button"
                              className="tl-pd-btn"
                              onClick={(e) => {
                                e.stopPropagation();
                                setActiveThemeId(t.taxonomy_id);
                                setScreen("builder");
                                setBuilderStep(1);
                              }}
                            >
                              Build →
                            </button>
                          </td>
                        </tr>
                      ))}
                      {themes.length === 0 && (
                        <tr>
                          <td colSpan={5} className="dim">
                            {taxonomies.isPending ? "Loading the themes…" : q ? "No themes match." : "No themes yet. Start one with New theme."}
                          </td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </section>

                <section className="tl-pd-sec" aria-labelledby="tl-candidates">
                  <h2 id="tl-candidates" className="tl-pd-sec-title">
                    Candidates <span className="mono dim">{candidates.length}</span>
                  </h2>
                  {radar.isError && (
                    <p className="error-text" role="alert">The radar could not be loaded: {errorDetail(radar.error)}</p>
                  )}
                  <table className="tl-pd-table" aria-label="Candidates">
                    <thead>
                      <tr>
                        <th>Candidate</th>
                        <th>Flag</th>
                        <th>Burst</th>
                        <th>Companies</th>
                        <th>Status</th>
                      </tr>
                    </thead>
                    <tbody>
                      {candidates.map((t) => (
                        <tr
                          key={t.radar_id}
                          className={`click${selectedCandidate?.radar_id === t.radar_id ? " sel" : ""}`}
                          {...activatable(() => select("candidate", t.radar_id))}
                        >
                          <td>{t.label}</td>
                          <td>{flagLabel(t.flag)}</td>
                          <td className="mono">{one(t.burst)}</td>
                          <td className="mono">{t.company_count}</td>
                          <td className="dim">{statusLabel(t.status)}</td>
                        </tr>
                      ))}
                      {candidates.length === 0 && (
                        <tr>
                          <td colSpan={5} className="dim">
                            {radar.isPending ? "Loading the radar…" : q ? "No candidates match." : "No candidates yet. Run a scan on Theme Radar."}
                          </td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </section>
              </>
            )}

            {screen === "builder" && (
              <ThemeLabBuilderSteps
                step={builderStep}
                activeTheme={activeTheme}
                setupValues={setup.values}
                setupVersion={setup.version}
                onChangeSetup={setup.change}
                graphNodes={graphNodes}
                hasGraph={hasGraph}
                onSynthesizeGraph={synthesizeGraph}
                synthesizing={synthesizing}
                onInspectNode={(node) => {
                  setInspectedNode(node);
                  setRightTab("node");
                }}
                onInspectSource={(src) => {
                  setInspectedSource(src);
                  setRightTab("source");
                }}
                cascade={cascade}
                onCascade={(c) => {
                  setCascade(c);
                  setRightTab("summary");
                }}
                onGoStep={setBuilderStep}
              />
            )}

            {screen === "research" && (
              <section className="tl-pd-sec" aria-label="Theme Lab Research">
                {researchStep === 1 && (
                  <>
                    <h2 className="tl-pd-sec-title">16 Core Research Questions</h2>
                    <table className="tl-pd-table" aria-label="Research questions">
                      <thead>
                        <tr>
                          <th>Pick</th>
                          <th>ID</th>
                          <th>Question</th>
                          <th>Readiness</th>
                        </tr>
                      </thead>
                      <tbody>
                        {RESEARCH_QUESTIONS.map(([id, cat, title, readiness]) => (
                          <tr key={id}>
                            <td>
                              <input
                                type="checkbox"
                                aria-label={`Select ${id}`}
                                checked={selectedQs.includes(id)}
                                onChange={() =>
                                  setSelectedQs((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id]))
                                }
                              />
                            </td>
                            <td className="mono">{id}</td>
                            <td>
                              <strong>{title}</strong> <span className="dim mono">({cat})</span>
                            </td>
                            <td>
                              <span className={`tl-pd-badge ${readiness === "Supported" ? "grn" : "acc"}`}>{readiness}</span>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </>
                )}

                {researchStep === 2 && (
                  <div className="tl-pd-row-2">
                    <div className="tl-pd-field">
                      <label className="tl-pd-field-lbl" htmlFor="pd-btb">Book-to-Bill Gate (Q5)</label>
                      <input id="pd-btb" className="tl-pd-inp mono" type="number" step="0.05" value={btbGate} onChange={(e) => setBtbGate(Number(e.target.value) || 0)} />
                    </div>
                    <div className="tl-pd-field">
                      <label className="tl-pd-field-lbl" htmlFor="pd-mw">BoM Scenario Scale MW (Q9)</label>
                      <input id="pd-mw" className="tl-pd-inp mono" type="number" step="100" value={mwScale} onChange={(e) => setMwScale(Number(e.target.value) || 0)} />
                    </div>
                  </div>
                )}

                {researchStep === 3 && (
                  <>
                    <p className="dim">{selectedQs.length} deterministic modules queued ($0 replay · zero gap imputation).</p>
                    <div>
                      <button type="button" className="tl-pd-btn steel" onClick={() => setResearchRan(true)}>
                        ▶ Execute Selected Research ($0)
                      </button>
                    </div>
                    {researchRan && <p className="mono" role="status">Completed {selectedQs.length} modules at $0.00.</p>}
                  </>
                )}

                {researchStep === 4 && (
                  <table className="tl-pd-table" aria-label="Research findings">
                    <thead>
                      <tr>
                        <th>Module</th>
                        <th>Gate / Scale</th>
                        <th>Output</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr><td>Q5 Momentum</td><td className="mono">BtB ≥ {btbGate}</td><td>Deterministic order-intake gate (zero imputation).</td></tr>
                      <tr><td>Q8–Q9 BoM Scaler</td><td className="mono">{mwScale} MW</td><td className="mono">~{Math.round(mwScale * 0.45)} kg Pt · ~{Math.round(mwScale * 0.12)} kg Ir</td></tr>
                      <tr><td>Q12–Q13 Concentration</td><td className="mono">Deduplicated</td><td>Overlapping issuers counted once; unquantified weight preserved.</td></tr>
                    </tbody>
                  </table>
                )}

                {researchStep === 5 && (
                  <>
                    <div className="tl-pd-field">
                      <label className="tl-pd-field-lbl" htmlFor="pd-memo">Q16 Thesis &amp; Caveats</label>
                      <textarea id="pd-memo" className="tl-pd-inp" rows={4} value={memoDraft} placeholder="Summarize conclusions pinned to this theme version…" onChange={(e) => setMemoDraft(e.target.value)} />
                    </div>
                    <div>
                      <button
                        type="button"
                        className="tl-pd-btn pri"
                        disabled={!memoDraft.trim()}
                        onClick={() => {
                          setSavedMemos((p) => [memoDraft.trim(), ...p]);
                          setMemoDraft("");
                        }}
                      >
                        Save Hypothesis
                      </button>
                    </div>
                    {savedMemos.map((m, i) => (
                      <div key={i} className="tl-pd-paper">{m}</div>
                    ))}
                  </>
                )}
              </section>
            )}

            {screen === "glasbox" && (
              <section className="tl-pd-sec" aria-label="Glasbox 6-stage pipeline">
                <h2 className="tl-pd-sec-title">6-Stage Transparent Batch Engine</h2>
                <div className="tl-pd-stages">
                  {GLASBOX_STAGES.map(([name, desc]) => (
                    <div key={name} className="tl-pd-stage">
                      <strong>{name}</strong>
                      <span>{desc}</span>
                    </div>
                  ))}
                </div>
              </section>
            )}

            {screen === "review" && (
              <section className="tl-pd-sec" aria-label="Review and Overrides">
                <GovernanceControls
                  taxonomyId={activeTheme?.taxonomy_id ?? "draft_theme"}
                  companyCount={activeTheme?.theme.activities.length ?? 0}
                  initialWorkspace={{
                    taxonomy_id: activeTheme?.taxonomy_id ?? "draft_theme",
                    version: setup.version,
                    sources: setup.values.sources,
                    graph_enabled: setup.values.graph,
                    roles: setup.values.roles,
                    depth: setup.values.depth,
                    descoped_activity_ids: setup.values.descoped_activity_ids,
                    regions_excluded: setup.values.regions_excluded,
                    sectors_excluded: setup.values.sectors_excluded,
                    market_cap_min_usd_m: setup.values.market_cap_min_usd_m,
                    market_cap_max_usd_m: setup.values.market_cap_max_usd_m,
                    inclusion_rules: [],
                    exclusion_rules: [],
                    universe_source_id: setup.values.universe_source_id,
                    data_rules: setup.values.data_rules,
                    lifecycle_state: activeTheme?.status === "ratified" ? "ratified" : "draft",
                    taxonomy_version: activeTheme?.version ?? 1,
                    submitted_by: null,
                    ratified_by: activeTheme?.ratified_by ?? null,
                    ratified_at: null,
                    override_log: [],
                    mnpi_doc_ids: [],
                    updated_by: null,
                    updated_at: null,
                  }}
                />
              </section>
            )}

            {screen === "portfolio" && (
              <>
                <section className="tl-pd-sec" aria-label="Portfolio concentration">
                  <ThemeConcentrationPanel />
                </section>
                <section className="tl-pd-sec" aria-label="StewardIQ and downstream handoffs">
                  <DownstreamHandoffPanel
                    taxonomyId={activeTheme?.taxonomy_id ?? "draft_theme"}
                    taxonomyVersion={activeTheme?.version ?? 1}
                  />
                </section>
              </>
            )}
          </div>
        </div>

        <ThemeLabRightPane
          tab={rightTab}
          onTab={setRightTab}
          activeTheme={activeTheme}
          setupValues={setup.values}
          hasGraph={hasGraph}
          cascade={cascade}
          inspectedNode={inspectedNode}
          bomLines={bomsQuery.data ?? []}
          inspectedSource={inspectedSource}
          inspectedCandidate={selectedCandidate ?? null}
          auditEntries={[]}
        />
      </div>
    </div>
  );
}

function ThemeDetail({ theme, signal }: { theme: Taxonomy; signal: RadarTheme | undefined }) {
  return (
    <div className="tl-detail">
      <SignalChart theme={signal} label={theme.name} />
      <p>{theme.theme.description || "No description."}</p>
      <dl>
        <dt>Version</dt><dd>v{theme.version} · {theme.status}</dd>
        <dt>Activities</dt><dd>{theme.theme.activities.length}</dd>
        <dt>Method</dt><dd>{theme.derivation_method.replace(/_/g, " ")}</dd>
      </dl>
      <p><a href={`#/taxonomy/theme/${encodeURIComponent(theme.taxonomy_id)}/activities`}>Open the theme</a></p>
    </div>
  );
}

function CandidateDetail({ theme }: { theme: RadarTheme }) {
  return (
    <div className="tl-detail">
      <SignalChart theme={theme} label={theme.label} />
      <p>{flagLine(theme)}</p>
      {theme.labels.length > 0 && <p className="muted">{theme.labels.join(" · ")}</p>}
      <p><a href={`#/emergingThemes/${encodeURIComponent(theme.radar_id)}`}>Open in Theme Radar</a></p>
    </div>
  );
}
