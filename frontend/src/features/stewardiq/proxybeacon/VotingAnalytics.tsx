import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useContext, useEffect, useMemo, useState } from "react";
import { useLocation } from "react-router-dom";
import { PanelShowContext, useContextSelection, type PanelSelection } from "../../../lib/contextPanel";
import {
  analyticsApi,
  analyticsKeys,
  type CompanyPeerRowOut,
  type CompanyTimelineEventOut,
  type DashboardOut,
  type ExportFormat,
  type FilterPayload,
  type FundOptionOut,
  type ProposalRowOut,
  type SplitVoteItemOut,
  type WidgetSpec,
} from "./analyticsApi";
import { ChartRenderer } from "./ChartRenderer";
import { CompanyPeerBenchmark } from "./CompanyPeerBenchmark";
import { CompanyTimeline, type GuidelineSelection } from "./CompanyTimeline";
import { ProposalCategoryExplorer } from "./ProposalCategoryExplorer";
import { REGION_OPTIONS, RegionalBenchmark, SECTOR_OPTIONS } from "./RegionalBenchmark";
import { RepeatOffendersWidget } from "./RepeatOffendersWidget";
import { SplitVoteDetector } from "./SplitVoteDetector";
import { WidgetBuilderModal } from "./WidgetBuilderModal";

type ScopeMode = "all" | "entity" | "fund" | "group" | "company";
type ViewMode = "visuals" | "table";

function formatDateRange(selected?: number[], available?: number[]): string {
  const yrs = (selected && selected.length > 0 ? selected : available ?? [2023, 2024, 2025, 2026])
    .filter((y) => Number.isFinite(y))
    .sort((a, b) => a - b);
  if (yrs.length === 0) return "2023–2026";
  if (yrs.length === 1) return String(yrs[0]);
  return `${yrs[0]}–${yrs[yrs.length - 1]}`;
}

function WidgetCard({
  spec,
  filters,
  dateRange,
  editable,
  viewMode,
  onEdit,
  onDelete,
  onMove,
}: {
  spec: WidgetSpec;
  filters: FilterPayload;
  dateRange: string;
  editable: boolean;
  viewMode: ViewMode;
  onEdit: () => void;
  onDelete: () => void;
  onMove: (dir: -1 | 1) => void;
}) {
  const [localTable, setLocalTable] = useState<boolean | null>(null);
  const forceTable = localTable !== null ? localTable : viewMode === "table";
  const { data, isLoading, error } = useQuery({
    queryKey: analyticsKeys.widget(spec, filters),
    queryFn: () => analyticsApi.queryWidget(spec, filters),
  });

  return (
    <article className={`vs-card ${spec.span === 2 ? "vs-span-2" : ""}`}>
      <header className="vs-card-head">
        <div className="vs-card-title">
          <h3>
            {spec.title}
            <span className="vs-cnt">{dateRange}{data ? ` · ${data.points.length}` : ""}</span>
          </h3>
          {spec.subtitle && <p>{spec.subtitle}</p>}
        </div>
        <div className="vs-card-actions">
          <button
            type="button"
            className="secondary vs-sm"
            onClick={() => setLocalTable(!forceTable)}
            title={forceTable ? "Switch to visual chart" : "Switch to data table"}
          >
            {forceTable ? "Chart" : "Table"}
          </button>
          {editable && (
            <>
              <button type="button" className="secondary vs-sm" onClick={() => onMove(-1)} title="Move earlier">←</button>
              <button type="button" className="secondary vs-sm" onClick={() => onMove(1)} title="Move later">→</button>
              <button type="button" className="secondary vs-sm" onClick={onEdit}>Edit</button>
              <button type="button" className="secondary vs-sm" onClick={onDelete}>Remove</button>
            </>
          )}
        </div>
      </header>
      <div className="vs-card-body">
        {isLoading && <p className="vs-muted">Loading chart…</p>}
        {error && <p className="pb-amber">Failed to load widget data.</p>}
        {data && <ChartRenderer spec={spec} points={data.points} columns={data.columns} forceTable={forceTable} />}
      </div>
    </article>
  );
}

function FundGroupModal({
  funds,
  onSave,
  onClose,
}: {
  funds: FundOptionOut[];
  onSave: (name: string, description: string, fundIds: number[]) => void;
  onClose: () => void;
}) {
  const [name, setName] = useState("");
  const [desc, setDesc] = useState("");
  const [search, setSearch] = useState("");
  const [picked, setPicked] = useState<number[]>([]);

  const visible = useMemo(() => {
    const q = search.trim().toLowerCase();
    return funds.filter((f) => !q || f.fund_name.toLowerCase().includes(q) || f.fund_family_name.toLowerCase().includes(q)).slice(0, 80);
  }, [funds, search]);

  const toggle = (id: number) =>
    setPicked((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim() || picked.length === 0) return;
    onSave(name.trim(), desc.trim(), picked);
  };

  return (
    <div className="vs-modal-backdrop" role="dialog" aria-modal="true" aria-label="Create Fund Group">
      <form className="vs-modal" onSubmit={submit}>
        <div className="vs-modal-head">
          <h3>Create Custom Fund Group</h3>
          <button type="button" className="secondary" onClick={onClose}>Close</button>
        </div>
        <div className="vs-modal-grid">
          <label>
            Fund Group Name
            <input value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. German Retail Equity Core" required />
          </label>
          <label>
            Description
            <input value={desc} onChange={(e) => setDesc(e.target.value)} placeholder="Optional mandate or client note" />
          </label>
          <label>
            Select DWS Funds ({picked.length} selected)
            <input type="search" value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Filter 473 DWS funds…" />
          </label>
          <div className="vs-fund-list">
            {visible.map((f) => (
              <label key={f.fund_id} className="vs-check-lbl vs-fund-row">
                <input type="checkbox" checked={picked.includes(f.fund_id)} onChange={() => toggle(f.fund_id)} />
                <span>{f.fund_name}</span>
                <span className="vs-muted">{f.fund_family_name}</span>
              </label>
            ))}
          </div>
        </div>
        <div className="vs-modal-foot">
          <button type="button" className="secondary" onClick={onClose}>Cancel</button>
          <button type="submit" disabled={!name.trim() || picked.length === 0}>Save Fund Group</button>
        </div>
      </form>
    </div>
  );
}

const EMPTY_FILTERS: FilterPayload = {
  years: [],
  countries: [],
  sectors: [],
  company_basket: null,
  companies: [],
  meeting_types: [],
  fund_families: [],
  fund_ids: [],
  fund_group_id: null,
  esg_pillars: [],
  sponsors: [],
  proposal_categories: [],
  dws_votes: [],
  policy_clauses: [],
  against_only: false,
  search: "",
};

