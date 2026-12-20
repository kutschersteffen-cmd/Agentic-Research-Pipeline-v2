import { useEffect, useState } from "react";
import { typedApi, unwrap } from "../../api/typedClient";
import type { components } from "../../api/schema.gen";
import { errorDetail } from "../../lib/themeLayers";
import type { SetupValues } from "../../lib/themeSetup";
import { toggledList } from "../../lib/toggledList";
import type { Taxonomy } from "../../types";
import { GovernanceControls } from "../GovernanceControls";
import { PreFlightCheck } from "../PreFlightCheck";
import type { BuilderStep } from "./ThemeLabLeftPane";
import type { InspectedNode, InspectedSource } from "./ThemeLabRightPane";

const REGIONS = ["North America", "Europe", "APAC Developed", "EM / RoW"] as const;
const SECTORS = [
  "Industrials",
  "Utilities",
  "Energy",
  "Materials",
  "Information Technology",
  "Financials",
  "Health Care",
  "Consumer Staples",
] as const;

const STANDARD_FIELDS: Array<{ id: string; label: string }> = [
  { id: "revenue_usd_m", label: "Revenue ($M)" },
  { id: "rd_pct_rev", label: "R&D % of Revenue" },
  { id: "capex_pct_rev", label: "CapEx % of Revenue" },
  { id: "ebitda_margin_pct", label: "EBITDA Margin %" },
  { id: "debt_to_ebitda", label: "Net Debt / EBITDA" },
  { id: "coal_rev_pct", label: "Thermal Coal Revenue %" },
];

const SCHEMA_METRICS = [
  ["Activity Revenue Share", "number", "%", "revenue attributable to activity"],
  ["Activity CapEx Share", "number", "%", "capital expenditure allocated to activity"],
  ["Order Intake / Backlog", "number", "$M", "electrolyser / project order backlog"],
  ["Active Producer Role (NLI)", "enum", "role", "Active Producer vs Customer vs Future JV"],
];

type UniverseSource = components["schemas"]["UniverseSourceEntry"];
type CascadeResult = components["schemas"]["PreFilterCascadeResult"];
type DataRuleRecord = components["schemas"]["DataRule"];
type SourceCandidate = components["schemas"]["SourceCandidate"];
type GraphNode = { node_id?: string; id?: string; label?: string; name?: string; kind?: string; status?: string; description?: string };

interface Props {
  step: BuilderStep;
  activeTheme: Taxonomy | null;
  setupValues: SetupValues;
  setupVersion: number;
  onChangeSetup: (patch: Partial<SetupValues>) => void;
  graphNodes: GraphNode[];
  hasGraph: boolean;
  onSynthesizeGraph: () => Promise<void>;
  synthesizing: boolean;
  onInspectNode: (node: InspectedNode) => void;
  onInspectSource: (src: InspectedSource) => void;
  cascade: CascadeResult | null;
  onCascade: (c: CascadeResult) => void;
  onGoStep: (n: BuilderStep) => void;
}

