import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { DownstreamHandoffPanel } from "../src/components/DownstreamHandoffPanel";
import { ThemeConcentrationPanel } from "../src/components/ThemeConcentrationPanel";
import { computeThemeConcentration } from "../src/lib/themeConcentration";

const mockPost = vi.fn();
let mockRole: "viewer" | "analyst" | "approver" = "analyst";

vi.mock("../src/api/typedClient", () => ({
  typedApi: {
    POST: (...args: unknown[]) => mockPost(...args),
  },
  unwrap: <T,>(res: { data?: T; error?: unknown }): T => {
    if (res.error) throw res.error;
    return res.data as T;
  },
}));

vi.mock("../src/lib/reviewer", () => ({
  useMe: () => ({ user_id: `${mockRole}-1`, role: mockRole }),
}));

beforeEach(() => {
  mockPost.mockReset();
  mockRole = "analyst";
});

afterEach(() => {
  cleanup();
});

describe("Slice 6: cross-theme deduplicated portfolio concentration (AC-10)", () => {
  it("deduplicates overlapping issuers and preserves explicit unquantified weight in denominator", () => {
    const res = computeThemeConcentration(
      [
        { company_id: "siemens", name: "Siemens Energy", weight_pct: 6 },
        { company_id: "siemens", name: "Siemens Energy", weight_pct: 4 },
        { company_id: "nel", name: "Nel ASA", weight_pct: 5 },
        { company_id: "unmapped", name: "Pending Co", weight_pct: 10 },
        { company_id: "nd", name: "Opaque Co", weight_pct: 4 },
      ],
      [
        { theme_id: "h2", theme_name: "Clean Hydrogen", company_id: "siemens", exposure_pct: 60 },
        { theme_id: "grid", theme_name: "Grid Modernization", company_id: "siemens", exposure_pct: 70 },
        { theme_id: "h2", theme_name: "Clean Hydrogen", company_id: "nel", exposure_pct: 95 },
        { theme_id: "h2", theme_name: "Clean Hydrogen", company_id: "nd", exposure_pct: null, status: "not_disclosed" },
        { theme_id: "h2", theme_name: "Clean Hydrogen", company_id: "outside", exposure_pct: 100 },
      ],
    );

    expect(res.total_portfolio_weight_pct).toBe(29);
    expect(res.quantified_weight_pct).toBe(15);
    expect(res.unquantified_weight_pct).toBe(14);
    expect(res.raw_sum_holding_weight_pct).toBe(25);
    expect(res.deduplicated_holding_weight_pct).toBe(15);
    expect(res.raw_sum_revenue_weighted_pct).toBe(17.75);
    expect(res.deduplicated_revenue_weighted_pct).toBe(14.75);
    expect(res.overlap_count).toBe(1);
    expect(res.overlapping_issuers[0].themes).toEqual(["Clean Hydrogen", "Grid Modernization"]);
    expect(res.overlapping_issuers[0].capped_exposure_pct).toBe(100);
  });

  it("renders empty state and switches between Deduplicated and Raw Sum modes", () => {
    const { rerender } = render(<ThemeConcentrationPanel portfolioName="Empty Fund" holdings={[]} exposures={[]} />);
    expect(screen.getByText(/No portfolio holdings loaded/i)).toBeTruthy();

    rerender(
      <ThemeConcentrationPanel
        portfolioName="EU Art. 9"
        holdings={[
          { company_id: "siemens", name: "Siemens Energy", weight_pct: 10 },
          { company_id: "pending", name: "Pending Co", weight_pct: 5 },
        ]}
        exposures={[
          { theme_id: "h2", theme_name: "Clean Hydrogen", company_id: "siemens", exposure_pct: 60 },
          { theme_id: "grid", theme_name: "Grid Modernization", company_id: "siemens", exposure_pct: 70 },
        ]}
      />,
    );

    expect(screen.getByText("Deduplicated holding weight")).toBeTruthy();
    expect(screen.getAllByText("10.0%").length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText(/5\.0% of 15\.0%/)).toBeTruthy();
    expect(screen.getByText(/capped 100%/)).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Raw Sum" }));
    expect(screen.getByText("Raw sum holding weight")).toBeTruthy();
    expect(screen.getByText("20.0%")).toBeTruthy();
    expect(screen.getByText("13.0%")).toBeTruthy();
    expect(screen.getByText(/raw 130%/)).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Deduplicated" }));
    expect(screen.getByText("Deduplicated holding weight")).toBeTruthy();
  });
});

