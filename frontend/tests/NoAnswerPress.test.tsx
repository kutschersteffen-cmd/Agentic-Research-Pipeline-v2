// What a storing press, a file check and a page say when ARP does not answer (spec recheck-findings, slice 1), with the real client.
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../src/api/client";
import { typedApi, unwrap } from "../src/api/typedClient";
import { ProjectList } from "../src/features/argus/projects/ProjectList";
import { Feeds } from "../src/features/data_hub";
import * as reviewer from "../src/lib/reviewer";
import { createQueryClient } from "../src/lib/queryClient";
import { readFirst, storing } from "../src/lib/storing";
import { never, NO_ANSWER_YET, NOT_SAVED, seconds, stopClock } from "./noAnswer";

afterEach(() => { cleanup(); vi.useRealTimers(); vi.unstubAllGlobals(); vi.restoreAllMocks(); });

const down = async () => { throw new TypeError("Failed to fetch"); };
const press = () => api.approvePlan("p1").then(() => "stored", (e: Error) => e.message);

describe("a storing press", () => {
  it.each<[string, () => Promise<Response>, string]>([
    ["a status 504 (AC-12)", async () => new Response("Gateway Timeout", { status: 504 }), NO_ANSWER_YET],
    ["a connection that breaks after 6 s (AC-12)", async () => { vi.setSystemTime(Date.now() + 6000); return down(); }, NO_ANSWER_YET],
    ["a connection that fails at once (AC-9)", down, NOT_SAVED],
    ["a 500 without a text of ARP (AC-10)", async () => new Response("Internal Server Error", { status: 500 }), NOT_SAVED],
  ])("%s", async (_what, answer, says) => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.stubGlobal("fetch", answer);
    expect(await press()).toBe(says);
  });

  it("sends nothing when the read before it gets no answer (AC-48)", async () => {
    const send = vi.fn();
    vi.stubGlobal("fetch", never);
    stopClock();
    const pressed = readFirst(async () => unwrap(await typedApi.GET("/api/me")))
      .then(() => storing(send)).then(() => "stored", (e: Error) => e.message);
    await seconds(30);
    expect(await pressed).toBe(NOT_SAVED);
    expect(send).not.toHaveBeenCalled();
  });
});

describe("Feeds", () => {
  const show = (path: string[]) => {
    vi.spyOn(reviewer, "useMe").mockReturnValue({ user_id: "u", name: "U", role: "analyst", roles: ["holdings_reader"] } as never);
    render(<QueryClientProvider client={createQueryClient()}><MemoryRouter initialEntries={[`/feeds/${path.join("/")}`]}><Feeds params={path} /></MemoryRouter></QueryClientProvider>);
  };
  const STEP = { status: "now", text: "" };
  const HUB = { in_use: null, new: null, waiting: null, accepted: [], coming_up: [], points: [], feeds: [], steps: { load: STEP, match: STEP, check: STEP, release: STEP } };

  it("says in plain words why a file could not be checked (AC-17)", async () => {
    const answers = [down, async () => new Response("Internal Server Error", { status: 500 })];
    vi.stubGlobal("fetch", async (input: RequestInfo | URL) => {
      const url = input instanceof Request ? input.url : String(input);
      if (url.endsWith("/loads/check")) return answers.shift()!();
      return Response.json(url.endsWith("/state") ? HUB : { loads: [] });
    });
    show(["load", "security_master"]);
    fireEvent.change(await screen.findByLabelText("File"), { target: { files: [new File(["x"], "nov.csv")] } });
    expect((await screen.findByRole("alert")).textContent).toMatch(/^ARP did not answer/);
    fireEvent.click(screen.getByRole("button", { name: "Check file" }));
    await waitFor(() => expect(screen.getByRole("alert").textContent).toMatch(/^The server had a problem/));
    expect(document.body.textContent).not.toMatch(/Failed to fetch|Internal Server Error/);
  });
});

it("a page whose read fails says that ARP did not answer (AC-19)", async () => {
  vi.stubGlobal("fetch", down);
  render(<QueryClientProvider client={createQueryClient()}><MemoryRouter><ProjectList /></MemoryRouter></QueryClientProvider>);
  const line = await screen.findByRole("alert", {}, { timeout: 8000 });
  expect(line.textContent).toContain("could not be loaded: ARP did not answer.");
  expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy();
  expect(document.body.textContent).not.toContain("Failed to fetch");
}, 10_000);
