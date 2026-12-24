// `Use in RFP Q&A` on the company page (spec rfp-live-figures, slice 4): a released case study becomes the draft of an open question.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { api } from "../src/api/client";
import { createQueryClient } from "../src/lib/queryClient";
import * as companyApi from "../src/features/data_hub/companies/api";
import { UseInRfp } from "../src/features/data_hub/companies/UseInRfp";

const study = (issue_id: string, extra = {}) => ({ issue_id, title: `Alpha Steel AG, Climate ${issue_id}`, slot: "named", released_at: "2026-10-01", content_sha256: `sha-${issue_id}`, text: `Alpha Steel AG, Climate ${issue_id}, 2025 to 2026\n\nReason: No target.`, ...extra });
const summary = (id: number, investor: string, decided = 0) => ({ id, investor, due_date: null, filename: "x.xlsx", run_status: "done", not_located: 0, question_count: 3, approved_count: decided, decided_count: decided });
const question = (id: number, extra = {}) => ({ id, question: `Question ${id}?`, answer: "", status: "no source", flags: [], sources: [], ...extra });
const rfp = (id: number, investor: string, questions: object[]) => ({ ...summary(id, investor), questions });
const close = vi.fn();
const renderPanel = () => render(<QueryClientProvider client={createQueryClient()}><UseInRfp companyId="c-alpha" onCancel={close} /></QueryClientProvider>);

beforeEach(() => {
  vi.spyOn(companyApi, "rfpCaseStudies").mockResolvedValue({ released: [study("iss1")], engagements: [{ company_id: "alpha", issue_id: "iss1", theme: "Climate" }] } as never);
  vi.spyOn(api, "listRfpProjects").mockResolvedValue([summary(5, "Old Fund"), summary(7, "Nordic Fund"), summary(6, "Done Fund", 3)] as never);
  vi.spyOn(api, "getRfpProject").mockImplementation(async (id: number) => (id === 7
    ? rfp(7, "Nordic Fund", [question(1, { status: "approved" }), question(2, { answer: "Our old words.", status: "drafted" }), question(3)])
    : rfp(5, "Old Fund", [question(9)])) as never);
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); close.mockClear(); });

describe("the panel behind Use in RFP Q&A", () => {
  it("says so, with a link per engagement, when no case study of the company is released (AC-59)", async () => {
    vi.spyOn(companyApi, "rfpCaseStudies").mockResolvedValue({ released: [], engagements: [{ company_id: "alpha", issue_id: "iss1", theme: "Climate" }, { company_id: "alpha", issue_id: "iss2", theme: "Pay" }] } as never);
    renderPanel();
    expect(await screen.findByText("No case study of this company is released yet.")).toBeTruthy();
    expect(screen.getAllByRole("link").map((a) => a.getAttribute("href"))).toEqual(["#/stewardiq/reports/case-studies/alpha/iss1", "#/stewardiq/reports/case-studies/alpha/iss2"]);
  });

  it("says so when no RFP has an open question (AC-60)", async () => {
    vi.spyOn(api, "listRfpProjects").mockResolvedValue([summary(6, "Done Fund", 3)] as never);
    renderPanel();
    expect(await screen.findByText("No RFP has an open question.")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Open the RFPs" }).getAttribute("href")).toBe("#/agent?mode=rfp");
  });

  it("offers the RFPs with an open question, newest first, and only their open questions", async () => {
    renderPanel();
    const select = await screen.findByLabelText("RFP");
    expect([...select.querySelectorAll("option")].map((o) => o.textContent)).toEqual(["Nordic Fund", "Old Fund"]);
    await screen.findByText("Question 2?");
    expect(screen.queryByText("Question 1?")).toBeNull(); // approved
    expect(screen.getByText("Question 3?")).toBeTruthy();
    expect(screen.getByText(/Has a draft/).closest("label")!.textContent).toContain("Question 2?");
    expect((screen.getByRole("button", { name: "Insert as draft" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText(/Alpha Steel AG, Climate iss1, 2025 to 2026/)).toBeTruthy(); // the preview
    expect(document.querySelector(".co-pick")).toBeTruthy(); // the list scrolls in itself (AC-61)
  });

  it("finds a question by its words", async () => {
    renderPanel();
    await screen.findByText("Question 2?");
    fireEvent.change(screen.getByLabelText("Find a question"), { target: { value: "question 3" } });
    expect(screen.queryByText("Question 2?")).toBeNull();
    expect(screen.getByText("Question 3?")).toBeTruthy();
  });

  it("warns that a question with a draft is replaced, inserts, and links to the question (AC-64)", async () => {
    const insert = vi.spyOn(companyApi, "insertCaseStudy").mockResolvedValue({} as never);
    renderPanel();
    fireEvent.click(await screen.findByLabelText(/Question 3\?/));
    expect(screen.queryByText("This replaces the draft.")).toBeNull();
    fireEvent.click(screen.getByLabelText(/Question 2\?/));
    expect(screen.getByText("This replaces the draft.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Insert as draft" }));
    expect(await screen.findByText("Inserted in Q2 of Nordic Fund.")).toBeTruthy();
    expect(insert).toHaveBeenCalledWith(7, 2, { issue_id: "iss1", content_sha256: "sha-iss1", seen_answer: "Our old words." });
    expect(screen.getByRole("link", { name: "Open Q2" }).getAttribute("href")).toBe("#/agent?mode=rfp&project=7&question=2");
  });

  it("shows why an insertion was refused and stays open", async () => {
    vi.spyOn(companyApi, "insertCaseStudy").mockRejectedValue(new Error("The case study is no longer released."));
    renderPanel();
    fireEvent.click(await screen.findByLabelText(/Question 3\?/));
    fireEvent.click(screen.getByRole("button", { name: "Insert as draft" }));
    expect((await screen.findByRole("alert")).textContent).toBe("The case study is no longer released.");
    expect(screen.getByRole("button", { name: "Insert as draft" })).toBeTruthy();
  });

  it("lets the person pick another case study and another RFP", async () => {
    vi.spyOn(companyApi, "rfpCaseStudies").mockResolvedValue({ released: [study("iss1"), study("iss2")], engagements: [] } as never);
    renderPanel();
    fireEvent.change(await screen.findByLabelText("Case study"), { target: { value: "iss2" } });
    expect(screen.getByText(/Climate iss2, 2025 to 2026/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("RFP"), { target: { value: "5" } });
    await waitFor(() => expect(screen.getByText("Question 9?")).toBeTruthy());
    expect(within(screen.getByRole("group", { name: "Question" })).queryByText("Question 3?")).toBeNull();
  });
});
