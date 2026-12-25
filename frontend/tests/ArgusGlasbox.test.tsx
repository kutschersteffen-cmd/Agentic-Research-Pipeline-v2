// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ArgusGlasbox, classifyCompanies } from "../src/pages/ArgusGlasbox";
import { api } from "../src/api/client";
import type { CompanyProgress, StageStatus } from "../src/lib/runTrace";

afterEach(() => {
  vi.useRealTimers();
  cleanup();
  vi.restoreAllMocks();
});

const mkStage = (status: StageStatus, done_fields = 0, total_fields: number | null = null, error: string | null = null) => ({
  status, done_fields, total_fields, started_at: null, ended_at: null, error,
});

const company = (id: string, name: string, stages: Record<"read" | "find" | "extract" | "check" | "combine", ReturnType<typeof mkStage>>, percent: number | null = null): CompanyProgress => ({
  company_id: id, name, stages, percent,
});

const SAMPLE_COMPANIES: CompanyProgress[] = [
  company("c-wait", "Siemens Energy", { read: mkStage("not_reached"), find: mkStage("not_reached"), extract: mkStage("not_reached"), check: mkStage("not_reached"), combine: mkStage("not_reached") }, 0),
  company("c-extract", "RWE AG", { read: mkStage("done"), find: mkStage("done"), extract: mkStage("running", 6, 16), check: mkStage("not_reached"), combine: mkStage("not_reached") }, 52),
  company("c-fail", "E.ON SE", { read: mkStage("done"), find: mkStage("failed", 0, null, "Timeout reading PDF"), extract: mkStage("not_reached"), check: mkStage("not_reached"), combine: mkStage("not_reached") }, 20),
  company("c-done", "Ørsted", { read: mkStage("done"), find: mkStage("done"), extract: mkStage("done", 16, 16), check: mkStage("done"), combine: mkStage("done") }, 100),
];

import { PanelHost } from "./PanelHost";

const wrap = (ui: React.ReactElement) =>
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><PanelHost>{ui}</PanelHost></QueryClientProvider>);

