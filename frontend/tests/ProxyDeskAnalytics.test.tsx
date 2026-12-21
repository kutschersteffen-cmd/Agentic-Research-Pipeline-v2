import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { createQueryClient } from "../src/lib/queryClient";
import * as reviewer from "../src/lib/reviewer";
import { typedApi } from "../src/api/typedClient";
import {
  analyticsApi,
  analyticsKeys,
  type CompanyPeerBenchmarkOut,
  type CompanyTimelineEventOut,
  type DashboardOut,
  type ProposalRowOut,
  type RegionalBenchmarkOut,
  type RepeatOffendersOut,
  type SplitVotesOut,
  type WidgetSpec,
} from "../src/features/stewardiq/proxybeacon/analyticsApi";
import { ChartRenderer } from "../src/features/stewardiq/proxybeacon/ChartRenderer";
import { CompanyPeerBenchmark } from "../src/features/stewardiq/proxybeacon/CompanyPeerBenchmark";
import { CompanyTimeline } from "../src/features/stewardiq/proxybeacon/CompanyTimeline";
import { ProposalCategoryExplorer } from "../src/features/stewardiq/proxybeacon/ProposalCategoryExplorer";
import { RegionalBenchmark } from "../src/features/stewardiq/proxybeacon/RegionalBenchmark";
import { RepeatOffendersWidget } from "../src/features/stewardiq/proxybeacon/RepeatOffendersWidget";
import { SplitVoteDetector } from "../src/features/stewardiq/proxybeacon/SplitVoteDetector";
import { WidgetBuilderModal } from "../src/features/stewardiq/proxybeacon/WidgetBuilderModal";
import { ProxyBeacon } from "../src/features/stewardiq/proxybeacon/ProxyBeacon";
import { StewardIQList } from "../src/components/workbench/StewardIQList";
import { WithPanel } from "./panelHarness";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const SAMPLE_PROPOSALS: ProposalRowOut[] = [
  {
    id: 1,
    meeting_id: 101,
    year: 2026,
    meeting_date: "2026-03-31",
    company_name: "UniCredit SpA",
    country: "Italy",
    ticker: "UCG",
    meeting_type: "Annual",
    item_number: "3",
    proposal_text: "Approve 2026 Group Remuneration Policy",
    esg_pillar: "G",
    sponsor: "Management",
    proposal_category: "Say on Pay / Remuneration",
    mgmt_rec: "For",
    house_vote: "Against",
    voted_against_mgmt: true,
    policy_clause: "2.1.1",
    rationale: "Variable pay cap remains outside guidelines.",
  },
  {
    id: 2,
    meeting_id: 102,
    year: 2025,
    meeting_date: "2025-05-15",
    company_name: "Meta Platforms, Inc.",
    country: "USA",
    ticker: "META",
    meeting_type: "Annual",
    item_number: "1.1",
    proposal_text: "Elect Director Mark Zuckerberg",
    esg_pillar: "G",
    sponsor: "Management",
    proposal_category: "Board & Directors",
    mgmt_rec: "For",
    house_vote: "Withhold",
    voted_against_mgmt: true,
    policy_clause: "1.2.8",
    rationale: "Board independence below our threshold.",
  },
  {
    id: 3,
    meeting_id: 103,
    year: 2026,
    meeting_date: "2026-05-12",
    company_name: "SAP SE",
    country: "Germany",
    ticker: "SAP",
    meeting_type: "Annual",
    item_number: "4",
    proposal_text: "Approve Climate Transition Plan",
    esg_pillar: "E",
    sponsor: "Shareholder",
    proposal_category: "Climate & Transition",
    mgmt_rec: "Against",
    house_vote: "For",
    voted_against_mgmt: false,
    policy_clause: "",
    rationale: "",
  },
];

const SAMPLE_EVENTS: CompanyTimelineEventOut[] = [
  {
    meeting_id: 201,
    year: 2024,
    meeting_date: "2024-04-12",
    meeting_type: "Annual",
    company_name: "UniCredit SpA",
    country: "Italy",
    ticker: "UCG",
    funds_count: 28,
    proposals: 2,
    votable: 2,
    for_count: 1,
    against_count: 1,
    abstain_count: 0,
    withhold_count: 0,
    dissent_count: 1,
    for_rate_pct: 50,
    dissent_rate_pct: 50,
    key_clauses: ["2.1.1"],
    top_dissents: [
      {
        item_number: "4",
        proposal_text: "Approve 2024 Remuneration Policy",
        house_vote: "Against",
        esg_pillar: "G",
        proposal_category: "Say on Pay / Remuneration",
        policy_clause: "2.1.1",
        rationale: "Excessive variable pay cap.",
      },
    ],
    agenda: [
      {
        item_number: "1",
        proposal_text: "Approve Financial Statements",
        mgmt_rec: "For",
        house_vote: "For",
        voted_against_mgmt: false,
        esg_pillar: "G",
        sponsor: "Management",
        proposal_category: "Financial Statements",
        policy_clause: "",
        rationale: "",
        topic_key: "Financial Statements",
        repeated_item_years: [],
        repeated_reason_years: [],
      },
      {
        item_number: "4",
        proposal_text: "Approve 2024 Remuneration Policy",
        mgmt_rec: "For",
        house_vote: "Against",
        voted_against_mgmt: true,
        esg_pillar: "G",
        sponsor: "Management",
        proposal_category: "Say on Pay / Remuneration",
        policy_clause: "2.1.1",
        rationale: "Excessive variable pay cap.",
        topic_key: "Say on Pay",
        repeat_item_years: [2024, 2026],
        repeat_reason_years: [2024, 2026],
      },
      {
        item_number: "5",
        proposal_text: "Elect Board Director A",
        mgmt_rec: "For",
        house_vote: "Against",
        voted_against_mgmt: true,
        esg_pillar: "G",
        sponsor: "Management",
        proposal_category: "Board & Directors",
        policy_clause: "1.2.8",
        rationale: "Board independence below threshold.",
        topic_key: "Board Elections",
        repeat_item_years: [2024, 2026],
        repeat_reason_years: [],
      },
    ],
  },
  {
    meeting_id: 202,
    year: 2026,
    meeting_date: "2026-03-31",
    meeting_type: "Annual",
    company_name: "UniCredit SpA",
    country: "Italy",
    ticker: "UCG",
    funds_count: 34,
    proposals: 3,
    votable: 3,
    for_count: 1,
    against_count: 2,
    abstain_count: 0,
    withhold_count: 0,
    dissent_count: 2,
    for_rate_pct: 33.3,
    dissent_rate_pct: 66.7,
    key_clauses: ["2.1.1", "1.2.9"],
    top_dissents: [
      {
        item_number: "3",
        proposal_text: "Approve 2026 Remuneration Policy",
        house_vote: "Against",
        esg_pillar: "G",
        proposal_category: "Say on Pay / Remuneration",
        policy_clause: "2.1.1",
        rationale: "Variable pay cap still outside guidelines.",
      },
    ],
    agenda: [
      {
        item_number: "1",
        proposal_text: "Approve Financial Statements",
        mgmt_rec: "For",
        house_vote: "For",
        voted_against_mgmt: false,
        esg_pillar: "G",
        sponsor: "Management",
        proposal_category: "Financial Statements",
        policy_clause: "",
        rationale: "",
        topic_key: "Financial Statements",
        repeat_item_years: [],
        repeat_reason_years: [],
      },
      {
        item_number: "3",
        proposal_text: "Approve 2026 Remuneration Policy",
        mgmt_rec: "For",
        house_vote: "Against",
        voted_against_mgmt: true,
        esg_pillar: "G",
        sponsor: "Management",
        proposal_category: "Say on Pay / Remuneration",
        policy_clause: "2.1.1",
        rationale: "Variable pay cap still outside guidelines.",
        topic_key: "Say on Pay",
        repeat_item_years: [2024, 2026],
        repeat_reason_years: [2024, 2026],
      },
      {
        item_number: "5",
        proposal_text: "Elect Board Director B",
        mgmt_rec: "For",
        house_vote: "Against",
        voted_against_mgmt: true,
        esg_pillar: "G",
        sponsor: "Management",
        proposal_category: "Board & Directors",
        policy_clause: "1.2.9",
        rationale: "Overboarding concern.",
        topic_key: "Board Elections",
        repeat_item_years: [2024, 2026],
        repeat_reason_years: [],
      },
    ],
  },
];

