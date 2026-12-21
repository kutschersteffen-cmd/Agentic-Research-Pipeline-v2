import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../src/api/client";
import { createQueryClient } from "../src/lib/queryClient";
import { BarrierCellDetail } from "../src/pages/BarrierCellDetail";
import type { BarrierCell } from "../src/types";

// Deriving a cell is a job (spec job-engine-completion slice 3): the page shows a working state, polls the run, and reads the cell again.
const cell = (result: unknown): BarrierCell => ({
  code: "STL-R1", region: "European Union", sector: "Steel", category: "Regulation", criterion: "Carbon price",
  rating: "H", confidence: "medium", evidence: "e", source: "s", flags: [], history: [], status: "ratified",
  latest_result: result, refresh_enabled: true,
} as unknown as BarrierCell);

beforeEach(() => {
  vi.useFakeTimers();
  vi.spyOn(api, "getBarrierCriterionDetail").mockResolvedValue({ criterion: { code: "STL-R1", facts: [], primary_sources: [] } } as never);
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
});

const tick = (ms: number) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });
const open = () => render(
  <QueryClientProvider client={createQueryClient()}><MemoryRouter><BarrierCellDetail code="STL-R1" region="European Union" /></MemoryRouter></QueryClientProvider>,
);

describe("the cell page derives through a job", () => {
  it("shows a working state with the button off, then the finished line and the cell read again", async () => {
    const getCell = vi.spyOn(api, "getBarrierCell").mockResolvedValueOnce(cell(null)).mockResolvedValue(cell({ run_id: "R1", rating: "H", confidence: "high", rule_book_version: 1, missing_facts: [], open_params: [], notes: [], levels: {}, values: [] }));
    vi.spyOn(api, "deriveBarrierCells").mockResolvedValue({ run_id: "R1" } as never);
    vi.spyOn(api, "getRun").mockResolvedValueOnce({ status: "running" } as never).mockResolvedValue({ status: "completed" } as never);
    open();
    await tick(0);
    fireEvent.click(screen.getByRole("button", { name: "Derive this cell" }));
    await tick(0);
    expect(screen.getByRole("status").textContent).toContain("Deriving this cell…");
    expect((screen.getByRole("button", { name: "Derive this cell" }) as HTMLButtonElement).disabled).toBe(true);
    expect(getCell).toHaveBeenCalledTimes(1);
    await tick(2100);
    await tick(2100);
    expect(screen.getByRole("status").textContent).toContain("finished");
    expect(getCell).toHaveBeenCalledTimes(2);
  });

  it("says why when the run failed", async () => {
    vi.spyOn(api, "getBarrierCell").mockResolvedValue(cell(null));
    vi.spyOn(api, "deriveBarrierCells").mockResolvedValue({ run_id: "R1" } as never);
    vi.spyOn(api, "getRun").mockResolvedValue({ status: "failed", error: "interrupted" } as never);
    open();
    await tick(0);
    fireEvent.click(screen.getByRole("button", { name: "Derive this cell" }));
    await tick(0);
    await tick(0);
    expect(screen.getByRole("alert").textContent).toBe("Derivation failed: interrupted");
  });
});
