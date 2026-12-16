import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { TurnCard } from "../src/components/TurnCard";
import { inboxRows, type OntologyActionReceipt } from "../src/lib/inbox";
import type { AgentTurn } from "../src/types";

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
      {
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
      },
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
});
