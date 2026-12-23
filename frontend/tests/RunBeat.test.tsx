// One run list on one beat, one progress key per run (spec frontend-polling, slice 1).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup } from "@testing-library/react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../src/api/client";
import { projectApi, projectsQuery } from "../src/lib/argusProjects";
import { setToken, clearToken } from "../src/lib/auth";
import { useRunBeat, useRunProgress } from "../src/lib/runList";
import { useRuns } from "../src/lib/hubData";
import { renderWithQuery } from "./withQuery";
import type { RunManifest } from "../src/types";

const run = (status: string) => ({ run_id: "L", run_type: "extraction", status, created_at: "2026-12-04T10:00:00Z", updated_at: "2026-12-04T10:00:00Z" }) as RunManifest;

function Readers() {
  useRunBeat();
  useRuns();
  useRuns();
  return null;
}
function Projects() {
  useQuery({ ...projectsQuery, queryFn: () => projectApi.list() });
  return null;
}
function Progress({ r }: { r: RunManifest }) {
  useRunProgress(r);
  return null;
}

let runs: RunManifest[];
let listRuns: ReturnType<typeof vi.spyOn>;
let progress: ReturnType<typeof vi.spyOn>;
const tick = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));

beforeEach(() => {
  vi.useFakeTimers();
  runs = [];
  listRuns = vi.spyOn(api, "listRuns").mockImplementation(async () => ({ runs }) as never);
  progress = vi.spyOn(api, "getRunProgress").mockResolvedValue({ companies: [] } as never);
});
afterEach(() => {
  cleanup();
  clearToken();
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("the run list beat", () => {
  it("sends one request for every reader and one more per 15 s while no run is live", async () => {
    renderWithQuery(<Readers />);
    await tick(100);
    expect(listRuns).toHaveBeenCalledTimes(1);
    await tick(15_000);
    expect(listRuns).toHaveBeenCalledTimes(2);
  });

  it("reads the projects again once a run has ended: its values count there", async () => {
    const list = vi.spyOn(projectApi, "list").mockResolvedValue([]);
    runs = [run("running")];
    renderWithQuery(<><Readers /><Projects /></>);
    await tick(3_100);
    expect(list).toHaveBeenCalledTimes(1);
    runs = [run("completed")];
    await tick(3_100);
    expect(list).toHaveBeenCalledTimes(2);
  });

  it("beats every 3 s while a run is live, goes back to 15 s once it is not, and pauses while hidden", async () => {
    runs = [run("running")];
    renderWithQuery(<Readers />);
    await tick(100);
    await tick(9_000);
    expect(listRuns).toHaveBeenCalledTimes(4);
    runs = [];
    await tick(3_000);
    expect(listRuns).toHaveBeenCalledTimes(5);
    await tick(14_000);
    expect(listRuns).toHaveBeenCalledTimes(5);
    await tick(2_000);
    expect(listRuns).toHaveBeenCalledTimes(6);
    const state = vi.spyOn(document, "visibilityState", "get").mockReturnValue("hidden");
    await tick(60_000);
    expect(listRuns).toHaveBeenCalledTimes(6);
    state.mockReturnValue("visible");
    await act(async () => { document.dispatchEvent(new Event("visibilitychange")); });
    await tick(100);
    expect(listRuns).toHaveBeenCalledTimes(7);
  });

  it("a changed reviewer token refetches once, however many readers are mounted (AC-18)", async () => {
    renderWithQuery(<Readers />);
    await tick(100);
    act(() => setToken("tok"));
    await tick(1_000);
    expect(listRuns).toHaveBeenCalledTimes(2);
  });
});

describe("run progress", () => {
  it("is one request and one 3 s beat per run, however many components show it", async () => {
    const r = run("running");
    renderWithQuery(<><Progress r={r} /><Progress r={r} /></>);
    await tick(100);
    expect(progress).toHaveBeenCalledTimes(1);
    await tick(9_000);
    expect(progress).toHaveBeenCalledTimes(4);
  });

  it("does not beat for a run that is not live", async () => {
    renderWithQuery(<Progress r={run("completed")} />);
    await tick(100);
    await tick(30_000);
    expect(progress).toHaveBeenCalledTimes(1);
  });
});
