import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { api } from "../src/api/client";
import { PanelShowContext, type PanelSelection } from "../src/lib/contextPanel";
import * as reviewer from "../src/lib/reviewer";
import { RfpAnswers } from "../src/pages/RfpAnswers";
import type { RfpProject, RfpQuestion } from "../src/types";

function Harness() {
  const [, setSel] = useState<PanelSelection | null>(null);
  return (
    <PanelShowContext.Provider value={() => {}}>
      <RfpAnswers projectId={7} onOpen={() => {}} onSelection={setSel} />
    </PanelShowContext.Provider>
  );
}

const question = (id: number, over: Partial<RfpQuestion> = {}): RfpQuestion => ({
  id, location: `RFP!A${id}`, answer_location: `RFP!B${id}`, question: `Question ${id}?`, answer: "Yes.", status: "drafted",
  flags: [], assignee: null, last_editor: null, sources: [], document_priority: 0, base_entry_id: 1, kept_share: 100,
  segments: [], unchanged: true, ...over,
});

const project = (questions: RfpQuestion[], over: Partial<RfpProject> = {}): RfpProject => ({
  id: 7, investor: "Pension Fund", due_date: null, filename: "rfp.xlsx", run_status: "done", not_located: 0,
  question_count: questions.length, approved_count: 0, answered_count: questions.filter((q) => q.status !== "no source").length,
  open_count: 0, not_checked: [], questions, ...over,
});

function signIn(role: "approver" | "analyst") {
  vi.spyOn(reviewer, "useMe").mockReturnValue({ user_id: "u1", role, name: "U", email: "u@example.com" } as ReturnType<typeof reviewer.useMe>);
}

beforeEach(() => {
  vi.stubGlobal("matchMedia", (q: string) => ({ matches: false, media: q, addEventListener: () => {}, removeEventListener: () => {} }));
  vi.spyOn(api, "listRfpProjects").mockResolvedValue([]);
  vi.spyOn(api, "listRfpLibrary").mockResolvedValue([]);
  vi.spyOn(api, "listRfpDocuments").mockResolvedValue([]);
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("RFP answers: progress and the part of the file not read", () => {
  it("shows how many are answered and fills in answers every 2 seconds while the run works", async () => {
    signIn("analyst");
    const open = (id: number) => question(id, { status: "no source", answer: "", unchanged: false });
    const working = (done: number) =>
      project([1, 2, 3].map((id) => (id <= done ? question(id) : open(id))), { run_status: "drafting", open_count: 3 - done });
    vi.spyOn(api, "getRfpProject").mockResolvedValueOnce(working(1)).mockResolvedValueOnce(working(2)).mockResolvedValue(working(3));
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      render(<Harness />);
      await screen.findByText(/1 of 3 answered/);
      await vi.advanceTimersByTimeAsync(2100);
      await screen.findByText(/2 of 3 answered/);
      await vi.advanceTimersByTimeAsync(2100);
      await screen.findByText(/3 of 3 answered/);
    } finally {
      vi.useRealTimers();
    }
  });

  it("names the lines that were not read and reads them on the button", async () => {
    signIn("analyst");
    const notRead = [{ first: "RFP!A1", last: "RFP!A150" }, { first: "RFP!A301", last: "RFP!A450" }];
    vi.spyOn(api, "getRfpProject").mockResolvedValue(project([question(1)], { not_checked: notRead }));
    const sent: unknown[] = [];
    vi.stubGlobal("fetch", vi.fn(async (req: Request) => {
      sent.push({ url: new URL(req.url).pathname, body: await req.clone().json() });
      return new Response(JSON.stringify(project([question(1)], { run_status: "detecting", not_checked: notRead })), {
        status: 200, headers: { "Content-Type": "application/json" },
      });
    }));
    render(<Harness />);
    await screen.findByText(/Part of the file was not read: RFP!A1 to RFP!A150\. Part of the file was not read: RFP!A301 to RFP!A450\./);
    fireEvent.click(screen.getByRole("button", { name: "Read the rest" }));
    await waitFor(() => expect(sent).toEqual([{ url: "/api/rfp/projects/7/autofill", body: { include_live_stewardship: false, only_not_checked: true } }]));
  });

  it("shows no notice and no button when everything was read", async () => {
    signIn("analyst");
    vi.spyOn(api, "getRfpProject").mockResolvedValue(project([question(1)]));
    render(<Harness />);
    await screen.findByText("0 of 1 approved");
    expect(screen.queryByRole("button", { name: "Read the rest" })).toBeNull();
    expect(screen.queryByText(/was not read/)).toBeNull();
  });
});
