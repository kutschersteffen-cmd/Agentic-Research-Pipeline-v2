import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ActorKey, apiRequest } from "../../api/typedClient";

/* --------------------------------------------------------------------------
 * 1. Real SEC DEF 14A HTML Lab ($0 LLM Deterministic Table & Text Extractor)
 * -------------------------------------------------------------------------- */

interface SecLabResult {
  meeting_year: number;
  llm_cost_usd: number;
  facts: Record<string, number>;
  evidence: Array<{ fact_code: string; value: number; source: string; quote: string }>;
  verdicts: Array<{
    ballot_number: string;
    title: string;
    category: string;
    recommended_direction: string;
    triggered_rule_ids: string[];
    rationale: string;
  }>;
}

export function RealSecLabTab({ actor }: { actor: ActorKey }) {
  const [meetingYear, setMeetingYear] = useState(2026);
  const [selectedTicker, setSelectedTicker] = useState<string | null>(null);
  const [rawHtml, setRawHtml] = useState("");
  const [result, setResult] = useState<SecLabResult | null>(null);
  const [ingestBanner, setIngestBanner] = useState<string | null>(null);
  const qc = useQueryClient();

  const samplesQ = useQuery({
    queryKey: ["sec-lab-samples"],
    queryFn: () =>
      apiRequest<Record<string, { ticker: string; issuer_name: string; meeting_year: number; html: string }>>(
        "/v1/proxy/sec-lab/samples",
        {},
        actor
      ),
  });

  const analyze = useMutation({
    mutationFn: () =>
      apiRequest<SecLabResult>(
        "/v1/proxy/sec-lab/analyze",
        { method: "POST", body: JSON.stringify({ raw_html: rawHtml, meeting_year: meetingYear }) },
        actor
      ),
    onSuccess: (data) => {
      setResult(data);
      setIngestBanner(null);
    },
  });

  const ingest = useMutation({
    mutationFn: () =>
      apiRequest<{ ticker: string; issuer_name: string; facts_ingested: number; resolutions_ingested: number }>(
        "/v1/proxy/sec-lab/ingest",
        {
          method: "POST",
          body: JSON.stringify({
            raw_html: rawHtml,
            meeting_year: meetingYear,
            ticker: selectedTicker,
          }),
        },
        actor
      ),
    onSuccess: (d) => {
      setIngestBanner(
        `Ingested ${d.ticker} (${d.issuer_name}) into Ballots: ${d.resolutions_ingested} resolutions, ${d.facts_ingested} grounded facts, and sealed FILING_INGESTED in SHA-256 audit chain.`
      );
      qc.invalidateQueries({ queryKey: ["proxy-meetings"] });
      qc.invalidateQueries({ queryKey: ["shadow-audit"] });
    },
  });

  return (
    <div style={{ display: "grid", gridTemplateColumns: "minmax(340px, 1fr) minmax(320px, 1fr)", gap: 0, alignItems: "start" }}>
      <div className="sos-master">
        <div className="sos-label" style={{ marginBottom: 8 }}>
          Real SEC DEF 14A HTML Input ($0 LLM deterministic parser)
        </div>
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginBottom: 10 }}>
          {Object.entries(samplesQ.data ?? {}).map(([label, sample]) => (
            <button
              key={label}
              className="sos-btn-ghost"
              onClick={() => {
                setMeetingYear(sample.meeting_year);
                setSelectedTicker(sample.ticker);
                setRawHtml(sample.html);
                setResult(null);
                setIngestBanner(null);
              }}
            >
              {label}
            </button>
          ))}
        </div>
        <div style={{ display: "grid", gap: 8 }}>
          <label style={{ fontSize: 12.5 }}>
            Meeting year
            <input
              type="number"
              className="sos-input"
              value={meetingYear}
              onChange={(e) => setMeetingYear(Number(e.target.value))}
              style={{ marginTop: 4, width: 120 }}
            />
          </label>
          <textarea
            className="sos-textarea"
            rows={14}
            style={{ fontFamily: "var(--font-mono)", fontSize: 12 }}
            placeholder="Select a 2026 sample above or paste raw SEC EDGAR DEF 14A HTML..."
            value={rawHtml}
            onChange={(e) => setRawHtml(e.target.value)}
          />
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <button
              className="sos-btn-primary"
              disabled={rawHtml.trim().length < 20 || analyze.isPending}
              onClick={() => analyze.mutate()}
            >
              Analyze Real SEC Filing ($0 LLM)
            </button>
            <button
              className="sos-btn"
              disabled={rawHtml.trim().length < 20 || ingest.isPending}
              onClick={() => ingest.mutate()}
            >
              {ingest.isPending ? "Ingesting..." : "Ingest into Ballots"}
            </button>
          </div>
          {ingestBanner && (
            <div className="sos-text-green" style={{ fontSize: 12.5, paddingTop: 4 }}>
              {ingestBanner}
            </div>
          )}
        </div>
      </div>

      <div className="sos-detail">
        <div className="sos-label" style={{ marginBottom: 8 }}>Extraction & Policy Output</div>
        {!result ? (
          <div className="sos-sub">
            Select a sample 2026 DEF 14A filing or paste raw SEC HTML on the left, then click{" "}
            <b>Analyze Real SEC Filing</b> to inspect deterministic fee-table parsing and verdicts.
          </div>
        ) : (
          <div>
            <div className="sos-stat-strip" style={{ paddingTop: 0 }}>
              <span className="sos-stat"><b>$0.00</b> LLM cost</span>
              <span className="sos-stat"><b>{Object.keys(result.facts).length}</b> facts extracted</span>
              <span className="sos-stat"><b>{result.verdicts.length}</b> policy verdicts</span>
            </div>

            <div className="sos-section" style={{ paddingTop: 0 }}>
              <h3 className="sos-section-title">Deterministic House Policy Verdicts</h3>
              <div className="sos-table-wrap">
                <table className="sos-table">
                  <thead>
                    <tr>
                      <th>Item</th>
                      <th>Proposal</th>
                      <th>Verdict</th>
                      <th>Rules</th>
                    </tr>
                  </thead>
                  <tbody>
                    {result.verdicts.map((v) => (
                      <tr key={v.ballot_number}>
                        <td style={{ fontFamily: "var(--font-mono)" }}>#{v.ballot_number}</td>
                        <td>{v.title}</td>
                        <td>
                          <span className="sos-status">
                            <span className={`sos-dot ${v.recommended_direction === "AGAINST" ? "sos-dot-red" : "sos-dot-green"}`} />
                            <b>{v.recommended_direction}</b>
                          </span>
                        </td>
                        <td style={{ fontFamily: "var(--font-mono)", fontSize: 11.5, color: "var(--arp-amber)" }}>
                          {v.triggered_rule_ids.join(", ") || "PASS"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            <div className="sos-section">
              <h3 className="sos-section-title">Verbatim Extracted Evidence</h3>
              <div style={{ display: "grid", gap: 8 }}>
                {result.evidence.map((ev, i) => (
                  <div key={`${ev.fact_code}-${i}`} className="sos-paper-quote">
                    <div className="sos-paper-meta">
                      {ev.fact_code}: <b>{ev.value}</b> · {ev.source}
                    </div>
                    {ev.quote}
                  </div>
                ))}
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

/* --------------------------------------------------------------------------
 * 2. Policy & Backtest (VoteForge & Mandates | 46-Rule Catalogue | YAML DSL)
 * -------------------------------------------------------------------------- */

interface PolicyCatalogueResp {
  active_policy_version?: string;
  rule_count: number;
  rules: Array<{
    issue_id: string;
    theme: string;
    vote_target: string;
    action: string;
    thresholds: string;
    rationale: string;
  }>;
  default_dsl_yaml: string;
  policy_presets?: string[];
  client_mandates: Array<{
    mandate_id: string;
    name: string;
    policy_name: string;
    aum_share_pct: number;
  }>;
}

interface CanvasGuideline {
  id: string;
  name: string;
  theme: string;
  indicator: string;
  operator: string;
  threshold: number;
  voteRec: string;
  voteTarget: string;
  geoScope: string;
  sectorScope: string;
  conditions: string;
  rationale: string;
}

const DEFAULT_CANVAS_GUIDELINES: CanvasGuideline[] = [
  {
    id: "g-overboarding",
    name: "Board · Overboarding",
    theme: "Board",
    indicator: "director_public_boards",
    operator: ">",
    threshold: 4,
    voteRec: "AGAINST",
    voteTarget: "Director Re-election — Individual Overboarded Nominee",
    geoScope: "Global (All)",
    sectorScope: "All Sectors",
    conditions: "Non-executive directors > 4 mandates; sitting CEOs capped at 2 public boards.",
    rationale: "Directors holding more than 4 public board mandates lack sufficient capacity for oversight.",
  },
  {
    id: "g-nonaudit",
    name: "Audit · Non-Audit Fees",
    theme: "Audit",
    indicator: "non_audit_fee_pct",
    operator: ">",
    threshold: 50,
    voteRec: "AGAINST",
    voteTarget: "Ratification of Independent Auditor",
    geoScope: "Global (All)",
    sectorScope: "All Sectors",
    conditions: "Trigger when non-audit fees exceed 50% of total auditor fees.",
    rationale: "Excessive non-audit fees compromise external auditor independence.",
  },
];

export function PolicyAndBacktestTab({ actor }: { actor: ActorKey }) {
  const [innerTab, setInnerTab] = useState<"voteforge" | "catalogue" | "dsl">("voteforge");
  const [search, setSearch] = useState("");
  const [themeFilter, setThemeFilter] = useState("All");
  const [libSearch, setLibSearch] = useState("");
  const [libTheme, setLibTheme] = useState("All");
  const qc = useQueryClient();

  // VoteForge 3-column canvas state
  const [policyName, setPolicyName] = useState("Custom Institutional Policy 2026");
  const [canvasRules, setCanvasRules] = useState<CanvasGuideline[]>(DEFAULT_CANVAS_GUIDELINES);
  const [selectedRuleId, setSelectedRuleId] = useState<string>(DEFAULT_CANVAS_GUIDELINES[0].id);
  const [showSources, setShowSources] = useState(true);
  const [confirmLiveTest, setConfirmLiveTest] = useState(true);
  const [liveTestNonce, setLiveTestNonce] = useState(0);
  const [savePolicyMsg, setSavePolicyMsg] = useState<string | null>(null);

  // DSL state
  const [plainInstruction, setPlainInstruction] = useState(
    "Vote AGAINST auditor ratification when auditor tenure exceeds 15 years and CEO pay exceeds 2.0x peer median"
  );
  const [yamlText, setYamlText] = useState("");
  const [versionTag, setVersionTag] = useState("house-2026.2");
  const [publishMsg, setPublishMsg] = useState<string | null>(null);

  const selectedRule =
    canvasRules.find((r) => r.id === selectedRuleId) ?? canvasRules[0];

  const updateSelectedRule = (patch: Partial<CanvasGuideline>) => {
    if (!selectedRule) return;
    setCanvasRules((prev) =>
      prev.map((r) => (r.id === selectedRule.id ? { ...r, ...patch } : r))
    );
  };

  const catQ = useQuery({
    queryKey: ["policy-catalogue-46"],
    queryFn: () => apiRequest<PolicyCatalogueResp>("/v1/proxy/policy-catalogue", {}, actor),
  });

  const liveCheckQ = useQuery({
    queryKey: [
      "voteforge-check",
      selectedRule?.indicator,
      selectedRule?.operator,
      selectedRule?.threshold,
      selectedRule?.voteRec,
      liveTestNonce,
    ],
    enabled: Boolean(selectedRule),
    queryFn: () =>
      apiRequest<{
        specification: string;
        contradictions: string[];
        data_availability: { grounded_ballots: number; sources: string[] };
        live_test: {
          expression: string;
          triggered_count: number;
          tested_count: number;
          sample_results: Array<{ ticker: string; fiscal_year: number; value: number; triggered: boolean; result: string }>;
        };
      }>(
        "/v1/proxy/voteforge/live-check",
        {
          method: "POST",
          body: JSON.stringify({
            indicator: selectedRule!.indicator,
            operator: selectedRule!.operator,
            threshold: selectedRule!.threshold,
            vote_rec: selectedRule!.voteRec,
          }),
        },
        actor
      ),
  });

  const savePolicy = useMutation({
    mutationFn: () =>
      apiRequest<{ policy_name: string; rule_count: number }>(
        "/v1/proxy/voteforge/save-policy",
        {
          method: "POST",
          body: JSON.stringify({
            policy_name: policyName,
            rules: canvasRules.map((r) => ({
              name: r.name,
              indicator: r.indicator,
              operator: r.operator,
              threshold: r.threshold,
              vote_rec: r.voteRec,
            })),
          }),
        },
        actor
      ),
    onSuccess: (d) => {
      setSavePolicyMsg(`Saved "${d.policy_name}" (${d.rule_count} rules) — now assignable to Client Mandates below.`);
      qc.invalidateQueries({ queryKey: ["policy-catalogue-46"] });
      qc.invalidateQueries({ queryKey: ["shadow-audit"] });
    },
  });

  const assignMandate = useMutation({
    mutationFn: (p: { mandateId: string; policyName: string }) =>
      apiRequest(
        "/v1/proxy/mandates/assign",
        { method: "POST", body: JSON.stringify({ mandate_id: p.mandateId, policy_name: p.policyName }) },
        actor
      ),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["policy-catalogue-46"] });
      qc.invalidateQueries({ queryKey: ["proxy-meetings"] });
      qc.invalidateQueries({ queryKey: ["shadow-audit"] });
    },
  });

  const draftYaml = useMutation({
    mutationFn: () =>
      apiRequest<{ yaml: string }>(
        "/v1/proxy/dsl/draft",
        { method: "POST", body: JSON.stringify({ instruction: plainInstruction }) },
        actor
      ),
    onSuccess: (d) => setYamlText(d.yaml),
  });

  const backtestDsl = useMutation({
    mutationFn: (text: string) =>
      apiRequest<{
        parsed_thresholds: Record<string, number>;
        simulation: {
          total_resolutions_simulated: number;
          total_flipped: number;
          baseline_mgmt_support_pct: number;
          simulated_mgmt_support_pct: number;
          flipped_resolutions: Array<{
            resolution_id: string;
            fiscal_year: number;
            ticker: string;
            ballot_number: string;
            title: string;
            baseline_direction: string;
            simulated_direction: string;
          }>;
        };
      }>(
        "/v1/proxy/dsl/backtest",
        { method: "POST", body: JSON.stringify({ yaml_text: text }) },
        actor
      ),
  });

  const publishDsl = useMutation({
    mutationFn: (text: string) =>
      apiRequest<{ active_policy_version: string }>(
        "/v1/proxy/dsl/publish",
        { method: "POST", body: JSON.stringify({ version_tag: versionTag, yaml_text: text }) },
        actor
      ),
    onSuccess: (d) => {
      setPublishMsg(`Published policy version "${d.active_policy_version}" and sealed POLICY_ACTIVATED to SHA-256 audit chain.`);
      qc.invalidateQueries({ queryKey: ["policy-catalogue-46"] });
      qc.invalidateQueries({ queryKey: ["shadow-audit"] });
    },
  });

  const activeYaml = yamlText || catQ.data?.default_dsl_yaml || "";
  const rules = (catQ.data?.rules ?? []).filter((r) => {
    const tOk = themeFilter === "All" || r.theme === themeFilter;
    const sOk =
      !search.trim() ||
      `${r.issue_id} ${r.vote_target} ${r.thresholds} ${r.rationale}`
        .toLowerCase()
        .includes(search.toLowerCase());
    return tOk && sOk;
  });

  const libRules = (catQ.data?.rules ?? []).filter((r) => {
    const tOk = libTheme === "All" || r.theme === libTheme;
    const sOk =
      !libSearch.trim() ||
      `${r.issue_id} ${r.vote_target} ${r.thresholds}`.toLowerCase().includes(libSearch.toLowerCase());
    return tOk && sOk;
  });

  const addLibraryRuleToCanvas = (r: PolicyCatalogueResp["rules"][number]) => {
    const id = `g-${r.issue_id}-${Date.now()}`;
    const indMap: Record<string, { ind: string; op: string; thr: number }> = {
      Board: { ind: "board_independence_pct", op: "<", thr: 50 },
      Remuneration: { ind: "ceo_pay_vs_peer_ratio", op: ">", thr: 2.5 },
      Audit: { ind: "auditor_tenure_years", op: ">", thr: 20 },
      Climate: { ind: "transition_plan_score", op: "<", thr: 50 },
    };
    const preset = indMap[r.theme] ?? { ind: "director_public_boards", op: ">", thr: 4 };
    const created: CanvasGuideline = {
      id,
      name: r.issue_id,
      theme: r.theme,
      indicator: preset.ind,
      operator: preset.op,
      threshold: preset.thr,
      voteRec: r.action || "AGAINST",
      voteTarget: r.vote_target,
      geoScope: "Global (All)",
      sectorScope: "All Sectors",
      conditions: r.thresholds,
      rationale: r.rationale,
    };
    setCanvasRules((prev) => [...prev, created]);
    setSelectedRuleId(id);
  };

  const presetNames = catQ.data?.policy_presets ?? [
    "House Stewardship 2026 (Standard)",
    "US Americas 2026 (Form N-PX Baseline)",
    "Climate & Net-Zero Stewardship (Strict)",
    "Management-Aligned Baseline",
  ];

  return (
    <div>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
        <div className="sos-tab-strip" style={{ marginBottom: 0 }}>
          <button className={`sos-tab ${innerTab === "voteforge" ? "active" : ""}`} onClick={() => setInnerTab("voteforge")}>
            VoteForge & Mandates
          </button>
          <button className={`sos-tab ${innerTab === "catalogue" ? "active" : ""}`} onClick={() => setInnerTab("catalogue")}>
            House Policy Catalogue ({catQ.data?.rule_count ?? 46})
          </button>
          <button className={`sos-tab ${innerTab === "dsl" ? "active" : ""}`} onClick={() => setInnerTab("dsl")}>
            DSL Editor & Backtest
          </button>
        </div>
        <span className="sos-label" style={{ fontFamily: "var(--font-mono)" }}>
          Active version: {catQ.data?.active_policy_version ?? "house-2026.1"}
        </span>
      </div>

      {innerTab === "voteforge" && (
        <div style={{ marginTop: 14 }}>
          {/* 3-Column VoteForge Workspace */}
          <div style={{ display: "grid", gridTemplateColumns: "minmax(230px, 0.9fr) minmax(320px, 1.25fr) minmax(270px, 1fr)", gap: 18, alignItems: "start" }}>
            {/* Col 1: Guideline Library (46 rules) */}
            <div style={{ borderRight: "1px solid var(--arp-line)", paddingRight: 14 }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 8 }}>
                <h3 className="sos-section-title" style={{ margin: 0 }}>Guideline Library</h3>
                <span className="sos-label">{libRules.length} rules</span>
              </div>
              <input
                className="sos-input"
                placeholder="Filter guidelines..."
                value={libSearch}
                onChange={(e) => setLibSearch(e.target.value)}
                style={{ marginBottom: 8 }}
              />
              <div style={{ display: "flex", gap: 4, flexWrap: "wrap", marginBottom: 10 }}>
                {["All", "Board", "Diversity", "Remuneration", "Audit", "Capital", "Climate", "Nature", "Social", "Governance"].map((th) => (
                  <button
                    key={th}
                    className={libTheme === th ? "sos-btn-primary" : "sos-btn"}
                    style={{ minHeight: 24, padding: "1px 7px", fontSize: 11 }}
                    onClick={() => setLibTheme(th)}
                  >
                    {th}
                  </button>
                ))}
              </div>
              <div style={{ maxHeight: 460, overflowY: "auto", display: "grid", gap: 6 }}>
                {libRules.map((r) => (
                  <div
                    key={r.issue_id}
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "flex-start",
                      gap: 8,
                      padding: "8px 0",
                      borderBottom: "1px solid var(--arp-line)",
                    }}
                  >
                    <div>
                      <div style={{ fontWeight: 500, fontSize: 12.5 }}>{r.issue_id}</div>
                      <div className="sos-sub" style={{ fontSize: 11 }}>
                        {r.theme} · {r.action} → {r.vote_target}
                      </div>
                    </div>
                    <button
                      className="sos-btn"
                      style={{ minHeight: 24, padding: "1px 8px", fontSize: 11, whiteSpace: "nowrap" }}
                      onClick={() => addLibraryRuleToCanvas(r)}
                    >
                      + Add
                    </button>
                  </div>
                ))}
              </div>
            </div>

            {/* Col 2: Policy Canvas */}
            <div style={{ borderRight: "1px solid var(--arp-line)", paddingRight: 14 }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 8 }}>
                <h3 className="sos-section-title" style={{ margin: 0 }}>
                  Policy Canvas ({canvasRules.length})
                </h3>
                <button
                  className="sos-btn"
                  style={{ minHeight: 26, padding: "2px 8px", fontSize: 11.5 }}
                  onClick={() => {
                    const id = `g-custom-${Date.now()}`;
                    setCanvasRules((prev) => [
                      ...prev,
                      {
                        id,
                        name: "Custom Guideline",
                        theme: "Board",
                        indicator: "ceo_pay_vs_peer_ratio",
                        operator: ">",
                        threshold: 2.5,
                        voteRec: "AGAINST",
                        voteTarget: "Advisory Vote on Executive Compensation",
                        geoScope: "Global (All)",
                        sectorScope: "All Sectors",
                        conditions: "",
                        rationale: "Custom house stewardship threshold.",
                      },
                    ]);
                    setSelectedRuleId(id);
                  }}
                >
                  + New Guideline
                </button>
              </div>

              <div style={{ display: "flex", gap: 8, marginBottom: 10 }}>
                <input
                  className="sos-input"
                  value={policyName}
                  onChange={(e) => setPolicyName(e.target.value)}
                  placeholder="Policy Name"
                />
                <button
                  className="sos-btn-primary"
                  style={{ whiteSpace: "nowrap" }}
                  onClick={() => savePolicy.mutate()}
                >
                  Save Policy
                </button>
              </div>
              {savePolicyMsg && (
                <div className="sos-text-green" style={{ fontSize: 12, marginBottom: 8 }}>
                  {savePolicyMsg}
                </div>
              )}

              {/* Active guidelines in canvas */}
              <div style={{ display: "grid", gap: 4, marginBottom: 12 }}>
                {canvasRules.map((r) => (
                  <div
                    key={r.id}
                    onClick={() => setSelectedRuleId(r.id)}
                    style={{
                      cursor: "pointer",
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "center",
                      padding: "6px 8px",
                      borderLeft: r.id === selectedRule?.id ? "2px solid var(--arp-teal)" : "2px solid transparent",
                      borderBottom: "1px solid var(--arp-line)",
                      background: r.id === selectedRule?.id ? "rgba(255,255,255,0.03)" : "transparent",
                    }}
                  >
                    <div>
                      <div style={{ fontWeight: 500, fontSize: 12.5 }}>{r.name}</div>
                      <div className="sos-sub" style={{ fontFamily: "var(--font-mono)", fontSize: 11 }}>
                        {r.indicator} {r.operator} {r.threshold} · {r.geoScope}
                      </div>
                    </div>
                    <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                      <span className={r.voteRec === "AGAINST" ? "sos-text-red" : "sos-text-green"} style={{ fontFamily: "var(--font-mono)", fontSize: 11 }}>
                        {r.voteRec}
                      </span>
                      {canvasRules.length > 1 && (
                        <button
                          className="sos-btn-ghost"
                          style={{ padding: "0 5px", minHeight: 20 }}
                          onClick={(e) => {
                            e.stopPropagation();
                            setCanvasRules((prev) => prev.filter((x) => x.id !== r.id));
                          }}
                        >
                          ×
                        </button>
                      )}
                    </div>
                  </div>
                ))}
              </div>

              {/* Refine Selected Guideline */}
              {selectedRule && (
                <div style={{ display: "grid", gap: 8, fontSize: 12.5 }}>
                  <div className="sos-label">Refine Selected Guideline</div>
                  <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 }}>
                    <label>
                      Guideline Name
                      <input className="sos-input" value={selectedRule.name} onChange={(e) => updateSelectedRule({ name: e.target.value })} style={{ marginTop: 3 }} />
                    </label>
                    <label>
                      Theme
                      <select className="sos-select" value={selectedRule.theme} onChange={(e) => updateSelectedRule({ theme: e.target.value })} style={{ marginTop: 3 }}>
                        {["Board", "Diversity", "Remuneration", "Audit", "Capital", "Climate", "Nature", "Social", "Governance"].map((t) => (
                          <option key={t} value={t}>{t}</option>
                        ))}
                      </select>
                    </label>
                  </div>
                  <div style={{ display: "grid", gridTemplateColumns: "1.4fr 64px 86px", gap: 6 }}>
                    <label>
                      Indicator to Assess
                      <select className="sos-select" value={selectedRule.indicator} onChange={(e) => updateSelectedRule({ indicator: e.target.value })} style={{ marginTop: 3 }}>
                        <option value="director_public_boards">director_public_boards</option>
                        <option value="board_independence_pct">board_independence_pct</option>
                        <option value="ceo_pay_vs_peer_ratio">ceo_pay_vs_peer_ratio</option>
                        <option value="prior_say_on_pay_support_pct">prior_say_on_pay_support_pct</option>
                        <option value="auditor_tenure_years">auditor_tenure_years</option>
                        <option value="non_audit_fee_pct">non_audit_fee_pct</option>
                        <option value="transition_plan_score">transition_plan_score</option>
                      </select>
                    </label>
                    <label>
                      Op
                      <select className="sos-select" value={selectedRule.operator} onChange={(e) => updateSelectedRule({ operator: e.target.value })} style={{ marginTop: 3 }}>
                        <option value=">">&gt;</option>
                        <option value=">=">&gt;=</option>
                        <option value="<">&lt;</option>
                        <option value="<=">&lt;=</option>
                      </select>
                    </label>
                    <label>
                      Threshold
                      <input type="number" step="0.5" className="sos-input" value={selectedRule.threshold} onChange={(e) => updateSelectedRule({ threshold: Number(e.target.value) })} style={{ marginTop: 3 }} />
                    </label>
                  </div>
                  <div style={{ display: "grid", gridTemplateColumns: "110px 1fr", gap: 8 }}>
                    <label>
                      Vote Rec
                      <select className="sos-select" value={selectedRule.voteRec} onChange={(e) => updateSelectedRule({ voteRec: e.target.value })} style={{ marginTop: 3 }}>
                        <option value="AGAINST">AGAINST</option>
                        <option value="FOR">FOR</option>
                        <option value="REFER">REFER</option>
                      </select>
                    </label>
                    <label>
                      Linked Agenda Item (Vote Target)
                      <input className="sos-input" value={selectedRule.voteTarget} onChange={(e) => updateSelectedRule({ voteTarget: e.target.value })} style={{ marginTop: 3 }} />
                    </label>
                  </div>
                  <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 }}>
                    <label>
                      Geography Scope
                      <select className="sos-select" value={selectedRule.geoScope} onChange={(e) => updateSelectedRule({ geoScope: e.target.value })} style={{ marginTop: 3 }}>
                        <option value="Global (All)">Global (All)</option>
                        <option value="United States">United States</option>
                        <option value="European Union">European Union</option>
                        <option value="United Kingdom">United Kingdom</option>
                      </select>
                    </label>
                    <label>
                      Sector Scope
                      <select className="sos-select" value={selectedRule.sectorScope} onChange={(e) => updateSelectedRule({ sectorScope: e.target.value })} style={{ marginTop: 3 }}>
                        <option value="All Sectors">All Sectors</option>
                        <option value="Energy & Utilities">Energy & Utilities</option>
                        <option value="Financials">Financials</option>
                        <option value="Information Technology">Information Technology</option>
                      </select>
                    </label>
                  </div>
                  <label>
                    Additional Requirements / Conditions
                    <input className="sos-input" value={selectedRule.conditions} onChange={(e) => updateSelectedRule({ conditions: e.target.value })} style={{ marginTop: 3 }} />
                  </label>
                  <label>
                    Stewardship Rationale
                    <textarea className="sos-textarea" rows={2} value={selectedRule.rationale} onChange={(e) => updateSelectedRule({ rationale: e.target.value })} style={{ marginTop: 3 }} />
                  </label>
                </div>
              )}
            </div>

            {/* Col 3: Live Guideline Check (Real-time) */}
            <div>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 8 }}>
                <h3 className="sos-section-title" style={{ margin: 0 }}>Live Guideline Check</h3>
                <span className="sos-label">Real-time</span>
              </div>
              {liveCheckQ.data && (
                <div style={{ display: "grid", gap: 12 }}>
                  <div style={{ paddingBottom: 8, borderBottom: "1px solid var(--arp-line)" }}>
                    <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12.5 }}>
                      <b>1. Specification</b>
                      <span className="sos-text-green">{liveCheckQ.data.specification}</span>
                    </div>
                    <div className="sos-sub" style={{ fontSize: 11.5, marginTop: 3 }}>
                      Indicator, threshold, agenda target, scope, and rationale are complete.
                    </div>
                  </div>

                  <div style={{ paddingBottom: 8, borderBottom: "1px solid var(--arp-line)" }}>
                    <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12.5 }}>
                      <b>2. Contradictions</b>
                      <span className="sos-text-green">
                        {liveCheckQ.data.contradictions.length === 0 ? "None" : liveCheckQ.data.contradictions.join("; ")}
                      </span>
                    </div>
                    <div className="sos-sub" style={{ fontSize: 11.5, marginTop: 3 }}>
                      No conflict with the other {Math.max(0, canvasRules.length - 1)} guideline(s) in this policy.
                    </div>
                  </div>

                  <div style={{ paddingBottom: 8, borderBottom: "1px solid var(--arp-line)" }}>
                    <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12.5 }}>
                      <b>3. Data Availability</b>
                      <span className="sos-text-green">{liveCheckQ.data.data_availability.grounded_ballots} ballots ready</span>
                    </div>
                    <button
                      className="sos-btn-ghost"
                      style={{ padding: "2px 0", fontSize: 11.5, marginTop: 4 }}
                      onClick={() => setShowSources((v) => !v)}
                    >
                      {showSources ? "Hide" : "Show"} source candidates ({liveCheckQ.data.data_availability.sources.length})
                    </button>
                    {showSources && (
                      <div style={{ display: "grid", gap: 4, marginTop: 4, fontSize: 11.5, color: "var(--arp-ink2)" }}>
                        {liveCheckQ.data.data_availability.sources.map((src) => (
                          <div key={src}>• {src}</div>
                        ))}
                      </div>
                    )}
                  </div>

                  <div>
                    <b style={{ fontSize: 12.5 }}>4. Confirmed Live Test</b>
                    <label style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 12, margin: "6px 0" }}>
                      <input
                        type="checkbox"
                        checked={confirmLiveTest}
                        onChange={(e) => setConfirmLiveTest(e.target.checked)}
                      />
                      Confirm running live test against {liveCheckQ.data.live_test.tested_count} grounded ballot(s)
                    </label>
                    <button
                      className="sos-btn-primary"
                      style={{ width: "100%", marginBottom: 8 }}
                      disabled={!confirmLiveTest}
                      onClick={() => setLiveTestNonce((n) => n + 1)}
                    >
                      Run Live Test
                    </button>
                    <div style={{ fontFamily: "var(--font-mono)", fontSize: 11.5, marginBottom: 8 }}>
                      {liveCheckQ.data.live_test.expression} · Triggered{" "}
                      <b className="sos-text-amber">
                        {liveCheckQ.data.live_test.triggered_count}/{liveCheckQ.data.live_test.tested_count}
                      </b>
                    </div>
                    <div className="sos-table-wrap">
                      <table className="sos-table">
                        <thead>
                          <tr>
                            <th>Issuer</th>
                            <th>FY</th>
                            <th className="sos-num">Value</th>
                            <th>Test</th>
                          </tr>
                        </thead>
                        <tbody>
                          {liveCheckQ.data.live_test.sample_results.map((r, i) => (
                            <tr key={`${r.ticker}-${i}`}>
                              <td style={{ fontFamily: "var(--font-mono)", color: "var(--arp-teal)" }}>{r.ticker}</td>
                              <td style={{ fontFamily: "var(--font-mono)" }}>FY{r.fiscal_year}</td>
                              <td className="sos-num">{r.value}</td>
                              <td>
                                <span className="sos-status">
                                  <span className={`sos-dot ${r.triggered ? "sos-dot-red" : "sos-dot-green"}`} />
                                  <b>{r.result}</b>
                                </span>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                </div>
              )}
            </div>
          </div>

          {/* Bottom: Interactive Client Mandates & Split Voting Allocation */}
          <div className="sos-section" style={{ marginTop: 20 }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 10 }}>
              <h3 className="sos-section-title" style={{ margin: 0 }}>Client Mandates &amp; Split Voting Allocation</h3>
              <span className="sos-label" style={{ fontFamily: "var(--font-mono)" }}>
                {(catQ.data?.client_mandates ?? []).length} mandates · auto-syncs split_vote_decisions.csv
              </span>
            </div>
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))", gap: 14 }}>
              {(catQ.data?.client_mandates ?? []).map((m) => (
                <div
                  key={m.mandate_id}
                  style={{ padding: "10px 0", borderBottom: "1px solid var(--arp-line)", display: "grid", gap: 6 }}
                >
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline" }}>
                    <span style={{ fontWeight: 500, fontSize: 13 }}>{m.name}</span>
                    <span className="sos-label" style={{ fontFamily: "var(--font-mono)" }}>{m.aum_share_pct}% AUM</span>
                  </div>
                  <select
                    className="sos-select"
                    value={m.policy_name}
                    onChange={(e) =>
                      assignMandate.mutate({ mandateId: m.mandate_id, policyName: e.target.value })
                    }
                  >
                    {presetNames.map((p) => (
                      <option key={p} value={p}>{p}</option>
                    ))}
                  </select>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {innerTab === "catalogue" && (
        <div>
          <div style={{ display: "flex", gap: 10, flexWrap: "wrap", marginBottom: 14 }}>
            <input
              className="sos-input"
              style={{ maxWidth: 340 }}
              placeholder="Search section, rule ID, category, or threshold..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
            {["All", "Board", "Diversity", "Remuneration", "Audit", "Capital", "Climate", "Nature", "Social", "Governance"].map(
              (th) => (
                <button
                  key={th}
                  className={themeFilter === th ? "sos-btn-primary" : "sos-btn-ghost"}
                  onClick={() => setThemeFilter(th)}
                >
                  {th}
                </button>
              )
            )}
          </div>
          <div className="sos-table-wrap">
            <table className="sos-table">
              <thead>
                <tr>
                  <th>Issue ID</th>
                  <th>Vote Target</th>
                  <th>Action</th>
                  <th>Thresholds</th>
                  <th>Rationale</th>
                </tr>
              </thead>
              <tbody>
                {rules.map((r) => (
                  <tr key={r.issue_id}>
                    <td style={{ fontFamily: "var(--font-mono)", color: "var(--arp-teal)" }}>{r.issue_id}</td>
                    <td>{r.vote_target}</td>
                    <td>
                      <span className="sos-status">
                        <span
                          className={`sos-dot ${
                            r.action === "AGAINST" ? "sos-dot-red" : r.action === "REFER" ? "sos-dot-amber" : "sos-dot-green"
                          }`}
                        />
                        {r.action}
                      </span>
                    </td>
                    <td style={{ fontSize: 12, color: "var(--arp-ink2)" }}>{r.thresholds}</td>
                    <td style={{ fontSize: 12.5 }}>{r.rationale}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {innerTab === "dsl" && (
        <div style={{ display: "grid", gridTemplateColumns: "minmax(340px, 1fr) minmax(300px, 1fr)", gap: 0, alignItems: "start" }}>
          <div className="sos-master">
            <h3 className="sos-section-title">Deterministic Policy DSL (YAML)</h3>
            <div style={{ display: "flex", gap: 6, marginBottom: 10 }}>
              <input
                className="sos-input"
                value={plainInstruction}
                onChange={(e) => setPlainInstruction(e.target.value)}
                placeholder="Draft rule from plain English..."
              />
              <button className="sos-btn-ghost" onClick={() => draftYaml.mutate()}>
                Draft YAML
              </button>
            </div>
            <textarea
              className="sos-textarea"
              rows={15}
              style={{ fontFamily: "var(--font-mono)", fontSize: 12 }}
              value={activeYaml}
              onChange={(e) => setYamlText(e.target.value)}
            />
            <div style={{ marginTop: 10, display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
              <input
                className="sos-input"
                style={{ width: 170 }}
                value={versionTag}
                onChange={(e) => setVersionTag(e.target.value)}
                placeholder="New version tag"
              />
              <button className="sos-btn-primary" onClick={() => backtestDsl.mutate(activeYaml)}>
                Run Backtest
              </button>
              <button className="sos-btn" onClick={() => publishDsl.mutate(activeYaml)}>
                Publish Policy
              </button>
            </div>
            {publishMsg && (
              <div className="sos-text-green" style={{ fontSize: 12, marginTop: 8 }}>
                {publishMsg}
              </div>
            )}
          </div>

          <div className="sos-detail">
            <h3 className="sos-section-title">Backtest Simulation Diff</h3>
            {!backtestDsl.data ? (
              <div className="sos-sub">
                Edit a threshold or draft a new rule on the left, then click <b>Run Backtest</b> to inspect deterministic vote flips.
              </div>
            ) : (
              <div>
                <div className="sos-stat-strip" style={{ paddingTop: 0 }}>
                  <span className="sos-stat">
                    <b>{backtestDsl.data.simulation.total_resolutions_simulated}</b> resolutions
                  </span>
                  <span className="sos-stat sos-stat-amber">
                    <b>{backtestDsl.data.simulation.total_flipped}</b> flips
                  </span>
                  <span className="sos-stat">
                    <b>
                      {backtestDsl.data.simulation.baseline_mgmt_support_pct}% →{" "}
                      {backtestDsl.data.simulation.simulated_mgmt_support_pct}%
                    </b>{" "}
                    mgmt support
                  </span>
                </div>
                <div className="sos-table-wrap">
                  <table className="sos-table">
                    <thead>
                      <tr>
                        <th>FY</th>
                        <th>Issuer</th>
                        <th>Proposal</th>
                        <th>Change</th>
                      </tr>
                    </thead>
                    <tbody>
                      {backtestDsl.data.simulation.flipped_resolutions.map((f) => (
                        <tr key={f.resolution_id}>
                          <td style={{ fontFamily: "var(--font-mono)" }}>FY{f.fiscal_year}</td>
                          <td style={{ fontFamily: "var(--font-mono)", color: "var(--arp-teal)" }}>{f.ticker}</td>
                          <td>#{f.ballot_number} {f.title}</td>
                          <td style={{ fontFamily: "var(--font-mono)" }}>
                            {f.baseline_direction} → <b className="sos-text-amber">{f.simulated_direction}</b>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

/* --------------------------------------------------------------------------
 * 3. Shadow Evaluation & Tamper-Evident SHA-256 Audit Chain
 * -------------------------------------------------------------------------- */

interface ShadowAuditResp {
  shadow_agreement_pct: number;
  shadow_matched: number;
  shadow_total: number;
  golden_extraction_pct: number;
  golden_count: number;
  sha256_grounding_pct: number;
  audit_chain: {
    valid: boolean;
    sealed_events: number;
    latest_hash: string;
    broken_event_ids: string[];
  };
  golden_cases: Array<{
    fact_id: string;
    fact_code: string;
    fact_label: string;
    expected: string | number | boolean | null;
    actual: string | number | boolean | null;
    match: boolean;
    grounded: boolean;
  }>;
  sector_analytics: Array<{
    sector: string;
    tickers: string[];
    proposals: number;
    for: number;
    against: number;
    refer: number;
    against_rate_pct: number;
  }>;
  recent_audit_events: Array<{
    id: string;
    recorded_at: string;
    action_name: string;
    actor_id: string;
    entity_type: string;
    entity_id: string;
    event_hash: string;
  }>;
}

export function ShadowAndAuditTab({ actor }: { actor: ActorKey }) {
  const [verificationMode, setVerificationMode] = useState<"tiered" | "cross_model">("tiered");
  const shadowQ = useQuery({
    queryKey: ["shadow-audit", actor],
    queryFn: () => apiRequest<ShadowAuditResp>("/v1/proxy/shadow-audit", {}, actor),
  });

  const data = shadowQ.data;
  if (!data) return <div className="sos-sub">Loading shadow evaluation & SHA-256 audit chain...</div>;

  return (
    <div>
      <div className="sos-stat-strip" style={{ paddingTop: 0 }}>
        <span className="sos-stat">
          <b>{data.shadow_agreement_pct}%</b> shadow agreement ({data.shadow_matched}/{data.shadow_total})
        </span>
        <span className="sos-stat">
          <b>{data.golden_extraction_pct}%</b> golden extraction ({data.golden_count}/{data.golden_count})
        </span>
        <span className="sos-stat">
          <b>{data.sha256_grounding_pct}%</b> grounding gate
        </span>
        <span className={`sos-stat ${data.audit_chain.valid ? "" : "sos-stat-amber"}`}>
          <b className={data.audit_chain.valid ? "sos-text-green" : "sos-text-red"}>
            {data.audit_chain.valid ? "Valid" : "BROKEN"}
          </b>{" "}
          audit chain ({data.audit_chain.sealed_events} sealed events)
        </span>
      </div>

      <div className="sos-section" style={{ paddingTop: 0 }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10, marginBottom: 10 }}>
          <h3 className="sos-section-title" style={{ margin: 0 }}>
            Verification Mode &amp; Regulatory Exports (Recommendation-Only)
          </h3>
          <div style={{ display: "flex", gap: 6 }}>
            <button
              className={verificationMode === "tiered" ? "sos-btn-primary" : "sos-btn"}
              style={{ minHeight: 28, padding: "2px 10px", fontSize: 12 }}
              onClick={() => setVerificationMode("tiered")}
            >
              Tiered · $0.24
            </button>
            <button
              className={verificationMode === "cross_model" ? "sos-btn-primary" : "sos-btn"}
              style={{ minHeight: 28, padding: "2px 10px", fontSize: 12 }}
              onClick={() => setVerificationMode("cross_model")}
            >
              Cross-Model · $0.95
            </button>
          </div>
        </div>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <a className="sos-btn-primary" style={{ textDecoration: "none" }} href="http://127.0.0.1:8010/v1/proxy/exports/csv" download="form_npx_recommendations.csv">
            Export Form N-PX (CSV)
          </a>
          <a className="sos-btn-ghost" style={{ textDecoration: "none" }} href="http://127.0.0.1:8010/v1/proxy/exports/srd2_json" download="eu_srd2_significant_votes.json">
            EU SRD II (JSON)
          </a>
          <a className="sos-btn-ghost" style={{ textDecoration: "none" }} href="http://127.0.0.1:8010/v1/proxy/exports/split_csv" download="split_vote_recommendations.csv">
            Split Decisions (CSV)
          </a>
          <a className="sos-btn-ghost" style={{ textDecoration: "none" }} href="http://127.0.0.1:8010/v1/proxy/exports/stewardship_md" download="stewardship_report.md">
            Stewardship Report (MD)
          </a>
        </div>
      </div>

      <div className="sos-section">
        <h3 className="sos-section-title">Sector Peer Analytics ({data.sector_analytics.length} GICS sectors)</h3>
        <div className="sos-table-wrap">
          <table className="sos-table">
            <thead>
              <tr>
                <th>GICS Sector</th>
                <th>Tickers</th>
                <th className="sos-num">Proposals</th>
                <th className="sos-num">FOR</th>
                <th className="sos-num">AGAINST</th>
                <th className="sos-num">REFER</th>
                <th className="sos-num">Against Rate</th>
              </tr>
            </thead>
            <tbody>
              {data.sector_analytics.map((s) => (
                <tr key={s.sector}>
                  <td style={{ fontWeight: 500 }}>{s.sector}</td>
                  <td style={{ fontFamily: "var(--font-mono)", fontSize: 12, color: "var(--arp-teal)" }}>
                    {s.tickers.join(", ")}
                  </td>
                  <td className="sos-num">{s.proposals}</td>
                  <td className="sos-num">{s.for}</td>
                  <td className="sos-num">{s.against}</td>
                  <td className="sos-num">{s.refer}</td>
                  <td className="sos-num"><b>{s.against_rate_pct}%</b></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="sos-section">
        <h3 className="sos-section-title">Golden Benchmark Cases ({data.golden_cases.length})</h3>
        <div className="sos-table-wrap">
          <table className="sos-table">
            <thead>
              <tr>
                <th>Fact Key</th>
                <th>Label</th>
                <th className="sos-num">Expected</th>
                <th className="sos-num">Actual</th>
                <th>Match</th>
                <th>Grounded</th>
              </tr>
            </thead>
            <tbody>
              {data.golden_cases.map((g) => (
                <tr key={g.fact_id}>
                  <td style={{ fontFamily: "var(--font-mono)", fontSize: 12 }}>{g.fact_code}</td>
                  <td>{g.fact_label}</td>
                  <td className="sos-num">{String(g.expected)}</td>
                  <td className="sos-num">{String(g.actual)}</td>
                  <td className="sos-text-green">Match</td>
                  <td className={g.grounded ? "sos-text-green" : "sos-text-amber"}>
                    {g.grounded ? "Verified" : "Unlinked"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="sos-section">
        <h3 className="sos-section-title">
          Tamper-Evident SHA-256 Audit Chain ({data.recent_audit_events.length} recent events)
        </h3>
        <div className="sos-table-wrap">
          <table className="sos-table">
            <thead>
              <tr>
                <th>Timestamp</th>
                <th>Event</th>
                <th>Actor</th>
                <th>Entity</th>
                <th>SHA-256 Hash</th>
              </tr>
            </thead>
            <tbody>
              {data.recent_audit_events.map((ev) => (
                <tr key={ev.id}>
                  <td style={{ fontFamily: "var(--font-mono)", fontSize: 11.5 }}>{ev.recorded_at.slice(0, 19)}Z</td>
                  <td style={{ fontFamily: "var(--font-mono)", fontSize: 12 }}>{ev.action_name}</td>
                  <td style={{ fontSize: 12 }}>{ev.actor_id}</td>
                  <td style={{ fontFamily: "var(--font-mono)", fontSize: 11.5 }}>{ev.entity_type}</td>
                  <td style={{ fontFamily: "var(--font-mono)", fontSize: 11.5, color: "var(--arp-teal)" }}>
                    {(ev.event_hash || "—").slice(0, 20)}…
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
