// Demo polish (design review, 2026-11-29): Theme Builder step numbers.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { api } from "../src/api/client";
import { ThemeBuilder } from "../src/pages/ThemeBuilder";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("demo polish", () => {
  it("numbers the Theme Builder steps without a gap before activities exist", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("{}", { status: 200, headers: { "Content-Type": "application/json" } })));
    vi.spyOn(api, "listTaxonomies").mockResolvedValue({ taxonomies: [] } as never);
    vi.spyOn(api, "getThemeResults").mockResolvedValue({ results: [] } as never);
    render(<ThemeBuilder initialRunId="r1" />);
    expect(screen.getByRole("heading", { name: "2. Choose the company universe" })).toBeTruthy();
    expect(await screen.findByRole("heading", { name: "3. Run progress" })).toBeTruthy();
  });
});