const SAMPLE_PEERS: CompanyPeerBenchmarkOut = {
  peer_group_label: "Financials · Europe (ex-UK)",
  peer_count: 2,
  peer_avg_dissent_pct: 30,
  peer_median_dissent_pct: 30,
  focus_company: {
    company_name: "UniCredit SpA",
    country: "Italy",
    region: "Europe (ex-UK)",
    sector: "Financials",
    meetings: 2,
    votable_proposals: 20,
    dissent_count: 10,
    dissent_rate_pct: 50,
    for_rate_pct: 50,
    vs_peer_pp: 20,
    worst_rank: 1,
    top_clauses: ["2.1.1"],
  },
  worst_performers: [
    {
      company_name: "UniCredit SpA",
      country: "Italy",
      region: "Europe (ex-UK)",
      sector: "Financials",
      meetings: 2,
      votable_proposals: 20,
      dissent_count: 10,
      dissent_rate_pct: 50,
      for_rate_pct: 50,
      vs_peer_pp: 20,
      worst_rank: 1,
      top_clauses: ["2.1.1"],
    },
  ],
  best_performers: [
    {
      company_name: "Allianz SE",
      country: "Germany",
      region: "Europe (ex-UK)",
      sector: "Financials",
      meetings: 2,
      votable_proposals: 20,
      dissent_count: 2,
      dissent_rate_pct: 10,
      for_rate_pct: 90,
      vs_peer_pp: -20,
      worst_rank: 2,
      top_clauses: [],
    },
  ],
};

const SAMPLE_REGIONAL: RegionalBenchmarkOut = {
  focus: "Europe (ex-UK)",
  benchmark: "All Other Regions",
  sector: "All Sectors",
  focus_summary: { proposals: 100, votable: 95, for_rate_pct: 75, dissent_rate_pct: 25 },
  benchmark_summary: { proposals: 200, votable: 190, for_rate_pct: 70, dissent_rate_pct: 30 },
  yearly: [
    { year: 2024, focus_dissent_pct: 24, benchmark_dissent_pct: 29, gap_pp: -5 },
    { year: 2025, focus_dissent_pct: 26, benchmark_dissent_pct: 31, gap_pp: -5 },
  ],
  by_category: [
    { label: "Say on Pay / Remuneration", focus_dissent_pct: 35, benchmark_dissent_pct: 22, gap_pp: 13, focus_proposals: 30 },
    { label: "Board & Directors", focus_dissent_pct: 20, benchmark_dissent_pct: 21, gap_pp: -1, focus_proposals: 50 },
  ],
  by_sector: [
    { label: "Financials", focus_dissent_pct: 28, benchmark_dissent_pct: 24, gap_pp: 4, focus_proposals: 40 },
  ],
  emerging_topics: [
    { topic: "AI Governance & Oversight", pillar: "S", total: 14, for_rate_pct: 64, top_region: "North America", by_year: { "2025": 6, "2026": 8 } },
  ],
};

const SAMPLE_REPEAT: RepeatOffendersOut = {
  total_repeat_offenders: 2,
  remediation_rate_pct: 50,
  remediated_count: 1,
  evaluated_transitions: 2,
  items: [
    {
      company_name: "UniCredit SpA",
      sector: "Financials",
      country: "Italy",
      policy_clause: "2.1.1",
      streak_years: 3,
      years: [2024, 2025, 2026],
      latest_year: 2026,
      status: "Persistent",
      latest_rationale: "Variable pay cap still outside guidelines.",
    },
    {
      company_name: "Siemens AG",
      sector: "Industrials",
      country: "Germany",
      policy_clause: "1.1.9",
      streak_years: 2,
      years: [2023, 2024],
      latest_year: 2024,
      status: "Remediated",
      latest_rationale: "Director stepped down from excess mandate.",
    },
  ],
};

const SAMPLE_SPLITS: SplitVotesOut = {
  alignment_pct: 99.5,
  split_count: 1,
  total_resolutions_checked: 200,
  items: [
    {
      company_name: "TotalEnergies SE",
      country: "France",
      meeting_date: "2026-05-14",
      item_number: "14",
      proposal_text: "Sustainability & Climate Progress Report",
      policy_clause: "1.1.1.b",
      rationale: "Mandate override.",
      votes_by_entity: { "Alpha Asset Management": "Against", "Beta Americas": "For" },
    },
  ],
};

