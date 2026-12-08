// Schema Workbench, slice 6: `Preview hits` in the field editor and the terms it sends (AC-102, AC-113).
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render as plainRender, screen, waitFor } from "@testing-library/react";
import type { ReactElement } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../src/api/client";
import { PreviewHitsButton } from "../src/features/data_hub/definitions/PreviewHitsButton";
import { searchTerms, termKey } from "../src/features/data_hub/definitions/schemaEdit";
import type { FieldDefinition } from "../src/types";

const render = (ui: ReactElement) => plainRender(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider>);
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

const co = (name: string) => ({ company_id: `id-${name}`, name, sector: "Energy", doc_types: ["10-K"] });
const hits = { chunks: 2, companies_with_hits: 1, companies_without_hits: ["id-u1"], samples: [{ company_id: "id-e1", doc_id: "d1", page: 3, text: "A PEM stack here" }] };

describe("Preview hits", () => {
  it("sends the terms and doc types for the proposed sample and shows the counts, the companies without hits and the samples (AC-102)", async () => {
    vi.spyOn(api, "trialSample").mockResolvedValue({ companies: [co("e1"), co("u1")] });
    const preview = vi.spyOn(api, "previewHits").mockResolvedValue(hits);
    render(<PreviewHitsButton schemaId="sch_a" version={2} keywords={["PEM stack"]} docTypes={["10-K"]} />);
    await waitFor(() => expect((screen.getByRole("button", { name: "Preview hits" }) as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(screen.getByRole("button", { name: "Preview hits" }));
    expect(await screen.findByText("2 passages in 1 of 2 companies")).toBeTruthy();
    expect(preview).toHaveBeenCalledWith(["PEM stack"], ["id-e1", "id-u1"], ["10-K"]);
    expect(screen.getByText("Without hits: u1")).toBeTruthy();
    expect(screen.getByText(/A PEM stack here/)).toBeTruthy();
  });

  it("is disabled when no company is indexed, and for a draft that is not saved (AC-113)", async () => {
    vi.spyOn(api, "trialSample").mockResolvedValue({ companies: [] });
    render(<PreviewHitsButton schemaId="sch_a" version={1} keywords={["x"]} docTypes={[]} />);
    expect(await screen.findByText("No indexed companies to preview.")).toBeTruthy();
    expect((screen.getByRole("button", { name: "Preview hits" }) as HTMLButtonElement).disabled).toBe(true);
    cleanup();
    render(<PreviewHitsButton schemaId="sch_a" version={undefined} keywords={["x"]} docTypes={[]} />);
    expect(screen.getByText("Save this draft as a version to preview hits.")).toBeTruthy();
  });

  it("shows the server's message when the terms have no searchable word", async () => {
    vi.spyOn(api, "trialSample").mockResolvedValue({ companies: [co("e1")] });
    vi.spyOn(api, "previewHits").mockRejectedValue(new Error("400: Give at least one search term."));
    render(<PreviewHitsButton schemaId="sch_a" version={1} keywords={["the"]} docTypes={[]} />);
    await waitFor(() => expect((screen.getByRole("button", { name: "Preview hits" }) as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(screen.getByRole("button", { name: "Preview hits" }));
    expect(await screen.findByRole("alert")).toBeTruthy();
  });
});

describe("Preview hits, edge cases", () => {
  it("drops the old result after an error and when the terms change", async () => {
    vi.spyOn(api, "trialSample").mockResolvedValue({ companies: [co("e1")] });
    const preview = vi.spyOn(api, "previewHits").mockResolvedValueOnce(hits).mockRejectedValueOnce(new Error("500: boom"));
    const view = render(<PreviewHitsButton schemaId="sch_a" version={1} keywords={["PEM stack"]} docTypes={[]} />);
    await waitFor(() => expect((screen.getByRole("button", { name: "Preview hits" }) as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(screen.getByRole("button", { name: "Preview hits" }));
    await screen.findByText("2 passages in 1 of 1 companies");
    view.rerender(<QueryClientProvider client={new QueryClient()}><PreviewHitsButton schemaId="sch_a" version={1} keywords={["PEM"]} docTypes={[]} /></QueryClientProvider>);
    expect(screen.queryByText(/passages in/)).toBeNull();
    expect(preview).toHaveBeenCalledTimes(1);
    cleanup();
    render(<PreviewHitsButton schemaId="sch_a" version={1} keywords={["PEM stack"]} docTypes={[]} />);
    await waitFor(() => expect((screen.getByRole("button", { name: "Preview hits" }) as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(screen.getByRole("button", { name: "Preview hits" }));
    await screen.findByRole("alert");
    expect(screen.queryByText(/passages in/)).toBeNull();
  });

  it("is disabled without search terms, and sends the first 40 of more with a note", async () => {
    vi.spyOn(api, "trialSample").mockResolvedValue({ companies: [co("e1")] });
    const preview = vi.spyOn(api, "previewHits").mockResolvedValue(hits);
    render(<PreviewHitsButton schemaId="sch_a" version={1} keywords={[]} docTypes={[]} />);
    expect(await screen.findByText("Add a search term to preview hits.")).toBeTruthy();
    expect((screen.getByRole("button", { name: "Preview hits" }) as HTMLButtonElement).disabled).toBe(true);
    cleanup();
    const many = Array.from({ length: 45 }, (_, i) => `term${i}`);
    render(<PreviewHitsButton schemaId="sch_a" version={1} keywords={many} docTypes={[]} />);
    expect(screen.getByText("Previewing the first 40 of 45 search terms.")).toBeTruthy();
    await waitFor(() => expect((screen.getByRole("button", { name: "Preview hits" }) as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(screen.getByRole("button", { name: "Preview hits" }));
    await waitFor(() => expect(preview).toHaveBeenCalledWith(many.slice(0, 40), ["id-e1"], []));
  });
});

describe("searchTerms", () => {
  it("joins seed and graph keywords once and leaves out the graph terms the editor struck", () => {
    const field = { field_id: "f1", seed_keywords: ["PEM stack", "electrolyser"], graph_keywords: ["electrolyser", "membrane"] } as FieldDefinition;
    expect(searchTerms(field, new Set())).toEqual(["PEM stack", "electrolyser", "membrane"]);
    expect(searchTerms(field, new Set([termKey("f1", "membrane"), termKey("f2", "PEM stack")]))).toEqual(["PEM stack", "electrolyser"]);
  });
});
