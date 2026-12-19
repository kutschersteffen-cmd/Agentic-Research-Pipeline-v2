import { useMemo, useState } from "react";
import type { ProposalRowOut } from "./analyticsApi";

const C_NAVY = "#0B1F3A";
const C_PETROL = "#2E9AA6";
const C_VIOLET = "#6D4C9E";
const C_GREEN = "#1E6B4B";
const C_RED = "#B8434A";
const C_AMBER = "#C98A2E";

const DWS_GUIDELINE_TITLES: Record<string, string> = {
  "1.1.1": "Board Governance & Oversight",
  "1.1.1.a": "Board Composition & Diversity",
  "1.1.1.b": "Climate Risk Board Accountability",
  "1.1.2": "Board Structure & Committees",
  "1.1.3": "Annual Board Elections (Declassified Board)",
  "1.1.4": "Director Accountability & Attendance",
  "1.1.5": "Separation of Chair and CEO Roles",
  "1.1.6": "Audit & Remuneration Committee Independence",
  "1.1.7": "Board Tenure & Refreshment",
  "1.1.8": "Board Gender & Skills Diversity",
  "1.1.9": "Director Overboarding / Mandate Limits",
  "1.2.1": "Supervisory Board Independence",
  "1.2.8": "Board Independence Threshold",
  "2.1.1": "Executive Remuneration & Pay-for-Performance",
  "2.1.2": "Variable Pay Cap & Long-Term Incentives",
  "2.1.3": "Remuneration Disclosure & KPI Rigor",
  "2.2.1": "Severance & Change-in-Control Terms",
  "3.1.1": "Financial Statements & Discharge",
  "3.2.1": "External Auditor Appointment & Fees",
  "3.2.8": "External Auditor Tenure & Independence",
  "4.1.1": "Shareholder Rights & Voting Structure",
  "4.1.2": "One-Share-One-Vote / Dual-Class Opposition",
  "5.1.1": "Capital Issuance Without Pre-Emptive Rights",
  "5.1.2": "Share Repurchase & Dilution Limits",
  "6.1.1": "Climate Transition Plan & Net-Zero Targets",
  "7.2.4": "Environmental & Social Risk Disclosure",
};

function guidelineHeadline(clause: string, fallbackCategory?: string): string {
  const clean = clause.replace(/^§/, "").trim();
  if (DWS_GUIDELINE_TITLES[clean]) return DWS_GUIDELINE_TITLES[clean];
  const prefix = clean.split(".").slice(0, 3).join(".");
  if (DWS_GUIDELINE_TITLES[prefix]) return DWS_GUIDELINE_TITLES[prefix];
  return fallbackCategory || "DWS Corporate Governance Guideline";
}

type SortCol =
  | "meeting_date"
  | "company_name"
  | "country"
  | "proposal_category"
  | "esg_pillar"
  | "proposal_text"
  | "mgmt_rec"
  | "dws_vote"
  | "policy_clause";

type VoteQuickFilter = "all" | "against" | "for";

function voteColor(vote: string, against: boolean): string {
  if (against) return C_RED;
  const v = vote.trim().toLowerCase();
  if (v === "for") return C_GREEN;
  if (v === "abstain") return C_VIOLET;
  if (v === "withhold") return C_AMBER;
  return "var(--arp-ink2)";
}

