// Theme Lab unified Slice 3 tests: Pre-Flight savings/blocking (AC-4, AC-22), 6-stage Glasbox + Cancel/Retry (AC-5, AC-22),
// and Step 4 Table | Value-Chain Graph toggle + deterministic Exposure Buckets + Method C Innovator (AC-17, AC-26).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { api } from "../src/api/client";
import { createQueryClient } from "../src/lib/queryClient";
import { PreFlightCheck } from "../src/components/PreFlightCheck";
import {
  activityCoverage,
  DEFAULT_EXPOSURE_BUCKETS,
  glasboxStageCounts,
  tierForMatch,
} from "../src/lib/themeAnalytics";
import { MatchReview, MatchRun } from "../src/pages/MatchCompanies";
import { PanelHost } from "./PanelHost";
import type { CompanyMatch } from "../src/types";

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const urlOf = (i: RequestInfo | URL) => (typeof i === "string" ? i : i instanceof URL ? i.toString() : i.url);

const makeMatch = (id: string, over: Partial<CompanyMatch> = {}): CompanyMatch => ({
  company_id: id,
  name: `Issuer ${id}`,
  ticker: null,
  activity_id: "a1",
  activity_name: "PEM electrolyser stack",
  verdict: "include",
  exposure_estimate: "significant",
  confidence: 0.84,
  adjudicator_rationale: "Grounded.",
  citations: [],
  flagged_for_review: false,
  generated_at: "2026-12-19T00:00:00Z",
  ...over,
});

const wrap = (node: React.ReactNode) =>
  render(
    <QueryClientProvider client={createQueryClient()}>
      <PanelHost>{node}</PanelHost>
    </QueryClientProvider>,
  );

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

describe("AC-5, AC-17, AC-26: themeAnalytics pure helpers", () => {
  it("computes 6-stage Glasbox counts cleanly including null fallback", () => {
    expect(glasboxStageCounts({ manifest: null, results: null, pending: null })).toEqual({
      rules: null,
      read: null,
      funnel: null,
      extract: null,
      verify: null,
      commit: null,
    });
    const rows = [
      makeMatch("c1", {
        revenue_exposure: {
          activity_id: "a1",
          sector_relevant: true,
          revenue: { value_pct: 62, source: "extracted", confidence: 0.9, matched_catalogue_labels: [], notes: "" },
          capex: { value_pct: null, source: "none", confidence: 0, matched_catalogue_labels: [], notes: "" },
        },
      }),
      makeMatch("c2", { verdict: "exclude", flagged_for_review: true }),
    ];
    expect(glasboxStageCounts({ manifest: { company_count: 10, completed_count: 8 }, results: rows, pending: 1 })).toEqual({
      rules: 10,
      read: 8,
      funnel: 1,
      extract: 1,
      verify: 1,
      commit: 0,
    });
  });

  it("enforces strict 3-state empty values, live Exposure Buckets, and Method C Innovator role", () => {
    expect(tierForMatch(makeMatch("c0", { evidence_status: "not_assessed" }))).toBe("Not Yet Run");
    expect(tierForMatch(makeMatch("c1", { evidence_status: "no_documents" }))).toBe("Failed");
    expect(tierForMatch(makeMatch("c2", { verdict: "exclude", exposure_estimate: "none" }))).toBe("Not Disclosed");

    const revMatch = (rev: number | null, capex: number | null = null) =>
      makeMatch("c_rev", {
        revenue_exposure: {
          activity_id: "a1",
          sector_relevant: true,
          revenue: { value_pct: rev, source: "extracted", confidence: 0.9, matched_catalogue_labels: [], notes: "" },
          capex: { value_pct: capex, source: "extracted", confidence: 0.9, matched_catalogue_labels: [], notes: "" },
        },
      });

    expect(tierForMatch(revMatch(55), DEFAULT_EXPOSURE_BUCKETS)).toBe("High");
    expect(tierForMatch(revMatch(30), DEFAULT_EXPOSURE_BUCKETS)).toBe("Medium");
    expect(tierForMatch(revMatch(8), DEFAULT_EXPOSURE_BUCKETS)).toBe("Low");
    expect(tierForMatch(revMatch(2, 35), DEFAULT_EXPOSURE_BUCKETS)).toBe("Innovator");
    expect(tierForMatch(revMatch(2, 0), DEFAULT_EXPOSURE_BUCKETS)).toBe("Below threshold");
    expect(tierForMatch(revMatch(null, 28), DEFAULT_EXPOSURE_BUCKETS)).toBe("Innovator");
    expect(tierForMatch(makeMatch("c_pp", { exposure_estimate: "pure_play" }))).toBe("High");
    expect(tierForMatch(makeMatch("c_min", { exposure_estimate: "minor" }))).toBe("Low");
  });

  it("groups post-run activity coverage across multiple activities", () => {
    const cov = activityCoverage([
      makeMatch("c1", { activity_id: "a1", activity_name: "Stacks", confidence: 0.8 }),
      makeMatch("c2", { activity_id: "a1", activity_name: "Stacks", verdict: "exclude", confidence: 0.4 }),
      makeMatch("c3", { activity_id: "a2", activity_name: "Membranes", verdict: "exclude", confidence: 0.3 }),
    ]);
    expect(cov).toHaveLength(2);
    expect(cov[0]).toMatchObject({ activityId: "a1", total: 2, included: 1, avgConfidencePct: 80 });
    expect(cov[1]).toMatchObject({ activityId: "a2", total: 1, included: 0, avgConfidencePct: 0 });
  });
});

