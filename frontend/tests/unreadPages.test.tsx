/** @vitest-environment jsdom */
// While a page's reads run, or after they failed, it never says that something is empty or zero.
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ReactElement } from "react";
import { createQueryClient } from "../src/lib/queryClient";
import * as reviewer from "../src/lib/reviewer";
import { ArgusGlasbox } from "../src/pages/ArgusGlasbox";
import { ArgusInspector } from "../src/pages/ArgusInspector";
import { ArgusReview } from "../src/pages/ArgusReview";
import { ArgusView } from "../src/pages/ArgusView";
import { BackgroundAgents } from "../src/pages/BackgroundAgents";
import { DataLibrary } from "../src/pages/DataLibrary";
import { Drivers } from "../src/pages/Drivers";
import { EmergingThemesDetector } from "../src/pages/EmergingThemesDetector";
import { ReportBuilder } from "../src/pages/ReportBuilder";
import { RfpAnswers } from "../src/pages/RfpAnswers";
import { RunHistory } from "../src/pages/RunHistory";
import { CompaniesPage } from "../src/features/data_hub/companies/CompaniesPage";
import { Engagements } from "../src/features/stewardiq/engagements/Engagements";
import { Issuer360 } from "../src/features/stewardiq/Issuer360";
import { StewardReporting } from "../src/features/stewardiq/reporting/StewardReporting";
import { WhatIfBody } from "../src/features/stewardiq/proxybeacon/WhatIf";

const nothing = () => undefined;
const PAGES: [string, () => ReactElement][] = [
  ["Overview", () => <ArgusView search="" />],
  ["Progress", () => <ArgusGlasbox runId={null} />],
  ["Inspector", () => <ArgusInspector runId={null} companyId={null} fieldId={null} />],
  ["Run history", () => <RunHistory search="" />],
  ["Open reviews", () => <ArgusReview runId={null} itemKey={null} />],
  ["Documents", () => <DataLibrary initialTab="parsed" />],
  ["Presentations", () => <ReportBuilder openId={null} onOpen={nothing} onSelection={nothing} />],
  ["RFP answers", () => <RfpAnswers projectId={null} onOpen={nothing} onSelection={nothing} />],
  ["Background Agents", () => <BackgroundAgents />],
  ["Companies", () => <CompaniesPage />],
  ["Issuer 360", () => <Issuer360 params={[]} />],
  ["Universes", () => <Engagements sub="universes" />],
  ["Reporting", () => <StewardReporting />],
  ["What-If", () => <WhatIfBody />],
  ["Drivers", () => <Drivers />],
  ["Emerging themes", () => <EmergingThemesDetector />],
];
const EMPTY = /\bNo [a-z ]+ (yet|found|match)|\(0\)|\b0 (parsed|companies|runs|of)|\b0\/0\b|Nothing (waits|to)/;

const show = (page: ReactElement) => {
  const client = createQueryClient();
  client.setDefaultOptions({ queries: { ...client.getDefaultOptions().queries, retry: false } });
  render(<QueryClientProvider client={client}><MemoryRouter>{page}</MemoryRouter></QueryClientProvider>);
};

beforeEach(() => {
  vi.stubGlobal("matchMedia", vi.fn().mockReturnValue({ matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
  HTMLDialogElement.prototype.showModal ??= function (this: HTMLDialogElement) { this.setAttribute("open", ""); }; // jsdom has none
  vi.spyOn(reviewer, "useMe").mockReturnValue({ user_id: "ada", name: "Ada", role: "analyst" });
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

describe.each(PAGES)("%s", (_name, page) => {
  it("says that its reads failed, without a status code or a false zero, and reads again", async () => {
    const down = vi.fn(async () => new Response(JSON.stringify({ detail: "The store is down" }), { status: 500, headers: { "content-type": "application/json" } }));
    vi.stubGlobal("fetch", down);
    show(page());
    const again = await screen.findAllByRole("button", { name: "Try again" });
    await waitFor(() => expect(screen.getAllByRole("alert").some((a) => /could not be loaded: The store is down/.test(a.textContent ?? ""))).toBe(true));
    expect(document.body.textContent).not.toMatch(/500:/);
    expect(document.body.textContent).not.toMatch(EMPTY);
    const before = down.mock.calls.length;
    fireEvent.click(again[0]);
    await waitFor(() => expect(down.mock.calls.length).toBeGreaterThan(before));
  });

  it("does not call anything empty while it reads", async () => {
    vi.stubGlobal("fetch", vi.fn(() => new Promise(() => undefined)));
    show(page());
    await new Promise((r) => setTimeout(r, 30));
    expect(document.body.textContent).not.toMatch(EMPTY);
  });
});
