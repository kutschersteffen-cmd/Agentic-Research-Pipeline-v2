// Theme Builder quick fixes (spec thematic-universe-quick-fixes): the page as rendered.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { api } from "../src/api/client";
import { ThemeBuilder } from "../src/pages/ThemeBuilder";
import type { CompanyMatch, ThemeLayers } from "../src/types";

function match(name: string, exposure: CompanyMatch["exposure_estimate"], confidence: number): CompanyMatch {
  return {
    company_id: name, name, activity_id: "a1", activity_name: "Grid", verdict: "include",
    exposure_estimate: exposure, confidence, adjudicator_rationale: "", citations: [],
    flagged_for_review: false, generated_at: "2026-01-01T00:00:00Z",
  };
}

const layers = {
  run_id: "r1", as_of: "2026-01-01", decay: 0.5, weights: { w1: 0.5, w2: 0.3, w3: 0.2 },
  rows: [{ issuer_key: "k1", name: "Alpha", rank: 1, l1: 0.1234, l2: null, score: 0.5, status: "ok", l2_via: [] }],
} as unknown as ThemeLayers;

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("ThemeBuilder quick fixes", () => {
  it("starts empty with a Theme picker and keeps Load off until a theme is chosen", () => {
    vi.spyOn(api, "listTaxonomies").mockResolvedValue({ taxonomies: [] } as never);
    render(<ThemeBuilder />);
    expect(screen.getByRole("combobox", { name: "Theme" })).toBeTruthy();
    expect((screen.getByRole("button", { name: "Load" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("enables Load once a theme is picked", async () => {
    vi.spyOn(api, "listTaxonomies").mockResolvedValue({ taxonomies: [] } as never);
    vi.spyOn(api, "listOutputs").mockResolvedValue({ outputs: [{ id: "t1", name: "Hydrogen", version: 1, status: "ratified" }, { id: "t2", name: "Batteries", version: 2, status: "ratified" }] } as never);
    render(<ThemeBuilder />);
    const picker = await screen.findByRole("combobox", { name: "Theme" });
    await waitFor(() => expect(within(picker).getAllByRole("option").length).toBeGreaterThan(1));
    fireEvent.change(picker, { target: { value: "t2" } });
    expect((screen.getByRole("button", { name: "Load" }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("sorts by strongest exposure first, then confidence, then name, with readable labels and percent layers", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("{}", { status: 200, headers: { "Content-Type": "application/json" } })));
    vi.spyOn(api, "listTaxonomies").mockResolvedValue({ taxonomies: [] } as never);
    vi.spyOn(api, "getThemeLayers").mockResolvedValue(layers);
    vi.spyOn(api, "getThemeResults").mockResolvedValue({
      results: [match("Minor Co", "minor", 0.9), match("Beta", "pure_play", 0.6), match("Alpha", "pure_play", 0.6), match("Top", "pure_play", 0.8)],
    } as never);
    render(<ThemeBuilder initialRunId="r1" />);
    const sort = (await screen.findByRole("combobox", { name: "Sort results" })) as HTMLSelectElement;
    expect(sort.value).toBe("exposure_desc");
    const table = sort.closest("section")!.querySelector("tbody")!;
    const names = [...table.querySelectorAll(":scope > tr")].map((tr) => tr.querySelector("td")!.textContent!.trim());
    expect(names).toEqual(["Top", "Alpha", "Beta", "Minor Co"]);
    expect(within(table).getAllByText("Pure play")).toHaveLength(3);
    expect(await screen.findByText("12.3%")).toBeTruthy();
  });
});
