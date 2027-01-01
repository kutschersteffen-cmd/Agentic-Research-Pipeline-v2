// The documents of an extraction: one table, each company with its files and a way to add more, one company or many at once.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { api } from "../src/api/client";
import { ArgusDocuments } from "../src/pages/ArgusDocuments";
import type { ArgusFlow } from "../src/types";

const file = (key: string, company_id: string, filename: string, state: "kept" | "removed" | null = null) => ({
  key, company_id, company_name: company_id, doc_type: "10-K", filename, source: "upload", year: 2025, passes: true, check: "ok", state, duplicate_of: null,
});
const flow = {
  flow_id: "f1",
  source: "upload",
  reporting_year: 2025,
  discovery: null,
  companies: [{ company_id: "a", name: "Alpha AG" }, { company_id: "b", name: "Beta plc" }, { company_id: "c", name: "Gamma SA" }],
  files: [file("k1", "a", "alpha-2025.pdf"), file("k2", "c", "gamma-old.pdf", "removed")],
} as unknown as ArgusFlow;

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const pdf = (name: string) => new File(["%PDF-1.4"], name, { type: "application/pdf" });
function mount(over: Partial<ArgusFlow> = {}, busy = false) {
  vi.spyOn(api, "flowAssist").mockResolvedValue({ issues: 0, message: "", actions: [] } as never);
  const upload = vi.spyOn(api, "uploadFlowDocument").mockResolvedValue(flow);
  const act = vi.fn((fn: () => Promise<unknown>) => void fn().catch(() => {}));
  render(<ArgusDocuments flow={{ ...flow, ...over }} busy={busy} act={act} refresh={() => {}} />);
  return { upload, act };
}
const group = (company: string) => within(screen.getByRole("rowgroup", { name: `Documents of ${company}` }));

