import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { api } from "../src/api/client";
import { AskTab } from "../src/components/AskTab";
import { TurnCard } from "../src/components/TurnCard";
import { createQueryClient } from "../src/lib/queryClient";
import { useAskChat } from "../src/lib/useAskChat";
import type { AgentSkill, AgentTurn } from "../src/types";

function AskHarness() {
  const chat = useAskChat(true, "#/argus", "Argus View", () => {});
  return <AskTab canAsk chat={chat} />;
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

describe("Agent Skills UI", () => {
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
});
