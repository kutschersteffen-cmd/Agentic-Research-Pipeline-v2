import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../src/api/client";
import { Outputs } from "../src/pages/Outputs";
import { ReportBuilder } from "../src/pages/ReportBuilder";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const output = (kind: string, id: string, name: string) => ({ kind, id, name, version: null, as_of: null, status: "saved", by: null, used_by: [] });

describe("21 Dec review, slice R6", () => {
  it("Outputs links name the item that was clicked (S6-06, S8-04)", async () => {
    vi.spyOn(api, "listOutputs").mockResolvedValue({ outputs: [output("run", "run_1", "A run"), output("taxonomy", "tax_1", "A theme")] } as never);
    render(<Outputs />);
    expect((await screen.findByRole("link", { name: "A run" })).getAttribute("href")).toBe("#/argus/runs?run=run_1");
    expect(screen.getByRole("link", { name: "A theme" }).getAttribute("href")).toBe("#/taxonomy/theme/tax_1");
  });

  it("a template is offered for the house deck only, and only then sent (S6-03)", async () => {
    const style = { template_id: "t1", source_filename: "bank.pptx", layouts: ["a"], major_font: "Arial", minor_font: null };
    vi.spyOn(api, "listReportTemplates").mockResolvedValue({ templates: [style] } as never);
    vi.spyOn(api, "listReports").mockResolvedValue({ reports: [] } as never);
    const create = vi.spyOn(api, "createReport").mockResolvedValue({ report_id: "r1", output_format: "pptx" } as never);
    vi.spyOn(api, "getReportPlan").mockResolvedValue(null as never);
    const { container } = render(<ReportBuilder onOpen={() => undefined} onSelection={() => undefined} />);
    await waitFor(() => expect(api.listReports).toHaveBeenCalled());
    expect(container.querySelector('input[type="file"][accept=".pptx"]')).toBeNull();
    expect(screen.getByText(/A template applies to the House deck format only/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Output format"), { target: { value: "house_deck" } });
    expect(container.querySelector('input[type="file"][accept=".pptx"]')).not.toBeNull();
    fireEvent.change(screen.getByLabelText("Template"), { target: { value: "t1" } });
    expect(screen.getByText(/Using "bank.pptx"/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Output format"), { target: { value: "pptx" } });
    fireEvent.change(screen.getByPlaceholderText("Electrification Thematic Review"), { target: { value: "T" } });
    fireEvent.change(screen.getByPlaceholderText(/Paste analysis/), { target: { value: "N" } });
    fireEvent.click(screen.getByRole("button", { name: /Draft content plan/ }));
    await waitFor(() => expect(create).toHaveBeenCalled());
    expect((create.mock.calls[0][0] as { template_id: string | null }).template_id).toBeNull();
  });
});
