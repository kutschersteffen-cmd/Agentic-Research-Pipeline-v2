import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { QueryClientProvider } from "@tanstack/react-query";
import { api } from "../src/api/client";
import { AskTab } from "../src/components/AskTab";
import { TurnCard } from "../src/components/TurnCard";
import { PanelSelectionContext, PanelShowContext, type PanelSelection } from "../src/lib/contextPanel";
import { inboxRows, type OntologyActionReceipt } from "../src/lib/inbox";
import { createQueryClient } from "../src/lib/queryClient";
import * as reviewer from "../src/lib/reviewer";
import { useAskChat } from "../src/lib/useAskChat";
import { Inbox } from "../src/pages/Inbox";
import type { AgentSkill, AgentTurn } from "../src/types";

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

const SAMPLE_ACTION: OntologyActionReceipt = {
  action_id: "act_1",
  action_kind: "propose_fact_correction",
  status: "PENDING_APPROVAL",
  target_entity_kind: "Fact",
  target_entity_id: "fact_99",
  company_id: "co_1",
  rationale: "Normalized kt to tCO2e",
  payload: { value: 12000 },
  proposed_by: "alice",
  proposed_at: "2026-12-16T10:00:00Z",
  skill_id: "pcaf-climate-attribution",
};

function AskHarness() {
  const chat = useAskChat(true, "#/argus", "Argus View", () => {});
  return <AskTab canAsk chat={chat} />;
}

function InboxAt() {
  return <Inbox search={useLocation().search} />;
}

function InboxHarness({ search = "" }: { search?: string }) {
  const [sel, setSel] = useState<PanelSelection | null>(null);
  const [queries] = useState(createQueryClient);
  return (
    <QueryClientProvider client={queries}>
      <PanelSelectionContext.Provider value={setSel}>
        <PanelShowContext.Provider value={() => {}}>
          <MemoryRouter initialEntries={[`/inbox${search}`]}><InboxAt /></MemoryRouter>
        </PanelShowContext.Provider>
        <aside className="ctx-panel">
          {sel?.tabs?.source}
          {sel?.actions}
        </aside>
      </PanelSelectionContext.Provider>
    </QueryClientProvider>
  );
}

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

