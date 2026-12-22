// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { TurnCard } from "../src/components/TurnCard";
import { scanDisclosureText, type DisclosureFinding, type DisclosureScanResult } from "../src/lib/disclosureGuard";
import { buildTurnHtmlDocument } from "../src/lib/turnExport";
import type { AgentTurn } from "../src/types";

function makeTurn(overrides: Partial<AgentTurn> = {}): AgentTurn {
  return {
    turn_id: "turn-guard-1",
    question: "What is our stance on Big Tech governance?",
    standalone_question: "What is our stance on Big Tech governance?",
    route: "code",
    capability: null,
    skill: "voice-portfolio-stewardship",
    reason: "matched voice-portfolio-stewardship",
    status: "done",
    result: null,
    narrative: "We raised board independence during our Q1 2026 meeting. Separately, the company announced a new lead director.",
    narrative_unverified: [],
    error: null,
    plan_id: null,
    desk_chat_id: null,
    exploration_id: null,
    ...overrides,
  };
}

describe("Public Disclosure Language Guard (frontend)", () => {
  afterEach(() => cleanup());

  it("flags BLOCK and WARN phrasing and passes strictly factual prose", () => {
    const blocked: DisclosureScanResult = scanDisclosureText(
      "Following our engagement (alongside broader market developments), the company changed its policy.",
    );
    expect(blocked.hasBlock).toBe(true);
    const first: DisclosureFinding = blocked.findings[0];
    expect(first.ruleId).toBe("sole_or_implied_causality");
    expect(first.suggestion).toContain("Separately");

    const warned = scanDisclosureText("Our process delivers real-world impact and guarantees returns.");
    expect(warned.hasBlock).toBe(false);
    expect(warned.hasWarn).toBe(true);
    expect(warned.findings.length).toBe(2);

    const clean = scanDisclosureText(
      "We raised dual-class voting during our Q1 2026 meeting. Separately, the issuer published its 2026 proxy statement.",
    );
    expect(clean.findings).toHaveLength(0);
  });

  it("blocks TurnCard ShareBar exports and renders alert banner on BLOCK wording", () => {
    render(
      <TurnCard
        turn={makeTurn({
          narrative: "Following our engagement, the board adopted a sunset clause.",
        })}
      />,
    );
    expect(screen.getByRole("alert").textContent).toContain("Export blocked");
    expect(screen.getByRole("alert").textContent).toContain("Following our engagement");
    expect((screen.getByRole("button", { name: "Copy brief" }) as HTMLButtonElement).disabled).toBe(true);
    expect((screen.getByRole("button", { name: "Word (.docx)" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("shows warning banner while permitting export on WARN wording and annotates HTML footer", () => {
    const warnTurn = makeTurn({
      narrative: "Our stewardship programme delivers real-world impact across global equities.",
    });
    render(<TurnCard turn={warnTurn} />);
    expect(screen.getByRole("status").textContent).toContain("Disclosure wording review:");
    expect((screen.getByRole("button", { name: "Copy brief" }) as HTMLButtonElement).disabled).toBe(false);
    expect(buildTurnHtmlDocument(warnTurn)).toContain("Disclosure Review:");
  });

  it("scans the earlier reads of a turn too", () => {
    render(<TurnCard turn={makeTurn({
      route: "read", capability: "query_votes", narrative: null, result: { rows: [{ note: "clean" }] },
      earlier_reads: [{ capability: "query_votes", result: { rows: [{ note: "Following our engagement, the board adopted a sunset clause." }] } }],
    })} />);
    expect(screen.getByRole("alert").textContent).toContain("Export blocked");
  });

  it("shows no disclosure banner on clean factual output", () => {
    render(<TurnCard turn={makeTurn()} />);
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.queryByRole("status")).toBeNull();
  });
});