export function VotingAnalytics({ onActiveDashboardName }: { onActiveDashboardName?: (name: string) => void } = {}) {
  const qc = useQueryClient();
  const location = useLocation();
  const showPanel = useContext(PanelShowContext);
  const [selectedId, setSelectedId] = useState<string>("preset-executive-overview");
  const [draftDash, setDraftDash] = useState<DashboardOut | null>(null);
  const [scopeMode, setScopeMode] = useState<ScopeMode>("all");
  const [viewMode, setViewMode] = useState<ViewMode>("visuals");
  const [fundSearch, setFundSearch] = useState<string>("");
  const [companySearch, setCompanySearch] = useState<string>("");
  const [filters, setFilters] = useState<FilterPayload>(EMPTY_FILTERS);
  const [modalWidget, setModalWidget] = useState<{ open: boolean; widget?: WidgetSpec }>({ open: false });
  const [groupModalOpen, setGroupModalOpen] = useState(false);
  const [exporting, setExporting] = useState<ExportFormat | null>(null);
  const [statusMsg, setStatusMsg] = useState<string>("");
  const [showProposals, setShowProposals] = useState<boolean>(true);
  const [selectedProposal, setSelectedProposal] = useState<ProposalRowOut | null>(null);
  const [selectedMeeting, setSelectedMeeting] = useState<CompanyTimelineEventOut | null>(null);
  const [selectedPeer, setSelectedPeer] = useState<CompanyPeerRowOut | null>(null);
  const [selectedGuideline, setSelectedGuideline] = useState<GuidelineSelection | null>(null);
  const [selectedSplit, setSelectedSplit] = useState<SplitVoteItemOut | null>(null);
  const [timelineTable, setTimelineTable] = useState<boolean | null>(null);
  const [focusRegion, setFocusRegion] = useState<string>("Europe (ex-UK)");
  const [benchmarkRegion, setBenchmarkRegion] = useState<string>("all_other");
  const [sectorFilter, setSectorFilter] = useState<string>("");
  const [peerCompany, setPeerCompany] = useState<string>("");
  const [peerRegion, setPeerRegion] = useState<string>("");

  const peerRecentQ = useQuery({
    queryKey: analyticsKeys.companyTimeline({ ...filters, companies: selectedPeer ? [selectedPeer.company_name] : [] }),
    queryFn: () => analyticsApi.companyTimeline({ ...filters, companies: selectedPeer ? [selectedPeer.company_name] : [] }),
    enabled: Boolean(selectedPeer),
  });

  useEffect(() => {
    const sp = new URLSearchParams(location.search);
    const dashParam = sp.get("dashboard");
    const groupParam = sp.get("group");
    if (dashParam) {
      setDraftDash(null);
      setSelectedId(dashParam);
      if (dashParam === "preset-company-analytics") setScopeMode("company");
    }
    if (groupParam) {
      setScopeMode("group");
      setFilters((prev) => ({ ...prev, fund_families: [], fund_ids: [], fund_group_id: groupParam }));
    }
  }, [location.search]);

  const filtersQ = useQuery({ queryKey: analyticsKeys.filters, queryFn: analyticsApi.filters });
  const dashboardsQ = useQuery({ queryKey: analyticsKeys.dashboards, queryFn: analyticsApi.dashboards });
  const groupsQ = useQuery({ queryKey: analyticsKeys.fundGroups, queryFn: analyticsApi.fundGroups });

  const activeDash = useMemo<DashboardOut | null>(() => {
    if (draftDash) return draftDash;
    const list = dashboardsQ.data ?? [];
    return list.find((d) => d.dashboard_id === selectedId) ?? list[0] ?? null;
  }, [draftDash, dashboardsQ.data, selectedId]);

  const showCompanyAnalysis = activeDash?.dashboard_id === "preset-company-analytics" || scopeMode === "company" || (filters.companies ?? []).length > 0;
  const activeFocusCompany = (filters.companies ?? [])[0] || peerCompany || null;
  const companyPeersQ = useQuery({
    queryKey: analyticsKeys.companyPeers(activeFocusCompany, sectorFilter || null, peerRegion || null, filters),
    queryFn: () => analyticsApi.companyPeers(activeFocusCompany, sectorFilter || null, peerRegion || null, filters),
    enabled: showCompanyAnalysis,
  });

  const panelSelection = useMemo<PanelSelection | null>(() => {
    if (selectedSplit) {
      const s = selectedSplit;
      const entries = Object.entries(s.votes_by_entity ?? {});
      return {
        title: `Split Vote — ${s.company_name}`,
        detail: `${s.meeting_date} · Item #${s.item_number}${s.country ? ` · ${s.country}` : ""}`,
        clearOnEscape: () => setSelectedSplit(null),
        tabs: {},
        panes: [
          {
            id: "split",
            label: "Entity Breakdown",
            content: (
              <dl className="vs-ctx-dl">
                <div>
                  <dt>Resolution</dt>
                  <dd><strong>#{s.item_number}:</strong> {s.proposal_text}</dd>
                </div>
                <div>
                  <dt>Votes by DWS Legal Entity</dt>
                  <dd>
                    {entries.map(([ent, vote]) => (
                      <div key={ent} className="vs-ctx-box" style={{ marginTop: 6, display: "flex", justifyContent: "space-between", gap: 8 }}>
                        <span>{ent}</span>
                        <strong className="vs-mono" style={{ color: vote.toLowerCase().includes("against") || vote.toLowerCase().includes("withhold") ? "var(--arp-red)" : "var(--arp-green)" }}>
                          {vote}
                        </strong>
                      </div>
                    ))}
                  </dd>
                </div>
                <div>
                  <dt>Triggered DWS Guideline</dt>
                  <dd className="vs-mono">{s.policy_clause ? `§${s.policy_clause}` : "—"}</dd>
                </div>
                {s.rationale && (
                  <div>
                    <dt>Policy Rationale</dt>
                    <dd className="vs-ctx-box">{s.rationale}</dd>
                  </div>
                )}
              </dl>
            ),
          },
        ],
      };
    }
    if (selectedGuideline) {
      const g = selectedGuideline;
      return {
        title: g.clause ? `DWS Guideline §${g.clause}` : `Repeated Topic: ${g.topic}`,
        detail: `${g.title} · ${g.years.length} years (${g.years.join(", ")})`,
        clearOnEscape: () => setSelectedGuideline(null),
        tabs: {},
        panes: [
          {
            id: "guideline",
            label: "DWS Guideline",
            content: (
              <dl className="vs-ctx-dl">
                <div>
                  <dt>Policy Guideline</dt>
                  <dd>
                    <strong className="vs-mono">{g.clause ? `§${g.clause}` : g.topic}</strong> — {g.title}
                  </dd>
                </div>
                <div>
                  <dt>Recurrence Pattern</dt>
                  <dd>
                    {g.kind === "same_reason"
                      ? `Voted against management for this exact DWS guideline across ${g.years.length} years (${g.years.join(", ")}).`
                      : `Voted against this recurring agenda topic across ${g.years.length} years (${g.years.join(", ")}) for varying underlying guidelines.`}
                  </dd>
                </div>
              </dl>
            ),
          },
        ],
      };
    }
    if (selectedPeer) {
      const c = selectedPeer;
      const peerData = companyPeersQ.data;
      const avg = peerData?.peer_avg_dissent_pct ?? 0;
      const med = peerData?.peer_median_dissent_pct ?? 0;
      const total = peerData?.peer_count ?? 1;
      const rate = c.dissent_rate_pct ?? 0;
      const spread = c.vs_peer_pp ?? Number((rate - avg).toFixed(1));
      const isBest = rate <= med;
      const bestRank = Math.max(1, total - (c.worst_rank ?? total) + 1);
      const standingText = isBest
        ? `Best Performer · #${bestRank} of ${total}`
        : `Worst Performer · #${c.worst_rank ?? 1} of ${total}`;
      const recentEvents = peerRecentQ.data?.events ?? [];
      const latestMeeting = recentEvents.length > 0 ? recentEvents[recentEvents.length - 1] : null;
      return {
        title: c.company_name,
        detail: `${c.sector} · ${c.country} (${c.region})`,
        clearOnEscape: () => setSelectedPeer(null),
        tabs: {},
        panes: [
          {
            id: "peer",
            label: "Peer Scorecard",
            content: (
              <dl className="vs-ctx-dl">
                <div>
                  <dt>Peer Group Standing</dt>
                  <dd>
                    <strong className="vs-mono" style={{ color: isBest ? "var(--arp-green)" : "var(--arp-red)" }}>{standingText}</strong>
                    <div className="vs-muted" style={{ marginTop: 2 }}>
                      {spread > 0 ? "+" : ""}{spread.toFixed(1)} pp vs. peer avg {avg.toFixed(1)}% (median {med.toFixed(1)}%)
                    </div>
                  </dd>
                </div>
                <div>
                  <dt>DWS Voting Record</dt>
                  <dd className="vs-mono">
                    Votes Against: <strong>{rate.toFixed(1)}%</strong> ({c.dissent_count ?? 0}/{c.votable_proposals ?? 0}) · FOR Support: <strong>{(c.for_rate_pct ?? 0).toFixed(1)}%</strong>
                  </dd>
                </div>
                <div>
                  <dt>Primary Policy Guidelines</dt>
                  <dd className="vs-mono">{(c.top_clauses ?? []).map((x) => `§${x}`).join(" · ") || "None"}</dd>
                </div>
                <div>
                  <dt>Most Recent Meeting Agenda{latestMeeting ? ` (${latestMeeting.meeting_date} ${latestMeeting.meeting_type})` : ""}</dt>
                  <dd>
                    {peerRecentQ.isLoading && <p className="vs-muted">Loading latest agenda &amp; DWS votes…</p>}
                    {!peerRecentQ.isLoading && !latestMeeting && <p className="vs-muted">No recent meeting agenda found.</p>}
                    {latestMeeting && (latestMeeting.agenda ?? []).map((it, idx) => (
                      <div key={`${it.item_number}-${idx}`} className="vs-ctx-box" style={{ marginTop: 6 }}>
                        <div style={{ display: "flex", justifyContent: "space-between", gap: 8 }}>
                          <span><span className="vs-mono vs-muted">#{it.item_number || idx + 1}</span> {it.proposal_text}</span>
                          <strong className="vs-mono" style={{ color: it.voted_against_mgmt ? "var(--arp-red)" : "var(--arp-green)", whiteSpace: "nowrap" }}>
                            {(it.dws_vote || "—").toUpperCase()}
                          </strong>
                        </div>
                        {it.voted_against_mgmt && (it.policy_clause || it.rationale) && (
                          <div className="vs-muted" style={{ marginTop: 3, fontSize: 12 }}>
                            {it.policy_clause ? <strong className="vs-mono">§{it.policy_clause} </strong> : null}
                            {it.rationale}
                          </div>
                        )}
                      </div>
                    ))}
                  </dd>
                </div>
              </dl>
            ),
          },
        ],
      };
    }
    if (selectedMeeting) {
      const m = selectedMeeting;
      return {
        title: `${m.company_name} — ${m.meeting_date}`,
        detail: `${m.meeting_type} · ${m.country} · ${m.funds_count ?? 0} DWS funds`,
        clearOnEscape: () => setSelectedMeeting(null),
        tabs: {},
        panes: [
          {
            id: "meeting",
            label: "Meeting",
            content: (
              <dl className="vs-ctx-dl">
                <div><dt>Outcome</dt><dd><strong>{(m.for_rate_pct ?? 0).toFixed(1)}% FOR</strong> · {m.dissent_count ?? 0} against management ({(m.dissent_rate_pct ?? 0).toFixed(1)}%)</dd></div>
                <div><dt>Vote Split</dt><dd className="vs-mono">For {m.for_count ?? 0} · Against {m.against_count ?? 0} · Abstain {m.abstain_count ?? 0} · Withhold {m.withhold_count ?? 0}</dd></div>
                <div><dt>Policy Guidelines</dt><dd className="vs-mono">{(m.key_clauses ?? []).map((c) => `§${c}`).join(" · ") || "None"}</dd></div>
                {(m.top_dissents ?? []).length > 0 && (
                  <div>
                    <dt>Votes Against Management ({(m.top_dissents ?? []).length})</dt>
                    <dd>
                      {(m.top_dissents ?? []).map((d, i) => (
                        <div key={`${d.item_number}-${i}`} className="vs-ctx-box" style={{ marginTop: 6 }}>
                          <div><strong>Item {d.item_number}</strong> · {d.dws_vote} ({d.esg_pillar} · {d.proposal_category})</div>
                          <div>{d.proposal_text}</div>
                          {d.rationale && <div className="vs-muted" style={{ marginTop: 4 }}>{d.policy_clause ? `§${d.policy_clause} — ` : ""}{d.rationale}</div>}
                        </div>
                      ))}
                    </dd>
                  </div>
                )}
              </dl>
            ),
          },
        ],
      };
    }
    if (!selectedProposal) return null;
    const p = selectedProposal;
    return {
      title: p.company_name,
      detail: `${p.country} · ${p.ticker || "—"} · ${p.meeting_date}`,
      clearOnEscape: () => setSelectedProposal(null),
      tabs: {},
      panes: [
        {
          id: "proposal",
          label: "Resolution",
          content: (
            <dl className="vs-ctx-dl">
              <div><dt>Resolution</dt><dd><strong>Item {p.item_number}:</strong> {p.proposal_text}</dd></div>
              <div><dt>Classification</dt><dd>{p.esg_pillar} · {p.sponsor} · {p.proposal_category}</dd></div>
              <div><dt>Vote Decision</dt><dd><strong className={p.voted_against_mgmt ? "pb-amber" : ""}>DWS: {p.dws_vote || "—"}</strong> (Management: {p.mgmt_rec || "—"})</dd></div>
              <div><dt>Policy Guideline</dt><dd className="vs-mono">{p.policy_clause ? `§${p.policy_clause}` : "—"}</dd></div>
              <div><dt>DWS Policy Rationale</dt><dd className="vs-ctx-box">{p.rationale || "No policy rationale disclosed."}</dd></div>
            </dl>
          ),
        },
      ],
    };
  }, [selectedSplit, selectedGuideline, selectedPeer, companyPeersQ.data, peerRecentQ.data, peerRecentQ.isLoading, selectedProposal, selectedMeeting]);
  useContextSelection(panelSelection);

  const timelineQ = useQuery({
    queryKey: analyticsKeys.companyTimeline(filters),
    queryFn: () => analyticsApi.companyTimeline(filters),
    enabled: showCompanyAnalysis,
  });

  const showRegional = activeDash?.dashboard_id === "preset-regional-sector-analytics";
  const regionalQ = useQuery({
    queryKey: analyticsKeys.regionalBenchmark(focusRegion, benchmarkRegion, sectorFilter || null, filters),
    queryFn: () => analyticsApi.regionalBenchmark(focusRegion, benchmarkRegion, sectorFilter || null, filters),
    enabled: showRegional,
  });

  const [categoryExplorerPick, setCategoryExplorerPick] = useState<string>("");
  const showProposalCategories = activeDash?.dashboard_id === "preset-proposal-categories";
  const showExecutiveExtras = !showCompanyAnalysis && !showRegional && !showProposalCategories;
  const catFilters = useMemo<FilterPayload>(
    () => ({ ...filters, proposal_categories: categoryExplorerPick ? [categoryExplorerPick] : filters.proposal_categories ?? [] }),
    [filters, categoryExplorerPick],
  );
  const categoryProposalsQ = useQuery({
    queryKey: analyticsKeys.proposals(catFilters, 0),
    queryFn: () => analyticsApi.proposals(catFilters, 500, 0),
    enabled: showProposalCategories,
  });

  const repeatOffendersQ = useQuery({
    queryKey: analyticsKeys.repeatOffenders(filters),
    queryFn: () => analyticsApi.repeatOffenders(filters),
    enabled: showExecutiveExtras,
  });

  const splitVotesQ = useQuery({
    queryKey: analyticsKeys.splitVotes(filters),
    queryFn: () => analyticsApi.splitVotes(filters),
    enabled: showExecutiveExtras,
  });

  const proposalsQ = useQuery({
    queryKey: analyticsKeys.proposals(filters, 0),
    queryFn: () => analyticsApi.proposals(filters, 500, 0),
    enabled: showProposals && showExecutiveExtras,
  });

  const saveMut = useMutation({
    mutationFn: (dash: DashboardOut) =>
      analyticsApi.saveDashboard({
        dashboard_id: dash.builtin ? null : dash.dashboard_id,
        name: dash.name,
        description: dash.description ?? "",
        default_filters: dash.default_filters ?? {},
        widgets: dash.widgets ?? [],
      }),
    onSuccess: (saved) => {
      qc.invalidateQueries({ queryKey: analyticsKeys.dashboards });
      setDraftDash(null);
      setSelectedId(saved.dashboard_id);
      setStatusMsg(`Saved "${saved.name}".`);
    },
  });

  const dupMut = useMutation({
    mutationFn: (id: string) => analyticsApi.duplicateDashboard(id),
    onSuccess: (copied) => {
      qc.invalidateQueries({ queryKey: analyticsKeys.dashboards });
      setDraftDash(null);
      setSelectedId(copied.dashboard_id);
      setStatusMsg(`Created editable copy "${copied.name}".`);
    },
  });

  const delMut = useMutation({
    mutationFn: (id: string) => analyticsApi.deleteDashboard(id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: analyticsKeys.dashboards });
      setDraftDash(null);
      setSelectedId("preset-executive-overview");
      setStatusMsg("Deleted custom dashboard.");
    },
  });

  const saveGroupMut = useMutation({
    mutationFn: (p: { name: string; description: string; fund_ids: number[] }) => analyticsApi.saveFundGroup(p),
    onSuccess: (saved) => {
      qc.invalidateQueries({ queryKey: analyticsKeys.fundGroups });
      setGroupModalOpen(false);
      setScopeMode("group");
      setFilters({ ...filters, fund_families: [], fund_ids: [], fund_group_id: saved.group_id });
      setStatusMsg(`Saved fund group "${saved.name}" (${saved.fund_ids?.length ?? 0} funds).`);
    },
  });

  const switchScopeMode = (mode: ScopeMode) => {
    setScopeMode(mode);
    setSelectedMeeting(null);
    setFilters({ ...filters, fund_families: [], fund_ids: [], fund_group_id: null, companies: [] });
  };

  const toggleYear = (yr: number) => {
    const cur = filters.years ?? [];
    const next = cur.includes(yr) ? cur.filter((y) => y !== yr) : [...cur, yr];
    setFilters({ ...filters, years: next });
  };

  const handleNewDashboard = () => {
    setDraftDash({
      dashboard_id: `draft-${Date.now().toString(36)}`,
      name: "New Custom Voting Dashboard",
      description: "Custom institutional board & stewardship analytics view",
      builtin: false,
      default_filters: {},
      widgets: [
        {
          widget_id: `w-${Date.now().toString(36)}`,
          title: "Top 12 Markets (Multi-Column)",
          subtitle: "Meetings, fund×meetings & dissent rate",
          chart_type: "table",
          dimension: "country",
          metric: "unique_meetings",
          metrics: ["unique_meetings", "fund_meetings", "dissent_count", "dissent_rate"],
          limit: 12,
          sort_dir: "desc",
          span: 2,
        },
      ],
    });
    setStatusMsg("Editing new unsaved dashboard — add multi-column charts and click Save.");
  };

  const updateWidgets = (fn: (prev: WidgetSpec[]) => WidgetSpec[]) => {
    if (!activeDash) return;
    const base = activeDash.builtin
      ? { ...activeDash, dashboard_id: `draft-${Date.now().toString(36)}`, name: `${activeDash.name} (Custom)`, builtin: false }
      : { ...activeDash };
    setDraftDash({ ...base, widgets: fn([...(base.widgets ?? [])]) });
  };

  const handleExport = async (fmt: ExportFormat) => {
    if (!activeDash) return;
    setExporting(fmt);
    setStatusMsg("");
    try {
      await analyticsApi.exportReport(activeDash, filters, fmt);
      setStatusMsg(`Exported ${fmt.toUpperCase()} report for "${activeDash.name}".`);
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : "Export failed");
    } finally {
      setExporting(null);
    }
  };

  const editable = Boolean(activeDash && !activeDash.builtin);
  const dateRangeLabel = formatDateRange(filters.years, filtersQ.data?.years);

  useEffect(() => {
    if (activeDash?.name) onActiveDashboardName?.(activeDash.name);
  }, [activeDash?.name, onActiveDashboardName]);

  return (
    <div className="vs-studio">
      {/* Top Dashboard Switcher Toggle Bar */}
      <nav className="vs-dash-toggle" aria-label="Switch dashboard">
        {draftDash && (
          <button type="button" aria-pressed="true">
            {draftDash.name} (Unsaved)
          </button>
        )}
        {(dashboardsQ.data ?? []).map((d) => {
          const isCurrent = !draftDash && d.dashboard_id === (activeDash?.dashboard_id ?? selectedId);
          return (
            <button
              key={d.dashboard_id}
              type="button"
              aria-pressed={isCurrent}
              onClick={() => {
                setDraftDash(null);
                setSelectedId(d.dashboard_id);
                setStatusMsg("");
              }}
            >
              {d.name}
            </button>
          );
        })}
      </nav>

      {/* Studio Toolbar, Scope Bar, Filter Ribbon & Global KPI Strip — hidden on Company Analysis */}
      {activeDash?.dashboard_id !== "preset-company-analytics" && (
        <>
          {/* Studio Toolbar: Builder Actions + Visuals/Table Toggle + Export Suite */}
          <div className="pb-bar vs-toolbar">
            <div className="vs-toolbar-group">
              <button type="button" className={editable ? "vs-ghost" : undefined} onClick={handleNewDashboard}>+ New Dashboard</button>
              {activeDash && (
                <button type="button" className="vs-ghost" onClick={() => dupMut.mutate(activeDash.dashboard_id)}>
                  Duplicate
                </button>
              )}
              {editable && activeDash && (
                <>
                  <button type="button" className="vs-ghost" onClick={() => setModalWidget({ open: true })}>
                    + Add Widget
                  </button>
                  <button type="button" onClick={() => saveMut.mutate(activeDash)} disabled={saveMut.isPending}>
                    {saveMut.isPending ? "Saving…" : "Save Dashboard"}
                  </button>
                  {!draftDash && (
                    <button type="button" className="vs-ghost" onClick={() => delMut.mutate(activeDash.dashboard_id)}>
                      Delete
                    </button>
                  )}
                </>
              )}
            </div>

            <div className="vs-toolbar-group" aria-label="Display mode and export">
              <div className="vs-view-toggle" role="group" aria-label="Switch between Visuals and Table view">
                <button
                  type="button"
                  className={viewMode === "visuals" ? "active" : ""}
                  aria-pressed={viewMode === "visuals"}
                  onClick={() => setViewMode("visuals")}
                >
                  Visuals
                </button>
                <button
                  type="button"
                  className={viewMode === "table" ? "active" : ""}
                  aria-pressed={viewMode === "table"}
                  onClick={() => setViewMode("table")}
                >
                  Table
                </button>
              </div>
              <span className="vs-export-lbl">Export:</span>
              {(["xlsx", "pptx", "docx", "pdf"] as ExportFormat[]).map((fmt) => (
                <button
                  key={fmt}
                  type="button"
                  className="vs-ghost vs-mono"
                  disabled={!activeDash || exporting !== null}
                  onClick={() => handleExport(fmt)}
                >
                  {exporting === fmt ? "…" : fmt.toUpperCase()}
                </button>
              ))}
            </div>
          </div>

          {/* Scope Bar: Legal Entity (1+) / Funds (1+) / Saved Fund Group / Company (fixed height across all modes) */}
          <div className="vs-scope-bar">
            <div className="vs-scope-row">
              <div className="vs-year-pills" role="group" aria-label="Scope level" style={{ flexWrap: "nowrap" }}>
                {(
                  [
                    ["all", "All Entities"],
                    ["entity", "Legal Entities (1+)"],
                    ["fund", "Funds (1+)"],
                    ["group", "Saved Fund Group"],
                    ["company", "Company (Issuer)"],
                  ] as [ScopeMode, string][]
                ).map(([m, lbl]) => (
                  <button
                    key={m}
                    type="button"
                    className={scopeMode === m ? "vs-pill active" : "vs-pill"}
                    onClick={() => switchScopeMode(m)}
                  >
                    {lbl}
                  </button>
                ))}
              </div>
            </div>

            <div className="vs-scope-row vs-scope-detail">
              {scopeMode === "all" && (
                <span className="vs-muted" style={{ fontSize: 12 }}>
                  All DWS legal entities and funds included. Select a scope above to narrow.
                </span>
              )}

              {scopeMode === "entity" && (
                <div className="vs-year-pills" role="group" aria-label="Select one or more legal entities" style={{ flexWrap: "nowrap" }}>
                  {(filtersQ.data?.fund_families ?? []).map((fam) => {
                    const cur = filters.fund_families ?? [];
                    const on = cur.includes(fam);
                    return (
                      <button
                        key={fam}
                        type="button"
                        className={on ? "vs-pill active" : "vs-pill"}
                        onClick={() =>
                          setFilters({
                            ...filters,
                            fund_families: on ? cur.filter((x) => x !== fam) : [...cur, fam],
                          })
                        }
                      >
                        {fam}
                      </button>
                    );
                  })}
                </div>
              )}

              {scopeMode === "fund" && (
                <div className="vs-toolbar-group" style={{ flexWrap: "nowrap" }}>
                  <input
                    type="search"
                    placeholder="Search funds to add…"
                    value={fundSearch}
                    onChange={(e) => setFundSearch(e.target.value)}
                  />
                  <select
                    aria-label="Add a fund to selection"
                    value=""
                    onChange={(e) => {
                      if (!e.target.value) return;
                      const id = Number(e.target.value);
                      const cur = filters.fund_ids ?? [];
                      if (!cur.includes(id)) setFilters({ ...filters, fund_ids: [...cur, id] });
                    }}
                  >
                    <option value="">+ Add Fund ({(filters.fund_ids ?? []).length} selected)…</option>
                    {(filtersQ.data?.funds ?? [])
                      .filter((f) => !fundSearch.trim() || f.fund_name.toLowerCase().includes(fundSearch.trim().toLowerCase()))
                      .slice(0, 120)
                      .map((f) => (
                        <option key={f.fund_id} value={f.fund_id}>{f.fund_name} ({f.fund_family_name})</option>
                      ))}
                  </select>
                  {(filters.fund_ids ?? []).map((fid) => {
                    const found = (filtersQ.data?.funds ?? []).find((x) => x.fund_id === fid);
                    return (
                      <button
                        key={fid}
                        type="button"
                        className="vs-pill active"
                        onClick={() => setFilters({ ...filters, fund_ids: (filters.fund_ids ?? []).filter((x) => x !== fid) })}
                        title="Remove fund"
                      >
                        {found?.fund_name ?? `Fund #${fid}`} ×
                      </button>
                    );
                  })}
                </div>
              )}

              {scopeMode === "group" && (
                <>
                  <select
                    aria-label="Select fund group"
                    value={filters.fund_group_id ?? ""}
                    onChange={(e) => setFilters({ ...filters, fund_group_id: e.target.value || null })}
                  >
                    <option value="">Choose Fund Group…</option>
                    {(groupsQ.data ?? []).map((g) => (
                      <option key={g.group_id} value={g.group_id}>{g.name} ({g.fund_ids?.length ?? 0} funds)</option>
                    ))}
                  </select>
                  <button type="button" className="vs-ghost" onClick={() => setGroupModalOpen(true)}>
                    + New Fund Group
                  </button>
                </>
              )}

              {scopeMode === "company" && (
                <div className="vs-toolbar-group" style={{ flexWrap: "nowrap" }}>
                  <input
                    type="search"
                    placeholder="Search company / issuer…"
                    value={companySearch}
                    onChange={(e) => setCompanySearch(e.target.value)}
                  />
                  <select
                    aria-label="Select company"
                    value={(filters.companies ?? [])[0] ?? ""}
                    onChange={(e) => {
                      setSelectedMeeting(null);
                      setFilters({ ...filters, companies: e.target.value ? [e.target.value] : [] });
                    }}
                  >
                    <option value="">Choose Company (Multi-Year Timeline)…</option>
                    {(filtersQ.data?.companies ?? [])
                      .filter((c) => !companySearch.trim() || c.toLowerCase().includes(companySearch.trim().toLowerCase()))
                      .slice(0, 150)
                      .map((c) => (
                        <option key={c} value={c}>{c}</option>
                      ))}
                  </select>
                </div>
              )}
            </div>
          </div>

      {/* Editable Dashboard Title when in custom mode */}
      {editable && activeDash && (
        <div className="vs-title-edit">
          <input
            aria-label="Dashboard Name"
            value={activeDash.name}
            onChange={(e) => setDraftDash({ ...activeDash, name: e.target.value })}
          />
          <input
            aria-label="Dashboard Description"
            value={activeDash.description ?? ""}
            placeholder="Add description for executive exports…"
            onChange={(e) => setDraftDash({ ...activeDash, description: e.target.value })}
          />
        </div>
      )}

      {statusMsg && <p className="vs-status">{statusMsg}</p>}

      {/* Interactive Filter Ribbon */}
      <div className="vs-filters">
        <div className="vs-year-pills" role="group" aria-label="Year filter">
          <button
            type="button"
            className={(filters.years ?? []).length === 0 ? "vs-pill active" : "vs-pill"}
            onClick={() => setFilters({ ...filters, years: [] })}
          >
            All Years
          </button>
          {(filtersQ.data?.years ?? [2026, 2025, 2024, 2023]).map((yr) => (
            <button
              key={yr}
              type="button"
              className={(filters.years ?? []).includes(yr) ? "vs-pill active" : "vs-pill"}
              onClick={() => toggleYear(yr)}
            >
              {yr}
            </button>
          ))}
        </div>

        <div className="vs-year-pills" role="group" aria-label="E/S/G pillar filter">
          <button
            type="button"
            className={(filters.esg_pillars ?? []).length === 0 ? "vs-pill active" : "vs-pill"}
            onClick={() => setFilters({ ...filters, esg_pillars: [] })}
          >
            All E/S/G
          </button>
          {(["E", "S", "G"] as const).map((p) => {
            const cur = filters.esg_pillars ?? [];
            const on = cur.includes(p);
            return (
              <button
                key={p}
                type="button"
                className={on ? "vs-pill active" : "vs-pill"}
                onClick={() =>
                  setFilters({ ...filters, esg_pillars: on ? cur.filter((x) => x !== p) : [...cur, p] })
                }
              >
                {p}
              </button>
            );
          })}
        </div>

        <div className="vs-year-pills" role="group" aria-label="Sponsor filter">
          {(["All", "Management", "Shareholder"] as const).map((sp) => {
            const active = sp === "All" ? (filters.sponsors ?? []).length === 0 : (filters.sponsors ?? []).includes(sp);
            return (
              <button
                key={sp}
                type="button"
                className={active ? "vs-pill active" : "vs-pill"}
                onClick={() => setFilters({ ...filters, sponsors: sp === "All" ? [] : [sp] })}
              >
                {sp === "All" ? "All Proposals" : sp}
              </button>
            );
          })}
        </div>

        <select
          aria-label="Proposal category filter"
          value={(filters.proposal_categories ?? [])[0] ?? ""}
          onChange={(e) => setFilters({ ...filters, proposal_categories: e.target.value ? [e.target.value] : [] })}
        >
          <option value="">All Proposal Categories</option>
          {(filtersQ.data?.proposal_categories ?? []).map((c) => <option key={c} value={c}>{c}</option>)}
        </select>

        <select
          aria-label="Company basket filter"
          value={filters.company_basket ?? ""}
          onChange={(e) => setFilters({ ...filters, company_basket: e.target.value || null })}
        >
          <option value="">All Company Baskets</option>
          {(filtersQ.data?.company_baskets ?? []).map((b) => <option key={b} value={b}>{b}</option>)}
        </select>

        <select
          aria-label="Sector filter"
          value={(filters.sectors ?? [])[0] ?? ""}
          onChange={(e) => setFilters({ ...filters, sectors: e.target.value ? [e.target.value] : [] })}
        >
          <option value="">All Sectors</option>
          {(filtersQ.data?.sectors ?? SECTOR_OPTIONS).map((s) => <option key={s} value={s}>{s}</option>)}
        </select>

        <select
          aria-label="Market filter"
          value={(filters.countries ?? [])[0] ?? ""}
          onChange={(e) => setFilters({ ...filters, countries: e.target.value ? [e.target.value] : [] })}
        >
          <option value="">All Markets</option>
          {(filtersQ.data?.countries ?? []).map((c) => <option key={c} value={c}>{c}</option>)}
        </select>

        <select
          aria-label="Meeting type filter"
          value={(filters.meeting_types ?? [])[0] ?? ""}
          onChange={(e) => setFilters({ ...filters, meeting_types: e.target.value ? [e.target.value] : [] })}
        >
          <option value="">All Meeting Types</option>
          {(filtersQ.data?.meeting_types ?? []).map((m) => <option key={m} value={m}>{m}</option>)}
        </select>

        <label className="vs-check-lbl">
          <input
            type="checkbox"
            checked={Boolean(filters.against_only)}
            onChange={(e) => setFilters({ ...filters, against_only: e.target.checked })}
          />
          Votes against mgmt only
        </label>

        <input
          type="search"
          placeholder="Search issuer, ticker, rationale…"
          value={filters.search ?? ""}
          onChange={(e) => setFilters({ ...filters, search: e.target.value })}
        />

        <button
          type="button"
          className="vs-ghost"
          onClick={() => {
            setScopeMode("all");
            setFilters(EMPTY_FILTERS);
          }}
        >
          Reset
        </button>
      </div>

        </>
      )}

      {/* Consolidated Company Analysis Screen:
          Company Selector -> Company Profile -> DWS Equity Holdings ->
          1. Most Recent Meeting Agenda -> 2. Company Agenda Timeline -> 3. Company Peer Benchmark */}
      {showCompanyAnalysis && (() => {
        const tlEvents = timelineQ.data?.events ?? [];
        const latestEvent = tlEvents.length > 0 ? tlEvents[tlEvents.length - 1] : null;
        const latestAgenda = latestEvent?.agenda ?? [];
        const profile = timelineQ.data?.company_profile ?? null;
        const entityHoldings = timelineQ.data?.legal_entity_holdings ?? [];
        const fundHoldings = timelineQ.data?.fund_holdings ?? [];
        const persistenceStatus = timelineQ.data?.persistence_status ?? "None";
        const persistentIssues = timelineQ.data?.persistent_issues ?? [];
        const persistentCount = persistentIssues.filter((i) => i.status === "Persistent").length;
        const hasPersistent = persistenceStatus === "Persistent" || persistentCount > 0;
        const persistenceLabel = hasPersistent
          ? `Persistent Dissent (${persistentCount} recurring ${persistentCount === 1 ? "issue" : "issues"})`
          : persistentIssues.length > 0
            ? `Remediated (${persistentIssues.length} resolved)`
            : "No Persistent Issues";
        const persistenceColor = hasPersistent ? "var(--arp-red)" : "var(--arp-green)";
        const companyLabel = timelineQ.data?.company_name || activeFocusCompany || "Selected Company";
        return (
          <>
            {/* Dedicated Company Selector Bar (first element on Company Analysis) */}
            <div className="pb-bar vs-toolbar">
              <div className="vs-toolbar-group">
                <label className="vs-inline-lbl">
                  Company
                  <select
                    value={(filters.companies ?? [])[0] ?? ""}
                    onChange={(e) => {
                      const name = e.target.value;
                      setPeerCompany(name);
                      setFilters({ ...filters, companies: name ? [name] : [] });
                    }}
                  >
                    <option value="">Select a company…</option>
                    {(filtersQ.data?.companies ?? []).slice(0, 200).map((c) => (
                      <option key={c} value={c}>{c}</option>
                    ))}
                  </select>
                </label>
              </div>
              <div className="vs-toolbar-group" aria-label="Company view mode and export">
                <div className="vs-view-toggle" role="group" aria-label="Switch between Visuals and Table view">
                  <button type="button" className={viewMode === "visuals" ? "active" : ""} aria-pressed={viewMode === "visuals"} onClick={() => setViewMode("visuals")}>Visuals</button>
                  <button type="button" className={viewMode === "table" ? "active" : ""} aria-pressed={viewMode === "table"} onClick={() => setViewMode("table")}>Table</button>
                </div>
                <span className="vs-export-lbl">Export:</span>
                {(["xlsx", "pptx", "docx", "pdf"] as ExportFormat[]).map((fmt) => (
                  <button key={fmt} type="button" className="vs-ghost vs-mono" disabled={!activeDash || exporting !== null} onClick={() => handleExport(fmt)}>
                    {exporting === fmt ? "…" : fmt.toUpperCase()}
                  </button>
                ))}
              </div>
            </div>
            {/* 0a. Company Profile (Centrally Stored Company Information) */}
            {profile && (
              <article className="vs-card vs-span-2">
                <header className="vs-card-head">
                  <div className="vs-card-title">
                    <h3>
                      Company Profile — {profile.company_name}
                      {profile.ticker && <span className="vs-cnt">{profile.ticker}</span>}
                    </h3>
                    <p>Centrally stored company metadata (sector, country, market cap, business model &amp; operating segments)</p>
                  </div>
                  <div className="vs-card-actions">
                    <span
                      className="vs-mono"
                      style={{
                        fontSize: 12,
                        fontWeight: 700,
                        padding: "3px 10px",
                        borderRadius: 999,
                        border: `1px solid ${persistenceColor}`,
                        color: persistenceColor,
                        background: `color-mix(in srgb, ${persistenceColor} 8%, transparent)`,
                      }}
                    >
                      {persistenceLabel}
                    </span>
                  </div>
                </header>
                <div className="vs-card-body" style={{ minHeight: "auto" }}>
                  <dl className="vs-kpis" style={{ marginBottom: 12 }}>
                    <div className="vs-kpi"><dt>Sector</dt><dd><strong>{profile.sector || "—"}</strong>{profile.gics_code ? ` · GICS ${profile.gics_code}` : ""}</dd></div>
                    <div className="vs-kpi"><dt>Country / Region</dt><dd><strong>{profile.country || "—"}</strong>{profile.region ? ` (${profile.region})` : ""}</dd></div>
                    <div className="vs-kpi"><dt>Market Cap</dt><dd className="vs-mono"><strong>{profile.market_cap || "—"}</strong></dd></div>
                    <div className="vs-kpi"><dt>DWS Equity Footprint</dt><dd className="vs-mono"><strong>{entityHoldings.length} entities · {fundHoldings.length} funds</strong></dd></div>
                  </dl>
                  <div className="vs-grid" style={{ gap: "12px 28px" }}>
                    <div>
                      <div className="vs-mono vs-muted" style={{ fontSize: 11, textTransform: "uppercase", marginBottom: 4 }}>Business Model</div>
                      <p style={{ margin: 0, fontSize: 13 }}>{profile.business_model || "Pulls from central company master when populated."}</p>
                    </div>
                    <div>
                      <div className="vs-mono vs-muted" style={{ fontSize: 11, textTransform: "uppercase", marginBottom: 4 }}>Operating Segments</div>
                      <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
                        {(profile.segments ?? []).length > 0
                          ? (profile.segments ?? []).map((seg) => <span key={seg} className="vs-pill">{seg}</span>)
                          : <span className="vs-muted" style={{ fontSize: 13 }}>No operating segments populated in central store yet.</span>}
                      </div>
                    </div>
                  </div>
                </div>
              </article>
            )}

            {/* 0a-ii. Persistent / Remediated Governance Issues */}
            {timelineQ.data && (
              <article className="vs-card vs-span-2">
                <header className="vs-card-head">
                  <div className="vs-card-title">
                    <h3>
                      Governance Persistence &amp; Recurring Issue Details — {companyLabel}
                      <span className="vs-cnt">{dateRangeLabel} · {persistentIssues.length} recurring</span>
                    </h3>
                    <p>Whether DWS voted against management repeatedly for the exact same DWS guideline, and what the underlying issue is</p>
                  </div>
                  <div className="vs-card-actions">
                    <span className="vs-mono" style={{ fontSize: 12, fontWeight: 700, color: persistenceColor }}>
                      {persistenceLabel}
                    </span>
                  </div>
                </header>
                <div className="vs-card-body" style={{ minHeight: "auto" }}>
                  {persistentIssues.length === 0 ? (
                    <p style={{ margin: 0, fontSize: 13, color: "var(--arp-green)" }}>
                      No persistent multi-year DWS guideline violations detected for {companyLabel} in the active date scope.
                    </p>
                  ) : (
                    <table className="pb-rows vs-table">
                      <thead>
                        <tr>
                          <th>Status</th>
                          <th>DWS Guideline</th>
                          <th>Streak &amp; Years</th>
                          <th>Exact Issue &amp; Latest DWS Rationale</th>
                        </tr>
                      </thead>
                      <tbody>
                        {persistentIssues.map((iss, idx) => {
                          const isP = iss.status === "Persistent";
                          return (
                            <tr
                              key={`${iss.policy_clause}-${idx}`}
                              style={{ cursor: "pointer" }}
                              onClick={() => {
                                setSelectedSplit(null);
                                setSelectedProposal(null);
                                setSelectedPeer(null);
                                setSelectedMeeting(null);
                                setSelectedGuideline({
                                  kind: "same_reason",
                                  clause: iss.policy_clause,
                                  topic: companyLabel,
                                  title: iss.latest_rationale || `Recurring DWS Guideline §${iss.policy_clause} (${iss.status})`,
                                  years: iss.years ?? [],
                                });
                                showPanel();
                              }}
                            >
                              <td className="vs-mono" style={{ fontWeight: 700, color: isP ? "var(--arp-red)" : "var(--arp-green)", whiteSpace: "nowrap" }}>
                                {iss.status}
                              </td>
                              <td className="vs-mono" style={{ fontWeight: 700, whiteSpace: "nowrap" }}>
                                §{iss.policy_clause}
                              </td>
                              <td className="vs-mono" style={{ whiteSpace: "nowrap" }}>
                                <strong>{iss.streak_years}y</strong>{" "}
                                <span className="vs-muted">({(iss.years ?? []).join(", ")})</span>
                              </td>
                              <td className="vs-muted">{iss.latest_rationale || "Voted against management across multiple AGMs under this DWS guideline."}</td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  )}
                </div>
              </article>
            )}

            {/* 0b. DWS Equity Positions: Legal Entities & Funds Holding the Company */}
            {(entityHoldings.length > 0 || fundHoldings.length > 0) && (() => {
              const eqColors = ["#0B1F3A", "#2E9AA6", "#6D4C9E", "#3B7DD8", "#1E6B4B"];
              const totalFunds = Math.max(entityHoldings.reduce((acc, e) => acc + (e.fund_count || 0), 0), 1);
              const maxEntityFunds = Math.max(...entityHoldings.map((e) => e.fund_count || 0), 1);
              const maxFundMeetings = Math.max(...fundHoldings.slice(0, 12).map((f) => f.meetings_voted || 0), 1);
              const entityColorMap = new Map(entityHoldings.map((e, i) => [e.legal_entity, eqColors[i % eqColors.length]]));
              return (
                <article className="vs-card vs-span-2">
                  <header className="vs-card-head">
                    <div className="vs-card-title">
                      <h3>
                        DWS Equity Positions — Legal Entities &amp; Funds
                        <span className="vs-cnt">{latestEvent?.meeting_date ? `As of ${latestEvent.meeting_date}` : dateRangeLabel} · {entityHoldings.length} entities · {fundHoldings.length} funds</span>
                      </h3>
                      <p>Legal entities and individual funds holding voting equity positions in {companyLabel}</p>
                    </div>
                  </header>
                  <div className="vs-card-body" style={{ minHeight: "auto" }}>
                    {viewMode === "table" ? (
                      <div className="vs-grid" style={{ gap: "16px 28px" }}>
                        <div>
                          <div className="vs-mono vs-muted" style={{ fontSize: 11, textTransform: "uppercase", marginBottom: 6 }}>Legal Entities ({entityHoldings.length})</div>
                          <table className="pb-rows vs-table">
                            <thead><tr><th>Legal Entity</th><th className="vs-num">Funds</th><th className="vs-num">Meetings Voted</th></tr></thead>
                            <tbody>
                              {entityHoldings.map((e) => (
                                <tr key={e.legal_entity}>
                                  <td><strong>{e.legal_entity}</strong></td>
                                  <td className="vs-num vs-mono">{e.fund_count}</td>
                                  <td className="vs-num vs-mono">{e.meetings_voted}</td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                        <div>
                          <div className="vs-mono vs-muted" style={{ fontSize: 11, textTransform: "uppercase", marginBottom: 6 }}>Funds Holding Equity ({fundHoldings.length})</div>
                          <table className="pb-rows vs-table">
                            <thead><tr><th>Fund</th><th>Legal Entity</th><th className="vs-num">Meetings</th><th>Latest Vote</th></tr></thead>
                            <tbody>
                              {fundHoldings.slice(0, 20).map((f) => (
                                <tr key={f.fund_id}>
                                  <td><strong>{f.fund_name}</strong></td>
                                  <td className="vs-muted">{f.legal_entity}</td>
                                  <td className="vs-num vs-mono">{f.meetings_voted}</td>
                                  <td className="vs-mono vs-muted">{f.latest_meeting_date || "—"}</td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      </div>
                    ) : (
                      <div className="vs-grid" style={{ gap: "16px 28px" }}>
                        <div>
                          <div className="vs-mono vs-muted" style={{ fontSize: 11, textTransform: "uppercase", marginBottom: 8 }}>
                            Legal Entity Footprint ({entityHoldings.length} entities · {totalFunds} fund positions)
                          </div>
                          {/* Stacked share bar across legal entities */}
                          <div style={{ display: "flex", height: 10, borderRadius: 2, overflow: "hidden", marginBottom: 12, background: "var(--arp-line)" }}>
                            {entityHoldings.map((e, i) => (
                              <div
                                key={e.legal_entity}
                                style={{
                                  width: `${((e.fund_count || 0) / totalFunds) * 100}%`,
                                  background: eqColors[i % eqColors.length],
                                }}
                                title={`${e.legal_entity}: ${e.fund_count} funds (${(((e.fund_count || 0) / totalFunds) * 100).toFixed(1)}%)`}
                              />
                            ))}
                          </div>
                          <div className="vs-hbars">
                            {entityHoldings.map((e, i) => (
                              <div key={e.legal_entity} className="vs-hbar-multi" style={{ gridTemplateColumns: "minmax(130px, 185px) minmax(0, 1fr) 62px 52px" }}>
                                <span className="vs-hbar-lbl" title={e.legal_entity}>{e.legal_entity}</span>
                                <div className="vs-hbar-track">
                                  <div
                                    className="vs-hbar-fill"
                                    style={{
                                      width: `${((e.fund_count || 0) / maxEntityFunds) * 100}%`,
                                      background: eqColors[i % eqColors.length],
                                    }}
                                  />
                                </div>
                                <span className="vs-hbar-val vs-mono">{e.fund_count} funds</span>
                                <span className="vs-hbar-val vs-mono vs-muted">{(((e.fund_count || 0) / totalFunds) * 100).toFixed(0)}%</span>
                              </div>
                            ))}
                          </div>
                        </div>
                        <div>
                          <div className="vs-mono vs-muted" style={{ fontSize: 11, textTransform: "uppercase", marginBottom: 8 }}>
                            Top Funds Holding Equity ({Math.min(fundHoldings.length, 12)} of {fundHoldings.length} shown · Meetings Voted)
                          </div>
                          <div className="vs-hbars">
                            {fundHoldings.slice(0, 12).map((f) => (
                              <div key={f.fund_id} className="vs-hbar-multi" style={{ gridTemplateColumns: "minmax(140px, 210px) minmax(0, 1fr) 56px 76px" }}>
                                <span className="vs-hbar-lbl" title={`${f.fund_name} (${f.legal_entity})`}>{f.fund_name}</span>
                                <div className="vs-hbar-track">
                                  <div
                                    className="vs-hbar-fill"
                                    style={{
                                      width: `${((f.meetings_voted || 0) / maxFundMeetings) * 100}%`,
                                      background: entityColorMap.get(f.legal_entity) ?? "#2E9AA6",
                                    }}
                                  />
                                </div>
                                <span className="vs-hbar-val vs-mono">{f.meetings_voted} mtg</span>
                                <span className="vs-hbar-val vs-mono vs-muted">{f.latest_meeting_date || "—"}</span>
                              </div>
                            ))}
                          </div>
                        </div>
                      </div>
                    )}
                  </div>
                </article>
              );
            })()}

            {/* 1. Most Recent Meeting Agenda, Vote Decisions, Rationales & Relevant DWS Guidelines */}
            <article className="vs-card vs-span-2">
              <header className="vs-card-head">
                <div className="vs-card-title">
                  <h3>
                    Most Recent Meeting Agenda — {companyLabel}
                    {latestEvent && <span className="vs-cnt">{latestEvent.meeting_date} · {latestEvent.meeting_type}</span>}
                  </h3>
                  <p>
                    {latestEvent
                      ? `${(latestEvent.for_rate_pct ?? 0).toFixed(1)}% FOR · ${latestEvent.dissent_count ?? 0} against management · ${latestEvent.funds_count ?? 0} DWS funds · Triggered Guidelines: ${(latestEvent.key_clauses ?? []).map((c) => `§${c}`).join(", ") || "None"}`
                      : "Full agenda items, DWS vote decisions, policy rationales, and relevant DWS guidelines from the latest shareholder meeting"}
                  </p>
                </div>
              </header>
              <div className="vs-card-body">
                {timelineQ.isLoading && <p className="vs-muted">Loading most recent meeting agenda…</p>}
                {!timelineQ.isLoading && !latestEvent && (
                  <p className="vs-muted">Select a company in the scope bar above to inspect its most recent meeting agenda, vote decisions, and DWS guidelines.</p>
                )}
                {latestEvent && (
                  <table className="pb-rows vs-table">
                    <thead>
                      <tr>
                        <th>#</th>
                        <th>Agenda Item</th>
                        <th>Topic</th>
                        <th>DWS Vote</th>
                        <th>DWS Guideline</th>
                        <th>Rationale</th>
                      </tr>
                    </thead>
                    <tbody>
                      {latestAgenda.map((it, idx) => (
                        <tr
                          key={`${latestEvent.meeting_id}-${idx}`}
                          onClick={() => {
                            setSelectedProposal(null);
                            setSelectedPeer(null);
                            setSelectedMeeting(latestEvent);
                            showPanel();
                          }}
                          style={{ cursor: "pointer" }}
                        >
                          <td className="vs-mono vs-muted">{it.item_number || idx + 1}</td>
                          <td><strong>{it.proposal_text}</strong></td>
                          <td className="vs-muted">{it.topic_key || "—"}</td>
                          <td
                            className="vs-mono"
                            style={{ fontWeight: 700, color: it.voted_against_mgmt ? "var(--arp-red)" : "var(--arp-green)" }}
                          >
                            {(it.dws_vote || "—").toUpperCase()}
                          </td>
                          <td className="vs-mono">{it.policy_clause ? `§${it.policy_clause}` : "—"}</td>
                          <td className="vs-muted">{it.rationale || (it.voted_against_mgmt ? "Voted against management per DWS policy." : "Supported management recommendation.")}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </div>
            </article>

            {/* 2. Company Agenda Timeline (Multi-Year Historical Canvas) */}
            <article className="vs-card vs-span-2">
              <header className="vs-card-head">
                <div className="vs-card-title">
                  <h3>
                    Company Agenda Timeline — {companyLabel}
                    {tlEvents.length > 0 && <span className="vs-cnt">{tlEvents.length}</span>}
                  </h3>
                  <p>Multi-year chronological voting results across shareholder meetings (click any agenda item to inspect recurring guidelines &amp; DWS rationales)</p>
                </div>
                <div className="vs-card-actions">
                  <button
                    type="button"
                    className="secondary vs-sm"
                    onClick={() => setTimelineTable(!(timelineTable !== null ? timelineTable : viewMode === "table"))}
                  >
                    {(timelineTable !== null ? timelineTable : viewMode === "table") ? "Chart" : "Table"}
                  </button>
                </div>
              </header>
              <div className="vs-card-body">
                {timelineQ.isLoading && <p className="vs-muted">Loading multi-year timeline…</p>}
                {timelineQ.data && (
                  <CompanyTimeline
                    companyName={timelineQ.data.company_name ?? ""}
                    events={tlEvents}
                    forceTable={timelineTable !== null ? timelineTable : viewMode === "table"}
                    selectedMeetingId={selectedMeeting?.meeting_id ?? null}
                    onSelectEvent={(ev) => {
                      setSelectedSplit(null);
                      setSelectedGuideline(null);
                      setSelectedProposal(null);
                      setSelectedPeer(null);
                      setSelectedMeeting(ev);
                      showPanel();
                    }}
                    onSelectGuideline={(gl) => {
                      setSelectedSplit(null);
                      setSelectedProposal(null);
                      setSelectedPeer(null);
                      setSelectedMeeting(null);
                      setSelectedGuideline(gl);
                      showPanel();
                    }}
                  />
                )}
              </div>
            </article>

            {/* 3. Company Peer Benchmark (Best & Worst Governance Performers) */}
            <div className="vs-filters">
              <label className="vs-inline-lbl">
                Peer Sector
                <select value={sectorFilter} onChange={(e) => setSectorFilter(e.target.value)}>
                  <option value="">All Sectors</option>
                  {SECTOR_OPTIONS.map((s) => <option key={s} value={s}>{s}</option>)}
                </select>
              </label>
              <label className="vs-inline-lbl">
                Peer Region / Market
                <select value={peerRegion} onChange={(e) => setPeerRegion(e.target.value)}>
                  <option value="">All Regions</option>
                  {REGION_OPTIONS.map((r) => <option key={r} value={r}>{r}</option>)}
                </select>
              </label>
            </div>
            {companyPeersQ.isLoading && <p className="vs-muted">Ranking peer group by votes against management…</p>}
            {companyPeersQ.data && (
              <CompanyPeerBenchmark
                data={companyPeersQ.data}
                dateRange={dateRangeLabel}
                forceTable={viewMode === "table"}
                onSelectCompany={(row) => {
                  setPeerCompany(row.company_name);
                  setSelectedSplit(null);
                  setSelectedGuideline(null);
                  setSelectedMeeting(null);
                  setSelectedProposal(null);
                  setSelectedPeer(row);
                  showPanel();
                }}
              />
            )}
          </>
        );
      })()}

      {/* Region, Market & Sector Benchmark + Emerging Topics */}
      {showRegional && (
        <>
          <div className="vs-filters">
            <label className="vs-inline-lbl">
              Focus
              <select value={focusRegion} onChange={(e) => setFocusRegion(e.target.value)}>
                {REGION_OPTIONS.map((r) => <option key={r} value={r}>{r}</option>)}
              </select>
            </label>
            <label className="vs-inline-lbl">
              Compare vs.
              <select value={benchmarkRegion} onChange={(e) => setBenchmarkRegion(e.target.value)}>
                <option value="all_other">All Other Regions</option>
                {REGION_OPTIONS.filter((r) => r !== focusRegion).map((r) => <option key={r} value={r}>{r}</option>)}
              </select>
            </label>
            <label className="vs-inline-lbl">
              Sector
              <select value={sectorFilter} onChange={(e) => setSectorFilter(e.target.value)}>
                <option value="">All Sectors</option>
                {SECTOR_OPTIONS.map((s) => <option key={s} value={s}>{s}</option>)}
              </select>
            </label>
          </div>
          {regionalQ.isLoading && <p className="vs-muted">Loading regional &amp; sector benchmark…</p>}
          {regionalQ.data && (
            <RegionalBenchmark
              data={regionalQ.data}
              dateRange={dateRangeLabel}
              forceTable={viewMode === "table"}
              onSelectTopic={(topic) => {
                setDraftDash(null);
                setCategoryExplorerPick("");
                setFilters((prev) => ({ ...prev, search: topic }));
                setSelectedId("preset-proposal-categories");
                setStatusMsg(`Filtered Proposal Categories to emerging topic "${topic}".`);
              }}
            />
          )}
        </>
      )}

      {/* Proposal Categories — Sortable Line-Item Detail & Category Analytics */}
      {showProposalCategories && (
        <ProposalCategoryExplorer
          categories={filtersQ.data?.proposal_categories ?? []}
          selectedCategory={categoryExplorerPick}
          onSelectCategory={setCategoryExplorerPick}
          rows={categoryProposalsQ.data?.items ?? []}
          totalCount={categoryProposalsQ.data?.total ?? 0}
          loading={categoryProposalsQ.isLoading}
          dateRange={dateRangeLabel}
          forceTable={viewMode === "table"}
          selectedRowKey={selectedProposal ? `${selectedProposal.meeting_id}-${selectedProposal.item_number}` : null}
          onSelectRow={(p) => {
            setSelectedSplit(null);
            setSelectedGuideline(null);
            setSelectedMeeting(null);
            setSelectedPeer(null);
            setSelectedProposal(p);
            showPanel();
          }}
          onSelectGuideline={(clause, count) => {
            setSelectedSplit(null);
            setSelectedProposal(null);
            setSelectedPeer(null);
            setSelectedMeeting(null);
            setSelectedGuideline({
              kind: "same_reason",
              clause,
              topic: categoryExplorerPick || "All Categories",
              title: `${count} triggered resolution${count === 1 ? "" : "s"} in ${categoryExplorerPick || "all categories"}`,
              years: filters.years && filters.years.length > 0 ? filters.years : [2023, 2024, 2025, 2026],
            });
            showPanel();
          }}
        />
      )}

      {/* Dynamic Widget Grid */}
      <div className="vs-grid">
        {(activeDash?.widgets ?? []).map((w, idx) => (
          <WidgetCard
            key={w.widget_id}
            spec={w}
            filters={filters}
            dateRange={dateRangeLabel}
            editable={editable}
            viewMode={viewMode}
            onEdit={() => setModalWidget({ open: true, widget: w })}
            onDelete={() => updateWidgets((list) => list.filter((x) => x.widget_id !== w.widget_id))}
            onMove={(dir) =>
              updateWidgets((list) => {
                const target = idx + dir;
                if (target < 0 || target >= list.length) return list;
                const copy = [...list];
                const [item] = copy.splice(idx, 1);
                copy.splice(target, 0, item);
                return copy;
              })
            }
          />
        ))}
      </div>

      {/* Executive Overview: Portfolio-Wide Repeat Offenders & Cross-Entity Split-Vote Detector */}
      {showExecutiveExtras && (
        <div className="vs-grid">
          <RepeatOffendersWidget
            data={repeatOffendersQ.data}
            loading={repeatOffendersQ.isLoading}
            dateRange={dateRangeLabel}
            onSelectCompany={(companyName) => {
              setDraftDash(null);
              setPeerCompany(companyName);
              setScopeMode("company");
              setFilters((prev) => ({ ...prev, companies: [companyName] }));
              setSelectedId("preset-company-analytics");
              window.scrollTo({ top: 0, behavior: "auto" });
              document.querySelectorAll("main, .scr-page, .pb-page").forEach((el) => {
                if ("scrollTop" in el) (el as HTMLElement).scrollTop = 0;
              });
            }}
          />
          <SplitVoteDetector
            data={splitVotesQ.data}
            loading={splitVotesQ.isLoading}
            dateRange={dateRangeLabel}
            selectedKey={
              selectedSplit
                ? `${selectedSplit.company_name}-${selectedSplit.meeting_date}-${selectedSplit.item_number}`
                : null
            }
            onSelectSplit={(item) => {
              setSelectedGuideline(null);
              setSelectedProposal(null);
              setSelectedPeer(null);
              setSelectedMeeting(null);
              setSelectedSplit(item);
              showPanel();
            }}
          />
        </div>
      )}

      {/* Proposal & Rationale Drill-Down (Executive Overview only; replaced by sortable explorer on Proposal Categories) */}
      {showExecutiveExtras && (
      <section className="vs-drilldown">
        <div className="pb-bar">
          <h3>Proposal-Level Drill-Down &amp; DWS Policy Rationales (E / S / G Tagged) <span className="vs-cnt">{dateRangeLabel}</span></h3>
          <button type="button" className="secondary" onClick={() => setShowProposals((v) => !v)}>
            {showProposals ? "Hide Table" : "Load Filtered Proposals"}
          </button>
        </div>
        {showProposals && proposalsQ.data && (
          <div className="table-wrap" style={{ maxHeight: 460, overflowY: "auto", overflowX: "auto" }}>
            <p className="vs-muted">Showing {proposalsQ.data.items.length} of {proposalsQ.data.total.toLocaleString("en-US")} matching proposals</p>
            <table className="pb-rows">
              <thead style={{ position: "sticky", top: 0, background: "var(--arp-ground)", zIndex: 2 }}>
                <tr>
                  <th>Date</th>
                  <th>Issuer</th>
                  <th>Item &amp; Proposal</th>
                  <th>Mgmt / DWS</th>
                  <th>Guideline &amp; Rationale</th>
                </tr>
              </thead>
              <tbody>
                {proposalsQ.data.items.map((p) => (
                  <tr
                    key={p.id}
                    aria-selected={selectedProposal?.id === p.id}
                    onClick={() => {
                      setSelectedProposal(p);
                      showPanel();
                    }}
                  >
                    <td className="vs-mono">{p.meeting_date}</td>
                    <td><strong>{p.company_name}</strong><span className="pb-ids">{p.country} · {p.ticker}</span></td>
                    <td className="pb-text"><span className="pb-num">{p.item_number}</span> {p.proposal_text}</td>
                    <td className="pb-dir">
                      <span className={p.voted_against_mgmt ? "pb-amber" : ""}>{p.dws_vote || "—"}</span>
                      <span className="pb-ids">Mgmt: {p.mgmt_rec || "—"}</span>
                    </td>
                    <td className="pb-text">
                      {p.policy_clause && <span className="pb-key">§{p.policy_clause} </span>}
                      {p.rationale}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
      )}

      {modalWidget.open && (
        <WidgetBuilderModal
          initial={modalWidget.widget}
          onClose={() => setModalWidget({ open: false })}
          onSave={(saved) => {
            updateWidgets((list) => {
              const idx = list.findIndex((x) => x.widget_id === saved.widget_id);
              if (idx >= 0) {
                const copy = [...list];
                copy[idx] = saved;
                return copy;
              }
              return [...list, saved];
            });
            setModalWidget({ open: false });
          }}
        />
      )}

      {groupModalOpen && (
        <FundGroupModal
          funds={filtersQ.data?.funds ?? []}
          onClose={() => setGroupModalOpen(false)}
          onSave={(name, description, fund_ids) => saveGroupMut.mutate({ name, description, fund_ids })}
        />
      )}
    </div>
  );
}
