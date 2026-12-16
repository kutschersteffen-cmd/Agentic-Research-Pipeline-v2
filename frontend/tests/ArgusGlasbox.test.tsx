// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ArgusGlasbox, classifyCompanies } from "../src/pages/ArgusGlasbox";
import { api } from "../src/api/client";
import type { CompanyProgress, StageStatus } from "../src/lib/runTrace";

afterEach(() => {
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

const wrap = (ui: React.ReactElement) =>
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider>);

describe("ArgusGlasbox", () => {
  it("classifies companies into Waiting, active/failed pipeline stages, and Done", () => {
    const b = classifyCompanies(SAMPLE_COMPANIES);
    expect(b.waiting.map((c) => c.company_id)).toEqual(["c-wait"]);
    expect(b.byStage.extract.map((c) => c.company_id)).toEqual(["c-extract"]);
    expect(b.byStage.find.map((c) => c.company_id)).toEqual(["c-fail"]);
    expect(b.done.map((c) => c.company_id)).toEqual(["c-done"]);
  });

  it("renders the 3-panel flow chart with glowing active stage, toggles to Kanban, and restarts failed runs", async () => {
    vi.spyOn(api, "listRuns").mockResolvedValue({
      runs: [{ run_id: "run-1", run_type: "extraction", status: "running", label: "EU Utilities 2026", created_at: "2026-12-16T10:00:00Z", updated_at: "2026-12-16T10:05:00Z" }],
    } as never);
    vi.spyOn(api, "getRunProgress").mockResolvedValue({ companies: SAMPLE_COMPANIES } as never);
    const resumeSpy = vi.spyOn(api, "resumeRun").mockResolvedValue({} as never);

    wrap(<ArgusGlasbox runId="run-1" />);

    const waiting = await screen.findByRole("region", { name: "Waiting companies" });
    expect(await within(waiting).findByText("Siemens Energy")).toBeTruthy();

    const flow = screen.getByTestId("glasbox-flow");
    const extractNode = flow.querySelector('[data-stage="extract"]')!;
    expect(extractNode.getAttribute("data-state")).toBe("active");
    expect(within(extractNode as HTMLElement).getByText("RWE AG")).toBeTruthy();
    expect(within(extractNode as HTMLElement).getByText("6/16 fields")).toBeTruthy();

    const findNode = flow.querySelector('[data-stage="find"]')!;
    expect(findNode.getAttribute("data-state")).toBe("failed");

    const done = screen.getByRole("region", { name: "Completed companies" });
    expect(within(done).getByText("Ørsted")).toBeTruthy();

    // Restart button appears because a stage failed
    fireEvent.click(screen.getByRole("button", { name: "Restart run" }));
    await waitFor(() => expect(resumeSpy).toHaveBeenCalledWith("run-1"));

    // Toggle to Kanban board
    fireEvent.click(screen.getByRole("button", { name: "Kanban" }));
    const kanban = screen.getByTestId("glasbox-kanban");
    expect(within(kanban).getByText("Siemens Energy")).toBeTruthy();
    expect(within(kanban).getByText("RWE AG")).toBeTruthy();
    expect(within(kanban).getByText("Ørsted")).toBeTruthy();
  });
});