/** Proposal D Steps 1–4 of Theme Builder, wired directly to the Slice 1–6 FastAPI endpoints. */
export function ThemeLabBuilderSteps({
  step,
  activeTheme,
  setupValues,
  setupVersion,
  onChangeSetup,
  graphNodes,
  hasGraph,
  onSynthesizeGraph,
  synthesizing,
  onInspectNode,
  onInspectSource,
  cascade,
  onCascade,
  onGoStep,
}: Props) {
  const taxonomyId = activeTheme?.taxonomy_id ?? "draft_theme";
  const [kind, setKind] = useState<"activity" | "risk">("activity");
  const [thesis, setThesis] = useState<string>(activeTheme?.theme.description ?? "");
  const [sources, setSources] = useState<UniverseSource[]>([]);
  const [candidates, setCandidates] = useState<SourceCandidate[]>([]);
  const [discoverBusy, setDiscoverBusy] = useState(false);
  const [discoverErr, setDiscoverErr] = useState<string | null>(null);
  const [cascadeBusy, setCascadeBusy] = useState(false);
  const [cascadeErr, setCascadeErr] = useState<string | null>(null);

  const [newField, setNewField] = useState<string>(STANDARD_FIELDS[0].id);
  const [newOp, setNewOp] = useState<"gte" | "lte" | "gt" | "lt">("gte");
  const [newVal, setNewVal] = useState<string>("10");

  const [inScopeTerms, setInScopeTerms] = useState<string[]>(() =>
    activeTheme?.theme.activities.map((a) => a.name) ?? ["Electrolyser OEM", "Hydrogen Storage"],
  );
  const [outScopeTerms, setOutScopeTerms] = useState<string[]>(["Unabated Grey Hydrogen", "LNG Terminals"]);
  const [inDraft, setInDraft] = useState("");
  const [outDraft, setOutDraft] = useState("");

  // Step 2 sub-view
  const [step2View, setStep2View] = useState<"graph" | "schema">("graph");
  const [k1, setK1] = useState(25);
  const [k2, setK2] = useState(6);
  const [tRerank, setTRerank] = useState(1.5);
  const [tEntail, setTEntail] = useState(0.8);

  // Step 4 sub-view + Exposure Buckets
  const [step4View, setStep4View] = useState<"table" | "graph">("table");
  const [highBucket, setHighBucket] = useState(50);
  const [medBucket, setMedBucket] = useState(20);
  const [lowBucket, setLowBucket] = useState(5);

  useEffect(() => {
    setThesis(activeTheme?.theme.description ?? "");
    if (activeTheme?.theme.activities.length) {
      setInScopeTerms(activeTheme.theme.activities.map((a) => a.name));
    }
  }, [activeTheme?.taxonomy_id, activeTheme?.theme.description, activeTheme?.theme.activities]);

  useEffect(() => {
    let mounted = true;
    void (async () => {
      try {
        const res = await typedApi.GET("/api/rd-lab/universe-sources");
        if (mounted && res.data) setSources(res.data.sources);
      } catch {
        /* offline test harness */
      }
    })();
    return () => {
      mounted = false;
    };
  }, []);

  const rules: DataRuleRecord[] =
    setupValues.data_rules.length > 0
      ? (setupValues.data_rules as unknown as DataRuleRecord[])
      : [
          {
            rule_id: "r_granular_graph",
            label: "Granular Activity vs. ThemeGraph",
            field: "granular_activity",
            operator: "granular_graph_screen",
            value: null,
            keep_missing: true,
            enabled: true,
            coverage_mode: "rev_capex_100",
          },
        ];

  function addDataRule() {
    const parsed = Number(newVal);
    if (Number.isNaN(parsed)) return;
    const meta = STANDARD_FIELDS.find((f) => f.id === newField);
    const next: DataRuleRecord[] = [
      ...rules,
      {
        rule_id: `r_${newField}_${rules.length + 1}`,
        label: `${meta?.label ?? newField} ${newOp} ${parsed}`,
        field: newField,
        operator: newOp,
        value: parsed,
        keep_missing: true,
        enabled: true,
        coverage_mode: "rev_capex_100",
      },
    ];
    onChangeSetup({ data_rules: next as unknown as Record<string, unknown>[] });
  }

  function removeDataRule(id: string) {
    const next = rules.filter((r) => r.rule_id !== id);
    onChangeSetup({ data_rules: next as unknown as Record<string, unknown>[] });
  }

  async function runCascade() {
    setCascadeBusy(true);
    setCascadeErr(null);
    try {
      const data = unwrap(
        await typedApi.POST("/api/rd-lab/workspaces/{taxonomy_id}/prefilter-cascade", {
          params: { path: { taxonomy_id: taxonomyId } },
          body: {
            companies: [],
            regions_excluded: setupValues.regions_excluded,
            sectors_excluded: setupValues.sectors_excluded,
            market_cap_min_usd_m: setupValues.market_cap_min_usd_m,
            market_cap_max_usd_m: setupValues.market_cap_max_usd_m,
            data_rules: rules,
            has_graph: hasGraph,
            graph_dirty: false,
            theme_graph_codes: [],
          },
        }),
      );
      onCascade(data);
    } catch (err) {
      setCascadeErr(errorDetail(err));
    } finally {
      setCascadeBusy(false);
    }
  }

  async function discoverSources() {
    if (!activeTheme?.name) return;
    setDiscoverBusy(true);
    setDiscoverErr(null);
    try {
      const data = unwrap(
        await typedApi.POST("/api/rd-lab/authority-sources/discover", {
          body: { theme_name: activeTheme.name, max_candidates: 8, rank: false },
        }),
      );
      setCandidates(data.candidates);
      if (data.candidates[0]) {
        onInspectSource({
          name: data.candidates[0].name,
          url: data.candidates[0].url,
          excerpt: data.candidates[0].snippet ?? "",
          score: data.candidates[0].authority_score,
        });
      }
    } catch (err) {
      setDiscoverErr(errorDetail(err));
    } finally {
      setDiscoverBusy(false);
    }
  }

  if (step === 1) {
    return (
      <>
        <section className="tl-pd-sec" aria-label="Theme Scope, Universe and Pre-Filters">
          <div className="tl-pd-sec-head">
            <div>
              <h2 className="tl-pd-sec-title">1A. Theme Scope, Universe &amp; Pre-Filters</h2>
              <p className="tl-pd-sec-sub">All regions and sectors start included; click any item to exclude at $0 before the Funnel.</p>
            </div>
            <div className="tl-pd-seg" role="group" aria-label="Theme kind">
              <button type="button" className={kind === "activity" ? "on" : undefined} onClick={() => setKind("activity")}>
                Activity
              </button>
              <button type="button" className={kind === "risk" ? "on" : undefined} onClick={() => setKind("risk")}>
                Risk
              </button>
            </div>
          </div>

          <div className="tl-pd-field">
            <label className="tl-pd-field-lbl" htmlFor="pd-univ-sel">Base Index / Portfolio</label>
            <select
              id="pd-univ-sel"
              className="tl-pd-inp"
              value={setupValues.universe_source_id ?? ""}
              onChange={(e) => onChangeSetup({ universe_source_id: e.target.value || null })}
            >
              <option value="">Select stored index, portfolio, or saved universe…</option>
              {sources.map((s) => (
                <option key={s.source_id} value={s.source_id}>
                  {s.name}
                  {s.company_count != null ? ` (${s.company_count})` : ""}
                  {s.as_of ? ` · ${s.as_of}` : ""}
                </option>
              ))}
            </select>
          </div>

          <div className="tl-pd-row-2">
            <div className="tl-pd-field">
              <span className="tl-pd-field-lbl">Regions</span>
              <div className="tl-pd-chip-grid" role="group" aria-label="Regions">
                {REGIONS.map((region) => {
                  const excluded = setupValues.regions_excluded.includes(region);
                  return (
                    <button
                      key={region}
                      type="button"
                      className={`tl-pd-excl${excluded ? " excluded" : ""}`}
                      aria-pressed={excluded}
                      onClick={() => onChangeSetup({ regions_excluded: toggledList(setupValues.regions_excluded, region) })}
                    >
                      {region}
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="tl-pd-field">
              <span className="tl-pd-field-lbl">GICS Sectors</span>
              <div className="tl-pd-chip-grid" role="group" aria-label="GICS sectors">
                {SECTORS.map((sector) => {
                  const excluded = setupValues.sectors_excluded.includes(sector);
                  return (
                    <button
                      key={sector}
                      type="button"
                      className={`tl-pd-excl${excluded ? " excluded" : ""}`}
                      aria-pressed={excluded}
                      onClick={() => onChangeSetup({ sectors_excluded: toggledList(setupValues.sectors_excluded, sector) })}
                    >
                      {sector}
                    </button>
                  );
                })}
              </div>
            </div>
          </div>

          <div className="tl-pd-row-2">
            <div className="tl-pd-field">
              <span className="tl-pd-field-lbl">Market Cap Limits ($M)</span>
              <div className="tl-pd-mcap">
                <input
                  aria-label="Min market cap"
                  className="tl-pd-inp mono"
                  type="number"
                  placeholder="Min $M"
                  value={setupValues.market_cap_min_usd_m ?? ""}
                  onChange={(e) =>
                    onChangeSetup({ market_cap_min_usd_m: e.target.value.trim() ? Number(e.target.value) : null })
                  }
                />
                <span className="dim">–</span>
                <input
                  aria-label="Max market cap"
                  className="tl-pd-inp mono"
                  type="number"
                  placeholder="Max $M"
                  value={setupValues.market_cap_max_usd_m ?? ""}
                  onChange={(e) =>
                    onChangeSetup({ market_cap_max_usd_m: e.target.value.trim() ? Number(e.target.value) : null })
                  }
                />
              </div>
            </div>

            <div className="tl-pd-field">
              <span className="tl-pd-field-lbl">Pre-Filter Cascade ($0)</span>
              <div>
                <button type="button" className="tl-pd-btn" disabled={cascadeBusy} onClick={() => void runCascade()}>
                  {cascadeBusy ? "Evaluating…" : "Evaluate Cascade ($0)"}
                </button>
                {cascadeErr && <span className="dim" role="alert"> {cascadeErr}</span>}
              </div>
            </div>
          </div>

          <div className="tl-pd-field">
            <div className="tl-pd-field-head">
              <span className="tl-pd-field-lbl">Standardized Company Data Rules ($0, Pre-Funnel)</span>
              <span className="dim mono">{rules.length} active</span>
            </div>
            <div className="tl-pd-scroll-box">
              {rules.map((r) => (
                <div key={r.rule_id} className="tl-pd-scroll-row">
                  <span>
                    {r.label}{" "}
                    {r.operator === "granular_graph_screen" && !hasGraph && (
                      <span className="tl-pd-badge amb">Pending Step 2</span>
                    )}
                  </span>
                  <button type="button" className="tl-pd-btn" onClick={() => removeDataRule(r.rule_id)}>
                    ×
                  </button>
                </div>
              ))}
            </div>
            <div className="tl-pd-head-r" style={{ flexWrap: "wrap" }}>
              <select aria-label="Rule field" className="tl-pd-inp" value={newField} onChange={(e) => setNewField(e.target.value)}>
                {STANDARD_FIELDS.map((f) => (
                  <option key={f.id} value={f.id}>{f.label}</option>
                ))}
              </select>
              <select aria-label="Rule operator" className="tl-pd-inp" value={newOp} onChange={(e) => setNewOp(e.target.value as "gte" | "lte" | "gt" | "lt")}>
                <option value="gte">≥</option>
                <option value="lte">≤</option>
                <option value="gt">&gt;</option>
                <option value="lt">&lt;</option>
              </select>
              <input aria-label="Rule value" className="tl-pd-inp mono" type="number" style={{ width: 84 }} value={newVal} onChange={(e) => setNewVal(e.target.value)} />
              <button type="button" className="tl-pd-btn" onClick={addDataRule}>
                + Add rule
              </button>
            </div>
          </div>
        </section>

        <section className="tl-pd-sec" aria-label="Definition and Investment Thesis">
          <h2 className="tl-pd-sec-title">1B. Definition &amp; Investment Thesis</h2>
          <div className="tl-pd-field">
            <div className="tl-pd-field-head">
              <span className="tl-pd-field-lbl">Authoritative Sources</span>
              <button type="button" className="tl-pd-btn" disabled={discoverBusy || !activeTheme} onClick={() => void discoverSources()}>
                {discoverBusy ? "Discovering…" : "✦ Discover Sources"}
              </button>
            </div>
            {discoverErr && <p className="dim" role="alert">{discoverErr}</p>}
            <div className="tl-pd-scroll-box" style={{ height: 94 }}>
              {candidates.length === 0 ? (
                <div className="tl-pd-scroll-row dim">
                  <span>Click “✦ Discover Sources” to ground this theme in EU Taxonomy, IEA, or ISO standards.</span>
                </div>
              ) : (
                candidates.map((c) => {
                  const cid = c.candidate_id ?? c.url;
                  const included = setupValues.sources.includes(c.name);
                  return (
                    <div
                      key={cid}
                      className={`tl-pd-scroll-row${included ? " sel" : ""}`}
                      onClick={() =>
                        onInspectSource({ name: c.name, url: c.url, excerpt: c.snippet ?? "", score: c.authority_score })
                      }
                    >
                      <span>{c.name}</span>
                      <button
                        type="button"
                        className="tl-pd-btn"
                        onClick={(e) => {
                          e.stopPropagation();
                          onChangeSetup({ sources: toggledList(setupValues.sources, c.name) });
                        }}
                      >
                        {included ? "Included" : "Include"}
                      </button>
                    </div>
                  );
                })
              )}
            </div>
          </div>

          <div className="tl-pd-field">
            <label className="tl-pd-field-lbl" htmlFor="pd-thesis">Thesis &amp; Scope Description</label>
            <textarea
              id="pd-thesis"
              className="tl-pd-inp"
              rows={3}
              value={thesis}
              placeholder="Define the investable thesis, value-chain boundaries, and materiality criteria…"
              onChange={(e) => setThesis(e.target.value)}
            />
          </div>
        </section>

        <section className="tl-pd-sec" aria-label="Inclusion and Exclusion of Activities">
          <h2 className="tl-pd-sec-title">1C. Inclusion &amp; Exclusion of Activities</h2>
          <div className="tl-pd-row-2">
            <div className="tl-pd-field">
              <span className="tl-pd-field-lbl">Included Activities (In-Scope)</span>
              <div className="tl-pd-tags">
                {inScopeTerms.map((term) => (
                  <span key={term} className="tl-pd-chip">
                    {term}
                    <button type="button" aria-label={`Remove ${term}`} onClick={() => setInScopeTerms((p) => p.filter((x) => x !== term))}>×</button>
                  </span>
                ))}
                <input
                  aria-label="Add included activity"
                  className="tl-pd-inp"
                  style={{ border: 0, height: 24, flex: 1, minWidth: 110 }}
                  placeholder="Add in-scope activity…"
                  value={inDraft}
                  onChange={(e) => setInDraft(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && inDraft.trim()) {
                      setInScopeTerms((p) => [...p, inDraft.trim()]);
                      setInDraft("");
                    }
                  }}
                />
              </div>
            </div>

            <div className="tl-pd-field">
              <span className="tl-pd-field-lbl">Excluded Activities (Out-of-Scope)</span>
              <div className="tl-pd-tags">
                {outScopeTerms.map((term) => (
                  <span key={term} className="tl-pd-chip exc">
                    {term}
                    <button type="button" aria-label={`Remove ${term}`} onClick={() => setOutScopeTerms((p) => p.filter((x) => x !== term))}>×</button>
                  </span>
                ))}
                <input
                  aria-label="Add excluded activity"
                  className="tl-pd-inp"
                  style={{ border: 0, height: 24, flex: 1, minWidth: 110 }}
                  placeholder="Add out-of-scope exclusion…"
                  value={outDraft}
                  onChange={(e) => setOutDraft(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && outDraft.trim()) {
                      setOutScopeTerms((p) => [...p, outDraft.trim()]);
                      setOutDraft("");
                    }
                  }}
                />
              </div>
            </div>
          </div>
        </section>
      </>
    );
  }

  if (step === 2) {
    return (
      <section className="tl-pd-sec" aria-label="Canonical ThemeGraph">
        <div className="tl-pd-sec-head">
          <div className="tl-pd-seg" role="tablist" aria-label="Step 2 view">
            <button type="button" role="tab" aria-selected={step2View === "graph"} className={step2View === "graph" ? "on" : undefined} onClick={() => setStep2View("graph")}>
              Graph ({graphNodes.length} nodes)
            </button>
            <button type="button" role="tab" aria-selected={step2View === "schema"} className={step2View === "schema" ? "on" : undefined} onClick={() => setStep2View("schema")}>
              Schema (4 std metrics)
            </button>
          </div>
          <div className="tl-pd-head-r">
            <button type="button" className="tl-pd-btn" disabled={synthesizing || !activeTheme} onClick={() => void onSynthesizeGraph()}>
              {synthesizing ? "Synthesizing…" : "✦ Synthesize Graph"}
            </button>
            {activeTheme && (
              <a className="tl-pd-btn" href={`#/taxonomy/graph/${encodeURIComponent(activeTheme.taxonomy_id)}/${activeTheme.version}`}>
                Full Graph Editor →
              </a>
            )}
          </div>
        </div>

        {step2View === "graph" ? (
          graphNodes.length === 0 ? (
            <p className="dim">No ThemeGraph nodes yet. Click “✦ Synthesize Graph” to propose Upstream / Core / Downstream activities (purely structural, 0 pre-run match counts).</p>
          ) : (
            <table className="tl-pd-table" aria-label="ThemeGraph nodes">
              <thead>
                <tr>
                  <th>Node</th>
                  <th>Kind</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {graphNodes.map((n, idx) => {
                  const id = n.node_id ?? n.id ?? `n_${idx}`;
                  const label = n.label ?? n.name ?? id;
                  return (
                    <tr
                      key={id}
                      className="click"
                      onClick={() =>
                        onInspectNode({
                          id,
                          label,
                          kind: n.kind ?? "Activity",
                          status: n.status ?? "proposed",
                          description: n.description,
                        })
                      }
                    >
                      <td><strong>{label}</strong></td>
                      <td className="mono dim">{n.kind ?? "Activity"}</td>
                      <td><span className="tl-pd-badge">{n.status ?? "proposed"}</span></td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )
        ) : (
          <>
            <div className="tl-pd-row-4">
              <div className="tl-pd-field">
                <label className="tl-pd-field-lbl" htmlFor="pd-k1">Embed Top k1</label>
                <input id="pd-k1" className="tl-pd-inp mono" type="number" value={k1} onChange={(e) => setK1(Number(e.target.value) || 0)} />
              </div>
              <div className="tl-pd-field">
                <label className="tl-pd-field-lbl" htmlFor="pd-k2">Rerank Top k2</label>
                <input id="pd-k2" className="tl-pd-inp mono" type="number" value={k2} onChange={(e) => setK2(Number(e.target.value) || 0)} />
              </div>
              <div className="tl-pd-field">
                <label className="tl-pd-field-lbl" htmlFor="pd-tr">Rerank Threshold</label>
                <input id="pd-tr" className="tl-pd-inp mono" type="number" step="0.1" value={tRerank} onChange={(e) => setTRerank(Number(e.target.value) || 0)} />
              </div>
              <div className="tl-pd-field">
                <label className="tl-pd-field-lbl" htmlFor="pd-te">Role-NLI Threshold</label>
                <input id="pd-te" className="tl-pd-inp mono" type="number" step="0.05" value={tEntail} onChange={(e) => setTEntail(Number(e.target.value) || 0)} />
              </div>
            </div>
            <table className="tl-pd-table" aria-label="Schema activity metrics">
              <thead>
                <tr>
                  <th>Metric</th>
                  <th>Type</th>
                  <th>Unit</th>
                  <th>Extraction Query</th>
                </tr>
              </thead>
              <tbody>
                {SCHEMA_METRICS.map(([name, dtype, unit, query]) => (
                  <tr key={name}>
                    <td><strong>{name}</strong></td>
                    <td className="mono dim">{dtype}</td>
                    <td className="mono">{unit}</td>
                    <td className="dim">{query}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </>
        )}
      </section>
    );
  }

  if (step === 3) {
    const total = cascade?.total_companies ?? 0;
    const finalIn = cascade?.final_remaining_count ?? 0;
    const excluded = Math.max(0, total - finalIn);
    return (
      <section className="tl-pd-sec" aria-label="Issuer Scope and Filings">
        <div className="tl-pd-sec-head">
          <div>
            <h2 className="tl-pd-sec-title">3. Issuer Scope &amp; Filings (Settings-Free Review)</h2>
            <p className="tl-pd-sec-sub">All filter settings live in Step 1. Review resolved scope and run Pre-Flight before launching the Funnel.</p>
          </div>
          <button type="button" className="tl-pd-btn" onClick={() => onGoStep(1)}>
            ← Edit in Step 1
          </button>
        </div>

        <div className="tl-pd-row-4">
          <div className="tl-pd-metric"><div className="tl-pd-metric-lbl">Universe Pool</div><div className="tl-pd-metric-val">{total}</div></div>
          <div className="tl-pd-metric"><div className="tl-pd-metric-lbl">Excluded Pre-Funnel</div><div className="tl-pd-metric-val">{excluded}</div></div>
          <div className="tl-pd-metric"><div className="tl-pd-metric-lbl">DB Reuse ($0)</div><div className="tl-pd-metric-val">0</div></div>
          <div className="tl-pd-metric"><div className="tl-pd-metric-lbl">Entering Funnel</div><div className="tl-pd-metric-val">{finalIn}</div></div>
        </div>

        <PreFlightCheck taxonomyId={taxonomyId} activityCount={activeTheme?.theme.activities.length ?? 0} companies={[]} />
      </section>
    );
  }

  // Step 4: Analytics & Ratify
  return (
    <section className="tl-pd-sec" aria-label="Analytics and Ratification">
      <div className="tl-pd-sec-head">
        <div className="tl-pd-seg" role="tablist" aria-label="Step 4 view">
          <button type="button" role="tab" aria-selected={step4View === "table"} className={step4View === "table" ? "on" : undefined} onClick={() => setStep4View("table")}>
            Table
          </button>
          <button type="button" role="tab" aria-selected={step4View === "graph"} className={step4View === "graph" ? "on" : undefined} onClick={() => setStep4View("graph")}>
            Value-Chain Graph
          </button>
        </div>
        <div className="tl-pd-head-r mono dim">
          <span>High ≥</span>
          <input aria-label="High bucket threshold" className="tl-pd-inp mono" style={{ width: 54 }} type="number" value={highBucket} onChange={(e) => setHighBucket(Number(e.target.value) || 0)} />
          <span>Med ≥</span>
          <input aria-label="Medium bucket threshold" className="tl-pd-inp mono" style={{ width: 54 }} type="number" value={medBucket} onChange={(e) => setMedBucket(Number(e.target.value) || 0)} />
          <span>Low ≥</span>
          <input aria-label="Low bucket threshold" className="tl-pd-inp mono" style={{ width: 54 }} type="number" value={lowBucket} onChange={(e) => setLowBucket(Number(e.target.value) || 0)} />
        </div>
      </div>

      {step4View === "graph" ? (
        <p className="dim">No completed batch run yet (`Not Yet Run`). Launch a Funnel run in Step 3 to overlay post-run company coverage onto the Value-Chain Graph.</p>
      ) : (
        <GovernanceControls
          taxonomyId={taxonomyId}
          companyCount={activeTheme?.theme.activities.length ?? 0}
          initialWorkspace={{
            taxonomy_id: taxonomyId,
            version: setupVersion,
            sources: setupValues.sources,
            graph_enabled: setupValues.graph,
            roles: setupValues.roles,
            depth: setupValues.depth,
            descoped_activity_ids: setupValues.descoped_activity_ids,
            regions_excluded: setupValues.regions_excluded,
            sectors_excluded: setupValues.sectors_excluded,
            market_cap_min_usd_m: setupValues.market_cap_min_usd_m,
            market_cap_max_usd_m: setupValues.market_cap_max_usd_m,
            inclusion_rules: [],
            exclusion_rules: [],
            universe_source_id: setupValues.universe_source_id,
            data_rules: setupValues.data_rules,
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
      )}
    </section>
  );
}
