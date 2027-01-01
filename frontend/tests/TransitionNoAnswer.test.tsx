// Spec six-severe-ux-findings, slice 4: the Transition Barriers benchmark form says so when its save gets no answer (AC-68).
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { createQueryClient } from "../src/lib/queryClient";
import { SectorWorkbench } from "../src/pages/transition/ProposeChange";

const PATHWAY = { sector: "Steel", low_carbon_capex_pct: 12, rd_tests: [], redlines: [], delivery_kpis: [], scenario_prices: [], status: "bundled", proposed: null };

vi.mock("../src/lib/transitionWorkbench", async (importOriginal) => {
  const real = await importOriginal<typeof import("../src/lib/transitionWorkbench")>();
  return { ...real, useCanRatify: () => false, workbench: { ...real.workbench, pathways: async () => [PATHWAY], proposePathway: () => new Promise(() => {}) } };
});
vi.mock("../src/pages/transition/ResearchPane", () => ({ ResearchPane: () => null }));
vi.mock("../src/pages/transition/DocViewer", () => ({ useSourceViewer: () => () => {} }));

afterEach(() => { cleanup(); vi.useRealTimers(); });

describe("Transition Barriers benchmark form", () => {
  it("shows the text of slice 4 with its own link after 30 seconds, and keeps its text", async () => {
    render(<QueryClientProvider client={createQueryClient()}><MemoryRouter><SectorWorkbench sector="Steel" /></MemoryRouter></QueryClientProvider>);
    const field = await screen.findByLabelText(/Low-carbon capex benchmark/);
    fireEvent.change(field, { target: { value: "15" } });
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: /Save as proposal/ })); });
    await act(async () => { await vi.advanceTimersByTimeAsync(29_000); });
    expect(screen.queryByText(/No answer yet/)).toBeNull();
    await act(async () => { await vi.advanceTimersByTimeAsync(1_000); });
    expect(screen.getByRole("alert").textContent).toContain("No answer yet. It may have been saved. Your text is still here.");
    expect(screen.getByRole("link", { name: "See the list" }).getAttribute("href")).toBe("#/transitionBarrier");
    expect((field as HTMLInputElement).value).toBe("15");
  });
});