export function ProposalCategoryExplorer({
  categories,
  selectedCategory,
  onSelectCategory,
  rows,
  totalCount,
  loading,
  dateRange = "2023–2026",
  forceTable = false,
  selectedRowKey,
  onSelectRow,
  onSelectGuideline,
}: {
  categories: string[];
  selectedCategory: string;
  onSelectCategory: (cat: string) => void;
  rows: ProposalRowOut[];
  totalCount: number;
  loading: boolean;
  dateRange?: string;
  forceTable?: boolean;
  selectedRowKey: string | null;
  onSelectRow: (row: ProposalRowOut) => void;
  onSelectGuideline?: (clause: string, count: number) => void;
}) {
  const [sortCol, setSortCol] = useState<SortCol>("meeting_date");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("desc");
  const [voteFilter, setVoteFilter] = useState<VoteQuickFilter>("all");
  const [countryFilter, setCountryFilter] = useState("");
  const [esgFilter, setEsgFilter] = useState("");
  const [sponsorFilter, setSponsorFilter] = useState("");
  const [guidelineFilter, setGuidelineFilter] = useState("");
  const [localSearch, setLocalSearch] = useState("");

  const toggleSort = (col: SortCol) => {
    if (sortCol === col) {
      setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    } else {
      setSortCol(col);
      setSortDir(col === "meeting_date" ? "desc" : "asc");
    }
  };

  const facetOptions = useMemo(() => {
    const countries = Array.from(new Set(rows.map((r) => r.country).filter(Boolean))).sort();
    const guidelines = Array.from(new Set(rows.map((r) => r.policy_clause).filter(Boolean))).sort();
    return { countries, guidelines };
  }, [rows]);

  const filteredRows = useMemo(() => {
    const q = localSearch.trim().toLowerCase();
    return rows.filter((r) => {
      if (voteFilter === "against" && !r.voted_against_mgmt) return false;
      if (voteFilter === "for" && r.voted_against_mgmt) return false;
      if (countryFilter && r.country !== countryFilter) return false;
      if (esgFilter && r.esg_pillar !== esgFilter) return false;
      if (sponsorFilter && r.sponsor !== sponsorFilter) return false;
      if (guidelineFilter && r.policy_clause !== guidelineFilter) return false;
      if (!q) return true;
      const hay = `${r.company_name} ${r.ticker} ${r.country} ${r.proposal_category} ${r.proposal_text} ${r.dws_vote} ${r.policy_clause} ${r.rationale}`.toLowerCase();
      return hay.includes(q);
    });
  }, [rows, voteFilter, countryFilter, esgFilter, sponsorFilter, guidelineFilter, localSearch]);

  const sortedRows = useMemo(() => {
    const copy = [...filteredRows];
    copy.sort((a, b) => {
      const av = String(a[sortCol] ?? "").toLowerCase();
      const bv = String(b[sortCol] ?? "").toLowerCase();
      const cmp = av.localeCompare(bv);
      return sortDir === "asc" ? cmp : -cmp;
    });
    return copy;
  }, [filteredRows, sortCol, sortDir]);

  const stats = useMemo(() => {
    const n = filteredRows.length;
    const against = filteredRows.filter((r) => r.voted_against_mgmt).length;
    const forCnt = filteredRows.filter((r) => (r.dws_vote || "").trim().toLowerCase() === "for").length;
    const withRat = filteredRows.filter((r) => Boolean(r.rationale)).length;

    const voteCounts = new Map<string, number>();
    const glCounts = new Map<string, number>();
    for (const r of filteredRows) {
      const v = (r.dws_vote || "Other").trim() || "Other";
      voteCounts.set(v, (voteCounts.get(v) ?? 0) + 1);
      if (r.policy_clause) {
        glCounts.set(r.policy_clause, (glCounts.get(r.policy_clause) ?? 0) + 1);
      }
    }
    const votes = [...voteCounts.entries()].sort((a, b) => b[1] - a[1]);
    const guidelines = [...glCounts.entries()].sort((a, b) => b[1] - a[1]);
    return {
      n,
      against,
      againstPct: n ? (against / n) * 100 : 0,
      forPct: n ? (forCnt / n) * 100 : 0,
      withRat,
      votes,
      guidelines,
    };
  }, [filteredRows]);

  const hasLocalFilters = Boolean(voteFilter !== "all" || countryFilter || esgFilter || sponsorFilter || guidelineFilter || localSearch);
  const arrow = (col: SortCol) => (sortCol === col ? (sortDir === "asc" ? " ▲" : " ▼") : "");
  const maxVote = Math.max(...stats.votes.map((v) => v[1]), 1);
  const maxGl = Math.max(...stats.guidelines.map((g) => g[1]), 1);

  return (
    <div className="vs-studio" style={{ gap: 14 }}>
      {/* Category Selector Pills */}
      <div className="vs-filters">
        <div className="vs-year-pills" role="group" aria-label="Filter by proposal category">
          <button
            type="button"
            className={!selectedCategory ? "vs-pill active" : "vs-pill"}
            onClick={() => onSelectCategory("")}
          >
            All Categories
          </button>
          {categories.map((cat) => (
            <button
              key={cat}
              type="button"
              className={selectedCategory === cat ? "vs-pill active" : "vs-pill"}
              onClick={() => onSelectCategory(cat)}
            >
              {cat}
            </button>
          ))}
        </div>
      </div>

      {/* Category KPI Strip */}
      <dl className="pb-kpis vs-kpis">
        <div>
          <dt>{totalCount.toLocaleString("en-US")}</dt>
          <dd>Matching proposals ({stats.n} shown)</dd>
        </div>
        <div>
          <dt style={{ color: C_GREEN }}>{stats.forPct.toFixed(1)}%</dt>
          <dd>FOR votes in view</dd>
        </div>
        <div>
          <dt style={{ color: C_RED }}>{stats.againstPct.toFixed(1)}%</dt>
          <dd>Against management ({stats.against} items)</dd>
        </div>
        <div>
          <dt className="vs-mono">{stats.guidelines[0] ? `§${stats.guidelines[0][0]}` : "—"}</dt>
          <dd>Top triggered DWS guideline ({stats.withRat} rationales)</dd>
        </div>
      </dl>

      {/* Category Analytics (Vote Split + Triggered Guidelines) */}
      <div className="vs-grid">
        <article className="vs-card">
          <header className="vs-card-head">
            <div className="vs-card-title">
              <h3>Vote Decision Split — {selectedCategory || "All Categories"}<span className="vs-cnt">{dateRange}</span></h3>
              <p>DWS vote breakdown within the active proposal category ({dateRange})</p>
            </div>
          </header>
          <div className="vs-card-body" style={{ minHeight: 170 }}>
            {forceTable ? (
              <table className="pb-rows vs-table">
                <thead><tr><th>Vote Decision</th><th className="vs-num">Count</th><th className="vs-num">Share %</th></tr></thead>
                <tbody>
                  {stats.votes.map(([v, cnt]) => (
                    <tr key={v}>
                      <td><strong>{v}</strong></td>
                      <td className="vs-num vs-mono">{cnt}</td>
                      <td className="vs-num vs-mono">{stats.n ? ((cnt / stats.n) * 100).toFixed(1) : "0.0"}%</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : (
              <div className="vs-hbars">
                {stats.votes.map(([v, cnt]) => {
                  const col = v.toLowerCase() === "for" ? C_GREEN : v.toLowerCase() === "against" ? C_RED : v.toLowerCase() === "abstain" ? C_VIOLET : C_NAVY;
                  return (
                    <div key={v} className="vs-hbar-multi" style={{ gridTemplateColumns: "120px minmax(0, 1fr) 54px 54px" }}>
                      <span className="vs-hbar-lbl">{v}</span>
                      <div className="vs-hbar-track">
                        <div className="vs-hbar-fill" style={{ width: `${(cnt / maxVote) * 100}%`, background: col }} />
                      </div>
                      <span className="vs-hbar-val vs-mono">{cnt}</span>
                      <span className="vs-hbar-val vs-mono vs-muted">{stats.n ? ((cnt / stats.n) * 100).toFixed(0) : 0}%</span>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </article>

        <article className="vs-card">
          <header className="vs-card-head">
            <div className="vs-card-title">
              <h3>
                Top Triggered DWS Guidelines
                <span className="vs-cnt">{dateRange} · {stats.guidelines.length}</span>
              </h3>
              <p>Click any guideline to filter line items below &amp; inspect in the right panel</p>
            </div>
          </header>
          <div className="vs-card-body" style={{ height: 220, minHeight: 220, maxHeight: 220, overflowY: "auto", paddingRight: 6 }}>
            {stats.guidelines.length === 0 ? (
              <p className="vs-muted">No policy guidelines triggered in the loaded items.</p>
            ) : forceTable ? (
              <table className="pb-rows vs-table">
                <thead><tr><th>DWS Guideline</th><th>Headline</th><th className="vs-num">Items</th></tr></thead>
                <tbody>
                  {stats.guidelines.map(([gl, cnt]) => (
                    <tr
                      key={gl}
                      aria-selected={guidelineFilter === gl}
                      onClick={() => {
                        setGuidelineFilter((prev) => (prev === gl ? "" : gl));
                        onSelectGuideline?.(gl, cnt);
                      }}
                      style={{ cursor: "pointer" }}
                    >
                      <td className="vs-mono" style={{ whiteSpace: "nowrap" }}><strong>§{gl}</strong></td>
                      <td>{guidelineHeadline(gl, selectedCategory || undefined)}</td>
                      <td className="vs-num vs-mono">{cnt}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : (
              <div className="vs-hbars">
                {stats.guidelines.map(([gl, cnt]) => {
                  const active = guidelineFilter === gl;
                  const title = guidelineHeadline(gl, selectedCategory || undefined);
                  return (
                    <div
                      key={gl}
                      className="vs-hbar-multi"
                      role="button"
                      tabIndex={0}
                      onClick={() => {
                        setGuidelineFilter((prev) => (prev === gl ? "" : gl));
                        onSelectGuideline?.(gl, cnt);
                      }}
                      onKeyDown={(e) => {
                        if (e.key === "Enter" || e.key === " ") {
                          e.preventDefault();
                          setGuidelineFilter((prev) => (prev === gl ? "" : gl));
                          onSelectGuideline?.(gl, cnt);
                        }
                      }}
                      style={{
                        gridTemplateColumns: "minmax(185px, 250px) minmax(0, 1fr) 44px",
                        cursor: "pointer",
                        opacity: guidelineFilter && !active ? 0.55 : 1,
                      }}
                      title={`§${gl} — ${title} (click to filter line items)`}
                    >
                      <span className="vs-hbar-lbl" style={{ fontWeight: active ? 700 : undefined }}>
                        <strong className="vs-mono" style={{ marginRight: 6 }}>§{gl}</strong>
                        <span className="vs-muted">{title}</span>
                      </span>
                      <div className="vs-hbar-track">
                        <div className="vs-hbar-fill" style={{ width: `${(cnt / maxGl) * 100}%`, background: active ? C_NAVY : C_PETROL }} />
                      </div>
                      <span className="vs-hbar-val vs-mono">{cnt}</span>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </article>
      </div>

      {/* Full Scrollable & Sortable Line-Item Detail Table */}
      <article className="vs-card vs-span-2">
        <header className="vs-card-head">
          <div className="vs-card-title">
            <h3>
              Proposal-Level Drill-Down &amp; DWS Policy Rationales (E / S / G Tagged) — {selectedCategory || "All Categories"}
              <span className="vs-cnt">{dateRange} · {sortedRows.length} of {totalCount.toLocaleString("en-US")} items</span>
            </h3>
            <p>Scroll through all matching line items · click any column header to sort · click any row for full rationale</p>
          </div>
        </header>

        {/* Inline Search & Multi-Facet Filter Bar */}
        <div className="vs-filters" style={{ marginBottom: 10 }}>
          <div className="vs-year-pills" role="group" aria-label="Filter by vote outcome">
            {(
              [
                ["all", "All Votes"],
                ["against", "Against Mgmt"],
                ["for", "Supported"],
              ] as [VoteQuickFilter, string][]
            ).map(([k, lbl]) => (
              <button
                key={k}
                type="button"
                className={voteFilter === k ? "vs-pill active" : "vs-pill"}
                onClick={() => setVoteFilter(k)}
              >
                {lbl}
              </button>
            ))}
          </div>
          <select aria-label="Filter by ESG pillar" value={esgFilter} onChange={(e) => setEsgFilter(e.target.value)}>
            <option value="">All E / S / G</option>
            <option value="E">E — Environmental</option>
            <option value="S">S — Social</option>
            <option value="G">G — Governance</option>
          </select>
          <select aria-label="Filter by proposal sponsor" value={sponsorFilter} onChange={(e) => setSponsorFilter(e.target.value)}>
            <option value="">All Proposals</option>
            <option value="Management">Management</option>
            <option value="Shareholder">Shareholder</option>
          </select>
          <select aria-label="Filter by market" value={countryFilter} onChange={(e) => setCountryFilter(e.target.value)}>
            <option value="">All Markets</option>
            {facetOptions.countries.map((c) => <option key={c} value={c}>{c}</option>)}
          </select>
          <select aria-label="Filter by DWS guideline" value={guidelineFilter} onChange={(e) => setGuidelineFilter(e.target.value)}>
            <option value="">All Guidelines (§)</option>
            {facetOptions.guidelines.map((g) => <option key={g} value={g}>§{g} — {guidelineHeadline(g)}</option>)}
          </select>
          <input
            type="search"
            placeholder="Search company, proposal, §guideline, rationale…"
            value={localSearch}
            onChange={(e) => setLocalSearch(e.target.value)}
            style={{ minWidth: 220, flex: "1 1 220px" }}
          />
          {hasLocalFilters && (
            <button
              type="button"
              className="secondary vs-sm"
              onClick={() => {
                setVoteFilter("all");
                setCountryFilter("");
                setEsgFilter("");
                setSponsorFilter("");
                setGuidelineFilter("");
                setLocalSearch("");
              }}
            >
              Reset
            </button>
          )}
        </div>

        <div className="vs-card-body">
          {loading ? (
            <p className="vs-muted">Loading all proposal line items…</p>
          ) : (
            <div style={{ maxHeight: 480, overflowY: "auto", overflowX: "auto", borderTop: "1px solid var(--arp-line)" }}>
              <table className="pb-rows vs-table">
                <thead>
                  <tr>
                    <th style={{ position: "sticky", top: 0, background: "var(--arp-ground)", zIndex: 2, cursor: "pointer" }} onClick={() => toggleSort("meeting_date")}>Date{arrow("meeting_date")}</th>
                    <th style={{ position: "sticky", top: 0, background: "var(--arp-ground)", zIndex: 2, cursor: "pointer" }} onClick={() => toggleSort("company_name")}>Company{arrow("company_name")}</th>
                    <th style={{ position: "sticky", top: 0, background: "var(--arp-ground)", zIndex: 2, cursor: "pointer" }} onClick={() => toggleSort("country")}>Country{arrow("country")}</th>
                    <th style={{ position: "sticky", top: 0, background: "var(--arp-ground)", zIndex: 2, cursor: "pointer" }} onClick={() => toggleSort("proposal_category")}>Category{arrow("proposal_category")}</th>
                    <th style={{ position: "sticky", top: 0, background: "var(--arp-ground)", zIndex: 2, cursor: "pointer" }} onClick={() => toggleSort("esg_pillar")}>Pillar{arrow("esg_pillar")}</th>
                    <th style={{ position: "sticky", top: 0, background: "var(--arp-ground)", zIndex: 2, cursor: "pointer" }} onClick={() => toggleSort("proposal_text")}>Item &amp; Proposal{arrow("proposal_text")}</th>
                    <th style={{ position: "sticky", top: 0, background: "var(--arp-ground)", zIndex: 2, cursor: "pointer" }} onClick={() => toggleSort("mgmt_rec")}>Mgmt{arrow("mgmt_rec")}</th>
                    <th style={{ position: "sticky", top: 0, background: "var(--arp-ground)", zIndex: 2, cursor: "pointer" }} onClick={() => toggleSort("dws_vote")}>DWS Vote{arrow("dws_vote")}</th>
                    <th style={{ position: "sticky", top: 0, background: "var(--arp-ground)", zIndex: 2, cursor: "pointer" }} onClick={() => toggleSort("policy_clause")}>Guideline{arrow("policy_clause")}</th>
                    <th style={{ position: "sticky", top: 0, background: "var(--arp-ground)", zIndex: 2 }}>Rationale</th>
                  </tr>
                </thead>
                <tbody>
                  {sortedRows.map((p, idx) => {
                    const rowKey = `${p.meeting_id}-${p.item_number}-${idx}`;
                    return (
                      <tr
                        key={rowKey}
                        aria-selected={selectedRowKey === `${p.meeting_id}-${p.item_number}`}
                        onClick={() => onSelectRow(p)}
                        style={{ cursor: "pointer" }}
                      >
                        <td className="vs-mono" style={{ whiteSpace: "nowrap" }}>{p.meeting_date}</td>
                        <td><strong>{p.company_name}</strong></td>
                        <td className="vs-muted">{p.country}</td>
                        <td className="vs-muted">{p.proposal_category}</td>
                        <td className="vs-mono">{p.esg_pillar} · {p.sponsor === "Shareholder" ? "SH" : "Mgmt"}</td>
                        <td>
                          <span className="vs-mono vs-muted">#{p.item_number}</span> {p.proposal_text}
                        </td>
                        <td className="vs-mono vs-muted">{p.mgmt_rec || "—"}</td>
                        <td className="vs-mono" style={{ fontWeight: 700, color: voteColor(p.dws_vote || "", Boolean(p.voted_against_mgmt)) }}>
                          {(p.dws_vote || "—").toUpperCase()}
                        </td>
                        <td className="vs-mono">{p.policy_clause ? `§${p.policy_clause}` : "—"}</td>
                        <td className="vs-muted">{p.rationale || "—"}</td>
                      </tr>
                    );
                  })}
                  {sortedRows.length === 0 && (
                    <tr>
                      <td colSpan={10} className="vs-muted">No proposal line items match the active filters.</td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </article>
    </div>
  );
}
