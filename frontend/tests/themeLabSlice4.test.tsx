// Theme Lab unified Slice 4 tests: Stored Indices/Portfolios universe sources (AC-29),
// exclusion-model Regions/Sectors/MarketCap cascade (AC-30), and 10+ Standardized Company Data Rules
// with 100% granular activity vs ThemeGraph + honest Pending Step 2 (AC-31).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { PreFilterCascadePanel } from "../src/components/PreFilterCascadePanel";

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const urlOf = (i: RequestInfo | URL) => (typeof i === "string" ? i : i instanceof URL ? i.toString() : i.url);

beforeEach(() => {
  vi.stubGlobal("matchMedia", (q: string) => ({
    matches: false,
    media: q,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  }));
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("AC-29, AC-30, AC-31: PreFilterCascadePanel universe sources, exclusions, data rules & cascade", () => {
  it("loads stored indices/portfolios, edits exclusions/market cap/data rules, evaluates cascade, and handles Pending Step 2 & errors", async () => {
    const patches: Record<string, unknown>[] = [];
    let cascadeMode: "pending" | "applied" | "error" = "pending";

    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation(async (input: RequestInfo | URL) => {
        const url = new URL(urlOf(input), "http://localhost");
        if (url.pathname === "/api/rd-lab/universe-sources") {
          return json({
            sources: [
              { source_id: "index:msci_acwi", kind: "index", name: "MSCI ACWI IMI", as_of: "2026-12-15", company_count: 2800 },
              { source_id: "portfolio:art9", kind: "portfolio", name: "EU Art. 9", as_of: null, company_count: null },
            ],
          });
        }
        if (url.pathname === "/api/rd-lab/workspaces/tax_h2/prefilter-cascade") {
          if (cascadeMode === "error") return json({ detail: "Cascade service unavailable" }, 503);
          return json({
            taxonomy_id: "tax_h2",
            total_companies: 100,
            final_remaining_count: cascadeMode === "pending" ? 80 : 62,
            remaining_company_ids: [],
            steps: [
              { step_id: "universe", label: "Universe pool", kind: "universe", status: "applied", removed_count: 0, remaining_count: 100 },
              { step_id: "regions", label: "Regions (excluding 1)", kind: "metadata", status: "applied", removed_count: 20, remaining_count: 80 },
              {
                step_id: "r_granular_graph",
                label: "Granular Activity vs. ThemeGraph",
                kind: "data_rule",
                status: cascadeMode === "pending" ? "pending_step_2" : "applied",
                removed_count: cascadeMode === "pending" ? 0 : 18,
                remaining_count: cascadeMode === "pending" ? 80 : 62,
              },
            ],
          });
        }
        return json({ detail: "not found" }, 404);
      }),
    );

    const { rerender } = render(
      <PreFilterCascadePanel
        taxonomyId="tax_h2"
        hasGraph={false}
        universeSourceId={null}
        regionsExcluded={[]}
        sectorsExcluded={[]}
        marketCapMinUsdM={null}
        marketCapMaxUsdM={null}
        dataRules={[]}
        onChange={(p) => patches.push(p)}
      />,
    );

    // Universe source loaded from GET /api/rd-lab/universe-sources (AC-29)
    const select = screen.getByLabelText("Base index or portfolio") as HTMLSelectElement;
    await waitFor(() => expect(select.textContent).toContain("MSCI ACWI IMI (2800) · 2026-12-15"));
    fireEvent.change(select, { target: { value: "index:msci_acwi" } });
    expect(patches.at(-1)).toEqual({ universe_source_id: "index:msci_acwi" });

    // Exclusion-model Regions & GICS Sectors + side-by-side Market Cap limits (AC-30)
    fireEvent.click(within(screen.getByRole("group", { name: "Regions" })).getByRole("button", { name: "EM / RoW" }));
    expect(patches.at(-1)).toEqual({ regions_excluded: ["EM / RoW"] });

    fireEvent.click(within(screen.getByRole("group", { name: "GICS sectors" })).getByRole("button", { name: "Energy" }));
    expect(patches.at(-1)).toEqual({ sectors_excluded: ["Energy"] });

    fireEvent.change(screen.getByLabelText("Min market cap ($M)"), { target: { value: "500" } });
    expect(patches.at(-1)).toEqual({ market_cap_min_usd_m: 500 });
    fireEvent.change(screen.getByLabelText("Max market cap ($M)"), { target: { value: "25000" } });
    expect(patches.at(-1)).toEqual({ market_cap_max_usd_m: 25000 });

    // Honest Pending Step 2 badge on granular graph rule when hasGraph=false (AC-31)
    const ruleList = screen.getByRole("list", { name: "Active data rules" });
    expect(ruleList.textContent).toContain("Pending Step 2");

    // Toggle coverage mode and add a standardized company data rule
    fireEvent.change(screen.getByLabelText("Coverage mode"), { target: { value: "rev_100" } });
    fireEvent.change(screen.getByLabelText("Rule field"), { target: { value: "rd_pct_rev" } });
    fireEvent.change(screen.getByLabelText("Rule operator"), { target: { value: "gt" } });
    fireEvent.change(screen.getByLabelText("Rule threshold"), { target: { value: "5" } });
    fireEvent.click(screen.getByLabelText("Keep N/D"));
    fireEvent.click(screen.getByRole("button", { name: "Add rule" }));
    expect(within(ruleList).getAllByRole("listitem")).toHaveLength(2);

    // Evaluate cascade -> Pending Step 2 shown cleanly
    fireEvent.click(screen.getByRole("button", { name: "Evaluate pre-filter cascade" }));
    const cascadeList = await screen.findByRole("list", { name: "Pre-filter cascade" });
    expect(cascadeList.textContent).toContain("Pending Step 2");
    expect(cascadeList.textContent).toContain("80");

    // Remove the newly added rule
    const removeButtons = within(ruleList).getAllByRole("button", { name: "Remove" });
    fireEvent.click(removeButtons[1]);
    expect(within(ruleList).getAllByRole("listitem")).toHaveLength(1);

    // Switch hasGraph=true -> applied cascade
    cascadeMode = "applied";
    rerender(
      <PreFilterCascadePanel
        taxonomyId="tax_h2"
        hasGraph
        universeSourceId="index:msci_acwi"
        regionsExcluded={["EM / RoW"]}
        sectorsExcluded={["Energy"]}
        marketCapMinUsdM={500}
        marketCapMaxUsdM={25000}
        dataRules={[]}
        onChange={(p) => patches.push(p)}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Evaluate pre-filter cascade" }));
    await waitFor(() => expect(screen.getByRole("list", { name: "Pre-filter cascade" }).textContent).toContain("62"));

    // Error state
    cascadeMode = "error";
    fireEvent.click(screen.getByRole("button", { name: "Evaluate pre-filter cascade" }));
    expect((await screen.findByRole("alert")).textContent).toContain("Cascade service unavailable");
  });
});
