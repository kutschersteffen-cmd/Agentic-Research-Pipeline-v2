import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { api } from "../src/api/client";
import { ContextPanel } from "../src/components/ContextPanel";
import { Rail } from "../src/components/workbench/Rail";
import { PANEL_MAX, type ContextPanelState } from "../src/lib/contextPanel";
import { createQueryClient } from "../src/lib/queryClient";
import { AskPanelContext, useAskChat } from "../src/lib/useAskChat";

function PanelChatHarness() {
  const [width, setWidth] = useState(440);
  const [chosen, setChosen] = useState<string | null>("ask");
  const panel = {
    docked: true,
    shown: true,
    width,
    chosen,
    selection: null,
    show: (tab?: string) => { if (tab) setChosen(tab); },
    hide: () => {},
    setSelection: () => {},
    setTab: setChosen,
    setWidth,
  } as unknown as ContextPanelState;
  const chat = useAskChat(true, "#/agent?mode=rfp&project=7", "RFP Answers", panel.show);
  return (
    <AskPanelContext.Provider value={{ show: chat.show, about: chat.about, asking: chat.asking !== null }}>
      <button
        type="button"
        onClick={() => chat.about(
          { workspace: "stewardiq" },
          "Explain our proxy voting stance",
          { skill: "voice-portfolio-stewardship", format: "vote_rationale", maxTurns: 3 },
        )}
      >
        Trigger contextual ask
      </button>
      <ContextPanel panel={panel} chat={chat} title="RFP Answers" />
    </AskPanelContext.Provider>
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
  vi.spyOn(api, "listTurnThreads").mockResolvedValue([]);
  vi.spyOn(api, "listAgentSkills").mockResolvedValue([
    { id: "voice-portfolio-stewardship", description: "Stewardship", routes: ["read", "code"], capabilities: ["query_stewardship"], triggers: ["VOICE"] },
  ]);
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("Wave 2 — Chat window positioning, width toggle, Rail Ask trigger, and contextual skill handoff", () => {
  it("toggles ContextPanel between compact (340 px) and expanded (560 px) widths and exposes Full screen link", async () => {
    const qc = createQueryClient();
    render(
      <QueryClientProvider client={qc}>
        <PanelChatHarness />
      </QueryClientProvider>,
    );

    const expandBtn = screen.getByRole("button", { name: "Expand panel" });
    expect(expandBtn.getAttribute("aria-pressed")).toBe("false");
    fireEvent.click(expandBtn);

    const compactBtn = screen.getByRole("button", { name: "Compact panel" });
    expect(compactBtn.getAttribute("aria-pressed")).toBe("true");
    expect(screen.getByRole("separator", { name: "Resize panel" }).getAttribute("aria-valuenow")).toBe(String(PANEL_MAX));

    fireEvent.click(compactBtn);
    expect(screen.getByRole("button", { name: "Expand panel" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Full" }).getAttribute("href")).toBe("#/agent");
  });

  it("pre-selects skill, output format, maxTurns, and prompt when AskPanelContext.about() is called with options", async () => {
    const qc = createQueryClient();
    render(
      <QueryClientProvider client={qc}>
        <PanelChatHarness />
      </QueryClientProvider>,
    );

    await screen.findByRole("option", { name: "voice-portfolio-stewardship" });
    fireEvent.click(screen.getByRole("button", { name: "Trigger contextual ask" }));

    expect((screen.getByLabelText("Skill") as HTMLSelectElement).value).toBe("voice-portfolio-stewardship");
    expect((screen.getByLabelText("Output format") as HTMLSelectElement).value).toBe("vote_rationale");
    expect((screen.getByLabelText("Max turns") as HTMLSelectElement).value).toBe("3");
    expect((screen.getByLabelText("Question") as HTMLTextAreaElement).value).toBe("Explain our proxy voting stance");
  });

  it("renders the 1-click Ask ARP button in the Rail and invokes onAsk when clicked", () => {
    const onAsk = vi.fn();
    render(
      <Rail
        hash="#/stewardiq"
        inbox={null}
        onSearch={() => {}}
        onAsk={onAsk}
        askShown={true}
        panelShown={true}
        onPanel={() => {}}
      />,
    );

    const askBtn = screen.getByRole("button", { name: "Ask ARP" });
    expect(askBtn.getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(askBtn);
    expect(onAsk).toHaveBeenCalledTimes(1);
  });
});