describe("ArgusGlasbox", () => {
  it("classifies companies into Waiting, active/failed pipeline stages, and Done", () => {
    const b = classifyCompanies(SAMPLE_COMPANIES);
    expect(b.waiting.map((c) => c.company_id)).toEqual(["c-wait"]);
    expect(b.byStage.extract.map((c) => c.company_id)).toEqual(["c-extract"]);
    expect(b.byStage.find.map((c) => c.company_id)).toEqual(["c-fail"]);
    expect(b.done.map((c) => c.company_id)).toEqual(["c-done"]);
  });

  it("renders Glasbox v2 flow DAG with active/failed stages, Right Panel Waterfall/Stage/Done, Matrix filters, and restarts failed runs", async () => {
    vi.spyOn(api, "listRuns").mockResolvedValue({
      runs: [{ run_id: "run-1", run_type: "extraction", status: "running", label: "EU Utilities 2026", created_at: "2026-12-16T10:00:00Z", updated_at: "2026-12-16T10:05:00Z" }],
    } as never);
    vi.spyOn(api, "getRunProgress").mockResolvedValue({ companies: SAMPLE_COMPANIES } as never);
    const resumeSpy = vi.spyOn(api, "resumeRun").mockResolvedValue({} as never);

    wrap(<ArgusGlasbox runId="run-1" />);

    // The Overview comes first: five steps with "<done> of <all> companies", one row per company, the log in a closed fold
    const overview = await screen.findByTestId("glasbox-overview");
    expect(within(overview).getByRole("list", { name: "Steps" }).querySelectorAll("li")).toHaveLength(5);
    expect(within(overview).getAllByText(`1 of ${SAMPLE_COMPANIES.length} companies`, { exact: false }).length).toBeGreaterThan(0);
    expect(within(within(overview).getByRole("region", { name: "Companies" })).getAllByRole("row")).toHaveLength(SAMPLE_COMPANIES.length + 1);
    expect((within(overview).getByText("Log").closest("details") as HTMLDetailsElement).open).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Flow" }));
    const flow = await screen.findByTestId("glasbox-flow");
    expect(screen.queryByRole("link", { name: "Continue to review" })).toBeNull(); // not while the run works
    expect(within(screen.getByRole("combobox", { name: "Select extraction run" })).getByRole("option").textContent).toBe("Extraction, running"); // in words
    const extractNode = flow.querySelector('[data-stage="extract"]')!;
    await waitFor(() => expect(extractNode.getAttribute("data-state")).toBe("active"));
    expect(within(extractNode as HTMLElement).getByText("RWE AG")).toBeTruthy();
    expect(within(extractNode as HTMLElement).getByText("6/16")).toBeTruthy();

    const findNode = flow.querySelector('[data-stage="find"]')!;
    expect(findNode.getAttribute("data-state")).toBe("failed");

    // Click company row -> opens Waterfall in Right Panel
    fireEvent.click(within(extractNode as HTMLElement).getByRole("button", { name: /RWE AG/ }));
    expect(await screen.findByRole("tabpanel", { name: "Waterfall" })).toBeTruthy();

    // Click stage header -> opens Stage details in Right Panel
    fireEvent.click(within(findNode as HTMLElement).getByRole("button", { name: /Find/ }));
    expect(await screen.findByRole("tabpanel", { name: "Stage" })).toBeTruthy();
    // ... and carries the run-level stage waterfall plus the completed list with the Review link
    const wf = await screen.findByTestId("glasbox-waterfall");
    expect(wf.querySelectorAll("li")).toHaveLength(5);
    expect(within(wf).getByText(/1 failed/)).toBeTruthy();
    expect(within(wf).getByText(/1 active/)).toBeTruthy();
    expect(screen.getByRole("link", { name: /Open completed in Review/ }).getAttribute("href")).toBe("#/argus/review/run-1");

    // Engine stream is visible and collapsible
    const stream = screen.getByRole("region", { name: "Engine stream" });
    const streamBtn = within(stream).getByRole("button", { name: /Engine stream/ });
    expect(streamBtn.getAttribute("aria-expanded")).toBe("true");
    fireEvent.click(streamBtn);
    expect(streamBtn.getAttribute("aria-expanded")).toBe("false");

    // Restart button appears because a stage failed
    fireEvent.click(screen.getAllByRole("button", { name: "Restart run" })[0]);
    await waitFor(() => expect(resumeSpy).toHaveBeenCalledWith("run-1"));

    // Toggle to Matrix table and exercise status filters + inline Retry
    fireEvent.click(screen.getByRole("button", { name: "Matrix" }));
    const matrix = screen.getByTestId("glasbox-matrix");
    expect(within(matrix).getByText("Siemens Energy")).toBeTruthy();
    expect(within(matrix).getByText("RWE AG")).toBeTruthy();
    expect(within(matrix).getByText("Ørsted")).toBeTruthy();

    fireEvent.click(within(matrix).getByRole("button", { name: /^Failed/ }));
    expect(within(matrix).getByText("E.ON SE")).toBeTruthy();
    expect(within(matrix).queryByText("Ørsted")).toBeNull();
    fireEvent.click(within(matrix).getByRole("button", { name: "Retry" }));
    await waitFor(() => expect(resumeSpy).toHaveBeenCalledTimes(2));

    fireEvent.click(within(matrix).getByRole("button", { name: /^Done/ }));
    expect(within(matrix).getByText("Ørsted")).toBeTruthy();
    fireEvent.click(within(matrix).getByRole("button", { name: /^Running/ }));
    expect(within(matrix).getByText("RWE AG")).toBeTruthy();
  });

  it("says how many companies a stopped run has not read", async () => {
    vi.spyOn(api, "listRuns").mockResolvedValue({ runs: [{ run_id: "run-1", run_type: "extraction", status: "cancelled", created_at: "2026-12-16T10:00:00Z", updated_at: "2026-12-16T10:05:00Z" }] } as never);
    vi.spyOn(api, "getRunProgress").mockResolvedValue({ companies: [SAMPLE_COMPANIES[0], SAMPLE_COMPANIES[3]] } as never);
    wrap(<ArgusGlasbox runId="run-1" />);
    expect(await screen.findByText("· 1 not read")).toBeTruthy();
    expect(screen.getByText("· 1 done")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Continue to review" }).getAttribute("href")).toBe("#/argus/review/run-1"); // once the run does not work any more
  });

  it("stops a running run, and says so until the run has ended", async () => {
    const run = { run_id: "run-1", run_type: "extraction", status: "running", created_at: "2026-12-16T10:00:00Z", updated_at: "2026-12-16T10:05:00Z" };
    const list = vi.spyOn(api, "listRuns").mockResolvedValue({ runs: [run] } as never);
    vi.spyOn(api, "getRunProgress").mockResolvedValue({ companies: SAMPLE_COMPANIES } as never);
    const cancel = vi.spyOn(api, "cancelRun").mockRejectedValueOnce(new Error("no connection")).mockResolvedValue({} as never);
    wrap(<ArgusGlasbox runId="run-1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Stop run" }));
    expect((await screen.findByRole("alert")).textContent).toContain("could not be stopped: no connection");
    list.mockResolvedValue({ runs: [{ ...run, cancel_requested: true }] } as never);
    fireEvent.click(screen.getByRole("button", { name: "Stop run" }));
    await waitFor(() => expect(cancel).toHaveBeenCalledTimes(2));
    const stop = screen.getByRole("button", { name: "Stop run" }) as HTMLButtonElement;
    await waitFor(() => expect(stop.getAttribute("aria-busy")).toBe("true"));
    expect(stop.disabled).toBe(true);
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("does not read a running run again by itself after its first read failed; Try again does", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    vi.spyOn(api, "listRuns").mockResolvedValue({ runs: [{ run_id: "run-1", run_type: "extraction", status: "running", created_at: "2026-12-16T10:00:00Z", updated_at: "2026-12-16T10:05:00Z" }] } as never);
    const read = vi.spyOn(api, "getRunProgress").mockRejectedValueOnce(new Error("500: The store is down")).mockResolvedValue({ companies: SAMPLE_COMPANIES } as never);
    wrap(<ArgusGlasbox runId="run-1" />);
    const again = await screen.findByRole("button", { name: "Try again" });
    await act(() => vi.advanceTimersByTimeAsync(20_000));
    expect(read).toHaveBeenCalledOnce();
    fireEvent.click(again);
    expect(await screen.findByText("· 1 done")).toBeTruthy();
    await act(() => vi.advanceTimersByTimeAsync(20_000));
    expect(read.mock.calls.length).toBeGreaterThan(2); // it reads on its interval again
  });

  it("keeps Restart run working until the worker has taken the run, then offers Stop run", async () => {
    const run = { run_id: "run-1", run_type: "extraction", status: "cancelled", created_at: "2026-12-16T10:00:00Z", updated_at: "2026-12-16T10:05:00Z" };
    const list = vi.spyOn(api, "listRuns").mockResolvedValue({ runs: [run] } as never);
    vi.spyOn(api, "getRunProgress").mockResolvedValue({ companies: [] } as never);
    vi.spyOn(api, "resumeRun").mockResolvedValue({} as never);
    wrap(<ArgusGlasbox runId="run-1" />);
    fireEvent.click((await screen.findAllByRole("button", { name: "Restart run" }))[0]);
    await waitFor(() => expect(list).toHaveBeenCalledTimes(2));
    expect(screen.getAllByRole("button", { name: "Restart run", busy: true }).length).toBeGreaterThan(0);
    list.mockResolvedValue({ runs: [{ ...run, status: "running", updated_at: "2026-12-16T10:06:00Z" }] } as never);
    expect(await screen.findByRole("button", { name: "Stop run" }, { timeout: 3000 })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Restart run" })).toBeNull();
  });
});
