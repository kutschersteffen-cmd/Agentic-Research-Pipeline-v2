// @vitest-environment jsdom
import { QueryClientProvider } from "@tanstack/react-query";
import type { ComponentProps } from "react";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { CompanyPicker } from "../src/components/CompanyPicker";
import { createQueryClient } from "../src/lib/queryClient";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("a company whose name starts with what is typed comes before one that only contains it", async () => {
  const held = ["Norwegian Cruise Line", "Ørsted", "RWE AG"].map((name) => ({ id: name, name, sector: null, country: null }));
  vi.stubGlobal("fetch", vi.fn(async (input: Request | string) => {
    const url = typeof input === "string" ? input : input.url;
    return new Response(JSON.stringify(url.includes("held-companies") ? held : url.includes("company-lists") ? [] : { outputs: [] }), { headers: { "Content-Type": "application/json" } });
  }));
  render(<QueryClientProvider client={createQueryClient()}><CompanyPicker {...({ busy: false, added: new Set() } as unknown as ComponentProps<typeof CompanyPicker>)} /></QueryClientProvider>);
  await screen.findByRole("checkbox", { name: /RWE AG/ });
  fireEvent.change(screen.getByPlaceholderText("Company, sector or country"), { target: { value: "rwe" } });
  const names = screen.getAllByRole("checkbox").map((b) => b.closest("li, label")?.textContent ?? "").filter((n) => /RWE|Norwegian/.test(n));
  expect(names.map((n) => n.trim().slice(0, 9))).toEqual(["RWE AG", "Norwegian"]);
});
