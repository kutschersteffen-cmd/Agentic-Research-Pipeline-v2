import React, { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ActorKey,
  apiRequest,
  EngagementItem,
  IssuerSummary,
  PortfolioSummary,
  ProxyMeetingItem,
  StagedActionItem,
} from "../../api/typedClient";
import { ProxyBeaconPanel } from "./ProxyBeaconPanel";
import { PolicyWhatIfPanel } from "./PolicyWhatIfPanel";
import { EngagementWorkbenchPanel } from "./EngagementWorkbenchPanel";
import { EvidenceDrawer } from "./EvidenceDrawer";

type TabKey = "cockpit" | "proxy" | "whatif" | "engagements" | "queue";
type ThemeKey = "marine" | "schneeweiss";

interface Company360Dossier {
  issuer: {
    id: string;
    name: string;
    ticker: string;
    cik: string | null;
    lei: string | null;
    sector: string;
    industry: string;
    market_cap_usd_m: number;
    consolidated_aum_usd: number;
  };
  holdings: Array<{
    portfolio_name: string;
    isin: string;
    asset_class: string;
    description: string;
    market_value_usd: number;
    weight_pct: number;
  }>;
  segments: Array<{
    segment_name: string;
    revenue_usd_m: number;
    revenue_share_pct: number;
    operating_margin_pct: number;
    fiscal_year: number;
  }>;
  news_events: Array<{
    id: string;
    event_date: string;
    category: string;
    sentiment: string;
    headline: string;
    source: string;
  }>;
  esg_performance_changes: Array<{
    kpi_code: string;
    label: string;
    unit: string;
    from_period: string;
    to_period: string;
    from_value: number;
    to_value: number;
    delta: number;
    pct_change: number;
  }>;
  upcoming_calendar: {
    engagements: Array<{
      engagement_id: string;
      date: string;
      theme: string;
      thematic_program: string;
      agenda: string | null;
    }>;
    shareholder_meetings: ProxyMeetingItem[];
  };
  value_chain_links: Array<{
    link_id: string;
    node_code: string;
    node_name: string;
    stage: string;
    role: string;
    revenue_share_est: number;
    status: string;
  }>;
  kpis: {
    query_id: string;
    latest: Record<
      string,
      { kpi_label: string; unit: string; value: number; peer_median: number | null; period_end: string }
    >;
  };
  proxy_meetings: ProxyMeetingItem[];
  engagements: EngagementItem[];
  research_context: Array<{
    chunk_id: string;
    access_scope: string;
    doc_type: string;
    page_ref: string | null;
    content: string;
  }>;
}

const fmtM = (n: number) => `$${(n / 1_000_000).toFixed(1)}M`;

const TAB_META: Record<TabKey, { crumb: string; title: string; desc: string }> = {
  cockpit: {
    crumb: "StewardOS / Issuer 360",
    title: "Issuer 360 Ledger",
    desc: "Central company dossier unifying holdings, financials, value-chain exposure, ESG trends, engagements, and proxy history.",
  },
  proxy: {
    crumb: "StewardOS / ProxyBeacon",
    title: "ProxyBeacon Research",
    desc: "DEF 14A proxy statements mapped to House Stewardship Policy rules, extracted evidence, and auditable recommendations.",
  },
  whatif: {
    crumb: "StewardOS / ProxyBeacon / What-If",
    title: "Policy What-If Simulator",
    desc: "Backtest alternative House Stewardship Policy thresholds across historical FY2025 and upcoming FY2026 agendas.",
  },
  engagements: {
    crumb: "StewardOS / Engagements",
    title: "Engagement Lifecycle",
    desc: "Upcoming dialogues, open objectives tracked against central-ledger KPIs, gap-driven briefings, and thematic universe sets.",
  },
  queue: {
    crumb: "StewardOS / Review Queue",
    title: "Awaiting Human Review",
    desc: "Staged briefings, outreach drafts, and extractions held for four-eyes approval. Zero silent execution.",
  },
};

