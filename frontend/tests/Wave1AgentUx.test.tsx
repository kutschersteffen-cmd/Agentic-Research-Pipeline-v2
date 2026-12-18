import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { api } from "../src/api/client";
import { AskTab } from "../src/components/AskTab";
import { askContext, formatQuestion, OUTPUT_FORMATS, suggestionsFor } from "../src/lib/askContext";
import { PanelShowContext, type PanelSelection } from "../src/lib/contextPanel";
import { createQueryClient } from "../src/lib/queryClient";
import * as reviewer from "../src/lib/reviewer";
import { useAskChat } from "../src/lib/useAskChat";
import { RfpAnswers } from "../src/pages/RfpAnswers";
import type { AgentSkill, AgentTurn, RfpProject } from "../types";

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

function AskHarness({ hash = "#/stewardship/review", title = "StewardIQ" }: { hash?: string; title?: string }) {
  const chat = useAskChat(true, hash, title, () => {});
  return <AskTab chat={chat} />;
}

function RfpHarness({ projectId = 7 }: { projectId?: number | null }) {
  const [sel, setSel] = useState<PanelSelection | null>(null);
  return (
    <PanelShowContext.Provider value={() => {}}>
      <RfpAnswers projectId={projectId} onOpen={() => {}} onSelection={setSel} />
      <aside data-testid="rfp-library-panel">{sel?.tabs?.library}</aside>
    </PanelShowContext.Provider>
  );
}

const SAMPLE_PROJECT: RfpProject = {
  id: 7,
  investor: "Nordic Pension Fund",
  due_date: "2027-01-15",
  filename: "stewardship_rfp.docx",
  run_status: "done",
  not_located: 0,
  question_count: 1,
  approved_count: 0,
  questions: [
    {
      id: 101,
      location: "Q1",
      answer_location: "A1",
      question: "What is your stance on Big Tech dual-class voting?",
      answer: "",
      status: "no source",
      flags: [],
      assignee: null,
      last_editor: null,
      sources: [],
      document_priority: null,
      base_entry_id: null,
      kept_share: null,
      segments: [],
    },
  ],
};

