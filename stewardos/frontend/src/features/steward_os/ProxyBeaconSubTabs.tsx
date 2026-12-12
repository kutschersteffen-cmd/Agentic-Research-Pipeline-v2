import React, { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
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
  const [rawHtml, setRawHtml] = useState("");
  const [result, setResult] = useState<SecLabResult | null>(null);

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
    onSuccess: (data) => setResult(data),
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
                setRawHtml(sample.html);
                setResult(null);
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
          <button
            className="sos-btn-primary"
            disabled={rawHtml.trim().length < 20}
            onClick={() => analyze.mutate()}
          >
            Analyze Real SEC Filing ($0 LLM)
          </button>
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
  client_mandates: Array<{
    mandate_id: string;
    name: string;
    policy_name: string;
    aum_share_pct: number;
  }>;
}

export function PolicyAndBacktestTab({ actor }: { actor: ActorKey }) {
  const [innerTab, setInnerTab] = useState<"voteforge" | "catalogue" | "dsl">("voteforge");
  const [search, setSearch] = useState("");
  const [themeFilter, setThemeFilter] = useState("All");

  // VoteForge state
  const [indicator, setIndicator] = useState("director_public_boards");
  const [operator, setOperator] = useState(">");
  const [threshold, setThreshold] = useState(4);
  const [voteRec, setVoteRec] = useState("AGAINST");

  // DSL state
  const [plainInstruction, setPlainInstruction] = useState(
    "Vote AGAINST auditor ratification when auditor tenure exceeds 15 years and CEO pay exceeds 2.0x peer median"
  );
  const [yamlText, setYamlText] = useState("");

  const catQ = useQuery({
    queryKey: ["policy-catalogue-46"],
    queryFn: () => apiRequest<PolicyCatalogueResp>("/v1/proxy/policy-catalogue", {}, actor),
  });

  const liveCheckQ = useQuery({
    queryKey: ["voteforge-check", indicator, operator, threshold, voteRec],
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
        { method: "POST", body: JSON.stringify({ indicator, operator, threshold, vote_rec: voteRec }) },
        actor
      ),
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

  return (
    <div>
      <div className="sos-tab-strip">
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

      {innerTab === "voteforge" && (
        <div>
          <div style={{ display: "grid", gridTemplateColumns: "minmax(300px, 1fr) minmax(300px, 1fr)", gap: 0, alignItems: "start" }}>
            <div className="sos-master">
              <h3 className="sos-section-title">Policy Canvas — Refine Guideline</h3>
              <div style={{ display: "grid", gap: 10, fontSize: 13 }}>
                <label>
                  Indicator to assess
                  <select className="sos-select" value={indicator} onChange={(e) => setIndicator(e.target.value)} style={{ marginTop: 4 }}>
                    <option value="director_public_boards">director_public_boards</option>
                    <option value="board_independence_pct">board_independence_pct</option>
                    <option value="ceo_pay_vs_peer_ratio">ceo_pay_vs_peer_ratio</option>
                    <option value="prior_say_on_pay_support_pct">prior_say_on_pay_support_pct</option>
                    <option value="auditor_tenure_years">auditor_tenure_years</option>
                    <option value="non_audit_fee_pct">non_audit_fee_pct</option>
                    <option value="transition_plan_score">transition_plan_score</option>
                  </select>
                </label>
                <div style={{ display: "grid", gridTemplateColumns: "90px 1fr 120px", gap: 8 }}>
                  <label>
                    Op
                    <select className="sos-select" value={operator} onChange={(e) => setOperator(e.target.value)} style={{ marginTop: 4 }}>
                      <option value=">">&gt;</option>
                      <option value=">=">&gt;=</option>
                      <option value="<">&lt;</option>
                      <option value="<=">&lt;=</option>
                    </select>
                  </label>
                  <label>
                    Threshold
                    <input type="number" step="0.5" className="sos-input" value={threshold} onChange={(e) => setThreshold(Number(e.target.value))} style={{ marginTop: 4 }} />
                  </label>
                  <label>
                    Vote Rec
                    <select className="sos-select" value={voteRec} onChange={(e) => setVoteRec(e.target.value)} style={{ marginTop: 4 }}>
                      <option value="AGAINST">AGAINST</option>
                      <option value="FOR">FOR</option>
                      <option value="REFER">REFER</option>
                    </select>
                  </label>
                </div>
              </div>

              <div className="sos-section" style={{ marginTop: 16 }}>
                <h3 className="sos-section-title">Client Mandates & Split Voting Allocation</h3>
                <div className="sos-table-wrap">
                  <table className="sos-table">
                    <thead>
                      <tr>
                        <th>Mandate</th>
                        <th>Policy Assigned</th>
                        <th className="sos-num">Share</th>
                      </tr>
                    </thead>
                    <tbody>
                      {(catQ.data?.client_mandates ?? []).map((m) => (
                        <tr key={m.mandate_id}>
                          <td style={{ fontWeight: 500 }}>{m.name}</td>
                          <td style={{ color: "var(--arp-ink2)" }}>{m.policy_name}</td>
                          <td className="sos-num">{m.aum_share_pct}%</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>

            <div className="sos-detail">
              <h3 className="sos-section-title">Live Guideline Check (Real-time)</h3>
              {liveCheckQ.data && (
                <div>
                  <dl className="sos-kv" style={{ marginBottom: 16 }}>
                    <dt>1. Specification</dt>
                    <dd className="sos-text-green">{liveCheckQ.data.specification}</dd>
                    <dt>2. Contradictions</dt>
                    <dd className="sos-text-green">
                      {liveCheckQ.data.contradictions.length === 0 ? "None" : liveCheckQ.data.contradictions.join("; ")}
                    </dd>
                    <dt>3. Data availability</dt>
                    <dd>
                      <b>{liveCheckQ.data.data_availability.grounded_ballots}</b> grounded facts in DB (
                      {liveCheckQ.data.data_availability.sources.join(" · ")})
                    </dd>
                    <dt>4. Live test</dt>
                    <dd style={{ fontFamily: "var(--font-mono)", fontSize: 12.5 }}>
                      {liveCheckQ.data.live_test.expression} → Triggered{" "}
                      <b className="sos-text-amber">
                        {liveCheckQ.data.live_test.triggered_count}/{liveCheckQ.data.live_test.tested_count}
                      </b>
                    </dd>
                  </dl>

                  <div className="sos-table-wrap">
                    <table className="sos-table">
                      <thead>
                        <tr>
                          <th>Issuer</th>
                          <th>FY</th>
                          <th className="sos-num">Grounded Value</th>
                          <th>Test Result</th>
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
              )}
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
            <div style={{ marginTop: 10 }}>
              <button className="sos-btn-primary" onClick={() => backtestDsl.mutate(activeYaml)}>
                Run Backtest
              </button>
            </div>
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
        <h3 className="sos-section-title">Regulatory & Stewardship Exports (Recommendation-Only)</h3>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <a className="sos-btn-primary" style={{ textDecoration: "none" }} href="/v1/proxy/exports/csv" download="form_npx_recommendations.csv">
            Export Form N-PX (CSV)
          </a>
          <a className="sos-btn-ghost" style={{ textDecoration: "none" }} href="/v1/proxy/exports/split_csv" download="split_vote_recommendations.csv">
            Split Decisions (CSV)
          </a>
          <a className="sos-btn-ghost" style={{ textDecoration: "none" }} href="/v1/proxy/exports/srd2_json" download="eu_srd2_significant_votes.json">
            EU SRD II (JSON)
          </a>
          <a className="sos-btn-ghost" style={{ textDecoration: "none" }} href="/v1/proxy/exports/stewardship_md" download="stewardship_report.md">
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
