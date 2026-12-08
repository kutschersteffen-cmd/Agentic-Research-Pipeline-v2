// R&D Lab stepper, slice 3 (spec rd-lab-stepper): the Overview's Themes in progress and its universe line. AC-54..56 (rows), AC-58, AC-62.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { api } from "../src/api/client";
import { createQueryClient } from "../src/lib/queryClient";
import { themesInProgress } from "../src/lib/themesInProgress";
import { WorkspacePage } from "../src/pages/WorkspacePage";
import type { Dossier, Taxonomy } from "../src/types";

const typed = vi.hoisted(() => ({ GET: vi.fn() }));
vi.mock("../src/api/typedClient", () => ({
  typedApi: typed,
  unwrap: (r: { data?: unknown; error?: { detail?: string } }) => {
    if (r.error) throw new Error(r.error.detail);
    return r.data;
  },
}));

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  typed.GET.mockReset();
});

const tax = (taxonomy_id: string, name: string, status: "draft" | "ratified", activities = 1) =>
  ({ taxonomy_id, name, version: 1, status, ratified_by: status === "ratified" ? "a" : null, ratified_at: status === "ratified" ? "2026-12-01T10:00:00Z" : null, theme: { activities: Array.from({ length: activities }, (_, i) => ({ activity_id: `a${i}` })) } }) as unknown as Taxonomy;
const dossier = (dossier_id: string, name: string, taxonomy_id: string) =>
  ({ dossier_id, name, taxonomy_id, status: "active", steps: [{ title: "Spot", state: "done", detail: "" }, { title: "Define", state: "waiting", detail: "ratify v1" }] }) as unknown as Dossier;

describe("themesInProgress", () => {
  it("lists taxonomies by name when no dossier exists (AC-54)", () => {
    const rows = themesInProgress([], [tax("e", "Electrolyser makers", "ratified"), tax("f", "Electrification value chain", "ratified")], {});
    expect(rows).toEqual([
      { name: "Electrification value chain", href: "#/taxonomy/theme/f", step: "2 · Define theme · Schema", waitingOn: "v1 · …" },
      { name: "Electrolyser makers", href: "#/taxonomy/theme/e", step: "2 · Define theme · Schema", waitingOn: "v1 · …" },
    ]);
  });
  it("puts dossiers first and leaves out a taxonomy a dossier links to (AC-55)", () => {
    const rows = themesInProgress([dossier("d1", "Hydrogen", "x")], [tax("x", "X", "ratified"), tax("y", "Y", "draft", 2)], {});
    expect(rows.map((r) => [r.name, r.href])).toEqual([["Hydrogen", "#/themes/d1"], ["Y", "#/taxonomy/theme/y"]]);
    expect(rows[0]).toMatchObject({ step: "Define", waitingOn: "you · ratify v1" });
    expect(rows[1]).toMatchObject({ step: "2 · Define theme · Graph", waitingOn: "No graph yet" });
  });
  it("shows a draft's open proposals from its graph", () => {
    const graph = { nodes: [{ status: "approved" }, { status: "proposed" }], edges: [] };
    expect(themesInProgress([], [tax("y", "Y", "draft", 2)], { y: graph })[0]).toMatchObject({ step: "2 · Define theme · Graph", waitingOn: "2 nodes · 1 open" });
  });
  it("is empty without themes (AC-56)", () => expect(themesInProgress([], [], {})).toEqual([]));
});

function stub(over: { dossiers?: Dossier[]; taxonomies?: Taxonomy[]; runs?: unknown[] } = {}) {
  const dossiers = over.dossiers ?? [];
  vi.spyOn(api, "listRuns").mockResolvedValue({ runs: over.runs ?? [] } as never);
  vi.spyOn(api, "listReviewItems").mockResolvedValue({ items: [] } as never);
  vi.spyOn(api, "listDrafts").mockResolvedValue({ drafts: [] } as never);
  vi.spyOn(api, "listFeeds").mockResolvedValue({ feeds: [] } as never);
  vi.spyOn(api, "lastMonthlyRun").mockResolvedValue(null as never);
  vi.spyOn(api, "listAgentSkills").mockResolvedValue([]);
  vi.spyOn(api, "listDossiers").mockResolvedValue({ items: dossiers.map((d) => ({ dossier_id: d.dossier_id, status: d.status })) } as never);
  vi.spyOn(api, "getDossier").mockImplementation((id: string) => Promise.resolve(dossiers.find((d) => d.dossier_id === id)!));
  vi.spyOn(api, "listTaxonomies").mockResolvedValue({ taxonomies: over.taxonomies ?? [] });
  typed.GET.mockResolvedValue({ error: { detail: "no graph" } });
}
const renderOverview = () => render(<QueryClientProvider client={createQueryClient()}><WorkspacePage id="rdLab" canAsk={false} /></QueryClientProvider>);

describe("R&D Lab Overview", () => {
  it("says so when there are no themes, and shows no universe line without a finished theme run (AC-58, AC-62)", async () => {
    stub();
    renderOverview();
    expect(await screen.findByText("No themes in progress. Start one with New theme, or promote a Theme Radar candidate.")).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Open the review" })).toBeNull();
    expect(screen.getByRole("heading", { name: "Build a thematic universe" })).toBeTruthy();
    expect(screen.queryByText("Research a theme")).toBeNull();
  });

  it("lists themes in a table with the new-theme link, and the universe line of the last finished run", async () => {
    stub({
      dossiers: [dossier("d1", "Hydrogen", "x")],
      taxonomies: [tax("x", "X", "ratified"), tax("y", "Y", "draft", 2)],
      runs: [{ run_id: "t1", run_type: "theme", status: "completed", created_at: "2026-11-29T10:00:00Z", params: {} }],
    });
    vi.spyOn(api, "getThemeResults").mockResolvedValue({ results: [{ company_id: "a", verdict: "include", flagged_for_review: false }, { company_id: "b", verdict: "exclude", flagged_for_review: false }] });
    renderOverview();
    const section = (await screen.findByRole("heading", { name: "Themes in progress" })).closest("section")!;
    const table = await within(section).findByRole("table");
    expect(within(table).getAllByRole("columnheader").map((h) => h.textContent)).toEqual(["Theme", "Step", "Waiting on"]);
    expect(within(table).getAllByRole("row").slice(1).map((r) => within(r).getAllByRole("cell")[0].textContent)).toEqual(["Hydrogen", "Y"]);
    expect(within(section).getByRole("link", { name: "New theme →" }).getAttribute("href")).toBe("#/taxonomy/new");
    expect(await screen.findByText(/2 screened · 1 exposed · 1 excluded · 0 uncertain/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Open the review" }).getAttribute("href")).toBe("#/review/theme/t1");
    // Only the draft's graph is fetched; a ratified taxonomy's row does not depend on it.
    expect(typed.GET.mock.calls.map((c) => c[1].params.path.taxonomy_id)).toEqual(["y"]);
  });
});
