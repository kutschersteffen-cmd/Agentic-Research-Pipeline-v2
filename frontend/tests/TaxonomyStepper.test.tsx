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
const renderStepper = (step?: string) => render(<QueryClientProvider client={createQueryClient()}><TaxonomyStepper taxonomyId="tax_s" step={step} onUseInTheme={onUse} /></QueryClientProvider>);

beforeEach(() => {
  HTMLDialogElement.prototype.showModal ??= function (this: HTMLDialogElement) { this.setAttribute("open", ""); };
  HTMLDialogElement.prototype.close ??= function (this: HTMLDialogElement) { this.removeAttribute("open"); };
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
  it("AC-11, AC-12, AC-15 (slice 6): a draft opens on Activities with its value chain, and the page has no tab strip", async () => {
    versions = [tax(1, "draft")];
    graph = () => json(GRAPH);
    renderStepper();
    expect((await screen.findByRole("heading", { level: 1 })).textContent).toBe("Stepper test");
    expect(await screen.findByRole("heading", { level: 2, name: "Value chain" })).toBeTruthy();
    expect(await screen.findByText("Open full graph")).toBeTruthy();
    expect(screen.queryByRole("tablist", { name: "Steps" })).toBeNull();
  });

  it("AC-13: while proposals are open the ratify button is disabled and says why", async () => {
    versions = [tax(1, "draft")];
    graph = () => json(GRAPH);
    renderStepper("ratify");
    expect((await screen.findByRole("button", { name: "Ratify version 1…" }) as HTMLButtonElement).disabled).toBe(true); // also while the graph loads
    expect(await screen.findByText("Decide the 1 open graph proposals first.")).toBeTruthy();
  });

  it("AC-16, AC-17: an unknown step acts as the current one; schema before ratifying says what it waits for", async () => {
    versions = [tax(1, "draft")];
    const view = renderStepper("bogus");
expect(await screen.findByRole("heading", { level: 2, name: "Value chain" })).toBeTruthy();
    view.unmount();
    renderStepper("schema");
    expect(await screen.findByText("The schema is generated from a ratified version. Ratify in Check and send first.")).toBeTruthy();
  });

  it("AC-22, AC-28: a ratified version without a graph says so and offers the way on", async () => {
    versions = [tax(1, "ratified")];
    renderStepper("graph");
    expect(await screen.findByText("Version 1 is ratified without a graph. Start version 2 in step 1 to add one.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Start the graph" })).toBeNull();
    expect(document.querySelector(".page-bar h1")!.textContent).toBe(document.querySelector(".page-bar")!.firstElementChild!.textContent); // the title comes first, no breadcrumb
    expect(screen.getAllByText("v1 · ratified").length).toBeGreaterThan(0);
    fireEvent.click(screen.getByRole("link", { name: "Next: Match companies →" }));
    expect(onUse).toHaveBeenCalledWith("tax_s");
  });

  it("AC-29: a newer draft shows both pills and keeps the schema step on the ratified version", async () => {
    versions = [tax(2, "draft"), tax(1, "ratified")];
    vi.spyOn(api, "getTaxonomySchema").mockResolvedValue({ schema_id: "s", version: 1, release_flag: false, fields: [] } as never);
    renderStepper();
    expect((await screen.findAllByText("v2 · draft")).length).toBeGreaterThan(0);
    expect(screen.getAllByText("v1 · ratified").length).toBeGreaterThan(0);
  });

  it("step 1 saves a new version, maps standards and reports a failure", async () => {
    versions = [tax(1, "draft")];
    const save = vi.spyOn(api, "newTaxonomyVersion").mockResolvedValue({} as never);
    const map = vi.spyOn(api, "mapStandards").mockResolvedValueOnce({ ...tax(2, "draft") } as never).mockRejectedValueOnce(new Error("409: boom"));
    renderStepper("activities");
    fireEvent.click(await screen.findByRole("button", { name: "Save as new version" }));
    await waitFor(() => expect(save).toHaveBeenCalledWith("tax_s", expect.objectContaining({ source_notes: "Manual edit." })));
    fireEvent.click(screen.getByLabelText(/sample input-output model/));
    fireEvent.click(screen.getByRole("button", { name: "Map to NACE / NAICS / SIC / GICS" }));
    expect(await screen.findByText("Standards mapped and saved as v2.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Map to NACE / NAICS / SIC / GICS" }));
    expect((await screen.findByRole("alert")).textContent).toBe("boom");
    expect(map).toHaveBeenCalledTimes(2);
    expect(within(screen.getByRole("list", { name: "Versions" })).getByText("v1 · draft")).toBeTruthy();
  });

  it("AC-23: a ratified latest version offers to start the next one", async () => {
    versions = [tax(1, "ratified")];
    renderStepper("activities");
    expect(await screen.findByRole("button", { name: "Start version 2" })).toBeTruthy();
  });

  it("AC-18, AC-19: ratifying asks for confirmation, calls the API and refreshes; a refusal is shown", async () => {
    setMe({ user_id: "u", name: "approver1", role: "approver" });
    versions = [tax(1, "draft")];
    const ratify = vi.spyOn(api, "ratifyTaxonomy").mockRejectedValueOnce(new Error("409: 1 graph proposals are still open")).mockImplementationOnce(async () => {
      versions = [tax(1, "ratified")];
      return {} as never;
    });
    renderStepper("ratify");
    const ask = async () => {
      const open = await screen.findByRole("button", { name: "Ratify version 1…" });
      await waitFor(() => expect((open as HTMLButtonElement).disabled).toBe(false)); // not while the graph loads
      fireEvent.click(open);
      fireEvent.click(await screen.findByRole("button", { name: "Ratify version 1" }));
    };
    await ask();
    expect((await screen.findByRole("alert")).textContent).toBe("1 graph proposals are still open");
    await ask();
    await waitFor(() => expect(screen.getAllByText("Ratified by approver1 on 2026-12-01")).toHaveLength(1));
    expect(ratify).toHaveBeenCalledWith("tax_s", { version: 1 });
    expect(screen.queryByRole("button", { name: "Ratify version 1…" })).toBeNull();
  });

  it("AC-20: the schema step shows the line of the ratified version", async () => {
    versions = [tax(1, "ratified")];
    vi.spyOn(api, "getTaxonomySchema").mockResolvedValue({ schema_id: "s", version: 1, release_flag: false, fields: [] } as never);
    renderStepper("schema");
    expect(await screen.findByText("Schema: Not released")).toBeTruthy();
  });
  it("slice 6: Describe shows the theme's own fields, and Material topics says none exist yet", async () => {
    versions = [tax(1, "draft", { source_notes: "From the catalog.", derivation_method: "llm_draft" })];
    const view = renderStepper("describe");
    expect(await screen.findByText("From the catalog.")).toBeTruthy();
    expect(screen.getByText("llm draft")).toBeTruthy();
    view.unmount();
    renderStepper("topics");
    expect(await screen.findByText("No material topics defined yet.")).toBeTruthy();
  });

  it("slice 6: a row selects an activity and Descope marks it out of scope", async () => {
    versions = [tax(1, "draft")];
    graph = () => json(GRAPH);
    renderStepper("activities");
    const row = (await screen.findByText("Stack making", { selector: "td, td *" })).closest("tr")!;
    fireEvent.click(row);
    await waitFor(() => expect(row.getAttribute("data-selected")).toBe("true"));
    fireEvent.click(within(row).getByRole("button", { name: /Descope/ }));
    expect(await screen.findByText("Out of scope", { selector: "td *, td" })).toBeTruthy();
    fireEvent.click(within(row).getByRole("button", { name: /Restore/ }));
    await waitFor(() => expect(within(row).queryByText("Out of scope")).toBeNull());
  });
});