describe("Slice 6: StewardIQ verified cohort & downstream handoffs (AC-24)", () => {
  it("hides intake form for viewers while preserving Drivers, Agent IC memo, and StewardIQ links", () => {
    mockRole = "viewer";
    render(<DownstreamHandoffPanel taxonomyId="clean-hydrogen" taxonomyVersion={2} />);

    expect(screen.queryByRole("button", { name: "Prepare StewardIQ cohort" })).toBeNull();
    expect(screen.getByRole("link", { name: "Open in Drivers" }).getAttribute("href")).toBe(
      "#/drivers?taxonomy_id=clean-hydrogen",
    );
    expect(screen.getByRole("link", { name: "Draft IC memo in Agent" }).getAttribute("href")).toContain(
      "#/agent?q=",
    );
    expect(screen.getByRole("link", { name: "Open StewardIQ" }).getAttribute("href")).toBe(
      "#/steward?taxonomy_id=clean-hydrogen&version=2",
    );
  });

  it("prepares verified StewardIQ cohort excluding Not Yet Run and surfaces MNPI redactions", async () => {
    mockPost.mockResolvedValueOnce({
      data: {
        taxonomy_id: "clean-hydrogen",
        taxonomy_version: 2,
        ratified_at: "2026-12-19T10:00:00Z",
        campaign_name: "Q4 H2 Campaign",
        audience: "public",
        eligible: [
          {
            company_id: "c1",
            name: "Nel ASA",
            isin: "NO0010081235",
            lei: "549300G1",
            taxonomy_id: "clean-hydrogen",
            version: 2,
            ratified_at: "2026-12-19T10:00:00Z",
            exposure: "High",
            role: "Pure Player",
            provenance: "2025 AR p.42",
            quote: "95% electrolyser revenue",
            filing_url: "https://filings.example/nel.pdf",
            mnpi_redacted: false,
          },
        ],
        excluded_not_yet_run: 2,
        excluded_other: 1,
        redacted_count: 1,
        csv: "ISIN,LEI,taxonomy_id,version,ratified_at,exposure,role,provenance,quote,filing_url\n",
        handoff_links: {
          steward_url: "#/steward?taxonomy_id=clean-hydrogen&version=2",
          drivers_url: "#/drivers?taxonomy_id=clean-hydrogen",
          agent_memo_url: "#/agent?q=Draft%20IC%20memo",
        },
      },
    });

    render(
      <DownstreamHandoffPanel
        taxonomyId="clean-hydrogen"
        taxonomyVersion={2}
        rows={[
          { company_id: "c1", name: "Nel ASA", status: "verified", exposure: "High" },
          { company_id: "c2", name: "Unrun Co", status: "not_yet_run" },
        ]}
      />,
    );

    fireEvent.change(screen.getByLabelText("Campaign name"), { target: { value: "Q4 H2 Campaign" } });
    fireEvent.change(screen.getByLabelText("Cohort audience"), { target: { value: "internal" } });
    fireEvent.click(screen.getByLabelText("Include verified Not Disclosed"));
    fireEvent.click(screen.getByRole("button", { name: "Prepare StewardIQ cohort" }));

    await waitFor(() => {
      expect(screen.getByText(/Q4 H2 Campaign · 1 verified issuers ready/)).toBeTruthy();
    });
    expect(screen.getByText(/2 Not Yet Run excluded/)).toBeTruthy();
    expect(screen.getByText(/1 other excluded/)).toBeTruthy();
    expect(screen.getByText(/1 MNPI redacted/)).toBeTruthy();
    expect(screen.getByText("Nel ASA")).toBeTruthy();
    expect(screen.getByText("NO0010081235")).toBeTruthy();
  });

  it("surfaces API error cleanly when cohort intake fails", async () => {
    mockPost.mockResolvedValueOnce({ error: new Error("Workspace unavailable") });
    render(<DownstreamHandoffPanel taxonomyId="clean-hydrogen" taxonomyVersion={1} />);

    fireEvent.click(screen.getByRole("button", { name: "Prepare StewardIQ cohort" }));
    await waitFor(() => {
      expect(screen.getByRole("alert").textContent).toContain("Workspace unavailable");
    });
  });
});
