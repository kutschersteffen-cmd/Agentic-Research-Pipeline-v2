// legacy-screens-linear slice 2: StewardIQ and report screens start with the shared head (spec rows AC-1..3, AC-11, AC-13, AC-50).
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { api } from "../src/api/client";
import * as reviewer from "../src/lib/reviewer";
import { ReportBuilder } from "../src/pages/ReportBuilder";
import { RfpAnswers } from "../src/pages/RfpAnswers";
import { StewardWorkflow } from "../src/pages/StewardWorkflow";

vi.mock("../src/pages/steward/workbench", () => ({ WorkbenchStudio: () => <p>workbench stub</p> }));
vi.mock("../src/pages/steward/drafting", () => ({ DraftingStudio: () => <p>drafting stub</p> }));
vi.mock("../src/features/stewardiq/reporting/StewardReporting", () => ({ StewardReporting: () => <p>reporting stub</p> }));

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const crumbs = () => within(screen.getByRole("navigation", { name: "Breadcrumb" })).getAllByRole("listitem").map((li) => li.textContent);

describe("StewardWorkflow head", () => {
  function setup(source: "sample" | "portfolio", name = "Tester") {
    vi.spyOn(reviewer, "useMe").mockReturnValue({ user_id: "t", name, role: "approver" });
    let info = { source, issuers: 12, set_by: "Ana" };
    vi.spyOn(api, "getHouseUniverse").mockImplementation(async () => info as never);
    return vi.spyOn(api, "setHouseUniverse").mockImplementation(async (b) => {
      info = { ...info, source: b.source };
      return info as never;
    });
  }

  it("shows the tab's title with crumbs, the lead, the covered-companies buttons in the head and the count under it", async () => {
    setup("sample");
    const { container } = render(<StewardWorkflow initialTab="drafting" />);
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Drafting");
    expect(crumbs()).toEqual(["StewardIQ", "Drafting"]);
    expect(container.querySelector("p.scr-lead")?.textContent).toMatch(/^Prioritise companies for engagement/);
    const pressed = await screen.findByRole("button", { name: "Synthetic sample" });
    expect(container.querySelector(".scr-aside")?.contains(pressed)).toBe(true);
    expect(pressed.getAttribute("aria-pressed")).toBe("true");
    expect(screen.getByText(/12 companies · set by Ana/)).toBeTruthy();
  });

  it("switches the universe once and shows the new choice", async () => {
    const put = setup("sample");
    render(<StewardWorkflow />);
    fireEvent.click(await screen.findByRole("button", { name: "Portfolio holdings" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Portfolio holdings" }).getAttribute("aria-pressed")).toBe("true"));
    expect(put).toHaveBeenCalledTimes(1);
    expect(put).toHaveBeenCalledWith({ source: "portfolio" });
  });

  it("asks for a name when none is set, and reports a failed load", async () => {
    setup("sample", " ");
    render(<StewardWorkflow />);
    expect(await screen.findByText(/enter your name at the bottom of the sidebar/)).toBeTruthy();
    cleanup();
    vi.spyOn(api, "getHouseUniverse").mockRejectedValue(new Error("no universe"));
    render(<StewardWorkflow />);
    expect((await screen.findByRole("alert")).textContent).toBe("no universe");
  });
});

describe("RFP detail head", () => {
  const project = { id: 1, investor: "Nordic Pension Fund", due_date: null, filename: "rfp_in.xlsx", run_status: "done", not_located: 0, question_count: 0, approved_count: 0, questions: [] };

  it("has the investor as title, a breadcrumb to the list instead of a back link, and the file line under the head", async () => {
    vi.spyOn(reviewer, "useMe").mockReturnValue({ user_id: "t", name: "T", role: "approver" });
    vi.spyOn(api, "getRfpProject").mockResolvedValue(project as never);
    const { container } = render(<RfpAnswers projectId={1} onOpen={() => undefined} />);
    expect(screen.getByText("Loading…")).toBeTruthy();
    await screen.findByRole("heading", { level: 1, name: "Nordic Pension Fund" });
    expect(crumbs()).toEqual(["StewardIQ", "RFP Answers", "Nordic Pension Fund"]);
    expect(container.querySelector('nav a[href="#/rfp"]')?.textContent).toBe("RFP Answers");
    expect(screen.queryByText(/All RFPs/)).toBeNull();
    expect(container.querySelector("p.scr-lead")).toBeNull();
    expect(container.querySelector("p.help-text")?.textContent).toContain("rfp_in.xlsx");
  });
});

describe("Presentations & Reports head", () => {
  it("starts with Home / Presentations & Reports and the lead", async () => {
    vi.spyOn(api, "listReportTemplates").mockResolvedValue({ templates: [] } as never);
    vi.spyOn(api, "listReports").mockResolvedValue({ reports: [] } as never);
    const { container } = render(<ReportBuilder />);
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Presentations & Reports");
    expect(crumbs()).toEqual(["Home", "Presentations & Reports"]);
    expect(container.querySelector("p.scr-lead")?.textContent).toMatch(/^Draft a report plan/);
    await waitFor(() => expect(api.listReports).toHaveBeenCalled());
  });
});