const SAMPLE_DASHBOARDS: DashboardOut[] = [
  {
    dashboard_id: "preset-executive-overview",
    name: "Overview",
    description: "Multi-year voting overview",
    builtin: true,
    default_filters: {},
    widgets: [
      {
        widget_id: "w1",
        title: "Annual Volume",
        subtitle: "Unique meetings by year",
        chart_type: "bar",
        dimension: "year",
        metric: "unique_meetings",
        metrics: ["unique_meetings", "dissent_rate"],
        limit: 10,
        sort_dir: "desc",
        span: 1,
      },
    ],
  },
  {
    dashboard_id: "preset-company-analytics",
    name: "Company Analysis",
    description: "Single company view",
    builtin: true,
    default_filters: {},
    widgets: [],
  },
  {
    dashboard_id: "preset-regional-sector-analytics",
    name: "Region & Sector",
    description: "Regional divergence",
    builtin: true,
    default_filters: {},
    widgets: [],
  },
  {
    dashboard_id: "preset-proposal-categories",
    name: "Proposal Categories",
    description: "Category explorer",
    builtin: true,
    default_filters: {},
    widgets: [],
  },
];

// The same rows with the vote, clause and rationale missing: the views fall back to dashes and default wording.
const BLANK_FIELDS = { house_vote: "", mgmt_rec: "", policy_clause: "", rationale: "" };
const BLANK_PROPOSALS: ProposalRowOut[] = SAMPLE_PROPOSALS.map((p, i) => ({
  ...p,
  ...BLANK_FIELDS,
  policy_clause: ["2.1.1.4", "9.9.9", ""][i] ?? "",
  proposal_category: i === 0 ? "" : p.proposal_category,
}));
const BLANK_EVENTS: CompanyTimelineEventOut[] = SAMPLE_EVENTS.map((ev) => ({
  ...ev,
  top_dissents: ev.top_dissents.map((d) => ({ ...d, house_vote: "" })),
  agenda: ev.agenda.map((a) => ({ ...a, ...BLANK_FIELDS, house_vote: undefined, policy_clause: "9.9.9", topic_key: "" })),
}));

describe("ChartRenderer", () => {
  const cols = [
    { key: "unique_meetings", label: "Unique Meetings", format: "int" },
    { key: "dissent_rate", label: "Dissent %", format: "pct" },
  ];
  const pts = [
    { label: "2025", value: 120, share_pct: 46.2, values: { unique_meetings: 120, dissent_rate: 22.5 } },
    { label: "2026", value: 140, share_pct: 53.8, values: { unique_meetings: 140, dissent_rate: 25.0 } },
  ];
  const baseSpec: WidgetSpec = {
    widget_id: "w",
    title: "Test",
    subtitle: "",
    chart_type: "bar",
    dimension: "year",
    metric: "unique_meetings",
    metrics: ["unique_meetings", "dissent_rate"],
    limit: 10,
    sort_dir: "desc",
    span: 1,
  };

  it("renders bar, hbar, line, donut, stacked, table, and empty states", () => {
    for (const chart_type of ["bar", "hbar", "line", "donut", "stacked", "table"] as const) {
      const { unmount } = render(<ChartRenderer spec={{ ...baseSpec, chart_type }} points={pts} columns={cols} />);
      expect(screen.getAllByText("2025").length).toBeGreaterThan(0);
      unmount();
    }
    const { rerender } = render(<ChartRenderer spec={baseSpec} points={pts} columns={cols} forceTable />);
    expect(screen.getByText("Unique Meetings")).toBeTruthy();
    rerender(<ChartRenderer spec={baseSpec} points={[]} columns={cols} />);
    expect(screen.getByText(/No records match/i)).toBeTruthy();
  });
});