describe("AC-4 & AC-22: PreFlightCheck savings, empty-batch guard, pilot cap & error handling", () => {
  it("disables Launch Funnel Run when 0 issuers enter the funnel, enables launch when eligible, and surfaces errors", async () => {
    let mode: "zero" | "eligible" | "error" = "zero";
    const launched: Array<{ entering: number; batch: boolean }> = [];

    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation(async (input: RequestInfo | URL) => {
        const url = new URL(urlOf(input), "http://localhost");
        if (url.pathname === "/api/rd-lab/workspaces/tax_h2/preflight") {
          if (mode === "error") return json({ detail: "Workspace unreachable" }, 503);
          if (mode === "zero") {
            return json({
              taxonomy_id: "tax_h2",
              total_companies: 5,
              excluded_pre_funnel: 3,
              db_reused: 2,
              entering_funnel: 0,
              pilot_limited_to: null,
              can_launch: false,
              batch_discount_applied: false,
              estimated_llm_pairs: 0,
              estimated_cost_usd: 0,
              saved_cost_usd: 0.4,
              impacts: [],
            });
          }
          return json({
            taxonomy_id: "tax_h2",
            total_companies: 10,
            excluded_pre_funnel: 2,
            db_reused: 3,
            entering_funnel: 3,
            pilot_limited_to: 3,
            can_launch: true,
            batch_discount_applied: true,
            estimated_llm_pairs: 6,
            estimated_cost_usd: 0.12,
            saved_cost_usd: 0.2,
            impacts: [],
          });
        }
        return json({ detail: "not found" }, 404);
      }),
    );

    render(
      <PreFlightCheck
        taxonomyId="tax_h2"
        activityCount={2}
        companies={[{ company_id: "c1", name: "Acme" }]}
        onLaunch={(s, b) => launched.push({ entering: s.entering_funnel, batch: b })}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Run pre-flight check" }));
    expect(await screen.findByText(/0 to Funnel\+LLM/)).toBeTruthy();
    const launchBtn = screen.getByRole("button", { name: "Launch Funnel Run" }) as HTMLButtonElement;
    expect(launchBtn.disabled).toBe(true);

    // Enable batch discount + pilot sample cap and re-evaluate with eligible issuers
    mode = "eligible";
    fireEvent.click(screen.getByLabelText(/Message Batches API/));
    fireEvent.change(screen.getByLabelText("Pilot sample cap"), { target: { value: "3" } });
    fireEvent.click(screen.getByRole("button", { name: "Run pre-flight check" }));

    await waitFor(() => expect((screen.getByRole("button", { name: "Launch Funnel Run" }) as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(screen.getByRole("button", { name: "Launch Funnel Run" }));
    expect(launched).toEqual([{ entering: 3, batch: true }]);

    // Error state
    mode = "error";
    fireEvent.click(screen.getByRole("button", { name: "Run pre-flight check" }));
    expect((await screen.findByRole("alert")).textContent).toContain("Workspace unreachable");
  });
});

describe("AC-5, AC-17, AC-22, AC-26: MatchRun Glasbox + Cancel/Retry and MatchReview Dual View", () => {
  it("renders 6-stage Glasbox on MatchRun and wires Cancel and Retry failed actions", async () => {
    vi.spyOn(api, "getThemeResults").mockResolvedValue({ results: [makeMatch("c1")] } as never);
    vi.spyOn(api, "getThemeLayers").mockRejectedValue(new Error("404"));
    vi.spyOn(api, "getThemeReviewQueue").mockResolvedValue({ pending: [], decided: [] });
    const cancelSpy = vi.spyOn(api, "cancelRun").mockResolvedValue({} as never);
    const resumeSpy = vi.spyOn(api, "resumeRun").mockResolvedValue({} as never);

    vi.spyOn(api, "getRun").mockResolvedValue({
      run_id: "r1",
      run_type: "theme",
      status: "running",
      company_count: 10,
      completed_count: 4,
      created_at: "2026-12-19T00:00:00Z",
      params: {},
    } as never);

    wrap(<MatchRun runId="r1" />);
    const glasbox = await screen.findByRole("list", { name: "Glasbox stages" });
    expect(glasbox.textContent).toContain("01 · Rules & Cheap Filters ($0)");
    expect(glasbox.textContent).toContain("03 · Funnel (Embed → Rerank → Role-NLI)");

    fireEvent.click(await screen.findByRole("button", { name: "Cancel run" }));
    await waitFor(() => expect(cancelSpy).toHaveBeenCalledWith("r1"));

    cleanup();
    vi.spyOn(api, "getRun").mockResolvedValue({
      run_id: "r2",
      run_type: "theme",
      status: "failed",
      company_count: 10,
      completed_count: 4,
      created_at: "2026-12-19T00:00:00Z",
      params: {},
    } as never);
    wrap(<MatchRun runId="r2" />);
    fireEvent.click(await screen.findByRole("button", { name: "Resume" }));
    await waitFor(() => expect(resumeSpy).toHaveBeenCalledWith("r2"));
  });

  it("re-tiers MatchReview live via Exposure Buckets and switches to Value-Chain Graph view (with unrun empty state)", async () => {
    vi.spyOn(api, "getThemeResults").mockResolvedValue({
      results: [
        makeMatch("c1", {
          revenue_exposure: {
            activity_id: "a1",
            sector_relevant: true,
            revenue: { value_pct: 35, source: "extracted", confidence: 0.9, matched_catalogue_labels: [], notes: "" },
            capex: { value_pct: null, source: "none", confidence: 0, matched_catalogue_labels: [], notes: "" },
          },
        }),
      ],
    } as never);

    wrap(<MatchReview runId="rM" />);
    const table = await screen.findByRole("table", { name: "Assessed companies" });
    await waitFor(() => expect(table.textContent).toContain("Medium"));

    // Lower High threshold from 50% to 30% -> Issuer c1 (35%) re-tiers deterministically to High!
    fireEvent.change(screen.getByLabelText("High ≥ %"), { target: { value: "30" } });
    fireEvent.change(screen.getByLabelText("Medium ≥ %"), { target: { value: "15" } });
    fireEvent.change(screen.getByLabelText("Low ≥ %"), { target: { value: "5" } });
    expect(table.textContent).toContain("High");

    // Switch to Value-Chain Graph tab
    fireEvent.click(screen.getByRole("tab", { name: "Value-Chain Graph" }));
    const coverageList = await screen.findByRole("list", { name: "Activity coverage" });
    expect(coverageList.textContent).toContain("PEM electrolyser stack");
    expect(coverageList.textContent).toContain("1/1 matched · avg 84%");

    // Switch back to Table
    fireEvent.click(screen.getByRole("tab", { name: "Table" }));
    expect(screen.getByRole("table", { name: "Assessed companies" })).toBeTruthy();

    // Unrun / empty state on Value-Chain Graph tab
    cleanup();
    vi.spyOn(api, "getThemeResults").mockResolvedValue({ results: [] } as never);
    wrap(<MatchReview runId="rEmpty" />);
    fireEvent.click(await screen.findByRole("tab", { name: "Value-Chain Graph" }));
    expect(await screen.findByText(/No completed batch results yet/)).toBeTruthy();
  });
});