describe("the documents of the confirmed companies", () => {
  it("lists every company with its files, says who has none, and offers another document", () => {
    mount();
    expect(screen.getAllByRole("table")).toHaveLength(1);
    expect(group("Alpha AG").getByText("alpha-2025.pdf")).toBeTruthy();
    expect(group("Alpha AG").getByRole("button", { name: "Add another document for Alpha AG" })).toBeTruthy();
    expect(group("Beta plc").getByText("No document yet")).toBeTruthy();
    expect(group("Beta plc").getByRole("button", { name: "Add a document for Beta plc" })).toBeTruthy();
    expect(group("Gamma SA").getByText("No document yet")).toBeTruthy(); // its only file was removed
    expect(screen.getByLabelText("Documents of this run").textContent).toContain("2 companies without a file");
    expect(screen.queryByRole("link", { name: /Research Desk/ })).toBeNull();
  });

  it("shows the year the API expects while nobody has set one", () => {
    mount({ reporting_year: null, expected_year: 2031 });
    expect(screen.getByLabelText<HTMLInputElement>("Reporting year").value).toBe("2031");
  });

  it("shows what a filing register said below the company, with a link where it lists the report", () => {
    const note = (company_id: string, state: string, message: string, link: string | null = null, doc_type = "10-K") => ({ company_id, register: "fr", state, doc_type, message, link });
    mount({
      register_notes: [
        note("a", "loaded", "French register (AMF): annual report filed 2026-03-17."),
        note("b", "listed", "French register (AMF) lists “Rapport 2025”, filed 2026-03-17, but the download failed (404). Open it there and add the file by hand.", "https://files.example/r.zip"),
        note("c", "none", "Brazilian register (CVM): no sustainability report filed in the last 18 months.", null, "sustainability_report"),
      ],
    } as unknown as Partial<ArgusFlow>);
    expect(group("Alpha AG").queryByText(/French register/)).toBeNull(); // a loaded report needs no note
    expect(group("Beta plc").getByText(/lists “Rapport 2025”/)).toBeTruthy();
    expect(group("Beta plc").getByRole("link", { name: "Open in the register" }).getAttribute("href")).toBe("https://files.example/r.zip");
    expect(group("Gamma SA").queryByText(/sustainability report/)).toBeNull();
  });

  it("uploads several files for one company with the chosen type", async () => {
    const { upload, act } = mount();
    const input = screen.getByLabelText("Beta plc", { exact: true }) as HTMLInputElement;
    const click = vi.spyOn(input, "click");
    fireEvent.click(screen.getByRole("button", { name: "Add a document for Beta plc" }));
    expect(click).toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText("Type"), { target: { value: "sustainability_report" } });
    fireEvent.change(input, { target: { files: [pdf("one.pdf"), pdf("two.pdf")] } });
    expect(act).toHaveBeenCalledTimes(1);
    await waitFor(() => expect(upload).toHaveBeenCalledTimes(2));
    expect(upload.mock.calls.map(([id, company, type, f]) => [id, company, type, f.name])).toEqual([
      ["f1", "b", "sustainability_report", "one.pdf"], ["f1", "b", "sustainability_report", "two.pdf"],
    ]);
  });

  it("disables the buttons while busy, and a dropped file waits for nothing", () => {
    const { upload } = mount({}, true);
    expect((screen.getByRole("button", { name: "Add a document for Beta plc" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.drop(screen.getByRole("rowgroup", { name: "Documents of Beta plc" }), { dataTransfer: { files: [pdf("beta.pdf")] } });
    expect(upload).not.toHaveBeenCalled();
  });

  it("many files at once: each goes to the company its name says, the rest wait for a choice, other formats are refused", async () => {
    const { upload } = mount();
    fireEvent.change(screen.getByLabelText("Documents for many companies"), {
      target: { files: [pdf("Beta-sustainability-report-2025.pdf"), pdf("report.pdf"), new File(["x"], "photo.png")] },
    });
    await waitFor(() => expect(upload).toHaveBeenCalledTimes(1));
    expect(upload.mock.calls[0].slice(0, 3)).toEqual(["f1", "b", "sustainability_report"]);
    expect(screen.getByText(/Not added, only PDF, HTML, TXT and XLSX can be read: photo\.png/)).toBeTruthy();
    const waiting = within(screen.getByRole("rowgroup", { name: "Documents without a company" }));
    expect((waiting.getByRole("button", { name: "Add documents" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(waiting.getByLabelText("Company of report.pdf"), { target: { value: "c" } });
    fireEvent.click(waiting.getByRole("button", { name: "Add 1 document" }));
    await waitFor(() => expect(upload).toHaveBeenCalledTimes(2));
    expect(upload.mock.calls[1].slice(0, 3)).toEqual(["f1", "c", "10-K"]);
    await waitFor(() => expect(screen.queryByRole("rowgroup", { name: "Documents without a company" })).toBeNull());
  });

  it("the drop area is a marked card, shows that it takes the dragged files, and sends them to the company in the name", async () => {
    const { upload } = mount();
    const area = screen.getByText("Drop many documents here at once").closest<HTMLElement>(".argus-drop")!;
    expect(area.dataset.box).toBe("card");
    expect(area.dataset.dropActive).toBeUndefined();
    fireEvent.dragOver(area);
    expect(area.dataset.dropActive).toBe("true");
    fireEvent.drop(area, { dataTransfer: { files: [pdf("Beta-report-2025.pdf")] } });
    expect(area.dataset.dropActive).toBeUndefined();
    await waitFor(() => expect(upload.mock.calls.map((c) => c[1])).toEqual(["b"]));
  });

  it("a file that fails stays listed with the reason, and the others are still added", async () => {
    const { upload } = mount();
    upload.mockRejectedValueOnce(new Error("422: This PDF cannot be read."));
    fireEvent.change(screen.getByLabelText("Beta plc", { exact: true }), { target: { files: [pdf("bad.pdf"), pdf("good.pdf")] } });
    await waitFor(() => expect(upload).toHaveBeenCalledTimes(2));
    const waiting = within(await screen.findByRole("rowgroup", { name: "Documents without a company" }));
    expect(waiting.getByText(/This PDF cannot be read/)).toBeTruthy();
    expect((waiting.getByLabelText("Company of bad.pdf") as HTMLSelectElement).value).toBe("b");
    expect(waiting.queryByText("good.pdf")).toBeNull();
    fireEvent.click(waiting.getByRole("button", { name: "Leave out bad.pdf" }));
    expect(screen.queryByText("bad.pdf")).toBeNull();
  });
});
