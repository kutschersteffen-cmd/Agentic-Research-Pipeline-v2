// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import { api } from "../src/api/client";
import { QueryClientProvider } from "@tanstack/react-query";
import { HomePage } from "../src/pages/Home";
import { useRunBeat } from "../src/lib/runList";
import { createQueryClient } from "../src/lib/queryClient";
import { clearToken, setToken } from "../src/lib/auth";
import { triageApi } from "../src/features/stewardiq/triage/triage";

afterEach(() => {
  cleanup();
  clearToken();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

function Beat() {
  useRunBeat();
  return null;
}

describe("Home after the first sign-in", () => {
  it("drops the 401 notice by itself once a token is entered", async () => {
    clearToken();
    const listRuns = vi.spyOn(api, "listRuns").mockRejectedValueOnce(new Error("401: unauthorized")).mockResolvedValue({ runs: [] } as never);
    vi.spyOn(api, "listDrafts").mockResolvedValue({ drafts: [] } as never);
    vi.spyOn(triageApi, "queue").mockResolvedValue({ pending_count: 0 } as never);
    vi.spyOn(api, "listEngagementRecords").mockResolvedValue({ records: [] } as never);
    vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener: () => {}, removeEventListener: () => {}, addListener: () => {}, removeListener: () => {} }));
    render(
      <QueryClientProvider client={createQueryClient()}>
        <Beat />
        <HomePage />
      </QueryClientProvider>,
    );
    expect(await screen.findByText(/Runs could not be loaded: 401/)).toBeTruthy();
    act(() => setToken("tok"));
    await waitFor(() => expect(screen.queryByText(/Runs could not be loaded/)).toBeNull());
    expect(listRuns).toHaveBeenCalledTimes(2);
  });
});
