// General rules of the main screens: empty, no hit and a failed read are three things; a column no row has a value for is left out.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { plural } from "../src/components/argus/ObjectResults";
import { EngagementList } from "../src/features/stewardiq/desk/EngagementList";
import type { Row } from "../src/features/stewardiq/desk/engagements";
import { createQueryClient } from "../src/lib/queryClient";
import { ArgusView } from "../src/pages/ArgusView";
import { PanelHost } from "./PanelHost";

const RUN = { run_id: "r1", run_type: "extraction", status: "completed", created_at: "2026-12-29T08:00:00Z", updated_at: "2026-12-29T08:00:00Z", params: { schema_name: "Climate" }, company_count: 2, completed_count: 2, failed_count: 0 };
function mount(page: React.ReactNode, answers: Record<string, unknown>, refused: string[] = []) {
  vi.stubGlobal("fetch", async (input: RequestInfo | URL) => {
    const path = new URL(input instanceof Request ? input.url : String(input), "http://x").pathname;
    return refused.includes(path) ? Response.json({ detail: "down" }, { status: 503 }) : Response.json(answers[path] ?? []);
  });
  render(<QueryClientProvider client={createQueryClient()}><MemoryRouter><PanelHost>{page}</PanelHost></MemoryRouter></QueryClientProvider>);
}
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("the overview of Argus", () => {
  it("without any run or draft shows one card with the next step, no filters and no table", async () => {
    mount(<ArgusView search="" />, { "/api/runs": { runs: [] }, "/api/argus/flows": { flows: [] } });
    expect(await screen.findByText("No runs yet")).toBeTruthy();
    expect(screen.getAllByRole("link", { name: "Start extraction" })).toHaveLength(1);
    expect(screen.queryByRole("group", { name: "Filter runs by status" })).toBeNull();
    expect(screen.queryByRole("table")).toBeNull();
  });
  it("says that a filter has no hit, and leads back to all runs", async () => {
    mount(<ArgusView search="" />, { "/api/runs": { runs: [RUN] }, "/api/argus/flows": { flows: [] } });
    fireEvent.click(await screen.findByRole("button", { name: "Failed (0)" }));
    expect(screen.getByText(/No run with this status/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Show all" }));
    expect(screen.queryByText(/No run with this status/)).toBeNull();
  });
  it("does not call the page empty when the drafts could not be read", async () => {
    mount(<ArgusView search="" />, { "/api/runs": { runs: [] } }, ["/api/argus/flows"]);
    expect((await screen.findByRole("alert")).textContent).toContain("The drafts");
    expect(screen.queryByText("No runs yet")).toBeNull();
  });
});

const row = (id: string, more: Partial<Row> = {}) => ({ engagement_id: id, company: `Company ${id}`, goal: "Publish a target", theme: "Transition", step: "Contacted", next_step: null, no_reply_days: null, lead: null, escalation: [], result: null, our_part: null, closed_on: null, simulated: false, ...more }) as unknown as Row;
const heads = () => screen.getAllByRole("columnheader").map((h) => h.textContent);

describe("the list of engagements", () => {
  it("leaves out the columns no engagement has a value for", () => {
    mount(<EngagementList state="open" rows={[row("1"), row("2")]} />, {});
    expect(heads()).toEqual(["Company", "Goal", "Theme", "Stage"]);
    expect(screen.getAllByRole("row")[1].querySelectorAll("td")).toHaveLength(4);
  });
  it("shows a column for every row as soon as one row has a value", () => {
    mount(<EngagementList state="open" rows={[row("1"), row("2", { lead: "Ana", next_step: { text: "Call", due: "2027-03-01" } } as never)]} />, {});
    expect(heads()).toEqual(["Company", "Goal", "Theme", "Stage", "Next step", "Due", "Lead"]);
    expect(screen.getAllByRole("row")[1].querySelectorAll("td")).toHaveLength(7);
  });
});

it("a kind of object that is a plural already stays as it is", () => {
  expect(["Emissions", "Safeguard", "Loss", "Policy", "Pay component", "Status"].map(plural)).toEqual(["Emissions", "Safeguards", "Losses", "Policies", "Pay components", "Statuses"]);
});