export function StewardOSApp() {
  const [tab, setTab] = useState<TabKey>("cockpit");
  const [actor, setActor] = useState<ActorKey>("analyst");
  const [theme, setTheme] = useState<ThemeKey>("marine");
  const [issuerListFilter, setIssuerListFilter] = useState<string>("all");
  const [issuerSearch, setIssuerSearch] = useState<string>("");
  const [selectedIssuerId, setSelectedIssuerId] = useState<string | null>(null);
  const [queueError, setQueueError] = useState<string | null>(null);
  const [evidenceState, setEvidenceState] = useState<{
    chunkId: string;
    label?: string;
    quote?: string;
  } | null>(null);
  const qc = useQueryClient();

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
  }, [theme]);

  const summaryQ = useQuery({
    queryKey: ["portfolio-summary"],
    queryFn: () => apiRequest<PortfolioSummary>("/v1/semantic/portfolio-summary", {}, actor),
  });

  const issuersQ = useQuery({
    queryKey: ["issuers", issuerListFilter],
    queryFn: () => {
      const params = new URLSearchParams();
      if (issuerListFilter === "engagement" || issuerListFilter === "voting") {
        params.set("scope", issuerListFilter);
      } else if (issuerListFilter.startsWith("portfolio:")) {
        params.set("portfolio_id", issuerListFilter.replace("portfolio:", ""));
      }
      return apiRequest<IssuerSummary[]>(`/v1/ontology/issuers?${params.toString()}`, {}, actor);
    },
  });

  const visibleIssuers = (issuersQ.data ?? []).filter((i) => {
    if (!issuerSearch.trim()) return true;
    const q = issuerSearch.toLowerCase();
    return (
      i.name.toLowerCase().includes(q) ||
      i.ticker.toLowerCase().includes(q) ||
      i.sector.toLowerCase().includes(q) ||
      (i.corporate_group ?? "").toLowerCase().includes(q)
    );
  });

  const activeIssuerId =
    (visibleIssuers.some((i) => i.id === selectedIssuerId) ? selectedIssuerId : null) ??
    visibleIssuers[0]?.id ??
    null;

  const dossierQ = useQuery({
    queryKey: ["company360", activeIssuerId, actor],
    enabled: Boolean(activeIssuerId),
    queryFn: () => apiRequest<Company360Dossier>(`/v1/company360/${activeIssuerId}`, {}, actor),
  });

  const meetingsQ = useQuery({
    queryKey: ["proxy-meetings"],
    queryFn: () => apiRequest<ProxyMeetingItem[]>("/v1/proxy/meetings", {}, actor),
  });

  const stagedQ = useQuery({
    queryKey: ["staged-actions", actor],
    queryFn: () => apiRequest<StagedActionItem[]>("/v1/staged-actions", {}, actor),
  });

  const stageBriefing = useMutation({
    mutationFn: (issuerId: string) =>
      apiRequest(`/v1/engagements/${issuerId}/gap-briefing?stage_briefing=true`, { method: "POST" }, actor),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["staged-actions"] });
      setTab("queue");
    },
  });

  const reviewStaged = useMutation({
    mutationFn: ({ id, decision }: { id: string; decision: "APPROVED" | "REJECTED" }) =>
      apiRequest(
        `/v1/kinetic/staged-actions/${id}/review`,
        { method: "POST", body: JSON.stringify({ decision, comment: "Reviewed in StewardOS" }) },
        actor
      ),
    onSuccess: () => {
      setQueueError(null);
      qc.invalidateQueries({ queryKey: ["staged-actions"] });
    },
    onError: (err: Error) => setQueueError(err.message),
  });

  const pendingCount = (stagedQ.data ?? []).filter((s) => s.status === "READY_FOR_REVIEW").length;
  const dossier = dossierQ.data;
  const meta = TAB_META[tab];

  return (
    <div className="sos-shell">
      <aside className="sos-rail" aria-label="StewardOS Navigation">
        <div className="sos-brand">
          <div className="sos-brand-title">StewardOS</div>
          <div className="sos-brand-sub">Active Ownership</div>
        </div>

        <nav className="sos-nav">
          <div className="sos-nav-group">Workspaces</div>
          <button
            className={`sos-nav-btn ${tab === "cockpit" ? "active" : ""}`}
            onClick={() => setTab("cockpit")}
          >
            <span>Issuer 360</span>
          </button>
          <button
            className={`sos-nav-btn ${tab === "proxy" ? "active" : ""}`}
            onClick={() => setTab("proxy")}
          >
            <span>ProxyBeacon</span>
          </button>
          <button
            className={`sos-nav-btn ${tab === "whatif" ? "active" : ""}`}
            onClick={() => setTab("whatif")}
          >
            <span>What-If Simulator</span>
          </button>
          <button
            className={`sos-nav-btn ${tab === "engagements" ? "active" : ""}`}
            onClick={() => setTab("engagements")}
          >
            <span>Engagements</span>
          </button>

          <div className="sos-nav-group">Governance</div>
          <button
            className={`sos-nav-btn ${tab === "queue" ? "active" : ""}`}
            onClick={() => setTab("queue")}
          >
            <span>Review Queue</span>
            {pendingCount > 0 && (
              <span className="sos-status sos-text-amber">
                <span className="sos-dot sos-dot-amber" />
                {pendingCount}
              </span>
            )}
          </button>
        </nav>

        <div className="sos-rail-footer">
          <div>
            <label htmlFor="actor-select" className="sos-label" style={{ display: "block", marginBottom: 4 }}>
              Signed in as
            </label>
            <select
              id="actor-select"
              className="sos-select"
              value={actor}
              onChange={(e) => setActor(e.target.value as ActorKey)}
            >
              <option value="analyst">Analyst (Public Wall)</option>
              <option value="pm">Portfolio Manager</option>
              <option value="head">Head of Stewardship</option>
              <option value="compliance">Compliance (Public + Credit)</option>
            </select>
          </div>
          <button
            className="sos-btn-ghost"
            onClick={() => setTheme(theme === "marine" ? "schneeweiss" : "marine")}
            style={{ width: "100%" }}
          >
            {theme === "marine" ? "Switch to Schneeweiß" : "Switch to Marine"}
          </button>
        </div>
      </aside>

      <main className="sos-main">
        <div className="sos-content">
          <div className="sos-crumb">{meta.crumb}</div>
          <h1 className="sos-page-title">{meta.title}</h1>
          <p className="sos-page-desc">{meta.desc}</p>

          {summaryQ.data && (
            <div className="sos-stat-strip" aria-label="Portfolio Stewardship Summary">
              <span className="sos-stat">
                <b>{fmtM(summaryQ.data.total_aum_usd)}</b> consolidated AUM ({summaryQ.data.issuer_count} issuers)
              </span>
              <span className="sos-stat">
                <b>{summaryQ.data.pct_aum_engaged}%</b> engaged ({fmtM(summaryQ.data.engaged_aum_usd)})
              </span>
              <span className="sos-stat">
                <b>{summaryQ.data.portfolio_waci_tco2e_per_musd}</b> WACI (tCO2e/$M)
              </span>
              <span className={`sos-stat ${pendingCount > 0 ? "sos-stat-amber" : ""}`}>
                <b>{pendingCount}</b> awaiting review
              </span>
            </div>
          )}

          {tab === "cockpit" && (
            <div className="sos-split">
              <div className="sos-master">
                <div className="sos-label" style={{ marginBottom: 6 }}>
                  Company list ({visibleIssuers.length})
                </div>
                <select
                  aria-label="Filter company list"
                  className="sos-select"
                  value={issuerListFilter}
                  onChange={(e) => setIssuerListFilter(e.target.value)}
                  style={{ marginBottom: 6 }}
                >
                  <option value="all">All issuers</option>
                  <option value="engagement">Engagement list</option>
                  <option value="voting">Voting list (upcoming AGMs)</option>
                  <option value="legal_entities">Legal entities (LEI)</option>
                  <option value="portfolio:GLOBAL_CORE_EQ">Portfolio: Global Core Equity</option>
                  <option value="portfolio:IG_CREDIT_OPP">Portfolio: IG Credit Fund</option>
                </select>
                <input
                  className="sos-input"
                  placeholder="Filter ticker, name, sector..."
                  value={issuerSearch}
                  onChange={(e) => setIssuerSearch(e.target.value)}
                  style={{ marginBottom: 10 }}
                />
                <div className="sos-list">
                  {visibleIssuers.map((iss) => (
                    <button
                      key={iss.id}
                      className={`sos-list-row ${activeIssuerId === iss.id ? "selected" : ""}`}
                      onClick={() => setSelectedIssuerId(iss.id)}
                    >
                      <div style={{ display: "flex", justifyContent: "space-between", gap: 6 }}>
                        <span style={{ fontWeight: 500 }}>
                          <span style={{ fontFamily: "var(--font-mono)", color: "var(--arp-teal)" }}>
                            {iss.ticker}
                          </span>{" "}
                          {iss.name}
                        </span>
                      </div>
                      <div className="sos-sub" style={{ fontSize: 12 }}>
                        {issuerListFilter === "legal_entities"
                          ? iss.lei ?? "No LEI"
                          : `${iss.sector} · ${fmtM(iss.consolidated_aum_usd)}`}
                      </div>
                    </button>
                  ))}
                </div>
              </div>

              {dossier && (
                <div className="sos-detail">
                  {/* Issuer Header */}
                  <div className="sos-section">
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", flexWrap: "wrap", gap: 12 }}>
                      <div>
                        <h2 style={{ margin: 0, fontSize: 22, fontWeight: 600 }}>
                          <span style={{ fontFamily: "var(--font-mono)", color: "var(--arp-teal)" }}>
                            {dossier.issuer.ticker}
                          </span>{" "}
                          {dossier.issuer.name}
                        </h2>
                        <div className="sos-sub" style={{ marginTop: 4 }}>
                          {dossier.issuer.sector} / {dossier.issuer.industry} · Consolidated AUM{" "}
                          <b style={{ fontFamily: "var(--font-mono)", color: "var(--arp-ink)" }}>
                            {fmtM(dossier.issuer.consolidated_aum_usd)}
                          </b>{" "}
                          · Market Cap ${(dossier.issuer.market_cap_usd_m / 1000).toFixed(0)}B
                        </div>
                      </div>
                      <button
                        className="sos-btn-primary"
                        onClick={() => stageBriefing.mutate(dossier.issuer.id)}
                      >
                        Stage Gap Briefing
                      </button>
                    </div>

                    <dl className="sos-kv" style={{ marginTop: 14 }}>
                      <dt>Identifiers</dt>
                      <dd style={{ fontFamily: "var(--font-mono)", fontSize: 12.5 }}>
                        CIK {dossier.issuer.cik ?? "—"} · LEI {dossier.issuer.lei ?? "—"}
                      </dd>
                      <dt>Value chain</dt>
                      <dd>
                        {dossier.value_chain_links
                          .map((vc) => `${vc.stage} ${vc.node_name} (${Math.round(vc.revenue_share_est * 100)}%)`)
                          .join(" · ") || "—"}
                      </dd>
                      <dt>Holdings</dt>
                      <dd>
                        {dossier.holdings
                          .map((h) => `${h.portfolio_name} ${h.asset_class} ${fmtM(h.market_value_usd)}`)
                          .join(" · ")}
                      </dd>
                    </dl>
                  </div>

                  {/* Upcoming Calendar */}
                  <div className="sos-section">
                    <h3 className="sos-section-title">
                      <span>Upcoming engagements & shareholder meetings</span>
                      <span className="sos-status sos-text-amber">
                        <span className="sos-dot sos-dot-amber" />
                        {dossier.upcoming_calendar.engagements.length} calls ·{" "}
                        {dossier.upcoming_calendar.shareholder_meetings.length} AGM
                      </span>
                    </h3>
                    {dossier.upcoming_calendar.engagements.map((ue) => (
                      <div key={ue.engagement_id} style={{ marginBottom: 8, fontSize: 13.5 }}>
                        <span style={{ fontFamily: "var(--font-mono)", color: "var(--arp-amber)" }}>
                          {ue.date}
                        </span>{" "}
                        <b>{ue.theme}</b> — <span className="sos-sub">{ue.agenda}</span>
                      </div>
                    ))}
                    {dossier.upcoming_calendar.shareholder_meetings.map((m) => (
                      <div key={m.meeting_id} style={{ marginTop: 8 }}>
                        <div style={{ fontSize: 13.5, marginBottom: 6 }}>
                          <span style={{ fontFamily: "var(--font-mono)", color: "var(--arp-teal)" }}>
                            {m.meeting_date}
                          </span>{" "}
                          <b>FY{m.fiscal_year} {m.meeting_type} Agenda</b>
                        </div>
                        <div className="sos-table-wrap">
                          <table className="sos-table">
                            <thead>
                              <tr>
                                <th>Item</th>
                                <th>Resolution</th>
                                <th>Mgmt</th>
                                <th>House Rec</th>
                              </tr>
                            </thead>
                            <tbody>
                              {m.resolutions.map((r) => (
                                <tr key={r.resolution_id}>
                                  <td style={{ fontFamily: "var(--font-mono)" }}>#{r.ballot_number}</td>
                                  <td>{r.title}</td>
                                  <td style={{ fontFamily: "var(--font-mono)" }}>{r.management_rec}</td>
                                  <td>
                                    <span className="sos-status">
                                      <span
                                        className={`sos-dot ${
                                          r.recommendation?.final_direction === "AGAINST"
                                            ? "sos-dot-red"
                                            : "sos-dot-green"
                                        }`}
                                      />
                                      {r.recommendation?.final_direction}
                                    </span>
                                  </td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      </div>
                    ))}
                  </div>

                  {/* Business Model Segments & Recent ESG Changes */}
                  <div className="sos-section">
                    <h3 className="sos-section-title">Business segments, financials & recent ESG changes</h3>
                    <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(300px, 1fr))", gap: 28 }}>
                      <div className="sos-table-wrap">
                        <table className="sos-table">
                          <thead>
                            <tr>
                              <th>Segment (FY25)</th>
                              <th className="sos-num">Rev ($M)</th>
                              <th className="sos-num">Share</th>
                              <th className="sos-num">Margin</th>
                            </tr>
                          </thead>
                          <tbody>
                            {dossier.segments.map((s) => (
                              <tr key={s.segment_name}>
                                <td>{s.segment_name}</td>
                                <td className="sos-num">${s.revenue_usd_m.toLocaleString()}</td>
                                <td className="sos-num">{s.revenue_share_pct}%</td>
                                <td className="sos-num">{s.operating_margin_pct}%</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>

                      <div className="sos-table-wrap">
                        <table className="sos-table">
                          <thead>
                            <tr>
                              <th>Sustainability trend</th>
                              <th className="sos-num">2023 → 2025</th>
                              <th className="sos-num">Delta</th>
                            </tr>
                          </thead>
                          <tbody>
                            {dossier.esg_performance_changes.map((c) => {
                              const good = c.kpi_code.includes("carbon") ? c.delta <= 0 : c.delta >= 0;
                              return (
                                <tr key={c.kpi_code}>
                                  <td>{c.label}</td>
                                  <td className="sos-num">
                                    {c.from_value} → <b>{c.to_value}</b>
                                  </td>
                                  <td className={`sos-num ${good ? "sos-text-green" : "sos-text-amber"}`}>
                                    {c.delta > 0 ? `+${c.delta}` : c.delta} ({c.pct_change > 0 ? `+${c.pct_change}%` : `${c.pct_change}%`})
                                  </td>
                                </tr>
                              );
                            })}
                          </tbody>
                        </table>
                      </div>
                    </div>
                  </div>

                  {/* Key Metrics & Recent News */}
                  <div className="sos-section">
                    <h3 className="sos-section-title">Key indicators & recent news</h3>
                    <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(300px, 1fr))", gap: 28 }}>
                      <div className="sos-table-wrap">
                        <table className="sos-table">
                          <thead>
                            <tr>
                              <th>Indicator</th>
                              <th className="sos-num">Latest</th>
                              <th className="sos-num">Peer</th>
                            </tr>
                          </thead>
                          <tbody>
                            {Object.entries(dossier.kpis.latest).map(([code, k]) => (
                              <tr key={code}>
                                <td>{k.kpi_label}</td>
                                <td className="sos-num">
                                  <b>{k.value.toLocaleString()}</b> {k.unit}
                                </td>
                                <td className="sos-num" style={{ color: "var(--arp-ink3)" }}>
                                  {k.peer_median !== null ? k.peer_median.toLocaleString() : "—"}
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>

                      <div>
                        {dossier.news_events.map((n) => (
                          <div
                            key={n.id}
                            style={{
                              padding: "8px 0",
                              borderBottom: "1px solid var(--arp-line)",
                              fontSize: 13,
                            }}
                          >
                            <div className="sos-status" style={{ marginBottom: 2 }}>
                              <span
                                className={`sos-dot ${
                                  n.sentiment === "NEGATIVE"
                                    ? "sos-dot-amber"
                                    : n.sentiment === "POSITIVE"
                                      ? "sos-dot-green"
                                      : ""
                                }`}
                              />
                              {n.event_date} · {n.category} · {n.source}
                            </div>
                            <div>{n.headline}</div>
                          </div>
                        ))}
                      </div>
                    </div>
                  </div>

                  {/* Historical Engagement & Voting Record */}
                  <div className="sos-section">
                    <h3 className="sos-section-title">
                      Historical engagement ({dossier.engagements.length}) & voting record ({dossier.proxy_meetings.length} meetings)
                    </h3>
                    {dossier.engagements.map((e) => (
                      <div key={e.engagement_id} style={{ padding: "8px 0", borderBottom: "1px solid var(--arp-line)", fontSize: 13.5 }}>
                        <div style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
                          <b>{e.theme}</b>
                          <span className={`sos-status ${e.escalation_triggered ? "sos-text-red" : "sos-text-green"}`}>
                            <span className={`sos-dot ${e.escalation_triggered ? "sos-dot-red" : "sos-dot-green"}`} />
                            {e.stage}
                          </span>
                        </div>
                        <div className="sos-sub" style={{ fontSize: 12.5 }}>
                          {e.thematic_program} · {e.interactions.length} interactions · {e.commitments.length} commitments
                        </div>
                      </div>
                    ))}
                    <div className="sos-table-wrap" style={{ marginTop: 12 }}>
                      <table className="sos-table">
                        <thead>
                          <tr>
                            <th>FY</th>
                            <th>Ballot Item</th>
                            <th>House Rec</th>
                            <th>Status</th>
                          </tr>
                        </thead>
                        <tbody>
                          {dossier.proxy_meetings.flatMap((m) =>
                            m.resolutions.map((r) => (
                              <tr key={r.resolution_id}>
                                <td style={{ fontFamily: "var(--font-mono)" }}>FY{m.fiscal_year}</td>
                                <td>#{r.ballot_number} {r.title}</td>
                                <td>
                                  <span className="sos-status">
                                    <span
                                      className={`sos-dot ${
                                        r.recommendation?.final_direction === "AGAINST"
                                          ? "sos-dot-red"
                                          : "sos-dot-green"
                                      }`}
                                    />
                                    {r.recommendation?.final_direction}
                                  </span>
                                </td>
                                <td style={{ fontFamily: "var(--font-mono)", fontSize: 12, color: "var(--arp-ink3)" }}>
                                  {r.recommendation?.status}
                                </td>
                              </tr>
                            ))
                          )}
                        </tbody>
                      </table>
                    </div>
                  </div>

                  {/* Warm Paper Filing Context */}
                  <div className="sos-section">
                    <h3 className="sos-section-title">
                      Cited filing context ({dossier.research_context.length} under current Chinese wall)
                    </h3>
                    <div style={{ display: "grid", gap: 10 }}>
                      {dossier.research_context.map((c) => (
                        <div
                          key={c.chunk_id}
                          role="button"
                          tabIndex={0}
                          className="sos-paper-quote sos-paper-quote-clickable"
                          onClick={() =>
                            setEvidenceState({
                              chunkId: c.chunk_id,
                              label: `${c.doc_type} (${c.page_ref ?? "Section"})`,
                              quote: c.content,
                            })
                          }
                          onKeyDown={(e) => {
                            if (e.key === "Enter" || e.key === " ") {
                              e.preventDefault();
                              setEvidenceState({
                                chunkId: c.chunk_id,
                                label: `${c.doc_type} (${c.page_ref ?? "Section"})`,
                                quote: c.content,
                              });
                            }
                          }}
                        >
                          <div className="sos-paper-meta" style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: 6 }}>
                            <span>
                              {c.doc_type} {c.page_ref ? `(${c.page_ref})` : ""} · {c.access_scope}
                            </span>
                            <span style={{ color: "#1c5e63", textDecoration: "underline" }}>
                              Open original filing &amp; trace →
                            </span>
                          </div>
                          {c.content}
                        </div>
                      ))}
                    </div>
                  </div>
                </div>
              )}
            </div>
          )}

          {tab === "proxy" && (
            <ProxyBeaconPanel
              actor={actor}
              meetings={meetingsQ.data ?? []}
              onPackStaged={() => setTab("queue")}
              onOpenWhatIf={() => setTab("whatif")}
              onOpenEvidence={(chunkId, label, quote) =>
                setEvidenceState({ chunkId, label, quote })
              }
            />
          )}

          {tab === "whatif" && <PolicyWhatIfPanel actor={actor} />}

          {tab === "engagements" && (
            <EngagementWorkbenchPanel actor={actor} onStaged={() => setTab("queue")} />
          )}

          {tab === "queue" && (
            <div>
              {queueError && (
                <div style={{ padding: "10px 0", borderBottom: "1px solid var(--arp-amber)", color: "var(--arp-amber)", fontSize: 13, marginBottom: 12 }} role="alert">
                  <b>Governance guardrail:</b> {queueError}
                </div>
              )}
              {(stagedQ.data ?? []).map((s) => (
                <div key={s.id} className="sos-section">
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10 }}>
                    <div>
                      <div style={{ display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
                        <b>{s.action_type}</b>
                        <span className="sos-status">
                          <span
                            className={`sos-dot ${
                              s.status === "APPROVED"
                                ? "sos-dot-green"
                                : s.status === "READY_FOR_REVIEW"
                                  ? "sos-dot-amber"
                                  : "sos-dot-red"
                            }`}
                          />
                          {s.status}
                        </span>
                        <span className="sos-label">{s.audience_scope}</span>
                      </div>
                      <div className="sos-sub" style={{ fontSize: 12.5, marginTop: 2 }}>
                        Proposed by {s.proposed_by} · {s.cited_chunk_ids.length} verified citation(s)
                      </div>
                    </div>
                    {s.status === "READY_FOR_REVIEW" && (
                      <div style={{ display: "flex", gap: 8 }}>
                        <button
                          className="sos-btn-primary"
                          onClick={() => reviewStaged.mutate({ id: s.id, decision: "APPROVED" })}
                        >
                          Approve
                        </button>
                        <button
                          className="sos-btn-danger"
                          onClick={() => reviewStaged.mutate({ id: s.id, decision: "REJECTED" })}
                        >
                          Reject
                        </button>
                      </div>
                    )}
                  </div>
                  <details style={{ marginTop: 8 }}>
                    <summary className="sos-label" style={{ cursor: "pointer" }}>
                      Inspect staged payload
                    </summary>
                    <pre
                      style={{
                        fontSize: 12,
                        fontFamily: "var(--font-mono)",
                        overflowX: "auto",
                        maxHeight: 260,
                        padding: "10px 0",
                        margin: 0,
                        color: "var(--arp-ink2)",
                      }}
                    >
                      {JSON.stringify(s.payload, null, 2)}
                    </pre>
                  </details>
                </div>
              ))}
            </div>
          )}
        </div>

        <footer className="sos-statusbar">
          <span>StewardOS · Recommendation-Only Mode (zero external vote execution)</span>
          <span>
            Actor: {actor} · Theme: {theme} · ARPv2-aligned ledger
          </span>
        </footer>
      </main>

      <EvidenceDrawer
        actor={actor}
        chunkId={evidenceState?.chunkId ?? null}
        focusLabel={evidenceState?.label}
        focusQuote={evidenceState?.quote}
        onClose={() => setEvidenceState(null)}
      />
    </div>
  );
}
