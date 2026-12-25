// A condition of Transition Barriers opens in the side panel, and `Close panel` closes it: the page must not open the panel again when it is closed, and pressing the open condition again opens it.
import { afterEach, expect, it, vi } from "vitest";
import { act, cleanup, render, screen } from "@testing-library/react";
import { useCallback, useState } from "react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { createQueryClient } from "../src/lib/queryClient";
import { PanelShowContext } from "../src/lib/contextPanel";
import { TransitionBarrierAssessment } from "../src/pages/TransitionBarrierAssessment";

const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
const MATRIX = {
  regions: ["European Union"],
  criteria: [{ code: "PWR-T1", criterion: "Grid access", sector: "Power", category: "Policy" }],
  cells: { "PWR-T1": { "European Union": { code: "PWR-T1", region: "European Union", rating: "M", status: "ratified", proposed: null } } },
};
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

/** The shell: its `show` is a new function whenever the panel opens or closes, as in the real one. */
function Shell({ opened }: { opened: () => void }) {
  const [shown, setShown] = useState(false);
  const show = useCallback(() => { if (shown) return; opened(); setShown(true); }, [shown, opened]);
  return (
    <PanelShowContext.Provider value={show}>
      <button type="button" onClick={() => setShown(false)}>Close panel</button>
      <output data-testid="shown">{String(shown)}</output>
      <MemoryRouter initialEntries={["/transitionBarrier?condition=PWR-T1"]}><TransitionBarrierAssessment /></MemoryRouter>
    </PanelShowContext.Provider>
  );
}

it("opens the condition once, and Close panel keeps it closed", async () => {
  vi.stubGlobal("matchMedia", vi.fn().mockReturnValue({ matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
    const path = new URL(input instanceof Request ? input.url : String(input), "http://x").pathname;
    if (path.endsWith("/barriers/matrix")) return json(MATRIX);
    if (path === "/api/transition-barrier/matrix") return json({ cells: [], refresh_enabled: false });
    if (path === "/api/transition-barrier/staleness") return json({ stale: 0, threshold_days: 90 });
    if (path === "/api/transition-barrier/refresh/coverage") return json({ automatable: 0, manual: 0, total_sources: 0, enabled_patterns: [] });
    return json({});
  }));
  const opened = vi.fn();
  render(<QueryClientProvider client={createQueryClient()}><Shell opened={opened} /></QueryClientProvider>);
  await vi.waitFor(() => expect(screen.getByTestId("shown").textContent).toBe("true"));
  await act(async () => { screen.getByRole("button", { name: "Close panel" }).click(); });
  await act(async () => { await new Promise((r) => setTimeout(r, 50)); });
  expect(screen.getByTestId("shown").textContent).toBe("false");
  expect(opened).toHaveBeenCalledTimes(1);
  // the address still holds the condition, so pressing the same one again must open the panel again
  await act(async () => { screen.getByRole("link", { name: "Grid access" }).click(); });
  expect(screen.getByTestId("shown").textContent).toBe("true");
  expect(opened).toHaveBeenCalledTimes(2);
});
