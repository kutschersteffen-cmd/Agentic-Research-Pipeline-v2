// Spec new-screens, slice 9: the thematic universes page has a link on Engagements and its own title with Engagements above it.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { createQueryClient } from "../src/lib/queryClient";
import { Engagements } from "../src/features/stewardiq/engagements/Engagements";
import { paletteItems } from "../src/lib/commandPalette";
import { ScreenTitleContext } from "../src/lib/screenTitle";

const show = (sub?: string) => render(<QueryClientProvider client={createQueryClient()}><MemoryRouter><Engagements sub={sub} /></MemoryRouter></QueryClientProvider>);

beforeEach(() => {
  vi.stubGlobal("fetch", vi.fn(async (url: string) => new Response(JSON.stringify(String(url).includes("programmes") ? { programmes: [] } : { engagements: [] }), { status: 200, headers: { "content-type": "application/json" } })));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("thematic universes", () => {
  it("has a link on the Engagements list, next to its other action", async () => {
    show();
    expect((await screen.findByRole("link", { name: "Thematic universes" })).getAttribute("href")).toBe("#/engagements/universes");
  });
  it("is titled Thematic universes, with Engagements above it", async () => {
    show("universes");
    expect((await screen.findByRole("heading", { level: 1, name: "Thematic universes" })).textContent).toBe("Thematic universes");
    expect(within(screen.getByRole("navigation", { name: "Breadcrumb" })).getByRole("link", { name: "Engagements" }).getAttribute("href")).toBe("#/engagements");
  });
  it("names the browser tab Thematic universes", async () => {
    const reported: (string | null)[] = [];
    render(<ScreenTitleContext.Provider value={(t) => reported.push(t)}><QueryClientProvider client={createQueryClient()}><MemoryRouter><Engagements sub="universes" /></MemoryRouter></QueryClientProvider></ScreenTitleContext.Provider>);
    await screen.findByRole("heading", { level: 1, name: "Thematic universes" });
    expect(reported).toContain("Thematic universes");
  });
  it("stands in the command palette", () => {
    expect(paletteItems([], []).find((i) => i.label === "Thematic universes")?.href).toBe("#/engagements/universes");
  });
});
