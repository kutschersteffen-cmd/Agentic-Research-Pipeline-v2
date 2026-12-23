// The extraction runs behind `#/argus/docs` are listed with a date that reads as on every other page: "1 Dec 2026".
import { QueryClientProvider } from "@tanstack/react-query";
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { api } from "../src/api/client";
import { createQueryClient } from "../src/lib/queryClient";
import { DataLibrary } from "../src/pages/DataLibrary";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

it("Documents: a run is listed with its date", async () => {
  vi.spyOn(api, "listRuns").mockResolvedValue({ runs: [{ run_id: "extraction_1", created_at: "2026-12-01T12:00:00Z", completed_count: 1, company_count: 2 }] } as never);
  render(<DataLibrary />);
  expect((await screen.findByRole("option", { name: /extraction_1/ })).textContent).toMatch(/^extraction_1 — 1 Dec 2026, \d\d:\d\d \(1\/2 companies\)$/);
});

it("Documents: a company by its stored name, else its id made readable", async () => {
  const doc = { doc_type: null, title: "t", char_len: 10, parser_version: "docling=2.1.0", created_at: "2026-12-01T12:00:00Z" };
  vi.spyOn(api, "listCachedDocuments").mockResolvedValue({ total: 2, documents: [{ ...doc, id: 1, company_id: "EOAN" }, { ...doc, id: 2, company_id: "quest_one" }] } as never);
  vi.spyOn(api, "listKnownCompanies").mockResolvedValue({ companies: [{ company_id: "EOAN", name: "E.ON SE", ticker: "EOAN" }] } as never);
  render(<QueryClientProvider client={createQueryClient()}><DataLibrary initialTab="parsed" /></QueryClientProvider>);
  expect((await screen.findByText("E.ON SE")).getAttribute("title")).toBe("EOAN");
  expect(screen.getByText("Quest One")).toBeTruthy();
});
