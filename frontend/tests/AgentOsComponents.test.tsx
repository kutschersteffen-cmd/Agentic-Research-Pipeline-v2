import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ActionInspectCard } from "../src/features/agent/ActionInspectCard";
import { ProvenanceBar } from "../src/features/agent/ProvenanceBar";
import { UiBlockRenderer, type UiBlock } from "../src/features/agent/UiBlockRenderer";

describe("Agent OS Frontend Components (AC-11)", () => {
  afterEach(() => {
    vi.restoreAllMocks();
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
});
