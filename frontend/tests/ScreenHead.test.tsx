// Spec transition-intel-linear, item 1: the head with breadcrumb, and the loading and error states that keep it.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { createQueryClient } from "../src/lib/queryClient";
import { ScreenHead } from "../src/components/ScreenHead";
import { TransitionBarrierAssessment } from "../src/pages/TransitionBarrierAssessment";

const renderMatrixPage = () => render(<QueryClientProvider client={createQueryClient()}><MemoryRouter><TransitionBarrierAssessment /></MemoryRouter></QueryClientProvider>);
const crumbText = () => screen.getByRole("navigation", { name: "Breadcrumb" }).textContent;

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("ScreenHead", () => {
  it("links every crumb with an href, keeps a crumb without one as text, and marks the last as the page", () => {
    render(<ScreenHead crumbs={[["Group"], ["Page"]]} title="Page" />);
    const nav = screen.getByRole("navigation", { name: "Breadcrumb" });
    expect(nav.querySelectorAll("a")).toHaveLength(1);
    expect(screen.getByRole("link", { name: "Design Studio" }).getAttribute("href")).toBe("#/transitionIntel");
    expect(screen.getByText("Group").tagName).toBe("SPAN");
    expect(screen.getByText("Group").getAttribute("aria-current")).toBeNull();
    expect(nav.querySelector('[aria-current="page"]')?.textContent).toBe("Page");
  });
});

describe("Barriers keeps its head while loading and on error", () => {
  const pending = () => vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>(() => {})));
  const failing = () =>
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ detail: "boom" }), { status: 500, headers: { "Content-Type": "application/json" } })));

  it("matrix page: loading", () => {
    pending();
    renderMatrixPage();
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Barriers");
    expect(screen.getByRole("status").textContent).toBe("Loading…");
  });

  it("matrix page: error", async () => {
    failing();
    renderMatrixPage();
    await screen.findByRole("alert");
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Barriers");
    expect(crumbText()).toContain("Barriers");
  });

  it("cell page: loading", () => {
    pending();
    render(<TransitionBarrierAssessment params={["cell", "PWR-T1", "European Union"]} />);
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("PWR-T1 — European Union");
    expect(screen.getByRole("link", { name: "Barriers" }).getAttribute("href")).toBe("#/transitionBarrier");
  });

  it("cell page: error", async () => {
    failing();
    render(<TransitionBarrierAssessment params={["cell", "PWR-T1", "European Union"]} />);
    await screen.findByRole("alert");
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("PWR-T1 — European Union");
  });
});
