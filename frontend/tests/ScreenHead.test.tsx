// Spec transition-intel-linear, item 1: the head with the way back, and the loading and error states that keep it.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { createQueryClient } from "../src/lib/queryClient";
import { ScreenHead } from "../src/components/ScreenHead";
import { TransitionBarrierAssessment } from "../src/pages/TransitionBarrierAssessment";

const renderMatrixPage = () => render(<QueryClientProvider client={createQueryClient()}><MemoryRouter><TransitionBarrierAssessment /></MemoryRouter></QueryClientProvider>);

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("ScreenHead", () => {
  it("holds the title, nothing else; the id, the lead and the control come under the bar", () => {
    const { container } = render(<ScreenHead title="Page" id="PWR" lead="What it is for" aside={<button>Go</button>} />);
    const bar = container.querySelector(".page-bar")!;
    expect([...bar.children].map((e) => e.textContent)).toEqual(["Page"]);
    expect(screen.getByRole("button", { name: "Go" }).closest(".page-sub")).not.toBeNull();
    expect(screen.queryByRole("navigation")).toBeNull();
    expect(bar.nextElementSibling?.textContent).toBe("PWR");
    expect(screen.getByText("What it is for").closest(".page-bar")).toBeNull();
  });
});

describe("Barriers keeps its head while loading and on error", () => {
  const pending = () => vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>(() => {})));
  const failing = () =>
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ detail: "boom" }), { status: 500, headers: { "Content-Type": "application/json" } })));

  it("matrix page: loading", () => {
    pending();
    renderMatrixPage();
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Transition Barriers");
    expect(screen.getByRole("status").textContent).toBe("Loading…");
  });

  it("matrix page: error", async () => {
    failing();
    renderMatrixPage();
    expect((await screen.findByRole("alert")).textContent).toContain("boom");
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Transition Barriers");
  });

  it("cell page: loading", () => {
    pending();
    render(<TransitionBarrierAssessment params={["cell", "PWR-T1", "European Union"]} />);
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("PWR-T1, European Union");
    expect(within(screen.getByRole("navigation", { name: "Breadcrumb" })).getByRole("link", { name: "Transition Barriers" }).getAttribute("href")).toBe("#/transitionBarrier");
    expect(screen.queryByText(/Back to/)).toBeNull();
    expect(screen.getByRole("heading", { level: 1 }).closest(".page-bar")?.textContent).toBe("Transition BarriersPWR-T1, European Union");
  });

  it("cell page: error", async () => {
    failing();
    render(<TransitionBarrierAssessment params={["cell", "PWR-T1", "European Union"]} />);
    await screen.findByRole("alert");
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("PWR-T1, European Union");
  });
});
