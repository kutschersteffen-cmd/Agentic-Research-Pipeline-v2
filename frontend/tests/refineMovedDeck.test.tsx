// Spec new-screens slice 8 (AC-71): Refine is no screen any more. A deck that belongs to a presentation opens the presentation's thread;
// any other deck keeps its own thread at `#/agent/refine/deck/<id>`.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, waitFor } from "@testing-library/react";
import { renderWithQuery as render } from "./withQuery";
import { AgentScreen } from "./AgentScreen";

const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
const replace = vi.fn();
let presentations: { report_id: string }[];

beforeEach(() => {
  presentations = [];
  replace.mockClear();
  vi.stubGlobal("matchMedia", vi.fn().mockReturnValue({ matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
  window.HTMLElement.prototype.scrollTo = vi.fn();
  Object.defineProperty(window, "location", { configurable: true, value: { ...window.location, replace } });
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
    const path = new URL(input instanceof Request ? input.url : String(input), "http://x").pathname;
    if (path === "/api/agent/presentations") return json(presentations);
    return json([]);
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("moves a deck of a presentation to the presentation's thread", async () => {
  presentations = [{ report_id: "d1" }];
  render(<AgentScreen initial={{ kind: "refine", id: "deck/d1" }} />);
  await waitFor(() => expect(replace).toHaveBeenCalledWith("#/agent/presentation/d1"));
});

it("keeps the thread of a deck that is no presentation where it is", async () => {
  presentations = [{ report_id: "other" }];
  render(<AgentScreen initial={{ kind: "refine", id: "deck/d1" }} />);
  const asked = () => vi.mocked(fetch).mock.calls.some(([input]) => (input instanceof Request ? input.url : String(input)).includes("/api/agent/presentations"));
  await waitFor(() => expect(asked()).toBe(true));
  await new Promise((r) => setTimeout(r, 50)); // the answer has come and was read
  expect(replace).not.toHaveBeenCalled();
});
