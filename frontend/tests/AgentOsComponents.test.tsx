import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ActionInspectCard } from "../src/features/agent/ActionInspectCard";
import { ProvenanceBar } from "../src/features/agent/ProvenanceBar";
import { UiBlockRenderer, type UiBlock } from "../src/features/agent/UiBlockRenderer";
import { downloadBoardFile } from "../src/lib/turnExport";

describe("Agent OS Frontend Components (AC-11)", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("renders ProvenanceBar with trust floor and amber alerts for conflicts/MNPI/simulated", () => {
    render(
      <ProvenanceBar
        provenance={{
          trust_floor: "accepted",
          coverage_by_tier: { published: 4, accepted_fact: 2 },
          simulated_count: 1,
          conflicting_sources_count: 2,
          restricted_issuers: ["issuer-1"],
        }}
      />,
    );
    expect(screen.getByText("accepted")).toBeTruthy();
    expect(screen.getByText(/1 simulated/)).toBeTruthy();
    expect(screen.getByText(/2 source conflicts/)).toBeTruthy();
    expect(screen.getByText(/1 restricted \(MNPI\)/)).toBeTruthy();
  });

  it("supports Tier 1 filterable table, charts, diagrams, safe hrefs, and Tier 2 interactive_lens slider+select", () => {
    const blocks: UiBlock[] = [
      {
        block_id: "tbl-1",
        tier: 1,
        kind: "data_table",
        title: "Utility Emissions",
        data: {
          rows: [
            { Company: "RWE", Scope1: 52 },
            { Company: "EnBW", Scope1: 14 },
          ],
        },
      },
      {
        block_id: "chart-1",
        tier: 1,
        kind: "vega_chart",
        title: "Capex Split",
        data: { values: [{ label: "BESS", value: 120 }, { label: "Wind", value: 80 }] },
      },
      {
        block_id: "diag-1",
        tier: 1,
        kind: "mermaid_diagram",
        title: "Value Chain",
        data: { mermaid: "graph LR; A-->B" },
      },
      {
        block_id: "ent-bad",
        tier: 1,
        kind: "entity_card",
        title: "Untrusted Link",
        data: { href: "javascript:alert(1)", summary: "Safe summary" },
      },
      {
        block_id: "lens-1",
        tier: 2,
        kind: "interactive_lens",
        title: "Carbon Cost Sensitivity",
        controls: [
          { key: "carbon_price", label: "Carbon price", control_type: "slider", default: 80, min_value: 20, max_value: 200, step: 10, unit: "EUR/t" },
          { key: "regime", label: "Regime", control_type: "select", default: "Base", options: ["Base", "Stress"] },
        ],
        data: {
          items: [
            { label: "Annual ETS Cost", base: 400, sensitivity: { carbon_price: 5 }, option_multipliers: { regime: { Base: 1, Stress: 1.5 } }, unit: "EUR m" },
          ],
        },
      },
    ];
    render(<UiBlockRenderer blocks={blocks} />);

    // Filter Tier 1 table
    const filter = screen.getByLabelText("Filter Utility Emissions");
    fireEvent.change(filter, { target: { value: "EnBW" } });
    expect(screen.getByText("EnBW")).toBeTruthy();
    expect(screen.queryByText("RWE")).toBeNull();

    // Chart & diagram render non-empty, javascript: href blocked
    expect(screen.getByText("BESS")).toBeTruthy();
    expect(screen.getByText(/graph LR/)).toBeTruthy();
    expect(screen.queryByRole("link", { name: /Open in/ })).toBeNull();

    // Slide Tier 2 carbon price from 80 -> 120 (+40 * 5 = +200 -> 600 EUR m), then select Stress (*1.5 = 900)
    const slider = screen.getByLabelText("Carbon price");
    expect(screen.getByText(/400 EUR m/)).toBeTruthy();
    fireEvent.change(slider, { target: { value: "120" } });
    expect(screen.getByText(/600 EUR m/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Regime"), { target: { value: "Stress" } });
    expect(screen.getByText(/900 EUR m/)).toBeTruthy();
  });

  it("runs 2-click Inspect -> Confirm & Run for medium/high risk Kinetic Actions", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            preview_hash: "abc123hash",
            summary: "Queue presentation job",
            estimated_cost_usd: 0.15,
            changes: [{ label: "Job kind", before: null, after: "presentation" }],
            warnings: ["Consumes worker slot"],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            action_id: "act_99",
            status: "EXECUTED",
            execution_result: { job_id: 7, status: "queued" },
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      );

    render(
      <ActionInspectCard
        action={{
          action_id: "platform.enqueue_job",
          domain: "platform",
          title: "Queue background worker job",
          summary: "Queue presentation job",
          risk_tier: "high",
          payload: { job_kind: "presentation", params: {} },
        }}
      />,
    );

    // Click 1: Inspect changes
    fireEvent.click(screen.getByRole("button", { name: "Inspect changes" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Confirm & Run" })).toBeTruthy());
    expect(screen.getByText(/Consumes worker slot/)).toBeTruthy();

    // Click 2: Confirm & Run (passes preview_hash)
    fireEvent.click(screen.getByRole("button", { name: "Confirm & Run" }));
    await waitFor(() => expect(screen.getByText(/EXECUTED/)).toBeTruthy());
    expect(fetchMock).toHaveBeenCalledTimes(2);
    const secondBody = JSON.parse(String(fetchMock.mock.calls[1][1]?.body));
    expect(secondBody.preview_hash).toBe("abc123hash");
  });

  it("supports DataTable sorting, toggle lens, kpi_grid, safe entity_card link, fallback chart, miniapp download, and pinning", () => {
    const createObjectURL = vi.fn(() => "blob:miniapp-url");
    const revokeObjectURL = vi.fn();
    vi.stubGlobal("URL", { ...URL, createObjectURL, revokeObjectURL });
    const onAsk = vi.fn();
    const onPin = vi.fn();

    const blocks: UiBlock[] = [
      {
        block_id: "kpi-1",
        tier: 1,
        kind: "kpi_grid",
        title: "Summary KPIs",
        data: { items: [{ label: "Issuers", value: 12 }, { label: "Coverage", value: "94%" }] },
      },
      {
        block_id: "tbl-sort",
        tier: 1,
        kind: "data_table",
        title: "Sortable Table",
        data: {
          rows: [
            { Name: "Zeta", Score: 30, Note: null },
            { Name: "Alpha", Score: 10, Note: "ok" },
          ],
        },
      },
      {
        block_id: "chart-fallback",
        tier: 1,
        kind: "vega_chart",
        title: "Empty Chart",
        data: { spec: { mark: "line" } },
      },
      {
        block_id: "ent-safe",
        tier: 1,
        kind: "entity_card",
        title: "RWE AG",
        data: { href: "#/theme-lab", workspace: "Theme Lab", summary: "Utility leader" },
      },
      {
        block_id: "lens-toggle",
        tier: 2,
        kind: "interactive_lens",
        title: "Policy Toggle",
        controls: [{ key: "cbam", label: "Enable CBAM", control_type: "toggle", default: false }],
        data: { items: [{ label: "Margin", base: 100, sensitivity: { cbam: -15 }, unit: "EUR m" }] },
      },
      {
        block_id: "app-1",
        tier: 3,
        kind: "miniapp",
        title: "Mini Dashboard",
        data: { html: "<section><h1>Hello</h1></section>", asks: ["Show breakdown"] },
      },
      {
        block_id: "act-inline",
        tier: 1,
        kind: "action_card",
        title: "Quick Folder",
        data: {
          action_id: "theme_lab.create_research_folder",
          domain: "theme_lab",
          title: "Quick Folder",
          summary: "Create folder",
          risk_tier: "low",
          payload: { name: "Test" },
        },
      },
    ];

    render(<UiBlockRenderer blocks={blocks} onAsk={onAsk} onPin={onPin} />);
    expect(screen.getByText("Summary KPIs")).toBeTruthy();
    expect(screen.getByText("94%")).toBeTruthy();
    expect(screen.getByText("—")).toBeTruthy();

    // Sort numeric & string columns ascending and descending
    fireEvent.click(screen.getByRole("button", { name: /^Score/ }));
    fireEvent.click(screen.getByRole("button", { name: /^Score/ }));
    fireEvent.click(screen.getByRole("button", { name: /^Name/ }));
    fireEvent.click(screen.getByRole("button", { name: /^Name/ }));

    // Safe link renders, fallback chart renders spec JSON
    expect(screen.getByRole("link", { name: "Open in Theme Lab" }).getAttribute("href")).toBe("#/theme-lab");
    expect(screen.getByText(/"mark": "line"/)).toBeTruthy();

    // Toggle lens checkbox updates value 100 -> 85
    expect(screen.getByText(/100 EUR m/)).toBeTruthy();
    fireEvent.click(screen.getByLabelText("Enable CBAM"));
    expect(screen.getByText(/85 EUR m/)).toBeTruthy();

    // MiniApp controls & pinning
    fireEvent.click(screen.getByRole("button", { name: "Scroll the mini-app" }));
    fireEvent.click(screen.getByRole("button", { name: "Download HTML" }));
    expect(createObjectURL).toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Show breakdown" }));
    expect(onAsk).toHaveBeenCalledWith("Show breakdown");

    fireEvent.click(screen.getAllByRole("button", { name: "Pin to Canvas" })[0]);
    expect(onPin).toHaveBeenCalledWith(blocks[0]);
  });

  it("handles 1-click low-risk action, preview/execute errors, cancel, and FAILED retry", async () => {
    const onExecuted = vi.fn();
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            action_id: "act_fail",
            status: "FAILED",
            execution_error: "Temporary store error",
            execution_result: { link: "#/theme-lab" },
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      )
      .mockRejectedValueOnce(new Error("Network down"));

    const { rerender } = render(
      <ActionInspectCard
        action={{
          action_id: "theme_lab.create_research_folder",
          domain: "theme_lab",
          title: "Create Folder",
          summary: "Create folder now",
          risk_tier: "low",
          payload: { name: "Grid" },
        }}
        onExecuted={onExecuted}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Run now" }));
    await waitFor(() => expect(screen.getByText(/Temporary store error/)).toBeTruthy());
    expect(screen.getByRole("link", { name: "Open result" })).toBeTruthy();
    expect(onExecuted).toHaveBeenCalled();

    // Retry resets receipt, next execute surfaces network error
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    fireEvent.click(screen.getByRole("button", { name: "Run now" }));
    await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("Network down"));

    // Preview error & Cancel path on medium-risk action
    vi.spyOn(globalThis, "fetch")
      .mockRejectedValueOnce(new Error("Preview denied"))
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({ preview_hash: "h2", summary: "Preview ok", changes: [], warnings: [] }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      );
    rerender(
      <ActionInspectCard
        action={{
          action_id: "argus.create_project",
          domain: "argus",
          title: "Create Argus Project",
          summary: "Create project",
          risk_tier: "medium",
          payload: { name: "P1" },
        }}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Inspect changes" }));
    await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("Preview denied"));
    fireEvent.click(screen.getByRole("button", { name: "Inspect changes" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Cancel" })).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.getByRole("button", { name: "Inspect changes" })).toBeTruthy();
  });

  it("returns null for empty UiBlockRenderer and empty ProvenanceBar and exports chat boards", async () => {
    const { container } = render(
      <>
        <UiBlockRenderer blocks={[]} />
        <ProvenanceBar provenance={null} />
      </>,
    );
    expect(container.textContent).toBe("");

    const createObjectURL = vi.fn(() => "blob:board-url");
    const revokeObjectURL = vi.fn();
    vi.stubGlobal("URL", { ...URL, createObjectURL, revokeObjectURL });
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response("# Board export", { status: 200, headers: { "Content-Type": "text/markdown" } }),
    );
    await downloadBoardFile("chat", "thr-12345678", "md");
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining("/api/agent/boards/chat/thr-12345678/export/md"),
      expect.objectContaining({ method: "POST" }),
    );
    expect(createObjectURL).toHaveBeenCalled();
  });

  it("renders OutputProposalBar, ARP Dashboard chart switcher, OpenUI blocks, and native RFP/Reports handoff links", () => {
    const onSelectFormat = vi.fn();
    const onApplyFormat = vi.fn();
    const onChartChange = vi.fn();
    const blocks: UiBlock[] = [
      {
        block_id: "dash-1",
        tier: 1,
        kind: "dashboard_chart",
        title: "Votes Against Management",
        data: {
          proposed_chart: "ranking",
          selected_chart: "ranking",
          allowed_charts: ["ranking", "bar", "lollipop", "table"],
          figure: {
            title: "Votes Against Management",
            rows: [
              { key: "0-Alphabet", label: "ALPHABET INC.", values: [6] },
              { key: "1-Meta", label: "META PLATFORMS, INC.", values: [6] },
            ],
            series: [{ name: "Against Management", color: 0 }],
            ordered: false,
            overTime: false,
            additive: true,
            compared: false,
          },
          rows: [
            { issuer: "ALPHABET INC.", against: 6 },
            { issuer: "META PLATFORMS, INC.", against: 6 },
          ],
        },
      },
      {
        block_id: "co-1",
        tier: 1,
        kind: "callout",
        title: "Stored Rationale Coverage",
        data: { tone: "amber", text: "13 votes have no stored rationale in Form N-PX." },
      },
      {
        block_id: "tl-1",
        tier: 1,
        kind: "timeline",
        title: "Chronology",
        data: { items: [{ date: "2026-06-05", title: "Alphabet AGM", detail: "against" }] },
      },
      {
        block_id: "tb-1",
        tier: 1,
        kind: "tabs",
        title: "Views",
        data: { tabs: [{ label: "Summary", content: "Summary content" }, { label: "Detail", content: "Detail content" }] },
      },
      {
        block_id: "ac-1",
        tier: 1,
        kind: "accordion",
        title: "Caveats",
        data: { items: [{ title: "N-PX Scope", content: "Public index fund filings" }] },
      },
    ];

    render(
      <UiBlockRenderer
        blocks={blocks}
        proposal={{
          proposed_format: "voting_executive_summary",
          selected_format: "voting_executive_summary",
          format_label: "Voting Executive Summary",
          disclosure_mode: "internal",
          deck_preset: { profile: "committee", purpose: "review", detail: "balanced", max_slides: 10 },
          alternatives: [
            { id: "voting_executive_summary", label: "Voting Executive Summary", recommended: true },
            { id: "rfp_answer", label: "RFP / Client Answer" },
            { id: "deck_storyline", label: "Deck Storyline" },
          ],
        }}
        onSelectFormat={onSelectFormat}
        onApplyFormat={onApplyFormat}
        onChartChange={onChartChange}
      />,
    );

    // Proposal bar & dashboard chart both render their agent proposal badges + native Standard Reports handoff
    expect(screen.getAllByText(/Agent proposal:/).length).toBe(2);
    expect(screen.getByRole("link", { name: "Open Standard Reports" }).getAttribute("href")).toBe("#/agent?mode=reports");

    // User switches output format -> RFP Answer shows Open RFP UI + Re-format button
    fireEvent.change(screen.getByLabelText("Switch output format"), { target: { value: "rfp_answer" } });
    expect(onSelectFormat).toHaveBeenCalledWith("rfp_answer");
    expect(screen.getByRole("link", { name: "Open RFP UI" }).getAttribute("href")).toBe("#/agent?mode=rfp");
    fireEvent.click(screen.getByRole("button", { name: "Re-format answer" }));
    expect(onApplyFormat).toHaveBeenCalledWith("rfp_answer");

    // User switches ARP dashboard chart from Ranking -> Bars -> Table
    fireEvent.click(screen.getByRole("button", { name: "Bars" }));
    expect(onChartChange).toHaveBeenCalledWith("dash-1", "bar");
    fireEvent.click(screen.getByRole("button", { name: "Table" }));
    expect(onChartChange).toHaveBeenCalledWith("dash-1", "table");

    // OpenUI blocks (callout, timeline, tabs, accordion)
    expect(screen.getByText(/13 votes have no stored rationale/)).toBeTruthy();
    expect(screen.getByText("Alphabet AGM")).toBeTruthy();
    expect(screen.getByText("Summary content")).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "Detail" }));
    expect(screen.getByText("Detail content")).toBeTruthy();
    expect(screen.getByText("N-PX Scope")).toBeTruthy();
  });
});
