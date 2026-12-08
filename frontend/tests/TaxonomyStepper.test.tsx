// spec rd-lab-stepper, slice 1: the theme stepper page (AC-11 to AC-19, AC-22, AC-28, AC-29) against a stubbed API.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { api } from "../src/api/client";
import { setMe } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import { TaxonomyStepper } from "../src/pages/TaxonomyStepper";
import type { Taxonomy } from "../src/types";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const tax = (version: number, status: "draft" | "ratified", extra = {}) =>
  ({
    taxonomy_id: "tax_s", name: "Stepper test", version, status, derivation_method: "manual", source_notes: "",
    ratified_by: status === "ratified" ? "approver1" : null, ratified_at: status === "ratified" ? "2026-12-01T10:00:00Z" : null,
    theme: { name: "Stepper test", description: "", activities: [{ activity_id: "a1", name: "Stack making", in_scope_description: "In scope", out_of_scope_description: "", seed_keywords: ["stack"] }] },
    ...extra,
  }) as unknown as Taxonomy;
const item = (status: string) => ({ status, node_id: "n", name: "N", kind: "Theme", sources: [], definition: "", synonyms: [], industry_codes: [] });
const GRAPH = { taxonomy_id: "tax_s", version: 1, taxonomy_status: "draft", nodes: [item("approved"), item("proposed")], edges: [], entries: [] };

let versions: Taxonomy[];
let graph: (() => Response) | null;
const onUse = vi.fn();
const tabs = () => within(screen.getByRole("tablist", { name: "Steps" })).getAllByRole("tab");
const renderStepper = (step?: string) => render(<QueryClientProvider client={createQueryClient()}><TaxonomyStepper taxonomyId="tax_s" step={step} onUseInTheme={onUse} /></QueryClientProvider>);

beforeEach(() => {
  vi.stubGlobal("matchMedia", (q: string) => ({ matches: false, media: q, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
  vi.spyOn(api, "listTaxonomyVersions").mockImplementation(async () => ({ versions }) as never);
  vi.spyOn(api, "getTaxonomySchema").mockRejectedValue(new Error("404: no schema"));
  graph = () => json({ detail: "no graph" }, 404);
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (input: RequestInfo | URL) => {
    const url = new URL(typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url, "http://localhost");
    if (url.pathname === "/api/theme-graph/tax_s/1" && graph) return graph();
    return json({ detail: "not found" }, 404);
  }));
  window.location.hash = "#/taxonomy/theme/tax_s";
});
afterEach(() => {
  cleanup();
  setMe(null);
  onUse.mockReset();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("the theme stepper", () => {
  it("AC-11, AC-12, AC-15: a draft with an open proposal starts on the graph step, and only that tab is in the tab order", async () => {
    versions = [tax(1, "draft")];
    graph = () => json(GRAPH);
    renderStepper();
    expect((await screen.findByRole("heading", { level: 1 })).textContent).toBe("Stepper test");
    await waitFor(() => expect(within(tabs()[1]).getByText("2 nodes · 1 open")).toBeTruthy());
    expect(screen.getByRole("tablist", { name: "Steps" })).toBeTruthy();
    expect(tabs().map((t) => t.getAttribute("data-state"))).toEqual(["done", "open", "locked", "locked"]);
    expect(tabs().map((t) => t.getAttribute("aria-selected"))).toEqual(["false", "true", "false", "false"]);
    expect(tabs().map((t) => t.getAttribute("tabindex"))).toEqual(["-1", "0", "-1", "-1"]);
  });

  it("AC-13: while proposals are open the ratify button is disabled and says why", async () => {
    versions = [tax(1, "draft")];
    graph = () => json(GRAPH);
    renderStepper("ratify");
    expect((await screen.findByRole("button", { name: "Ratify version 1…" }) as HTMLButtonElement).disabled).toBe(true); // also while the graph loads
    expect(await screen.findByText("Decide the 1 open graph proposals first.")).toBeTruthy();
  });

  it("AC-14: arrow keys, Home and End move between the tabs and wrap", async () => {
    versions = [tax(1, "draft")];
    graph = () => json(GRAPH);
    renderStepper("graph");
    await screen.findByRole("tabpanel");
    const press = (key: string) => { fireEvent.keyDown(document.activeElement ?? tabs()[1], { key }); return window.location.hash; };
    tabs()[1].focus();
    expect(press("ArrowRight")).toBe("#/taxonomy/theme/tax_s/ratify");
    expect(press("End")).toBe("#/taxonomy/theme/tax_s/schema");
    expect(press("ArrowRight")).toBe("#/taxonomy/theme/tax_s/activities");
    expect(press("Home")).toBe("#/taxonomy/theme/tax_s/activities");
    expect(press("ArrowLeft")).toBe("#/taxonomy/theme/tax_s/schema");
  });

  it("AC-16, AC-17: an unknown step acts as the current one; schema before ratifying says what it waits for", async () => {
    versions = [tax(1, "draft")];
    const view = renderStepper("bogus");
    await screen.findByRole("tabpanel");
    expect(tabs()[1].getAttribute("aria-selected")).toBe("true");
    view.unmount();
    renderStepper("schema");
    expect(await screen.findByText("The schema is generated from a ratified version. Ratify in step 3 first.")).toBeTruthy();
  });

  it("AC-22, AC-28: a ratified version without a graph says so and offers the way on", async () => {
    versions = [tax(1, "ratified")];
    renderStepper("graph");
    expect(await screen.findByText("Version 1 is ratified without a graph. Start version 2 in step 1 to add one.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Start the graph" })).toBeNull();
    expect(screen.getByRole("link", { name: "Define theme" }).getAttribute("href")).toBe("#/taxonomy");
    expect(screen.getByText("v1 · ratified")).toBeTruthy();
    fireEvent.click(screen.getByRole("link", { name: "Next: Theme Builder →" }));
    expect(onUse).toHaveBeenCalledWith("tax_s");
  });

  it("AC-29: a newer draft shows both pills and keeps the schema step on the ratified version", async () => {
    versions = [tax(2, "draft"), tax(1, "ratified")];
    vi.spyOn(api, "getTaxonomySchema").mockResolvedValue({ schema_id: "s", version: 1, release_flag: false, fields: [] } as never);
    renderStepper();
    expect(await screen.findByText("v2 · draft")).toBeTruthy();
    expect(screen.getByText("v1 · ratified")).toBeTruthy();
    await waitFor(() => expect(within(tabs()[3]).getByText("v1 · Not released")).toBeTruthy());
  });
});
