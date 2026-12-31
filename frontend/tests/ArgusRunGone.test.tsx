// Results and Inspector of a run that does not exist (spec recheck-findings, slice 2: AC-25 to AC-28).
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { ArgusInspector } from "../src/pages/ArgusInspector";
import { ArgusRunPage } from "../src/pages/ArgusRunPage";
import { createQueryClient } from "../src/lib/queryClient";
import { PanelHost } from "./PanelHost";

const GONE = "This run does not exist. It may have been deleted.";
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

/** The API with this answer to the run's progress; the list of results answers 200, as it does for an unknown run. */
function stub(progress: () => Response, others: () => Response = () => json({ total: 0, results: [] })) {
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
    const { pathname } = new URL(input instanceof Request ? input.url : String(input), "http://x");
    if (pathname.endsWith("/progress")) return progress();
    if (pathname === "/api/runs") return json({ runs: [] });
    if (pathname.endsWith("/calls") && others().ok) return json([]);
    return others();
  }));
}
const mount = (page: React.ReactElement) => render(<QueryClientProvider client={createQueryClient()}><MemoryRouter><PanelHost>{page}</PanelHost></MemoryRouter></QueryClientProvider>);
const PAGES: [string, React.ReactElement][] = [
  ["Results", <ArgusRunPage runId="extraction_unknown" />],
  ["Inspector", <ArgusInspector runId="extraction_unknown" companyId={null} fieldId={null} />],
];
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe.each(PAGES)("%s", (title, page) => {
  it("names a run that does not exist and leads to Run history, with nothing else", async () => {
    stub(() => json({ detail: "Run not found" }, 404));
    mount(page);
    expect((await screen.findByText(GONE)).getAttribute("role")).toBe("status");
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe(title);
    expect(screen.getAllByRole("link").map((a) => [a.textContent, a.getAttribute("href")])).toEqual([["Open Run history", "#/argus/runs"]]);
    expect(screen.queryByRole("button")).toBeNull();
    expect(screen.queryByRole("complementary")).toBeNull(); // the right panel is empty
  });

  it.each([["another 404", 404, "No such page"], ["a server error", 500, "Internal Server Error"]])("does not take %s for a missing run", async (_, status, detail) => {
    stub(() => json({ detail }, status), () => json({ detail }, status));
    mount(page);
    expect((await screen.findAllByRole("alert")).length).toBeGreaterThan(0);
    expect(screen.queryByText(GONE)).toBeNull();
  });
});

it("a run that waits and has no values yet stays as it is", async () => {
  stub(() => json({ companies: [{ company_id: "C", name: "Acme", percent: 0, stages: {} }] }));
  mount(<ArgusRunPage runId="R" />);
  await waitFor(() => expect(screen.getByRole("row", { name: /Acme/ })).toBeTruthy());
  expect(screen.queryByText(GONE)).toBeNull();
});