describe("Agent Skills & Kinetic Actions UI", () => {
  it("renders the active skill badge on TurnCard when turn.skill is set", () => {
    const turn: AgentTurn = {
      turn_id: "t1",
      thread_id: "th1",
      route: "code",
      capability: null,
      question: "Run PCAF financed emissions attribution",
      standalone_question: "Run PCAF financed emissions attribution",
      reason: "Multi-step holdings aggregation",
      status: "done",
      result: { total: 123 },
      error: null,
      exploration_id: "exp_1",
      desk_chat_id: null,
      desk_turn_id: null,
      plan_id: null,
      refine_turn_id: null,
      skill: "pcaf-climate-attribution",
    };
    render(<TurnCard turn={turn} />);
    const badges = screen.getAllByText("Skill: pcaf-climate-attribution");
    expect(badges.length).toBeGreaterThanOrEqual(1);
  });

  it("maps pending OntologyActionReceipts into Inbox Action rows and filters decided ones", () => {
    const actions: OntologyActionReceipt[] = [
      SAMPLE_ACTION,
      {
        action_id: "act_2",
        action_kind: "propose_alert_acknowledgement",
        status: "EXECUTED",
        target_entity_kind: "Run",
        target_entity_id: "run_1",
        company_id: null,
        rationale: "Already executed",
        payload: {},
        proposed_by: "alice",
        proposed_at: "2026-12-16T09:00:00Z",
      },
    ];
    const rows = inboxRows([], [], [], actions);
    expect(rows).toHaveLength(1);
    expect(rows[0].kind).toBe("Action");
    expect(rows[0].key).toBe("action/act_1");
    expect(rows[0].item).toBe("fact correction");
    expect(rows[0].action?.action_id).toBe("act_1");
  });

  it("lets analysts pick a skill and max turns in AskTab and forwards them to postAgentTurn", async () => {
    const skills: AgentSkill[] = [
      { id: "pcaf-climate-attribution", title: "PCAF Attribution", summary: "Financed emissions", route: "code", capabilities: ["semantic.query"] } as unknown as AgentSkill,
    ];
    vi.spyOn(api, "listAgentSkills").mockResolvedValue(skills);
    const postSpy = vi.spyOn(api, "postAgentTurn").mockResolvedValue({
      turn_id: "t2",
      thread_id: "th2",
      route: "code",
      capability: null,
      question: "Compute WACI",
      standalone_question: "Compute WACI",
      reason: "Skill match",
      status: "done",
      result: { waci: 42 },
      error: null,
      exploration_id: "exp_2",
      desk_chat_id: null,
      desk_turn_id: null,
      plan_id: null,
      refine_turn_id: null,
      skill: "pcaf-climate-attribution",
    });

    render(
      <QueryClientProvider client={createQueryClient()}>
        <AskHarness />
      </QueryClientProvider>,
    );

    const skillSelect = screen.getByLabelText("Skill") as HTMLSelectElement;
    await waitFor(() => expect(skillSelect.options.length).toBeGreaterThan(1));
    fireEvent.change(skillSelect, { target: { value: "pcaf-climate-attribution" } });

    const maxTurnsSelect = screen.getByLabelText("Max turns") as HTMLSelectElement;
    fireEvent.change(maxTurnsSelect, { target: { value: "3" } });

    const textarea = screen.getByRole("textbox", { name: "Question" });
    fireEvent.change(textarea, { target: { value: "Compute WACI" } });
    fireEvent.submit(textarea.closest("form")!);

    await waitFor(() => expect(postSpy).toHaveBeenCalledTimes(1));
    expect(postSpy).toHaveBeenCalledWith(
      expect.objectContaining({
        question: "Compute WACI",
        skill: "pcaf-climate-attribution",
        max_turns: 3,
      }),
    );
  });

  it("renders ActionSource and approves/rejects pending ontology actions from Inbox", async () => {
    const secondAction: OntologyActionReceipt = {
      ...SAMPLE_ACTION,
      action_id: "act_2",
      rationale: "Second action to reject",
      skill_id: null,
    };
    const called: { url: string; method?: string; body?: string }[] = [];
    vi.spyOn(reviewer, "useMe").mockReturnValue({ user_id: "u2", name: "Bob", role: "approver" });
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = new URL(typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url, "http://x");
        called.push({ url: url.pathname + url.search, method: init?.method, body: init?.body ? String(init.body) : undefined });
        if (url.pathname === "/api/runs") return json({ runs: [] });
        if (url.pathname === "/api/review/items") return json({ items: [] });
        if (url.pathname === "/api/ratings") return json([]);
        if (url.pathname === "/api/semantic/actions") return json([SAMPLE_ACTION, secondAction]);
        if (url.pathname === "/api/semantic/actions/act_1/approve") return json({ ...SAMPLE_ACTION, status: "EXECUTED" });
        if (url.pathname === "/api/semantic/actions/act_2/reject") return json({ ...secondAction, status: "REJECTED" });
        return json({});
      }),
    );

    render(<InboxHarness search="?action=act_1" />);

    await waitFor(() => expect(screen.getByText(/Skill: pcaf-climate-attribution/)).toBeTruthy());

    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(called.some((c) => c.url === "/api/semantic/actions/act_1/approve" && c.method === "POST")).toBe(true));

    await waitFor(() => expect(screen.getAllByText(/Second action to reject/).length).toBeGreaterThanOrEqual(1));
    fireEvent.click(screen.getByRole("button", { name: "Reject" }));
    await waitFor(() => expect(called.some((c) => c.url === "/api/semantic/actions/act_2/reject" && c.method === "POST")).toBe(true));
  });

  it("calls ontology action client helpers with optional status and note", async () => {
    const calls: { url: string; body?: string }[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = new URL(typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url, "http://x");
        calls.push({ url: url.pathname + url.search, body: init?.body ? String(init.body) : undefined });
        return json([SAMPLE_ACTION]);
      }),
    );

    await api.listOntologyActions();
    await api.listOntologyActions("PENDING_APPROVAL");
    await api.approveOntologyAction("act_1", "Verified against 10-K");
    await api.rejectOntologyAction("act_1", "Duplicate");

    expect(calls[0].url).toBe("/api/semantic/actions");
    expect(calls[1].url).toBe("/api/semantic/actions?status=PENDING_APPROVAL");
    expect(calls[2]).toEqual({ url: "/api/semantic/actions/act_1/approve", body: JSON.stringify({ note: "Verified against 10-K" }) });
    expect(calls[3]).toEqual({ url: "/api/semantic/actions/act_1/reject", body: JSON.stringify({ note: "Duplicate" }) });
  });

  it("approveOverride posts the letter the approver was shown (rating override, H2 AC-27b)", async () => {
    const calls: { url: string; body?: string }[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = new URL(typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url, "http://x");
        calls.push({ url: url.pathname, body: init?.body ? String(init.body) : undefined });
        return json({});
      }),
    );
    await api.approveOverride("rt_1", 2, "isin_DE000A", "BBB");
    expect(calls).toEqual([{ url: "/api/ratings/rt_1/versions/2/overrides/isin_DE000A/approve", body: JSON.stringify({ letter: "BBB" }) }]);
  });
});
