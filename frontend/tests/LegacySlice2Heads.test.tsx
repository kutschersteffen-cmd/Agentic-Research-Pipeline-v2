// legacy-screens-linear slice 2: StewardIQ and report screens start with the shared head (spec rows AC-1..3, AC-11).
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { createQueryClient } from "../src/lib/queryClient";
import { api } from "../src/api/client";
import * as reviewer from "../src/lib/reviewer";
import { ReportBuilder } from "../src/pages/ReportBuilder";
import { RfpAnswers } from "../src/pages/RfpAnswers";
import { CompaniesCovered } from "../src/features/stewardiq/desk/SettingsPage";

const show = () => render(<QueryClientProvider client={createQueryClient()}><CompaniesCovered /></QueryClientProvider>);

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("Companies covered (Settings, tab Data)", () => {
  function setup(source: "sample" | "portfolio", name = "Tester") {
    vi.spyOn(reviewer, "useMe").mockReturnValue({ user_id: "t", name, role: "approver" });
    let info = { source, issuers: 12, set_by: "Ana" };
    vi.spyOn(api, "getHouseUniverse").mockImplementation(async () => info as never);
    return vi.spyOn(api, "setHouseUniverse").mockImplementation(async (b) => {
      info = { ...info, source: b.source };
      return info as never;
    });
  }

  it("shows the covered-companies buttons and the count under them", async () => {
    setup("sample");
    show();
    const pressed = await screen.findByRole("button", { name: "Synthetic sample" });
    expect(pressed.getAttribute("aria-pressed")).toBe("true");
    expect(screen.getByText(/12 companies · set by Ana/)).toBeTruthy();
  });

  it("switches the universe once and shows the new choice", async () => {
    const put = setup("sample");
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Portfolio holdings" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Portfolio holdings" }).getAttribute("aria-pressed")).toBe("true"));
    expect(put).toHaveBeenCalledTimes(1);
    expect(put).toHaveBeenCalledWith({ source: "portfolio" });
  });

  it("asks for a name when none is set, and reports a failed load", async () => {
    setup("sample", " ");
    show();
    expect(await screen.findByText(/enter your name under Account on the left rail/)).toBeTruthy();
    cleanup();
    vi.spyOn(api, "getHouseUniverse").mockRejectedValue(new Error("no universe"));
    show();
    expect((await screen.findByRole("alert")).textContent).toContain("no universe");
  });
});

describe("RFP detail head", () => {
  const project = { id: 1, investor: "Nordic Pension Fund", due_date: null, filename: "rfp_in.xlsx", run_status: "done", not_located: 0, question_count: 0, approved_count: 0, questions: [] };

  // research-workbench slice 8: the Agent page carries the head (the investor); the page opens with the file line.
  it("has no head of its own and the file line first", async () => {
    vi.spyOn(reviewer, "useMe").mockReturnValue({ user_id: "t", name: "T", role: "approver" });
    vi.spyOn(api, "getRfpProject").mockResolvedValue(project as never);
    const { container } = render(<RfpAnswers projectId={1} onOpen={() => undefined} onSelection={() => undefined} />);
    expect(screen.getByText("Loading the questionnaire…")).toBeTruthy();
    await waitFor(() => expect(container.querySelector(".rfp-bar")?.textContent).toContain("rfp_in.xlsx"));
    expect(screen.queryByRole("heading", { level: 1 })).toBeNull();
    expect(container.querySelector("p.scr-lead")).toBeNull();
  });
});

describe("Presentations & Reports head", () => {
  // research-workbench slice 8: the Agent page carries the head ("Presentation builder", see ResearchWorkbenchSlice8.test.tsx).
  it("has no head of its own, and lists the previous reports", async () => {
    vi.spyOn(api, "listReportTemplates").mockResolvedValue({ templates: [] } as never);
    vi.spyOn(api, "listReports").mockResolvedValue({ reports: [] } as never);
    render(<ReportBuilder onOpen={() => undefined} onSelection={() => undefined} />);
    expect(screen.queryByRole("heading", { level: 1 })).toBeNull();
    await waitFor(() => expect(api.listReports).toHaveBeenCalled());
  });
});