describe("ProxyDesk standalone widgets", () => {
  it("renders RepeatOffendersWidget loading, empty, and rows with company click", () => {
    const onSel = vi.fn();
    const { rerender } = render(<RepeatOffendersWidget loading onSelectCompany={onSel} />);
    expect(screen.getByText(/Scanning multi-year/i)).toBeTruthy();

    rerender(<RepeatOffendersWidget loading={false} data={{ ...SAMPLE_REPEAT, items: [] }} onSelectCompany={onSel} />);
    expect(screen.getByText(/No repeat-offender/i)).toBeTruthy();

    rerender(<RepeatOffendersWidget loading={false} data={SAMPLE_REPEAT} dateRange="2023–2026" onSelectCompany={onSel} />);
    expect(screen.getByText(/Remediation Rate: 50.0%/)).toBeTruthy();
    fireEvent.click(screen.getByText("UniCredit SpA"));
    expect(onSel).toHaveBeenCalledWith("UniCredit SpA");
  });

  it("renders SplitVoteDetector loading, empty 100% alignment, and split rows", () => {
    const onSel = vi.fn();
    const { rerender } = render(<SplitVoteDetector loading selectedKey={null} onSelectSplit={onSel} />);
    expect(screen.getByText(/Checking cross-entity/i)).toBeTruthy();

    rerender(
      <SplitVoteDetector
        loading={false}
        data={{ alignment_pct: 100, split_count: 0, total_resolutions_checked: 100, items: [] }}
        selectedKey={null}
        onSelectSplit={onSel}
      />,
    );
    expect(screen.getByText(/100% cross-entity voting alignment/i)).toBeTruthy();

    rerender(<SplitVoteDetector loading={false} data={SAMPLE_SPLITS} selectedKey={null} onSelectSplit={onSel} />);
    fireEvent.click(screen.getByText("TotalEnergies SE"));
    expect(onSel).toHaveBeenCalledWith(SAMPLE_SPLITS.items![0]);
  });

  it("renders CompanyTimeline visuals, filters, SVG recurrence arcs, guideline selection, and table mode", async () => {
    const origRect = HTMLElement.prototype.getBoundingClientRect;
    const origSW = Object.getOwnPropertyDescriptor(HTMLElement.prototype, "scrollWidth");
    const origSH = Object.getOwnPropertyDescriptor(HTMLElement.prototype, "scrollHeight");
    let callIdx = 0;
    HTMLElement.prototype.getBoundingClientRect = function () {
      const idx = callIdx++;
      return { left: 10 + (idx % 4) * 120, top: 20 + (idx % 3) * 40, right: 200 + (idx % 4) * 120, bottom: 90, width: 600, height: 400, x: 10, y: 20, toJSON: () => ({}) } as DOMRect;
    };
    Object.defineProperty(HTMLElement.prototype, "scrollWidth", { configurable: true, get: () => 800 });
    Object.defineProperty(HTMLElement.prototype, "scrollHeight", { configurable: true, get: () => 400 });
    const onEv = vi.fn();
    const onGl = vi.fn();
    try {
      const { rerender, unmount, container } = render(
        <CompanyTimeline companyName="UniCredit SpA" events={[]} selectedMeetingId={null} onSelectEvent={onEv} onSelectGuideline={onGl} />,
      );
      expect(screen.getByText(/Select a company/i)).toBeTruthy();

      rerender(
        <CompanyTimeline companyName="UniCredit SpA" events={SAMPLE_EVENTS} selectedMeetingId={202} onSelectEvent={onEv} onSelectGuideline={onGl} />,
      );
      fireEvent.click(screen.getByText("Approve 2026 Remuneration Policy"));
      expect(onEv).toHaveBeenCalled();

      // Trigger hover + click on SVG recurrence arc paths after RAF measurement
      await waitFor(() => {
        expect(container.querySelectorAll("svg.vs-canvas-svg path[stroke='transparent']").length).toBeGreaterThan(0);
      });
      const hitPaths = container.querySelectorAll("svg.vs-canvas-svg path[stroke='transparent']");
      fireEvent.mouseEnter(hitPaths[0]);
      fireEvent.mouseLeave(hitPaths[0]);
      fireEvent.click(hitPaths[0]);
      expect(onGl).toHaveBeenCalled();

      for (const btn of screen.getAllByRole("button")) {
        if (/Against|Same|Repeat|All/i.test(btn.textContent ?? "")) fireEvent.click(btn);
      }
      unmount();

      render(
        <CompanyTimeline companyName="UniCredit SpA" events={SAMPLE_EVENTS} forceTable selectedMeetingId={null} onSelectEvent={onEv} onSelectGuideline={onGl} />,
      );
      expect(screen.getAllByText("2026-03-31").length).toBeGreaterThan(0);
    } finally {
      HTMLElement.prototype.getBoundingClientRect = origRect;
      if (origSW) Object.defineProperty(HTMLElement.prototype, "scrollWidth", origSW);
      if (origSH) Object.defineProperty(HTMLElement.prototype, "scrollHeight", origSH);
    }
  });

  it("renders CompanyPeerBenchmark visuals, table mode, and empty state", () => {
    const onSel = vi.fn();
    const { rerender } = render(<CompanyPeerBenchmark data={SAMPLE_PEERS} dateRange="2023–2026" onSelectCompany={onSel} />);
    expect(screen.getByText(/Peer Governance Spectrum/)).toBeTruthy();
    fireEvent.click(screen.getAllByText("UniCredit SpA")[0]);
    expect(onSel).toHaveBeenCalled();

    rerender(<CompanyPeerBenchmark data={SAMPLE_PEERS} forceTable onSelectCompany={onSel} />);
    expect(screen.getAllByText("Allianz SE").length).toBeGreaterThan(0);

    rerender(<CompanyPeerBenchmark data={{ ...SAMPLE_PEERS, worst_performers: [], best_performers: [] }} onSelectCompany={onSel} />);
    expect(screen.getByText(/No companies with at least 5/i)).toBeTruthy();
  });

  it("renders RegionalBenchmark visuals, table mode, empty state, and emerging topic click", () => {
    const onTopic = vi.fn();
    const { rerender } = render(<RegionalBenchmark data={SAMPLE_REGIONAL} dateRange="2023–2026" onSelectTopic={onTopic} />);
    fireEvent.click(screen.getByText("AI Governance & Oversight"));
    expect(onTopic).toHaveBeenCalledWith("AI Governance & Oversight");

    rerender(<RegionalBenchmark data={SAMPLE_REGIONAL} forceTable onSelectTopic={onTopic} />);
    fireEvent.click(screen.getByText("AI Governance & Oversight"));
    expect(onTopic).toHaveBeenCalledTimes(2);

    rerender(
      <RegionalBenchmark
        data={{ ...SAMPLE_REGIONAL, regions: [], yearly_trends: [], topic_divergences: [], emerging_topics: [] }}
        onSelectTopic={onTopic}
      />,
    );
    expect(screen.getByText(/No emerging topic keywords/i)).toBeTruthy();
  });

  it("renders ProposalCategoryExplorer with guideline headlines, keyboard nav, scroll window, sorting, and filters", () => {
    const onCat = vi.fn();
    const onRow = vi.fn();
    const onGl = vi.fn();
    const { rerender } = render(
      <ProposalCategoryExplorer
        categories={["Say on Pay / Remuneration", "Board & Directors"]}
        selectedCategory=""
        onSelectCategory={onCat}
        rows={SAMPLE_PROPOSALS}
        totalCount={3}
        loading={false}
        dateRange="2023–2026"
        selectedRowKey={null}
        onSelectRow={onRow}
        onSelectGuideline={onGl}
      />,
    );
    const glBar = screen.getAllByText(/Board Independence Threshold/)[0];
    expect(glBar).toBeTruthy();
    fireEvent.click(glBar);
    expect(onGl).toHaveBeenCalledWith("1.2.8", 1);
    fireEvent.keyDown(glBar.closest("[role='button']")!, { key: "Enter" });
    fireEvent.click(screen.getByRole("button", { name: "Say on Pay / Remuneration" }));
    expect(onCat).toHaveBeenCalledWith("Say on Pay / Remuneration");
    fireEvent.click(screen.getByRole("button", { name: "Against Mgmt" }));
    fireEvent.change(screen.getByLabelText("Filter by ESG pillar"), { target: { value: "G" } });
    fireEvent.change(screen.getByLabelText("Filter by proposal sponsor"), { target: { value: "Management" } });
    fireEvent.change(screen.getByLabelText("Filter by market"), { target: { value: "Italy" } });
    fireEvent.change(screen.getByPlaceholderText(/Search company/i), { target: { value: "UniCredit" } });
    for (const hdr of [/Date/, /Company/, /Category/, /Vote/, /Guideline/]) {
      const th = screen.queryAllByText(hdr)[0];
      if (th) fireEvent.click(th);
    }
    fireEvent.click(screen.getByText("UniCredit SpA"));
    expect(onRow).toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Reset" }));

    rerender(
      <ProposalCategoryExplorer
        categories={["Say on Pay / Remuneration"]}
        selectedCategory="Say on Pay / Remuneration"
        onSelectCategory={onCat}
        rows={SAMPLE_PROPOSALS}
        totalCount={3}
        loading={false}
        forceTable
        selectedRowKey="202-3"
        onSelectRow={onRow}
        onSelectGuideline={onGl}
      />,
    );
    fireEvent.click(screen.getAllByText("§2.1.1")[1]);
    expect(onGl).toHaveBeenCalledWith("2.1.1", 1);
  });

  it("shows dashes and the default guideline title in CompanyTimeline and ProposalCategoryExplorer when fields are missing", async () => {
    const origRect = HTMLElement.prototype.getBoundingClientRect;
    const origSW = Object.getOwnPropertyDescriptor(HTMLElement.prototype, "scrollWidth");
    const origSH = Object.getOwnPropertyDescriptor(HTMLElement.prototype, "scrollHeight");
    let callIdx = 0;
    HTMLElement.prototype.getBoundingClientRect = function () {
      const idx = callIdx++;
      return { left: 10 + (idx % 4) * 120, top: 20 + (idx % 3) * 40, right: 200 + (idx % 4) * 120, bottom: 90, width: 600, height: 400, x: 10, y: 20, toJSON: () => ({}) } as DOMRect;
    };
    Object.defineProperty(HTMLElement.prototype, "scrollWidth", { configurable: true, get: () => 800 });
    Object.defineProperty(HTMLElement.prototype, "scrollHeight", { configurable: true, get: () => 400 });
    const onGl = vi.fn();
    try {
      const { container, unmount } = render(
        <CompanyTimeline companyName="UniCredit SpA" events={BLANK_EVENTS} selectedMeetingId={null} onSelectEvent={vi.fn()} onSelectGuideline={onGl} />,
      );
      await waitFor(() => {
        expect(container.querySelectorAll("svg.vs-canvas-svg path[stroke='transparent']").length).toBeGreaterThan(0);
      });
      fireEvent.click(container.querySelectorAll("svg.vs-canvas-svg path[stroke='transparent']")[0]);
      expect(onGl).toHaveBeenCalled();
      expect(container.querySelectorAll(".vs-ag-vote")[0].textContent).toBe("—");
      unmount();

      render(<CompanyTimeline companyName="UniCredit SpA" events={BLANK_EVENTS} forceTable selectedMeetingId={null} onSelectEvent={vi.fn()} onSelectGuideline={onGl} />);
      expect(screen.getAllByText("—").length).toBeGreaterThan(0);
    } finally {
      HTMLElement.prototype.getBoundingClientRect = origRect;
      if (origSW) Object.defineProperty(HTMLElement.prototype, "scrollWidth", origSW);
      if (origSH) Object.defineProperty(HTMLElement.prototype, "scrollHeight", origSH);
    }
  });

  it("names a sub-clause by its parent guideline and falls back to the generic title in ProposalCategoryExplorer", () => {
    render(
      <ProposalCategoryExplorer
        categories={[]}
        selectedCategory=""
        onSelectCategory={vi.fn()}
        rows={BLANK_PROPOSALS}
        totalCount={3}
        loading={false}
        forceTable
        selectedRowKey={null}
        onSelectRow={vi.fn()}
        onSelectGuideline={vi.fn()}
      />,
    );
    expect(screen.getByRole("option", { name: /9\.9\.9 — Corporate Governance Guideline/ })).toBeTruthy();
    expect(screen.getByRole("option", { name: /2\.1\.1\.4 — (?!Corporate)/ })).toBeTruthy();
    expect(screen.getAllByText("—").length).toBeGreaterThan(0);
    fireEvent.click(screen.getByText(/Our Vote/));
    fireEvent.change(screen.getByLabelText("Filter by guideline"), { target: { value: "9.9.9" } });
  });

  it("renders WidgetBuilderModal for creating and editing multi-column widgets", () => {
    const onSave = vi.fn();
    const onClose = vi.fn();
    const { rerender } = render(<WidgetBuilderModal onSave={onSave} onClose={onClose} />);
    const inputs = screen.getAllByRole("textbox");
    fireEvent.change(inputs[0], { target: { value: "Custom Widget" } });
    fireEvent.change(inputs[1], { target: { value: "Custom Subtitle" } });
    for (const sel of screen.getAllByRole("combobox")) {
      const opts = sel.querySelectorAll("option");
      if (opts.length > 1) fireEvent.change(sel, { target: { value: opts[1].getAttribute("value") ?? "" } });
    }
    const checks = screen.getAllByRole("checkbox");
    fireEvent.click(checks[2]); // add Proposals column
    fireEvent.click(checks[0]); // toggle off first column
    fireEvent.change(screen.getByRole("spinbutton"), { target: { value: "15" } });
    fireEvent.click(screen.getByRole("button", { name: /Add to Dashboard/i }));
    expect(onSave).toHaveBeenCalled();

    rerender(
      <WidgetBuilderModal
        initial={{
          widget_id: "w-edit",
          title: "Edit Me",
          subtitle: "Sub",
          chart_type: "line",
          dimension: "year",
          metric: "dissent_rate",
          metrics: ["dissent_rate"],
          limit: 8,
          sort_dir: "asc",
          span: 2,
        }}
        onSave={onSave}
        onClose={onClose}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(onClose).toHaveBeenCalled();
  });
});

describe("analyticsApi and analyticsKeys", () => {
  it("exercises all analyticsApi endpoints, query keys, and export download", async () => {
    const okRes = { ok: true, status: 200 } as Response;
    const getSpy = vi.spyOn(typedApi, "GET").mockResolvedValue({ data: {} as never, response: okRes });
    const postSpy = vi.spyOn(typedApi, "POST").mockResolvedValue({ data: {} as never, response: okRes });
    const delSpy = vi.spyOn(typedApi, "DELETE").mockResolvedValue({ data: undefined as never, response: okRes });

    const flt = { years: [2026] };
    expect(analyticsKeys.overview(flt)[2]).toBe("overview");
    expect(analyticsKeys.companyTimeline(flt)[2]).toBe("company-timeline");
    expect(analyticsKeys.regionalBenchmark("Europe", "Global", null, flt)[2]).toBe("regional-benchmark");
    expect(analyticsKeys.companyPeers("UniCredit SpA", "Financials", "Europe", flt)[2]).toBe("company-peers");
    expect(analyticsKeys.repeatOffenders(flt)[2]).toBe("repeat-offenders");
    expect(analyticsKeys.splitVotes(flt)[2]).toBe("split-votes");
    expect(analyticsKeys.proposals(flt, 0)[2]).toBe("proposals");
    expect(analyticsKeys.widget(SAMPLE_DASHBOARDS[0].widgets[0], flt)[2]).toBe("widget");

    await analyticsApi.filters();
    await analyticsApi.overview(flt);
    await analyticsApi.companyTimeline(flt);
    await analyticsApi.regionalBenchmark("Europe", "Global", "Financials", flt);
    await analyticsApi.companyPeers("UniCredit SpA", "Financials", "Europe", flt);
    await analyticsApi.repeatOffenders(flt);
    await analyticsApi.splitVotes(flt);
    await analyticsApi.queryWidget(SAMPLE_DASHBOARDS[0].widgets[0], flt);
    await analyticsApi.proposals(flt, 25, 0);
    await analyticsApi.dashboards();
    await analyticsApi.saveDashboard({ name: "My Board", description: "", default_filters: {}, widgets: [] });
    await analyticsApi.duplicateDashboard("preset-executive-overview", "Copy");
    await analyticsApi.deleteDashboard("custom-1");
    await analyticsApi.fundGroups();
    await analyticsApi.saveFundGroup({ name: "Group A", description: "", fund_ids: [1] });
    await analyticsApi.deleteFundGroup("fg1");

    // Export download path
    const createUrl = vi.fn(() => "blob:mock");
    const revokeUrl = vi.fn();
    Object.defineProperty(URL, "createObjectURL", { value: createUrl, configurable: true });
    Object.defineProperty(URL, "revokeObjectURL", { value: revokeUrl, configurable: true });
    postSpy.mockResolvedValueOnce({ data: new Blob(["ok"]) as never, response: okRes });
    await analyticsApi.exportReport(SAMPLE_DASHBOARDS[0], flt, "xlsx");
    expect(createUrl).toHaveBeenCalled();
    expect(revokeUrl).toHaveBeenCalledWith("blob:mock");

    // Error paths
    delSpy.mockResolvedValueOnce({ data: undefined as never, response: { ok: false, status: 500 } as Response });
    await expect(analyticsApi.deleteDashboard("bad")).rejects.toThrow(/500/);
    delSpy.mockResolvedValueOnce({ data: undefined as never, response: { ok: false, status: 404 } as Response });
    await expect(analyticsApi.deleteFundGroup("bad")).rejects.toThrow(/404/);
    postSpy.mockResolvedValueOnce({ data: null as never, response: { ok: false, status: 500 } as Response });
    await expect(analyticsApi.exportReport(SAMPLE_DASHBOARDS[0], flt, "pdf")).rejects.toThrow(/500/);
    expect(getSpy).toHaveBeenCalled();
  });
});

describe("VotingAnalytics & StewardIQList integration", () => {
  function mockAnalyticsApis() {
    vi.spyOn(reviewer, "useMe").mockReturnValue({ user_id: "u1", name: "Analyst", role: "analyst" });
    vi.spyOn(analyticsApi, "filters").mockResolvedValue({
      years: [2023, 2024, 2025, 2026],
      countries: ["Germany", "Italy", "USA"],
      sectors: ["Financials", "Technology"],
      company_baskets: ["Big Tech (Mag 7)", "European Banks"],
      companies: ["UniCredit SpA", "Meta Platforms, Inc.", "SAP SE"],
      meeting_types: ["Annual"],
      fund_families: ["Alpha Asset Management", "Beta Funds S.A."],
      funds: [{ fund_id: 1, fund_name: "Alpha Top Dividend", fund_family_name: "Alpha Asset Management" }],
      esg_pillars: ["E", "S", "G"],
      sponsors: ["Management", "Shareholder"],
      proposal_categories: ["Say on Pay / Remuneration", "Board & Directors"],
      house_votes: ["For", "Against"],
      policy_clauses: ["1.2.8", "2.1.1"],
    });
    vi.spyOn(analyticsApi, "dashboards").mockResolvedValue(SAMPLE_DASHBOARDS);
    vi.spyOn(analyticsApi, "fundGroups").mockResolvedValue([
      { group_id: "fg1", name: "Core EU", description: "EU funds", fund_ids: [1], created_at: "2026-01-01" },
    ]);
    vi.spyOn(analyticsApi, "queryWidget").mockResolvedValue({
      dimension: "year",
      metric: "unique_meetings",
      columns: [{ key: "unique_meetings", label: "Unique Meetings", format: "int" }],
      points: [{ label: "2026", value: 140, share_pct: 100, values: { unique_meetings: 140 } }],
    });
    vi.spyOn(analyticsApi, "proposals").mockResolvedValue({ total: 3, items: SAMPLE_PROPOSALS });
    vi.spyOn(analyticsApi, "repeatOffenders").mockResolvedValue(SAMPLE_REPEAT);
    vi.spyOn(analyticsApi, "splitVotes").mockResolvedValue(SAMPLE_SPLITS);
    vi.spyOn(analyticsApi, "companyTimeline").mockResolvedValue({
      company_name: "UniCredit SpA",
      company_profile: {
        company_name: "UniCredit SpA",
        ticker: "UCG",
        sector: "Financials",
        gics_code: "4010",
        country: "Italy",
        region: "Europe (ex-UK)",
        market_cap: "€82.4B",
        business_model: "Pan-European commercial bank.",
        segments: ["Italy", "Germany", "Central Europe"],
      },
      legal_entity_holdings: [{ legal_entity: "Alpha Asset Management", fund_count: 14, meetings_voted: 4 }],
      fund_holdings: [{ fund_id: 1, fund_name: "Alpha Top Dividend", legal_entity: "Alpha Asset Management", meetings_voted: 4, latest_meeting_date: "2026-03-31" }],
      persistence_status: "Persistent",
      persistent_issues: [SAMPLE_REPEAT.items![0]],
      events: SAMPLE_EVENTS,
    });
    vi.spyOn(analyticsApi, "companyPeers").mockResolvedValue(SAMPLE_PEERS);
    vi.spyOn(analyticsApi, "regionalBenchmark").mockResolvedValue(SAMPLE_REGIONAL);
    vi.spyOn(analyticsApi, "exportReport").mockResolvedValue(undefined);
    vi.spyOn(analyticsApi, "saveDashboard").mockResolvedValue({ ...SAMPLE_DASHBOARDS[0], dashboard_id: "custom-1", name: "Saved Custom", builtin: false });
    vi.spyOn(analyticsApi, "duplicateDashboard").mockResolvedValue({ ...SAMPLE_DASHBOARDS[0], dashboard_id: "dup-1", name: "Overview (Copy)", builtin: false });
    vi.spyOn(analyticsApi, "deleteDashboard").mockResolvedValue(undefined);
    vi.spyOn(analyticsApi, "saveFundGroup").mockResolvedValue({ group_id: "fg2", name: "New Group", description: "", fund_ids: [1], created_at: "2026-01-01" });
    vi.spyOn(analyticsApi, "deleteFundGroup").mockResolvedValue(undefined);
  }

  it("falls back to dashes and default wording in the Company Analysis, meeting and proposal panels when fields are missing", async () => {
    mockAnalyticsApis();
    vi.spyOn(analyticsApi, "proposals").mockResolvedValue({ total: 3, items: BLANK_PROPOSALS });
    vi.spyOn(analyticsApi, "companyTimeline").mockResolvedValue({
      company_name: "UniCredit SpA",
      company_profile: null,
      legal_entity_holdings: [],
      fund_holdings: [],
      persistence_status: "Persistent",
      persistent_issues: [{ ...SAMPLE_REPEAT.items![0], latest_rationale: "", policy_clause: "9.9.9" }],
      events: BLANK_EVENTS,
    } as Awaited<ReturnType<typeof analyticsApi.companyTimeline>>);
    const qc = createQueryClient();
    const { unmount } = render(
      <QueryClientProvider client={qc}>
        <MemoryRouter initialEntries={["/proxybeacon/analytics"]}>
          <WithPanel>
            <ProxyBeacon sub="analytics" search="" />
          </WithPanel>
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(await screen.findByText(/Portfolio-Wide Repeat Offenders/)).toBeTruthy();

    // new fund group: the modal lists the funds to pick
    fireEvent.click(screen.getByRole("button", { name: "Saved Fund Group" }));
    fireEvent.click(screen.getByRole("button", { name: "+ New Fund Group" }));
    expect(await screen.findByPlaceholderText(/Filter .* funds/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));

    // the proposal table without votes, then its detail panel
    const propRows = await screen.findAllByText(/Approve 2026 Remuneration Policy|Approve 2026 Group Remuneration Policy/);
    fireEvent.click(propRows[0]);
    expect(await screen.findByText("No policy rationale disclosed.")).toBeTruthy();

    // Company scope shows every company in the picker
    fireEvent.click(screen.getByRole("button", { name: "Company (Issuer)" }));
    const sapOptions = await screen.findAllByRole("option", { name: "SAP SE" });
    expect(sapOptions.length).toBeGreaterThan(0);
    fireEvent.change(sapOptions[0].closest("select")!, { target: { value: "UniCredit SpA" } });

    expect(await screen.findByText(/Governance Persistence & Recurring Issue Details/)).toBeTruthy();
    expect(await screen.findByText(/Voted against management across multiple AGMs under this guideline/)).toBeTruthy();
    fireEvent.click(screen.getAllByText("§9.9.9").find((el) => /Persistent|Remediated/.test(el.closest("tr")?.textContent ?? ""))!);
    expect((await screen.findAllByText(/Recurring Guideline §9\.9\.9/)).length).toBeGreaterThan(0);
    for (const tb of screen.getAllByRole("button", { name: "Table" })) fireEvent.click(tb);
    fireEvent.click(screen.getByRole("button", { name: "Visuals" }));
    const agenda = await screen.findAllByText("Approve 2026 Remuneration Policy");
    fireEvent.click(agenda[agenda.length - 1]);
    expect((await screen.findAllByText(/Supported management recommendation|Voted against management per policy/)).length).toBeGreaterThan(0);
    unmount();
  });

  it("navigates all 4 ProxyDesk dashboards, Scope modes, custom studio, detail panels, and StewardIQList", async () => {
    mockAnalyticsApis();
    const qc = createQueryClient();
    const { unmount } = render(
      <QueryClientProvider client={qc}>
        <MemoryRouter initialEntries={["/proxybeacon/analytics"]}>
          <WithPanel>
            <ProxyBeacon sub="analytics" search="" />
          </WithPanel>
        </MemoryRouter>
      </QueryClientProvider>,
    );

    expect(await screen.findByRole("heading", { name: /ProxyDesk \/ Overview/i })).toBeTruthy();
    expect(await screen.findByText(/Portfolio-Wide Repeat Offenders/)).toBeTruthy();

    // Test fixed-height Scope modes + Fund Group creation & selection
    fireEvent.click(screen.getByRole("button", { name: "Legal Entities (1+)" }));
    fireEvent.click(screen.getByRole("button", { name: "Alpha Asset Management" }));
    fireEvent.click(screen.getByRole("button", { name: "Funds (1+)" }));
    fireEvent.change(screen.getByLabelText("Add a fund to selection"), { target: { value: "1" } });
    const removeChip = screen.queryByRole("button", { name: /Remove Alpha Top Dividend/i });
    if (removeChip) fireEvent.click(removeChip);
    fireEvent.click(screen.getByRole("button", { name: "Saved Fund Group" }));
    const groupSel = screen.queryByLabelText("Select saved fund group");
    if (groupSel) fireEvent.change(groupSel, { target: { value: "fg1" } });
    fireEvent.click(screen.getByRole("button", { name: "+ New Fund Group" }));
    const fgInputs = screen.getAllByRole("textbox");
    fireEvent.change(fgInputs[fgInputs.length - 2] ?? fgInputs[0], { target: { value: "Test Group" } });
    const fgChecks = screen.getAllByRole("checkbox");
    if (fgChecks.length) fireEvent.click(fgChecks[fgChecks.length - 1]);
    const saveFgBtn = screen.queryByRole("button", { name: /Save Fund Group/i });
    if (saveFgBtn) fireEvent.click(saveFgBtn);
    const cancelFgBtn = screen.queryByRole("button", { name: "Cancel" });
    if (cancelFgBtn) fireEvent.click(cancelFgBtn);
    fireEvent.click(screen.getByRole("button", { name: "All Entities" }));

    // Test filters, Table/Visuals toggle, Exports, Split Vote detail panel
    fireEvent.click(screen.getByRole("button", { name: "2026" }));
    fireEvent.click(screen.getByRole("button", { name: "G" }));
    fireEvent.click(screen.getByRole("button", { name: "Shareholder" }));
    for (const sel of screen.getAllByRole("combobox")) {
      const opts = sel.querySelectorAll("option");
      if (opts.length > 1) fireEvent.change(sel, { target: { value: opts[1].getAttribute("value") ?? "" } });
    }
    const searchInput = screen.queryByPlaceholderText(/Search issuer/i);
    if (searchInput) fireEvent.change(searchInput, { target: { value: "UniCredit" } });
    const againstBtn = screen.queryByRole("button", { name: /Against Mgmt/i });
    if (againstBtn) fireEvent.click(againstBtn);
    const clearBtn = screen.queryByRole("button", { name: /Clear/i });
    if (clearBtn) fireEvent.click(clearBtn);

    fireEvent.click(screen.getAllByRole("button", { name: "Table" })[0]);
    fireEvent.click(screen.getByRole("button", { name: "Visuals" }));
    fireEvent.click(screen.getByRole("button", { name: "XLSX" }));
    fireEvent.click(screen.getByRole("button", { name: "PDF" }));

    const splitRow = await screen.findByText("TotalEnergies SE");
    fireEvent.click(splitRow);
    expect(await screen.findByText(/Votes recorded/)).toBeTruthy();

    // Custom Dashboard Studio: New, Add Widget, Edit/Move/Remove Widget, Save, Duplicate
    fireEvent.click(screen.getByRole("button", { name: "+ New Dashboard" }));
    expect(await screen.findByRole("button", { name: "Save Dashboard" })).toBeTruthy();
    const addWBtn = screen.queryByRole("button", { name: /\+ Add Widget/i });
    if (addWBtn) {
      fireEvent.click(addWBtn);
      const modalSave = screen.queryByRole("button", { name: /Add to Dashboard/i });
      if (modalSave) fireEvent.click(modalSave);
    }
    const editBtn = screen.queryAllByRole("button", { name: "Edit" })[0];
    if (editBtn) {
      fireEvent.click(editBtn);
      const saveWBtn = screen.queryByRole("button", { name: /Save Widget/i });
      if (saveWBtn) fireEvent.click(saveWBtn);
    }
    const moveRight = screen.queryAllByRole("button", { name: "→" })[0];
    if (moveRight) fireEvent.click(moveRight);
    const removeW = screen.queryAllByRole("button", { name: "×" })[0];
    if (removeW) fireEvent.click(removeW);
    fireEvent.click(screen.getByRole("button", { name: "Save Dashboard" }));
    const dupBtn = screen.queryByRole("button", { name: /Duplicate/i });
    if (dupBtn) fireEvent.click(dupBtn);

    // Jump to Company Analysis via Repeat Offenders row click & exercise Meeting, Peer, Selects, and Table panels
    fireEvent.click(screen.getByRole("button", { name: "Overview" }));
    const ovProps = screen.queryAllByText(/Approve 2026 Remuneration Policy/);
    if (ovProps.length) fireEvent.click(ovProps[0]);
    const uniEl = (await screen.findAllByText("UniCredit SpA"))[0];
    fireEvent.click(uniEl);
    expect(await screen.findByText(/Governance Persistence & Recurring Issue Details/)).toBeTruthy();
    expect(await screen.findByText(/Equity Positions — Legal Entities & Funds/)).toBeTruthy();
    for (const sel of screen.getAllByRole("combobox")) {
      const opts = sel.querySelectorAll("option");
      if (opts.length > 1) fireEvent.change(sel, { target: { value: opts[1].getAttribute("value") ?? "" } });
    }
    for (const tb of screen.getAllByRole("button", { name: "Table" })) {
      fireEvent.click(tb);
    }
    fireEvent.click(screen.getByRole("button", { name: "Visuals" }));
    const tlItems = await screen.findAllByText("Approve 2026 Remuneration Policy");
    fireEvent.click(tlItems[tlItems.length - 1]);
    expect(await screen.findByText("Vote Split")).toBeTruthy();
    const peerEls = await screen.findAllByText("Allianz SE");
    fireEvent.click(peerEls[peerEls.length - 1]);
    expect(await screen.findByText(/Peer Group Standing/)).toBeTruthy();

    // Switch to Region & Sector, change Focus/Benchmark/Sector selects, and click Emerging Topic -> Proposal Categories
    fireEvent.click(screen.getByRole("button", { name: "Region & Sector" }));
    for (const sel of screen.getAllByRole("combobox")) {
      const opts = sel.querySelectorAll("option");
      if (opts.length > 1) fireEvent.change(sel, { target: { value: opts[1].getAttribute("value") ?? "" } });
    }
    const topicEl = await screen.findByText("AI Governance & Oversight");
    fireEvent.click(topicEl);
    expect(await screen.findByText(/Vote Decision Split/)).toBeTruthy();
    const glEl = (await screen.findAllByText(/Board Independence Threshold/))[0];
    fireEvent.click(glEl);
    const resetBtns = screen.queryAllByRole("button", { name: "Reset" });
    if (resetBtns.length) fireEvent.click(resetBtns[resetBtns.length - 1]);
    const propEls = await screen.findAllByText(/Approve 2026 Group Remuneration Policy/);
    fireEvent.click(propEls[0]);
    expect((await screen.findAllByText(/Policy Rationale/)).length).toBeGreaterThan(1); // table heading plus the opened panel

    unmount();

    // Render StewardIQList and verify neither Fund Groups nor duplicated Dashboards appear + ProxyDesk link picks
    const onPick = vi.fn();
    const { rerender: rerenderList } = render(
      <QueryClientProvider client={createQueryClient()}>
        <StewardIQList hash="#/proxybeacon/analytics" search="" onPick={onPick} />
      </QueryClientProvider>,
    );
    expect(screen.queryByText("Dashboards")).toBeNull();
    expect(screen.queryByText("Fund Groups")).toBeNull();
    expect(screen.getByText("Voting Analytics")).toBeTruthy();
    fireEvent.click(screen.getByText("Voting Analytics"));
    expect(onPick).toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Collapse ProxyDesk views" }));
    expect(screen.getByRole("button", { name: "Expand ProxyDesk views" })).toBeTruthy();

    rerenderList(
      <QueryClientProvider client={createQueryClient()}>
        <StewardIQList hash="#/proxybeacon" search="" onPick={onPick} />
      </QueryClientProvider>,
    );
    fireEvent.click(screen.getByRole("button", { name: "Expand ProxyDesk views" }));
    expect(screen.getByText("Ballots & grounding")).toBeTruthy();
  });
});