beforeEach(() => {
  vi.stubGlobal("matchMedia", (q: string) => ({
    matches: false,
    media: q,
    addEventListener: () => {},
    removeEventListener: () => {},
  }));
  Element.prototype.scrollIntoView = vi.fn();
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("Wave 1 — Workspace-aware Ask context, Output Format, and RFP StewardIQ controls", () => {
  it("resolves workspace, issuer360, and RFP document contexts with tailored suggestions", () => {
    const rfp = askContext("#/agent?mode=rfp&project=7", "RFP Answers");
    expect(rfp.context).toEqual({ workspace: "stewardiq", document: { kind: "rfp", id: "7" } });
    expect(suggestionsFor(rfp)[0]).toContain("DWS Stewardship Policy");

    const rfpDirect = askContext("#/rfp?project=9", "");
    expect(rfpDirect.label).toBe("RFP Answers");
    expect(rfpDirect.context).toEqual({ workspace: "stewardiq", document: { kind: "rfp", id: "9" } });

    const issuer = askContext("#/issuer360/AAPL", "Apple Inc.");
    expect(issuer.kind).toBe("Company");
    expect(issuer.context).toEqual({ workspace: "stewardiq", company_id: "AAPL" });
    expect(suggestionsFor(issuer)[0]).toContain("proxy voting history");

    const stewardWs = askContext("#/engagements", "Engagements");
    expect(stewardWs.kind).toBe("Workspace");
    expect(stewardWs.context.workspace).toBe("stewardiq");
    expect(suggestionsFor(stewardWs)[0]).toContain("Big Tech governance");

    const home = askContext("#/", "Home");
    expect(suggestionsFor(home)).toEqual(["Which runs failed?", "Which items wait longest?"]);
  });

  it("formats questions cleanly for all 6 canonical output formats and leaves Auto untouched", () => {
    expect(OUTPUT_FORMATS.length).toBe(7);
    expect(formatQuestion("  How did we vote?  ", "auto")).toBe("How did we vote?");
    expect(formatQuestion("How did we vote?", "executive_brief")).toBe("How did we vote?\n[Output format: Executive Brief]");
    expect(formatQuestion("How did we vote?", "vote_rationale")).toBe("How did we vote?\n[Output format: Vote Rationale]");
    expect(formatQuestion("   ", "portfolio_table")).toBe("");
  });

  it("renders workspace suggestions and appends chosen output format when sending a turn in AskTab", async () => {
    const skills: AgentSkill[] = [
      { id: "voice-portfolio-stewardship", description: "Stewardship", routes: ["read", "code"], capabilities: ["query_stewardship"], triggers: ["VOICE"] },
    ];
    vi.spyOn(api, "listTurnThreads").mockResolvedValue([]);
    vi.spyOn(api, "listAgentSkills").mockResolvedValue(skills);
    const posted: unknown[] = [];
    vi.spyOn(api, "postAgentTurn").mockImplementation(async (body) => {
      posted.push(body);
      return {
        turn_id: "t-fmt",
        thread_id: "th-fmt",
        route: "read",
        capability: "query_stewardship",
        question: body.question,
        standalone_question: body.question,
        reason: "ok",
        status: "done",
        result: { rows: [] },
        error: null,
        exploration_id: null,
        desk_chat_id: null,
        desk_turn_id: null,
        plan_id: null,
        refine_turn_id: null,
        skill: body.skill ?? null,
      } satisfies AgentTurn;
    });

    const qc = createQueryClient();
    render(
      <QueryClientProvider client={qc}>
        <AskHarness hash="#/engagements" title="Engagements" />
      </QueryClientProvider>,
    );

    expect(await screen.findByText(/Big Tech governance/i)).toBeTruthy();

    fireEvent.change(screen.getByLabelText("Output format"), { target: { value: "executive_brief" } });
    fireEvent.change(screen.getByLabelText("Question"), { target: { value: "Summarize Big Tech voting" } });
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));

    await waitFor(() => expect(posted.length).toBe(1));
    expect((posted[0] as { question: string }).question).toBe("Summarize Big Tech voting\n[Output format: Executive Brief]");
  });

  it("toggles live StewardIQ evidence on RfpAnswers autofill and syncs DWS Stewardship Statement library", async () => {
    vi.spyOn(reviewer, "useMe").mockReturnValue({
      user_id: "approver-1",
      role: "approver",
      name: "Approver",
      email: "approver@example.com",
    } as ReturnType<typeof reviewer.useMe>);
    vi.spyOn(api, "getRfpProject").mockResolvedValue(SAMPLE_PROJECT);
    vi.spyOn(api, "listRfpProjects").mockResolvedValue([SAMPLE_PROJECT]);
    vi.spyOn(api, "listRfpLibrary").mockResolvedValue([]);
    vi.spyOn(api, "listRfpDocuments").mockResolvedValue([]);
    const autofillSpy = vi.spyOn(api, "autofillRfp").mockResolvedValue({ ...SAMPLE_PROJECT, run_status: "drafting" });
    const syncSpy = vi.spyOn(api, "syncDwsStewardshipLibrary").mockResolvedValue({ inserted: 14, skipped: 0, total: 14 });

    render(<RfpHarness projectId={7} />);

    const liveToggle = await screen.findByLabelText(/Live StewardIQ evidence/i);
    fireEvent.click(liveToggle);
    fireEvent.click(screen.getByRole("button", { name: "Auto-fill again" }));
    await waitFor(() => expect(autofillSpy).toHaveBeenCalledWith(7, true));

    const syncBtn = await screen.findByRole("button", { name: "Sync DWS Stewardship Statement" });
    fireEvent.click(syncBtn);
    await waitFor(() => expect(syncSpy).toHaveBeenCalledTimes(1));
    expect(await screen.findByText("DWS Stewardship Statement synced: 14 added, 0 already present (14 total).")).toBeTruthy();
  });

  it("calls the Wave 1 RFP client endpoints with expected HTTP payloads", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/api/rfp/library/sync-stewardship") && init?.method === "POST") {
        return json({ inserted: 14, skipped: 0, total: 14 });
      }
      if (url.endsWith("/api/rfp/projects/7/autofill") && init?.method === "POST") {
        expect(JSON.parse(String(init.body))).toEqual({ include_live_stewardship: true });
        return json(SAMPLE_PROJECT);
      }
      return json({}, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const synced = await api.syncDwsStewardshipLibrary();
    expect(synced).toEqual({ inserted: 14, skipped: 0, total: 14 });
    const proj = await api.autofillRfp(7, true);
    expect(proj.id).toBe(7);
  });
});
