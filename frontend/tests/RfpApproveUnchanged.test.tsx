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

const project = (questions: RfpQuestion[]): RfpProject => ({
  id: 7, investor: "Pension Fund", due_date: null, filename: "rfp.xlsx", run_status: "done", not_located: 0,
  question_count: questions.length, approved_count: 0, questions,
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

describe("RFP answers: approve all unchanged", () => {
  it("sends the shown unchanged questions, after the figures are ticked", async () => {
    signIn("approver");
    const rows = [question(1), question(2, { flags: ["check figure"] }), question(3), question(4, { unchanged: false, status: "no source", answer: "" })];
    vi.spyOn(api, "getRfpProject").mockResolvedValue(project(rows));
    const sent: unknown[] = [];
    vi.stubGlobal("fetch", vi.fn(async (req: Request) => {
      sent.push(await req.clone().json());
      return new Response(JSON.stringify({ approved: 3, skipped: 0, project: project(rows.map((q) => ({ ...q, status: "approved", unchanged: false }))) }), {
        status: 200, headers: { "Content-Type": "application/json" },
      });
    }));
    render(<Harness />);
    const button = await screen.findByRole("button", { name: "Approve 3 unchanged answers" });
    expect((button as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByLabelText("1 of these answers contains figures. I have checked them."));
    expect((button as HTMLButtonElement).disabled).toBe(false);
    fireEvent.click(button);
    await waitFor(() => expect(sent).toEqual([{ question_ids: [1, 2, 3], confirm_figures: true }]));
    await waitFor(() => expect(screen.queryByRole("button", { name: /unchanged answer/ })).toBeNull());
  });

  it("needs no tick box when no answer has figures, and is for approvers only", async () => {
    signIn("approver");
    vi.spyOn(api, "getRfpProject").mockResolvedValue(project([question(1)]));
    render(<Harness />);
    const button = await screen.findByRole("button", { name: "Approve 1 unchanged answer" });
    expect((button as HTMLButtonElement).disabled).toBe(false);
    expect(screen.queryByRole("checkbox", { name: /figures/ })).toBeNull();
    cleanup();
    vi.restoreAllMocks();
    signIn("analyst");
    vi.spyOn(api, "getRfpProject").mockResolvedValue(project([question(1)]));
    render(<Harness />);
    await screen.findByRole("button", { name: "Question 1?" });
    expect(screen.queryByRole("button", { name: /unchanged answer/ })).toBeNull();
  });

  it("clears the tick when another answer with figures arrives while the run works", async () => {
    signIn("approver");
    const working = (rows: RfpQuestion[]) => ({ ...project(rows), run_status: "drafting" as const });
    const first = [question(1, { flags: ["check figure"] })];
    const second = [...first, question(2, { flags: ["check figure"] })];
    vi.spyOn(api, "getRfpProject").mockResolvedValueOnce(working(first)).mockResolvedValue(working(second));
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      render(<Harness />);
      const tick = await screen.findByLabelText("1 of these answers contains figures. I have checked them.");
      fireEvent.click(tick);
      expect((tick as HTMLInputElement).checked).toBe(true);
      await vi.advanceTimersByTimeAsync(4000);
      const again = await screen.findByLabelText("2 of these answers contain figures. I have checked them.");
      expect((again as HTMLInputElement).checked).toBe(false);
      expect((screen.getByRole("button", { name: "Approve 2 unchanged answers" }) as HTMLButtonElement).disabled).toBe(true);
    } finally {
      vi.useRealTimers();
    }
  });
});
